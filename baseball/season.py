"""1日の進行: 試合、疲れと故障、一軍登録の入れ替え、二軍の成績、優勝の判定"""
import datetime
import json
import math

from . import awards, data, game, offseason, postseason, roster, schedule, stats
from .model import BAT, PIT, B, P

RAIN = .045             # 屋根のない球場で雨天中止になる割合
FORM_KEEP, FORM_SD = .80, 2.0   # 調子は週ごとに前の値の FORM_KEEP 倍に戻り、FORM_SD だけぶれる
RECOVER = 11            # 1日で抜ける投球の疲れ(球数)
FARM_LEVEL = 37         # 二軍の対戦相手の平均的な能力


def advance_day(w):
    """1日進める。オフは予定のある日だけ動きがある"""
    w.date += datetime.timedelta(1)
    today = w.date.isoformat()
    yesterday = (w.date - datetime.timedelta(1)).isoformat()
    for p in w.players.values():
        if p.tired or p.streak:
            p.tired = max(0.0, p.tired - RECOVER)
            if p.last_pit != yesterday:
                p.streak = 0
            p.dirty = True
        if p.inj_until and p.inj_until <= today:
            p.inj_until = p.inj_name = ''
            p.dirty = True
    if w.phase == 'off':
        todo = offseason.calendar(w).get(w.date) if w.off_from else None
        if todo == 'awards':
            awards.decide(w)
        elif todo:
            offseason.STEPS[todo](w)
            if todo == 'new_year':
                w.off_from = ''
    elif w.date.weekday() == 0:
        weekly(w)
    games = w.con.execute("SELECT g.*, t.roof FROM game g JOIN team t ON t.id=g.home WHERE date=? AND status='予定' ORDER BY g.id",
                          (today,)).fetchall()
    if games and w.phase == 'off':
        w.phase = 'season'
    for g in games:
        if g['kind'] == 'R' and not g['roof'] and w.rng.random() < RAIN:
            d = schedule.postpone(w, g)
            w.event('中止', f'{w.teams[g["home"]].name}対{w.teams[g["away"]].name}は雨天中止。{d.month}月{d.day}日に振替', game_id=g['id'])
        else:
            play(w, g)
    if games and w.phase == 'season':
        clinch(w)
        if not w.con.execute("SELECT 1 FROM game WHERE status='予定' LIMIT 1").fetchone():
            finish(w)
    elif w.phase == 'post' and w.champion:
        w.phase, w.off_from = 'off', today
    w.flush()


def advance_step(w):
    """1日進める。オフは、何か動きのある日まで飛ばす"""
    while True:
        n = w.con.execute('SELECT MAX(id) FROM event').fetchone()[0]
        advance_day(w)
        if w.phase != 'off' or w.con.execute('SELECT MAX(id) FROM event').fetchone()[0] != n:
            return


# ---------------------------------------------------------------- 試合

def play(w, row):
    home, away = w.teams[row['home']], w.teams[row['away']]
    g = game.Game(w, home, away).play()
    gid, hs, as_ = row['id'], g.home.score, g.away.score
    dec = {x.dec: x.p.id for side in (g.home, g.away) for x in side.pits if x.dec in ('勝', '敗', 'S')}
    line = json.dumps({'a': g.away.by_inning, 'h': g.home.by_inning, 'ah': g.away.hits, 'hh': g.home.hits,
                       'ae': g.away.errors, 'he': g.home.errors})
    w.con.execute("UPDATE game SET status='終了', hs=?, aws=?, line=?, win=?, lose=?, save=? WHERE id=?",
                  (hs, as_, line, dec.get('勝'), dec.get('敗'), dec.get('S'), gid))
    w.con.executemany('INSERT INTO pa VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                      [(gid, i, inn, half, b, p, res, outs, bases, runs, sa, sh)
                       for i, (inn, half, b, p, res, outs, bases, runs, sa, sh) in enumerate(g.log)])
    bat, pit, today = [], [], w.date.isoformat()
    regular = row['kind'] == 'R'    # 個人成績と順位に数えるのは公式戦だけ
    for side, opp, team in ((g.home, g.away, home), (g.away, g.home, away)):
        for p, (order, sub, pos, s) in side.lines.items():
            bat.append((gid, p.id, team.id, order, sub, ''.join(data.POS.get(x, x) for x in pos), *s))
            if regular:
                p.bat = [a + b for a, b in zip(p.bat, s)]
                milestone(w, p, 'bat', s, B, gid)
            p.dirty = True
            injure(w, p, game.INJ_BAT, gid)
        for x in side.pits:
            p = x.p
            pit.append((gid, p.id, team.id, x.order, x.dec, *x.s))
            if regular:
                p.pit = [a + b for a, b in zip(p.pit, x.s)]
                milestone(w, p, 'pit', x.s, P, gid)
            p.tired += x.s[P['np']] + (4 if x.order > 1 else 0)
            p.streak = p.streak + 1 if x.order > 1 else 0
            p.last_pit = today
            if x.order == 1:
                p.last_start = today
            p.dirty = True
            injure(w, p, game.INJ_SP if x.order == 1 else game.INJ_RP, gid)
        if not regular:
            continue
        team.rs += side.score
        team.ra += opp.score
        if g.winner is None:
            team.t += 1
        elif g.winner is side:
            team.w += 1
        else:
            team.l += 1
    w.con.executemany(f'INSERT INTO bat_line VALUES({",".join("?" * (6 + len(BAT)))})', bat)
    w.con.executemany(f'INSERT INTO pit_line VALUES({",".join("?" * (5 + len(PIT)))})', pit)
    notable(w, g, gid)
    if not regular:
        postseason.after_game(w, row, g.winner and g.winner.team.id)


# 通算記録の節目: (成績の種類, 列, 呼び方, 節目)
MILESTONES = [('bat', 'h', '安打', (1000, 1500, 2000, 2500, 3000)), ('bat', 'hr', '本塁打', (100, 200, 300, 400, 500, 600)),
              ('bat', 'rbi', '打点', (1000, 1500, 2000)), ('bat', 'sb', '盗塁', (200, 300, 400, 500)),
              ('pit', 'w', '勝', (100, 150, 200, 250)), ('pit', 'sv', 'セーブ', (100, 200, 250, 300, 400)),
              ('pit', 'so', '奪三振', (1000, 1500, 2000, 2500, 3000))]


def milestone(w, p, kind, line, index, gid):
    for k, col, word, marks in MILESTONES:
        i = index.get(col)
        if k != kind or not line[i]:
            continue
        now = p.past[kind][i] + getattr(p, kind)[i]
        for m in marks:
            if now - line[i] < m <= now:
                t = w.teams[p.team_id]
                w.event('記録', f'{p.name}({t.name})が通算{m}{word}を達成', t.id, p.id, gid)


def notable(w, g, gid):
    """話題になる記録をニュースに残す"""
    for side, opp in ((g.home, g.away), (g.away, g.home)):
        vs = f'({opp.team.name}戦)'
        if opp.hits == 0 and len(opp.by_inning) >= 9:
            if len(side.pits) == 1:
                x = side.pits[0]
                perfect = x.s[P['bf']] == x.s[P['outs']]
                w.event('記録', f'{x.p.name}({side.team.name})が{"完全試合" if perfect else "ノーヒットノーラン"}を達成{vs}',
                        side.team.id, x.p.id, gid)
            else:
                w.event('記録', f'{side.team.name}が{len(side.pits)}投手の継投で無安打に抑える{vs}', side.team.id, None, gid)
        for x in side.pits:
            if x.s[P['so']] >= 13:
                w.event('記録', f'{x.p.name}({side.team.name})が{x.s[P["so"]]}奪三振{vs}', side.team.id, x.p.id, gid)
        for p, (_, _, _, s) in side.lines.items():
            single = s[B['h']] - s[B['d']] - s[B['t']] - s[B['hr']]
            if s[B['hr']] >= 3:
                w.event('記録', f'{p.name}({side.team.name})が1試合{s[B["hr"]]}本塁打{vs}', side.team.id, p.id, gid)
            if single and s[B['d']] and s[B['t']] and s[B['hr']]:
                w.event('記録', f'{p.name}({side.team.name})がサイクル安打を達成{vs}', side.team.id, p.id, gid)
            if s[B['rbi']] >= 7:
                w.event('記録', f'{p.name}({side.team.name})が1試合{s[B["rbi"]]}打点{vs}', side.team.id, p.id, gid)
    if g.walkoff and g.walkoff.startswith('HR'):
        p = w.players[g.log[-1][2]]
        w.event('試合', f'{p.name}({g.home.team.name})がサヨナラ本塁打({g.away.team.name}戦)', g.home.team.id, p.id, gid)


def injure(w, p, rate, gid):
    if w.rng.random() >= rate:
        return
    name, days = w.rng.choice(data.PITCHER_INJURIES if p.pos == 1 else data.INJURIES)
    days = max(10, round(days * w.rng.lognormvariate(0, .5)))
    p.inj_name, p.inj_until = name, (w.date + datetime.timedelta(days)).isoformat()
    p.leave_first(w.date)
    p.demoted = w.date.isoformat()
    t = w.teams[p.team_id]
    w.event('故障', f'{p.name}({t.name})が{name}で登録抹消。全治およそ{max(2, round(days / 7))}週間', t.id, p.id, gid)
    up, down = roster.set_first(w, t)
    report(w, t, up, down)


def report(w, t, up, down):
    for ps, text in ((up, '登録'), (down, '抹消')):
        for p in ps:
            w.event('公示', f'{t.name} {p.name}を{text}', t.id, p.id)


# ---------------------------------------------------------------- 週ごとの処理

def weekly(w):
    for p in w.players.values():
        p.form = round(p.form * FORM_KEEP + w.rng.gauss(0, FORM_SD), 2)
        p.dirty = True
        if p.status == 'active' and not p.first and not p.inj_until and w.phase == 'season':
            farm(w, p)
    if w.phase == 'season':
        offseason.midseason(w)
    for t in w.teams.values():
        report(w, t, *roster.set_first(w, t))


def draw(rng, n, p):
    """n 回のうち確率 p で起きる回数(二項分布を正規分布で近似)"""
    p = min(.95, max(0.0, p))
    return max(0, min(n, round(rng.gauss(n * p, math.sqrt(n * p * (1 - p))))))


def farm(w, p):
    """二軍の1週間分の成績。平均的な二軍選手と対戦したものとして、打席の確率からまとめて作る"""
    rng, o = w.rng, (FARM_LEVEL - 50) / 10
    k0, hr0, bip0 = (a + b for a, b in zip((game.K0, game.HR0, game.BIP0), (w.era['now'][1], w.era['now'][0], w.era['now'][2])))
    if p.pos != 1:
        n = max(0, round(rng.gauss(13, 6)))
        if not n:
            return
        c, pw, e, sp = ((getattr(p, k) + p.form - 50) / 10 for k in ('con', 'pow', 'eye', 'spd'))
        s = p.fbat
        so = draw(rng, n, game.prob(k0 + game.BAT_K[0] * c + game.BAT_K[1] * e + sum(game.PIT_K) * o))
        bb = draw(rng, n, game.prob(game.BB0 + game.BAT_BB[0] * e + game.BAT_BB[1] * pw - game.PIT_BB * o))
        hr = draw(rng, n, game.prob(hr0 + game.BAT_HR[0] * c + game.BAT_HR[1] * pw - sum(game.PIT_HR) * o))
        bip = max(0, n - so - bb - hr)
        h = draw(rng, bip, game.prob(bip0 + game.BAT_BIP[0] * c + game.BAT_BIP[1] * sp + game.BAT_BIP[2] * pw
                                     - (sum(game.PIT_BIP) + game.DEF_BIP) * o))
        if so + bb + hr > n:
            return
        d = draw(rng, h, .19)
        add = {'g': min(6, 1 + n // 4), 'pa': n, 'ab': n - bb, 'h': h + hr, 'd': d, 'hr': hr, 'bb': bb, 'so': so,
               'r': draw(rng, h + bb, .3) + hr, 'rbi': draw(rng, h, .4) + round(hr * 1.6), 'sb': draw(rng, h + bb, .05 * math.exp(.6 * sp))}
        for k, v in add.items():
            s[B[k]] += v
        return
    start = p.role == 'SP'
    if start and rng.random() < .35:     # 二軍の先発は6人より多いので、毎週は投げない
        return
    outs = round(rng.gauss(16, 3)) if start else round(rng.gauss(8, 3))
    if outs <= 0:
        return
    st, ct, br = ((getattr(p, k) + p.form - 50) / 10 for k in ('stu', 'ctl', 'brk'))
    hit = game.prob(bip0 - game.PIT_BIP[0] * st - game.PIT_BIP[1] * ct - game.PIT_BIP[2] * br
                    + (sum(game.BAT_BIP) - game.DEF_BIP) * o)
    k = game.prob(k0 + game.PIT_K[0] * st + game.PIT_K[1] * br + sum(game.BAT_K) * o)
    walk = game.prob(game.BB0 - game.PIT_BB * ct + sum(game.BAT_BB) * o)
    homer = game.prob(hr0 - game.PIT_HR[0] * st - game.PIT_HR[1] * ct - game.PIT_HR[2] * br + sum(game.BAT_HR) * o)
    bf = round(outs / max(.4, 1 - walk - homer - (1 - k - walk - homer) * hit))
    so, bb, hr = min(outs, draw(rng, bf, k)), draw(rng, bf, walk), draw(rng, bf, homer)
    h = max(0, bf - outs - bb)
    hr = min(hr, h)
    r = draw(rng, h + bb - hr, .27) + hr
    won = rng.random() < .33 if start else rng.random() < .08
    lost = not won and rng.random() < (.45 if start else .08)
    add = {'g': 1 if start else 2, 'gs': int(start), 'w': int(won), 'l': int(lost), 'outs': outs, 'bf': bf, 'h': h, 'hr': hr,
           'bb': bb, 'so': so, 'r': r, 'er': draw(rng, r, .9)}
    for key, v in add.items():
        p.fpit[P[key]] += v


# ---------------------------------------------------------------- 優勝とシーズンの終わり

def clinch(w):
    for lg, name in data.LEAGUES.items():
        if lg in w.clinched:
            continue
        top, *rest = w.standings(lg)
        left = schedule.GAMES - top.games
        worst = top.w / max(1, top.w + top.l + left)
        if all((t.w + schedule.GAMES - t.games) / max(1, t.w + t.l + schedule.GAMES - t.games) < worst for t in rest):
            champion(w, lg, name, top)


def champion(w, lg, name, t):
    w.clinched[lg] = t.id
    w.event('優勝', f'{t.name}が{name}優勝を決める({t.w}勝{t.l}敗{t.t}分)', t.id)


def finish(w):
    w.write()       # タイトルは season 表から数えるので、今日の分まで書いておく
    for lg, name in data.LEAGUES.items():
        if lg not in w.clinched:
            champion(w, lg, name, w.standings(lg)[0])
        for rank, t in enumerate(w.standings(lg), 1):
            w.con.execute('INSERT INTO team_season VALUES(?,?,?,?,?,?,?,?,?)', (w.year, t.id, lg, rank, t.w, t.l, t.t, t.rs, t.ra))
        for title, p, text in stats.titles(w, w.year, lg):
            w.con.execute('INSERT INTO award VALUES(?,?,?,?,?,?)', (w.year, lg, title, p['player_id'], p['team_id'], text))
            w.event('タイトル', f'{name} {title}: {p["name"]}({p["team"]}) {text}', p['team_id'], p['player_id'])
    w.event('球界', f'{w.year}年の公式戦が全日程を終える')
    for p in w.players.values():      # 登録日数は公式戦の終わりまで
        if p.since:
            p.days += (w.date - datetime.date.fromisoformat(p.since)).days + 1
            p.since, p.dirty = '', True
    w.phase = 'post'
    postseason.begin(w)
