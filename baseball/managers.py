"""監督: 球団ごとの起用と采配の癖、オフの解任と就任、監督の成績と殿堂

癖は強さではなく好みで、どちらに振れていても、勝ち数はほとんど変わらない。守備のうまい選手を使いたがる監督や、
早めに継投する監督がいるので、球団ごとの野球の形が変わる。
"""
import json
import math

from . import data, names

# 癖 → (名前, 正の側, 負の側, 正の側の説明, 負の側の説明)。値は平均0、ばらつき1で、±2まで
STYLES = {
    'field': ('起用の軸', '守備', '打撃', '守備のうまい選手を使いたがる', '守りに目をつぶっても打てる選手を使いたがる'),
    'speed': ('攻め方', '足', '長打', '足の速い選手を好み、よく走らせる', '長打のある選手を好み、あまり走らせない'),
    'young': ('若手と実績', '若手', '実績', '若手を思い切って使う', '実績のあるベテランを信頼する'),
    'change': ('打線', '日替わり', '固定', '相手投手に合わせて毎日のように打線を組み替える', '決まった顔ぶれで打線を固定する'),
    'bunt': ('走者が出たら', '送る', '強攻', '送りバントで手堅く走者を進める', '送りバントを嫌い、打たせる'),
    'hook': ('先発投手', '引っ張る', '早め', '先発に長い回を任せる', '早めの継投に出る'),
    'pinch': ('代打', '積極的', '控えめ', '代打をどんどん送る', '先発で出た野手に最後まで任せる')}
# 元選手の監督は、守っていた位置の色が癖に出やすい
FROM_POS = {2: dict(field=.6, bunt=.3), 3: dict(field=-.6, speed=-.6), 4: dict(field=.4, speed=.4, bunt=.4), 5: dict(speed=-.2),
            6: dict(field=.6, speed=.4), 7: dict(field=-.4, speed=-.3), 8: dict(field=.3, speed=.6), 9: dict(field=-.2)}
FROM_ROLE = {'SP': dict(hook=.6), 'RP': dict(hook=-.6)}
LEAN = {'field': 1.0, 'speed': .8, 'young': 1.3}   # 好みに合う選手を、どれだけ高く見るか(能力の差10点、年齢の差5歳あたり)

OLD = 68                # この年齢を過ぎると勇退しやすく、新しく招かれることもない
IDLE = 7                # 現場を離れてこの年数がたつと、もう戻らない
SACK = {4: .10, 5: .20, 6: .32}     # 契約の途中でも、この順位なら解任される割合
FAME = .8               # 監督に招かれる元選手の、現役時代の実績の下限
VOTE_KEEP = 10          # 監督の殿堂の候補でいられる年数
VOTE_LINE = 62          # この点数で得票率がおよそ半分になる
VOTE_PASS, VOTE_MIN = 75, 30


class Manager:
    COLS = ['id', 'name', 'player_id', 'birth', 'style', 'status', 'team_id', 'since', 'until', 'left_year']
    __slots__ = COLS

    def __init__(self, **kw):
        self.player_id = self.team_id = self.since = self.until = self.left_year = None
        self.status = 'free'    # active = 指揮を執っている / free = 次の声がかかるのを待っている / retired = 退いた
        for k, v in kw.items():
            setattr(self, k, v)

    def row(self):
        return [json.dumps(self.style) if c == 'style' else getattr(self, c) for c in self.COLS]


def save(w, m):
    w.con.execute(f'INSERT OR REPLACE INTO manager({",".join(Manager.COLS)}) VALUES({",".join("?" * len(Manager.COLS))})', m.row())


def load(w):
    """監督を読む。監督のいないころに作られた世界では、ここで12人が就任する"""
    for r in w.con.execute('SELECT * FROM manager ORDER BY id'):
        m = w.managers[r['id']] = Manager(**dict(r) | dict(style=json.loads(r['style'])))
        if m.status == 'active':
            w.teams[m.team_id].manager = m
    if not w.managers:
        begin(w)
        w.flush()
        w.con.commit()      # 開いたときに就任した分は、進めなくても残す


def age(w, m):
    return w.year - int(m.birth[:4])


# ---------------------------------------------------------------- 起用の癖

def lean(w, t, p):
    """監督の好みで、選手をどれだけ高く(低く)見るか"""
    s = t.manager.style
    v = s['young'] * LEAN['young'] * max(-1.5, min(1.5, (27 - w.age(p)) / 5))
    if p.pos != 1:
        v += s['field'] * LEAN['field'] * (p.fld - (p.con + p.pow) / 2) / 10
        v += s['speed'] * LEAN['speed'] * (p.spd - p.pow) / 10
    return v


def make_style(rng, bias=None):
    return {k: round(max(-2.0, min(2.0, rng.gauss((bias or {}).get(k, 0), .95))), 2) for k in STYLES}


def traits(m):
    """目立つ癖を、強い順に2つまで文にする"""
    top = sorted(STYLES, key=lambda k: -abs(m.style[k]))[:2]
    return [STYLES[k][3 if m.style[k] > 0 else 4] for k in top if abs(m.style[k]) >= .6]


# ---------------------------------------------------------------- 就任と退任

def newcomer(w):
    """選手としての記録が残っていない、コーチ出身の監督"""
    rng = w.rng
    year = w.year - rng.randint(44, 60)
    return Manager(id=None, name=names.person(rng, w.used_names()), birth=f'{year}-{rng.randint(1, 12):02}-{rng.randint(1, 28):02}',
                   style=make_style(rng))


def old_players(w):
    """監督に招けそうな元選手: (選手の行, 現役時代の実績)"""
    taken = {m.player_id for m in w.managers.values()}
    out = []
    for r in w.con.execute('''SELECT p.id, p.name, p.birth, p.pos, p.role, p.team_id,
            (SELECT SUM(h) / 1000.0 + SUM(hr) / 250.0 FROM season_bat s WHERE s.player_id=p.id AND lv=1) bat,
            (SELECT SUM(w) / 80.0 + SUM(sv) / 120.0 + SUM(hld) / 150.0 FROM season_pit s WHERE s.player_id=p.id AND lv=1) pit
            FROM player p WHERE status='retired' AND origin!='外国人' AND left_year BETWEEN ? AND ? ORDER BY p.id''', (w.year - 22, w.year - 2)):
        fame = (r['pit'] if r['pos'] == 1 else r['bat']) or 0
        if fame >= FAME and 40 <= w.year - int(r['birth'][:4]) <= 62 and r['id'] not in taken:
            out.append((r, fame))
    return out


def choose(w, t, players):
    """新しい監督。球団の元選手や、実績のある監督ほど選ばれやすい"""
    rng, cands, weights = w.rng, [None], [2.5]
    for r, fame in players:
        cands.append(r)
        weights.append(fame ** 1.5 * (4 if r['team_id'] == t.id else .5))
    for m in w.managers.values():
        if m.status == 'free' and m.left_year < w.year and age(w, m) < OLD - 3:
            c = career(w, m)
            cands.append(m)
            weights.append(1 + 3 * c['first'] + (2 if c['pct'] and c['pct'] > .5 else 0))
    pick = rng.choices(cands, weights)[0]
    if isinstance(pick, Manager):
        return pick
    if pick is None:
        m = newcomer(w)
    else:
        players[:] = [x for x in players if x[0]['id'] != pick['id']]
        bias = FROM_ROLE.get(pick['role'], {}) if pick['pos'] == 1 else FROM_POS[pick['pos']]
        m = Manager(id=None, name=pick['name'], player_id=pick['id'], birth=pick['birth'], style=make_style(rng, bias))
    m.id = max(w.managers, default=0) + 1
    w.managers[m.id] = m
    return m


def appoint(w, t, m, first):
    """first は、指揮を執る最初の年"""
    m.status, m.team_id, m.since, m.until = 'active', t.id, first, first + w.rng.randint(1, 2)
    t.manager = m
    save(w, m)


def begin(w):
    """12球団に最初の監督を置く"""
    players = old_players(w)
    over = w.phase == 'post' or bool(w.off_from)        # 今季の公式戦がもう終わっている
    for t in w.teams.values():
        appoint(w, t, choose(w, t, players), w.year + over)
    if not over:
        open_year(w)


def open_year(w):
    """今季を率いる監督を記録する"""
    w.con.executemany('INSERT INTO manager_season VALUES(?,?,?,0)', [(w.year, t.id, t.manager.id) for t in w.teams.values()])


def leave(w, t, how, text):
    m = t.manager
    m.status = 'retired' if how == '勇退' and age(w, m) >= OLD - 5 else 'free'
    m.left_year, t.manager = w.year, None
    save(w, m)
    c = career(w, m, t.id)
    w.event('監督', f'{t.name}の{m.name}監督が{text}。{len(c["years"])}年で{c["w"]}勝{c["l"]}敗{c["t"]}分'
            + (f'、優勝{c["first"]}回' if c['first'] else ''), t.id, m.player_id)


def review(w, t):
    """今季の成績と契約から、監督の去就を決める"""
    m, rng = t.manager, w.rng
    years = career(w, m, t.id)['years']
    if not years or years[-1]['year'] != w.year:
        return      # 就任したばかりで、まだ指揮を執っていない
    now, rank, old, last = years[-1], years[-1]['rank'], age(w, m), w.year >= m.until
    won = rank == 1 or now['js']
    if rng.random() < (.25 + .12 * (old - OLD) if old >= OLD else .12 if won and len(years) >= 7 else 0):
        return leave(w, t, '勇退', f'勇退({old}歳)')
    if not won:
        chance = SACK.get(rank, 0)
        if rank >= 4:
            if len(years) > 1 and years[-2]['rank'] >= 4:
                chance *= 1.8
            titles = [r[0] for r in w.con.execute('SELECT year FROM team_season WHERE team_id=? AND rank=1', (t.id,))]
            chance += .02 * min(10, w.year - max(titles, default=w.start_year))     # 優勝から遠いほど待てない
        if len(years) == 1 and not last:
            chance *= .5
        if last:
            chance += .30 if rank >= 4 else .10
        if rng.random() < chance:
            return leave(w, t, '退任', '契約満了で退任' if last else f'成績不振で解任される({rank}位)')
    if last:
        n = rng.randint(1, 2) + won
        m.until = w.year + n
        save(w, m)
        w.event('監督', f'{t.name}が{m.name}監督と新たに{n}年契約を結ぶ', t.id, m.player_id)


def personnel(w):
    """日本シリーズの後の監督人事"""
    for m in w.managers.values():
        if m.status == 'free' and (w.year - m.left_year >= IDLE or age(w, m) >= OLD):
            m.status = 'retired'
            save(w, m)
    for t in w.teams.values():
        review(w, t)
    empty = [t for t in w.teams.values() if t.manager is None]
    players = old_players(w) if empty else []
    for t in empty:
        m = choose(w, t, players)
        back = m.left_year is not None
        appoint(w, t, m, w.year + 1)
        who = f'{t.name}の新監督に{m.name}({w.year - int(m.birth[:4])}歳)'
        if back:
            c = career(w, m)
            who += f'。監督通算{c["w"]}勝{c["l"]}敗{c["t"]}分' + (f'、優勝{c["first"]}回' if c['first'] else '')
        elif m.player_id:
            pos, home = w.con.execute('SELECT pos, team_id FROM player WHERE id=?', (m.player_id,)).fetchone()
            who += f'。元{data.POS_LONG[pos]}' + ('で、球団の OB' if home == t.id else '')
        w.event('監督', f'{who}。{"、".join(traits(m)) or "癖の少ない采配をする"}', t.id, m.player_id)


# ---------------------------------------------------------------- 成績と表彰

def seasons(w, where='1', args=()):
    """監督の年ごとの成績。今季の分は、いまの時点のもの"""
    out = []
    for r in w.con.execute(f'''SELECT ms.*, ts.rank, ts.w, ts.l, ts.t, EXISTS(SELECT 1 FROM series s WHERE s.year=ms.year AND s.kind='JS'
            AND s.winner=ms.team_id) js FROM manager_season ms LEFT JOIN team_season ts ON ts.year=ms.year AND ts.team_id=ms.team_id
            WHERE {where} ORDER BY ms.year, ms.team_id''', args):
        d = dict(r)
        if d['rank'] is None:       # まだ終わっていない年
            t = w.teams[d['team_id']]
            d |= dict(w=t.w, l=t.l, t=t.t, live=True)
        out.append(d)
    return out


def total(years):
    """年ごとの成績の合計"""
    c = {k: sum(y[k] for y in years) for k in ('w', 'l', 't', 'js', 'award')}
    c['first'] = sum(y['rank'] == 1 for y in years)
    c['pct'] = c['w'] / (c['w'] + c['l']) if c['w'] + c['l'] else None
    return c | dict(years=years)


def career(w, m, team_id=None):
    if team_id:
        return total(seasons(w, 'ms.manager_id=? AND ms.team_id=? AND ms.year>=?', (m.id, team_id, m.since)))
    return total(seasons(w, 'ms.manager_id=?', (m.id,)))


def prize(w, lg):
    """最優秀監督: 勝率に、去年からの伸びと優勝を加えて比べる"""
    before = {r[0]: r[1] / (r[1] + r[2]) for r in w.con.execute('SELECT team_id, w, l FROM team_season WHERE year=?', (w.year - 1,))}
    ts = w.standings(lg)
    led = {r[0] for r in w.con.execute('SELECT team_id FROM manager_season WHERE year=?', (w.year,))}
    ts = [t for t in ts if t.id in led and t.manager]
    if not ts:
        return
    best = max(ts, key=lambda t: t.pct + .6 * (t.pct - before.get(t.id, .5)) + (.05 if w.clinched.get(lg) == t.id else 0))
    w.con.execute('UPDATE manager_season SET award=1 WHERE year=? AND team_id=?', (w.year, best.id))
    w.event('表彰', f'{data.LEAGUES[lg]} 最優秀監督: {best.manager.name}({best.name}) {best.w}勝{best.l}敗{best.t}分',
            best.id, best.manager.player_id)


def score(c):
    """監督としての実績。殿堂の投票に使う"""
    return c['w'] / 20 + c['first'] * 6 + c['js'] * 5 + c['award'] * 1.5


def vote(w):
    """監督の殿堂。退いた監督を、選手とは別に毎年1月の投票で選ぶ"""
    year = w.date.year
    done = {r[0] for r in w.con.execute('SELECT manager_id FROM manager_hall WHERE elected=1')}
    for m in w.managers.values():
        if m.status != 'retired' or m.id in done or not 1 <= year - m.left_year <= VOTE_KEEP + IDLE:
            continue
        c = career(w, m)
        s = score(c)
        if s < VOTE_MIN:
            continue
        pct = round(max(0.0, min(99.5, 100 / (1 + math.exp(-(s - VOTE_LINE) / 8)) + w.rng.gauss(0, 4))), 1)
        w.con.execute('INSERT INTO manager_hall VALUES(?,?,?,?)', (year, m.id, pct, int(pct >= VOTE_PASS)))
        if pct >= VOTE_PASS:
            w.event('殿堂', f'{m.name}が得票率{pct}%で、監督として殿堂入り。{c["w"]}勝{c["l"]}敗{c["t"]}分、優勝{c["first"]}回、日本一{c["js"]}回',
                    w.con.execute('SELECT team_id FROM manager_season WHERE manager_id=? ORDER BY year DESC', (m.id,)).fetchone()[0], m.player_id)


# ---------------------------------------------------------------- 画面に渡すデータ

def brief(w, m):
    c = career(w, m)
    c.pop('years')
    return c | dict(id=m.id, name=m.name, age=age(w, m), status=m.status, pid=m.player_id, tid=m.team_id, since=m.since, until=m.until,
                    left=m.left_year, traits=traits(m))


def of_team(w, tid):
    """球団の歴代監督。続けて率いた年をひとまとめにする"""
    runs = []
    for y in seasons(w, 'ms.team_id=?', (tid,)):
        if not runs or runs[-1][-1]['manager_id'] != y['manager_id']:
            runs.append([])
        runs[-1].append(y)
    out = []
    for ys in reversed(runs):
        c = total(ys)
        c.pop('years')
        out.append(c | dict(id=ys[0]['manager_id'], name=w.managers[ys[0]['manager_id']].name, y0=ys[0]['year'], y1=ys[-1]['year']))
    return out


def page(w, mid):
    """監督1人分"""
    m = w.managers[mid]
    teams = {}
    c = career(w, m)
    for y in c['years']:
        teams.setdefault(y['team_id'], []).append(y)
    return brief(w, m) | dict(
        birth=m.birth, years=c['years'], style=[dict(name=v[0], plus=v[1], minus=v[2], v=m.style[k]) for k, v in STYLES.items()],
        hall=[dict(r) for r in w.con.execute('SELECT year, pct, elected FROM manager_hall WHERE manager_id=? ORDER BY year', (mid,))])


def index(w):
    """いまの12人と、通算の勝ち数の多い監督"""
    rows = [brief(w, m) | dict(teams=list(dict.fromkeys(r[0] for r in w.con.execute(
        'SELECT team_id FROM manager_season WHERE manager_id=? ORDER BY year', (m.id,))))) for m in w.managers.values()]
    elected = {r[0] for r in w.con.execute('SELECT manager_id FROM manager_hall WHERE elected=1')}
    best = sorted((r | dict(hall=r['id'] in elected) for r in rows if r['w']), key=lambda r: -r['w'])[:50]
    return dict(now=sorted((r for r in rows if r['status'] == 'active'), key=lambda r: r['tid']), best=best)


def hall(w):
    """監督の殿堂: 殿堂入りした監督と、年ごとの投票"""
    return [dict(r) | brief(w, w.managers[r['manager_id']]) | dict(year=r['year'], vote=r['pct']) for r in w.con.execute(
        'SELECT * FROM manager_hall ORDER BY year DESC, pct DESC').fetchall()]


def search(w, text):
    text = text.replace(' ', '').replace('\u3000', '')
    return [brief(w, m) for m in w.managers.values() if text and text in m.name.replace(' ', '')]


def of_year(w, year):
    """球団 → その年の監督"""
    return {r[0]: dict(id=r[1], name=w.managers[r[1]].name, award=r[2]) for r in w.con.execute(
        'SELECT team_id, manager_id, award FROM manager_season WHERE year=?', (year,))}
