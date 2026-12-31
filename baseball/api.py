"""画面に渡すデータの読み出し"""
import datetime
import json

from . import data, db, era, managers, market, offseason, postseason, roster, sabr, schedule, splits, stats
from .db import BAT, PIT
from .model import BAT_ABIL, PIT_ABIL, Player

WEEK = '月火水木金土日'
BATTED = {'GO': 'ゴロ', 'FC': 'ゴロ', 'FO': '飛', 'LO': '直', 'DP': '併打', 'SF': '犠飛', 'SH': '犠打', 'SX': '犠打失', 'E': '失',
          '1B': '安', '2B': '二', '3B': '三', 'HR': '本', 'IH': '内安'}
FIXED = {'K': '三振', 'BB': '四球', 'HBP': '死球', 'SB': '盗塁', 'CS': '盗塁死'}
LONG = {'GO': 'ゴロ', 'FC': 'ゴロで走者が封殺', 'FO': 'フライ', 'LO': 'ライナー', 'DP': 'ゴロ併殺打', 'SF': '犠牲フライ', 'SH': '犠打',
        'SX': 'へのバント失敗', 'E': 'の失策で出塁', '1B': '安打', '2B': '二塁打', '3B': '三塁打', 'HR': '本塁打', 'IH': '内野安打'}
DIR = {1: '投', 2: '捕', 3: '一', 4: '二', 5: '三', 6: '遊', 7: '左', 8: '中', 9: '右'}
DIR_LONG = {1: '投手', 2: '捕手', 3: 'ファースト', 4: 'セカンド', 5: 'サード', 6: 'ショート', 7: 'レフト', 8: 'センター', 9: 'ライト'}


def pa_text(res, long=False):
    """打席の記号を「遊ゴロ」(表用)や「ショートゴロ」(経過用)に直す"""
    if res in FIXED:
        return FIXED[res]
    kind, pos = res[:-1], int(res[-1])
    return DIR_LONG[pos] + LONG[kind] if long else DIR[pos] + BATTED[kind]


def day_label(d):
    return f'{d.year}年{d.month}月{d.day}日({WEEK[d.weekday()]})'


def status(w):
    r = w.con.execute("SELECT MIN(date) FROM game WHERE status='予定'").fetchone()[0]
    what = {'season': 'シーズン終了まで', 'post': '日本一決定まで', 'off': '開幕まで'}[w.phase]
    if r:
        nxt = '次の試合 ' + day_label(datetime.date.fromisoformat(r))[5:]
    else:
        plan = {'awards': '年間表彰', 'managers': '監督の人事', 'departures': '引退・戦力外の発表', 'draft': 'ドラフト会議', 'foreigners': '外国人選手の契約',
                'fa_declare': 'FA 宣言の締め切り', 'fa_sign': 'FA 選手の移籍先決定', 'contracts': '契約更改', 'trades': 'トレード市場',
                'hall': '殿堂入りの発表', 'new_year': '新年度'}
        d, todo = min((d, x) for d, x in offseason.calendar(w).items() if d > w.date)
        nxt = f'次は{d.month}月{d.day}日の{plan[todo]}'
    return dict(date=w.date.isoformat(), label=day_label(w.date), next=nxt, year=w.year, start=w.start_year, phase=w.phase, until=what,
                teams=[dict(id=t.id, name=t.name, short=t.short, league=t.league, color=t.color) for t in w.teams.values()],
                leagues=data.LEAGUES, watch=w.watch)


def series(w, year):
    """その年のポストシーズン"""
    out = []
    for s in w.con.execute('SELECT * FROM series WHERE year=? ORDER BY id DESC', (year,)):
        out.append(dict(s) | dict(name=postseason.NAMES[s['kind']], lname=data.LEAGUES.get(s['league'], ''),
                                  games=games(w, 'WHERE g.series_id=? ORDER BY g.date', (s['id'],))))
    return out


def standings(w):
    totals = {}
    for table, cols in (('season_bat', ('ab', 'h', 'hr', 'sb')), ('season_pit', ('outs', 'er'))):
        for r in w.con.execute(f'SELECT team_id, {",".join(f"SUM({c}) {c}" for c in cols)} FROM {table} WHERE year=? AND lv=1 GROUP BY 1',
                               (w.year,)):
            totals.setdefault(r['team_id'], {}).update(dict(r))
    vs, run = {}, {}        # run は連勝(正)と連敗(負)。引き分けでは途切れない
    done = "SELECT home, away, hs, aws FROM game WHERE year=? AND kind='R' AND status='終了' ORDER BY date"
    for h, a, hs, aws in w.con.execute(done, (w.year,)):
        for me, op, x, y in ((h, a, hs, aws), (a, h, aws, hs)):
            c = vs.setdefault((me, op), [0, 0, 0])
            c[0 if x > y else 1 if x < y else 2] += 1
            if x != y:
                now, step = run.get(me, 0), 1 if x > y else -1
                run[me] = now + step if now * step > 0 else step
    out = []
    for lg, name in data.LEAGUES.items():
        ts = w.standings(lg)
        rows = []
        for i, t in enumerate(ts):
            d = totals.get(t.id, {})
            up = ts[i - 1]
            inter = [sum(v[k] for (me, op), v in vs.items() if me == t.id and w.teams[op].league != lg) for k in range(3)]
            rows.append(dict(id=t.id, g=t.games, w=t.w, l=t.l, t=t.t, pct=t.pct if t.games else None,
                             gb=((up.w - t.w) + (t.l - up.l)) / 2 if i else None, left=schedule.GAMES - t.games, rs=t.rs, ra=t.ra,
                             hr=d.get('hr', 0), sb=d.get('sb', 0), avg=stats.div(d.get('h', 0), d.get('ab', 0)),
                             era=stats.div(d.get('er', 0) * 27, d.get('outs', 0)), inter=inter, run=run.get(t.id, 0),
                             vs=[vs.get((t.id, o.id), [0, 0, 0]) for o in ts], champion=w.clinched.get(lg) == t.id))
        out.append(dict(league=lg, name=name, rows=rows))
    return out


def race(w, year):
    """公式戦の貯金(勝ち - 負け)の、日ごとの移り変わり"""
    dates, now, line = [], {t: 0 for t in w.teams}, {t: [] for t in w.teams}
    for d, h, a, hs, aws in w.con.execute("""SELECT date, home, away, hs, aws FROM game
            WHERE year=? AND kind='R' AND status='終了' ORDER BY date""", (year,)):
        if not dates or dates[-1] != d:
            dates.append(d)
            for t, v in line.items():
                v.append(now[t])
        win = (hs > aws) - (hs < aws)
        now[h] += win
        now[a] -= win
        line[h][-1], line[a][-1] = now[h], now[a]
    return dict(dates=dates, line=line)


def eras(w):
    """終わった年ごとの、球界全体の平均(1球団あたり)"""
    return [dict(r) for r in w.con.execute('''SELECT b.year, 1.0*b.h/b.ab avg, 1.0*b.r/n.g r, 1.0*b.hr/n.t hr, 1.0*b.so/n.t so,
        27.0*p.er/p.outs era FROM
        (SELECT year, SUM(h) h, SUM(ab) ab, SUM(r) r, SUM(hr) hr, SUM(so) so FROM season_bat WHERE lv=1 GROUP BY 1) b
        JOIN (SELECT year, SUM(er) er, SUM(outs) outs FROM season_pit WHERE lv=1 GROUP BY 1) p ON p.year=b.year
        JOIN (SELECT year, SUM(w+l+t) g, COUNT(*) t FROM team_season GROUP BY 1) n ON n.year=b.year ORDER BY 1''')]


GAME_SQL = """SELECT g.id, g.date, g.home, g.away, g.inter, g.status, g.hs, g.aws, g.orig_date, g.kind, g.year,
  pw.id wid, pw.name wname, pl.id lid, pl.name lname, ps.id sid, ps.name sname FROM game g
  LEFT JOIN player pw ON pw.id=g.win LEFT JOIN player pl ON pl.id=g.lose LEFT JOIN player ps ON ps.id=g.save """


def games(w, where, args):
    return [dict(r) for r in w.con.execute(GAME_SQL + where, args)]


# ニュース。文中の選手名をリンクにできるよう、名前も添える
NEWS_SQL = 'SELECT *, (SELECT name FROM player p WHERE p.id=event.player_id) pname FROM event WHERE '


def news(w, where='1', args=(), limit=60):
    rows = [dict(r) for r in w.con.execute(NEWS_SQL + f'{where} ORDER BY date DESC, id DESC LIMIT ?', (*args, limit))]
    moved = {}      # 日付 → その日に移籍した選手。交換相手や補償の選手は event に番号がない
    for r in rows:
        if r['kind'] in ('トレード', 'FA'):
            if r['date'] not in moved:
                moved[r['date']] = moves(w, 'm.date=?', (r['date'],))
            r['others'] = [[m['name'], m['player_id']] for m in moved[r['date']] if m['player_id'] != r['player_id'] and m['name'] in r['text']]
        elif '監督' in r['text']:
            r['managers'] = [[m.name, m.id] for m in w.managers.values() if m.name in r['text']]
    return rows


def home(w):
    last = w.con.execute("SELECT MAX(date) FROM game WHERE status='終了'").fetchone()[0]
    tops = []
    for lg, name in data.LEAGUES.items():
        bat, pit = stats.batting(w, w.year, 1, lg), stats.pitching(w, w.year, 1, lg)
        lists = []
        for rows, table, picks in ((bat, stats.TITLES_BAT, ('avg', 'hr', 'rbi')), (pit, stats.TITLES_PIT, ('-era', 'w', 'so'))):
            for _, key, cond, text in table:
                if key in picks:
                    k, sign = key.lstrip('-'), -1 if key[0] == '-' else 1
                    rs = sorted((r for r in rows if r[k] is not None and (not cond or cond(r)) and r[k]), key=lambda r: -sign * r[k])[:5]
                    lists.append(dict(key=k, rows=[dict(id=r['player_id'], name=r['name'], tid=r['team_id'], text=text(r)) for r in rs]))
        tops.append(dict(name=name, lists=lists))
    return dict(standings=standings(w), date=last, games=games(w, 'WHERE g.date=? ORDER BY g.id', (last,)) if last else [],
                news=news(w, "kind != '公示'", (), 25), tops=tops, series=series(w, w.year), phase=w.phase,
                watch=watched(w))


def watched(w):
    """注目に入れた選手と球団の、いまの様子と最近のニュース"""
    ids, tids = w.watch['player'], w.watch['team']
    players = []
    for pid in ids:
        p = find(w, pid)
        d = person(w, p)
        pit = p.pos == 1
        line, rates, cols = ('pit_line', stats.pit_rates, PIT) if pit else ('bat_line', stats.bat_rates, BAT)
        if p.status == 'active':
            d['s'] = rates(dict(zip(cols, p.pit if pit else p.bat)))
        r = w.con.execute(f"""SELECT l.*, g.date, g.home, g.away, g.hs, g.aws FROM {line} l JOIN game g ON g.id=l.game_id
            WHERE l.player_id=? AND g.year=? ORDER BY g.date DESC, g.id DESC LIMIT 1""", (pid, w.year)).fetchone()
        d['last'] = dict(r) if r else None
        players.append(d)
    rows = {r['id']: r | dict(rank=i) for lg in standings(w) for i, r in enumerate(lg['rows'], 1)} if tids else {}
    teams = []
    for t in tids:
        last = games(w, "WHERE (g.home=? OR g.away=?) AND g.status='終了' AND g.year=? ORDER BY g.date DESC, g.id DESC LIMIT 1", (t, t, w.year))
        teams.append(rows[t] | dict(last=last[0] if last else None))
    where = f"""(player_id IN ({','.join('?' * len(ids))}) OR team_id IN ({','.join('?' * len(tids))}) AND kind != '公示')"""
    return dict(players=players, teams=teams, news=news(w, where, (*ids, *tids), 12) if ids or tids else [])


def set_watch(w, kind, key, on):
    """注目に入れる、または外す"""
    now = [x for x in w.watch[kind] if x != key]
    w.watch = w.watch | {kind: now + [key] if on else now}
    db.set_meta(w.con, watch=w.watch)
    w.con.commit()


def month_now(w):
    """日程の画面で最初に開く月。試合のない月なら、いちばん近い後の月(なければ前の月)"""
    now = w.date.isoformat()[:7]
    r = w.con.execute('SELECT MIN(substr(date, 1, 7)) FROM game WHERE date>=?', (now,)).fetchone()[0]
    return r or w.con.execute('SELECT MAX(substr(date, 1, 7)) FROM game').fetchone()[0]


def calendar(w, month):
    year = int(month[:4])
    return dict(month=month, years=years(w), year=year, months=[
        r[0] for r in w.con.execute('SELECT DISTINCT substr(date, 1, 7) FROM game WHERE year=? ORDER BY 1', (year,))],
                games=games(w, 'WHERE g.date LIKE ? ORDER BY g.date, g.id', (month + '%',)))


def day(w, date):
    d = datetime.date.fromisoformat(date)

    def near(op, fn):
        return w.con.execute(f'SELECT {fn}(date) FROM game WHERE date{op}?', (date,)).fetchone()[0]
    return dict(date=date, label=day_label(d), prev=near('<', 'MAX'), next=near('>', 'MIN'),
                games=games(w, 'WHERE g.date=? ORDER BY g.id', (date,)), news=news(w, 'date=?', (date,), 200))


def game(w, gid):
    q = w.con.execute
    g = dict(games(w, 'WHERE g.id=?', (gid,))[0])
    g['series'] = postseason.NAMES.get(g['kind'])
    g['label'], g['park'] = day_label(datetime.date.fromisoformat(g['date'])), w.teams[g['home']].park
    led = managers.of_year(w, g['year'])
    g['managers'] = [led.get(g[k]) for k in ('away', 'home')]
    if g['status'] != '終了':
        return g
    g['line'] = json.loads(q('SELECT line FROM game WHERE id=?', (gid,)).fetchone()[0])
    join = 'JOIN player p ON p.id=l.player_id WHERE game_id=? ORDER BY ord'
    g['bat'] = [dict(r) for r in q(f'SELECT l.*, p.name, p.bats FROM bat_line l {join}, sub', (gid,))]
    g['pit'] = [dict(r) for r in q(f'SELECT l.*, p.name, p.throws FROM pit_line l {join}', (gid,))]
    names = {r['player_id']: r['name'] for r in g['bat'] + g['pit']}
    plays, cells, homers, count = [], {}, [], {}
    for r in q('SELECT * FROM pa WHERE game_id=? ORDER BY seq', (gid,)):
        res = r['res']
        plays.append(dict(inn=r['inn'], half=r['half'], bat=r['bat'], pit=r['pit'], bn=names[r['bat']], pn=names[r['pit']],
                          text=pa_text(res, True), res=res, outs=r['outs'], bases=r['bases'], runs=r['runs'], aws=r['aws'], hs=r['hs']))
        if res not in ('SB', 'CS'):
            hit = res[:2] in ('1B', '2B', '3B', 'HR', 'IH')
            cells.setdefault(r['bat'], []).append([r['inn'], pa_text(res), int(hit), r['runs']])
        if res.startswith('HR'):
            count[r['bat']] = count.get(r['bat'], 0) + 1
            before = q("""SELECT COALESCE(SUM(b.hr), 0) FROM bat_line b JOIN game g ON g.id=b.game_id
                WHERE b.player_id=? AND g.year=? AND (g.kind='R')=? AND (g.date < ? OR (g.date = ? AND g.id < ?))""",
                       (r['bat'], g['year'], g['kind'] == 'R', g['date'], g['date'], gid)).fetchone()[0]
            homers.append(dict(id=r['bat'], name=names[r['bat']], no=before + count[r['bat']], inn=r['inn'], half=r['half'],
                               runs=r['runs'], pit=names[r['pit']]))
    g['plays'], g['cells'], g['homers'] = plays, cells, homers
    for r in g['pit']:      # この試合までの勝敗とセーブ
        r['rec'] = q("""SELECT SUM(l.w), SUM(l.l), SUM(l.sv) FROM pit_line l JOIN game g ON g.id=l.game_id
            WHERE l.player_id=? AND g.year=? AND (g.kind='R')=? AND (g.date < ? OR (g.date = ? AND g.id <= ?))""",
                     (r['player_id'], g['year'], g['kind'] == 'R', g['date'], g['date'], gid)).fetchone()[:]
    return g


def person(w, p):
    d = {k: getattr(p, k) for k in ('id', 'name', 'number', 'pos', 'role', 'throws', 'bats', 'origin', 'home', 'entry_year', 'height', 'weight',
                                    'birth', 'pitches', 'inj_until', 'inj_name', 'first', 'status', 'left_year', 'salary')}
    d['age'] = w.age(p) if p.status != 'retired' else p.left_year - int(p.birth[:4])
    d['tid'] = p.team_id
    d['value'] = round(roster.value(p), 1)
    d['abil'] = {k: getattr(p, k) for k in (PIT_ABIL if p.pos == 1 else BAT_ABIL)}
    d['apt'] = sorted(([k, v] for k, v in p.apt.items()), key=lambda x: -x[1])
    return d


def team(w, tid):
    t = w.teams[tid]
    rows = []
    for p in t.players:
        d = person(w, p)
        if p.pos == 1:
            d['s'], d['f'] = stats.pit_rates(dict(zip(PIT, p.pit))), stats.pit_rates(dict(zip(PIT, p.fpit)))
        else:
            d['s'], d['f'] = stats.bat_rates(dict(zip(BAT, p.bat))), stats.bat_rates(dict(zip(BAT, p.fbat)))
        rows.append(d)
    numbers = [dict(number=k, id=v, name=find(w, v).name) for k, v in sorted(t.retired.items())]
    past = [dict(r) for r in w.con.execute('SELECT * FROM team_season WHERE team_id=? ORDER BY year DESC', (tid,))]
    champ = {r[0] for r in w.con.execute("SELECT year FROM series WHERE kind='JS' AND winner=?", (tid,))}
    for x in past:
        x['js'] = x['year'] in champ
    done = games(w, "WHERE (g.home=? OR g.away=?) AND g.status='終了' ORDER BY g.date DESC, g.id DESC LIMIT 10", (tid, tid))
    todo = games(w, "WHERE (g.home=? OR g.away=?) AND g.status='予定' ORDER BY g.date, g.id LIMIT 6", (tid, tid))
    return dict(id=tid, name=t.name, park=t.park, roof=t.roof, pf_hr=t.pf_hr, league=t.league, w=t.w, l=t.l, t=t.t,
                rank=w.standings(t.league).index(t) + 1, players=rows, past=past, retired=numbers,
                pay=sum(p.salary for p in t.players), pay_rank=1 + sum(sum(p.salary for p in o.players) > sum(p.salary for p in t.players)
                                                                       for o in w.teams.values()), rich=t.rich, done=done, todo=todo,
                manager=managers.brief(w, t.manager), managers=managers.of_team(w, tid),
                news=news(w, 'team_id=?', (tid,), 30))


def find(w, pid):
    """選手。去った選手は DB から読む"""
    if pid in w.players:
        return w.players[pid]
    r = w.con.execute('SELECT * FROM player WHERE id=?', (pid,)).fetchone()
    if r is None:
        raise KeyError(pid)
    return Player.from_row(r)


def player(w, pid):
    p = find(w, pid)
    d = person(w, p)
    pit = p.pos == 1
    table, line, rates = ('season_pit', 'pit_line', stats.pit_rates) if pit else ('season_bat', 'bat_line', stats.bat_rates)
    d['years'] = [rates(r) for r in w.con.execute(f'SELECT * FROM {table} WHERE player_id=? ORDER BY lv, year', (pid,))]
    d['total'] = [rates(dict(lv=lv) | {k: sum(y[k] for y in d['years'] if y['lv'] == lv) for k in (PIT if pit else BAT)}) for lv in (1, 2)]
    kind = 'pit' if pit else 'bat'
    d['total'][0] |= sabr.total(kind, sabr.add(w, kind, [y for y in d['years'] if y['lv'] == 1]))
    d['log'] = [dict(r) for r in w.con.execute(f"""SELECT l.*, g.date, g.home, g.away, g.hs, g.aws, g.kind FROM {line} l JOIN game g ON g.id=l.game_id
        WHERE l.player_id=? AND g.year=(SELECT MAX(x.year) FROM {line} y JOIN game x ON x.id=y.game_id WHERE y.player_id=?)
        ORDER BY g.date DESC, g.id DESC""", (pid, pid))]
    d['news'] = news(w, "player_id=? AND kind != '公示'", (pid,), 100)
    d['awards'] = [dict(r) for r in w.con.execute('SELECT * FROM award WHERE player_id=? ORDER BY year', (pid,))]
    r = w.con.execute('SELECT * FROM draft WHERE player_id=?', (pid,)).fetchone()
    d['draft'] = dict(r) if r else None
    d['moves'] = moves(w, 'player_id=?', (pid,))
    d['hall'] = [dict(r) for r in w.con.execute('SELECT year, pct, elected FROM hall WHERE player_id=? ORDER BY year', (pid,))]
    days = market.served(w, p)
    d['served'] = [days // market.YEAR_DAYS, days % market.YEAR_DAYS]
    d['manager'] = next((managers.page(w, m.id) for m in w.managers.values() if m.player_id == pid), None)
    d['fa_years'] = market.FA_YEARS.get(p.origin)
    d['fa_next'] = p.fa_year + market.FA_AGAIN if p.fa_year else None
    return d


def manager(w, mid):
    d = managers.page(w, mid)
    return d | dict(news=news(w, "text LIKE '%監督%' AND instr(text, ?)", (d['name'],), 60))


def player_splits(w, pid, year):
    """条件別の成績。年を省くと、いちばん新しい年"""
    p = find(w, pid)
    table = 'season_pit' if p.pos == 1 else 'season_bat'
    ys = [r[0] for r in w.con.execute(f'SELECT DISTINCT year FROM {table} WHERE player_id=? AND lv=1 ORDER BY 1', (pid,))]
    y = 'all' if year == 'all' else int(year) if year else ys[-1] if ys else None
    return dict(id=pid, name=p.name, pos=p.pos, years=ys, year=y, **(splits.splits(w, p, y) if y else {}))


def moves(w, where, args):
    return [dict(r) for r in w.con.execute(f'''SELECT m.*, p.name, p.pos, p.role FROM move m JOIN player p ON p.id=m.player_id
        WHERE {where} ORDER BY m.rowid''', args)]


def market_year(w, year):
    """1年度分(シーズン中とその後のオフ)の移籍と、年俸の上位"""
    ys = [r[0] for r in w.con.execute('SELECT DISTINCT year FROM move ORDER BY 1')]
    y = int(year) if year else ys[-1] if ys else None
    top = sorted((p for p in w.players.values() if p.status == 'active'), key=lambda p: -p.salary)[:20]
    away = [p for p in w.players.values() if p.status == 'abroad']
    return dict(year=y, years=ys, rows=moves(w, 'm.year=?', (y,)), top=[person(w, p) for p in top], abroad=[person(w, p) for p in away])


def hall(w, year):
    """殿堂入りした選手と、年ごとの投票の結果、永久欠番"""
    ys = [r[0] for r in w.con.execute('SELECT DISTINCT year FROM hall ORDER BY 1')]
    y = int(year) if year else ys[-1] if ys else None
    sql = '''SELECT h.*, p.name, p.pos, p.role, p.team_id, p.left_year FROM hall h JOIN player p ON p.id=h.player_id WHERE '''

    def rows(where, args=()):
        return [dict(r) | dict(text=stats.career_text(r['pos'], stats.career_of(w, find(w, r['player_id']))))
                for r in w.con.execute(sql + where, args).fetchall()]
    numbers = [dict(tid=t.id, number=k, id=v, name=find(w, v).name) for t in w.teams.values() for k, v in sorted(t.retired.items())]
    return dict(year=y, years=ys, members=rows('h.elected=1 ORDER BY h.year DESC, h.pct DESC'),
                ballot=rows('h.year=? ORDER BY h.pct DESC', (y,)), numbers=numbers,
                managers=managers.hall(w))


def search(w, text):
    text = text.replace(' ', '').replace('\u3000', '')
    if not text:
        return []
    like = '%' + text.replace('%', '').replace('_', '') + '%'
    return [person(w, find(w, r[0])) for r in w.con.execute(
        "SELECT id FROM player WHERE replace(name, ' ', '') LIKE ? ORDER BY status, id DESC LIMIT 100", (like,))]


def years(w):
    return list(range(w.start_year, w.year + 1))


def leaders(w, kind, lv, year):
    if year == 'all':
        return dict(rows=stats.with_sabr(w, kind)[1], years=years(w), year='all')
    y = int(year or w.year)
    rows = (stats.pitching if kind == 'pit' else stats.batting)(w, y, lv)
    return dict(rows=sabr.add(w, kind, rows) if lv == 1 else rows, years=years(w), year=y)


def titles(w, year):
    """タイトルと表彰。シーズン中の年は、いまの時点の首位"""
    y = int(year or w.year)
    saved = [dict(r) for r in w.con.execute("""SELECT a.*, p.name FROM award a JOIN player p ON p.id=a.player_id
        WHERE year=? ORDER BY a.rowid""", (y,))]
    names = {t[0] for t in stats.TITLES_BAT + stats.TITLES_PIT}
    out = []
    for lg, name in data.LEAGUES.items():
        mine = [r for r in saved if r['league'] == lg]
        if any(r['kind'] in names for r in mine):
            rows = [dict(title=r['kind'], id=r['player_id'], name=r['name'], tid=r['team_id'], text=r['note']) for r in mine]
        else:
            rows = [dict(title=t, id=r['player_id'], name=r['name'], tid=r['team_id'], text=text) for t, r, text in stats.titles(w, y, lg)]
        out.append(dict(name=name, titles=[r for r in rows if r['title'] in names], awards=[r for r in rows if r['title'] not in names]))
    led = managers.of_year(w, y)
    best = {w.teams[t].league: m | dict(tid=t) for t, m in led.items() if m['award']}
    for lg, r in zip(data.LEAGUES, out):
        r['manager'] = best.get(lg)
    return dict(year=y, years=years(w), live=y == w.year and w.phase == 'season', leagues=out)


def history(w):
    """歴代の優勝球団と主な表彰"""
    out = {}
    for r in w.con.execute('SELECT * FROM team_season WHERE rank=1'):
        out.setdefault(r['year'], dict(year=r['year'], js=None, mvp={}))[r['league']] = dict(r)
    for r in w.con.execute("SELECT * FROM series WHERE kind='JS' AND winner IS NOT NULL"):
        lose = r['low'] if r['winner'] == r['high'] else r['high']
        score = sorted((r['hw'], r['lw']), reverse=True)
        out[r['year']]['js'] = dict(winner=r['winner'], loser=lose, score=f'{score[0]}-{score[1]}' + (f'-{r["ties"]}' if r['ties'] else ''))
    for r in w.con.execute("SELECT a.*, p.name FROM award a JOIN player p ON p.id=a.player_id WHERE kind='MVP'"):
        out[r['year']]['mvp'][r['league']] = dict(id=r['player_id'], name=r['name'], tid=r['team_id'], text=r['note'])
    count = []
    for t in w.teams.values():
        n = w.con.execute('SELECT SUM(rank=1), SUM(w), SUM(l), SUM(rank<=3) FROM team_season WHERE team_id=?', (t.id,)).fetchone()
        js = w.con.execute("SELECT COUNT(*), SUM(winner=?) FROM series WHERE kind='JS' AND ? IN (high, low) AND winner IS NOT NULL",
                           (t.id, t.id)).fetchone()
        count.append(dict(id=t.id, first=n[0] or 0, a=n[3] or 0, w=n[1] or 0, l=n[2] or 0, pct=stats.div(n[1] or 0, (n[1] or 0) + (n[2] or 0)),
                          js=js[0], win=js[1] or 0))
    return dict(rows=sorted(out.values(), key=lambda x: -x['year']), teams=count, eras=eras(w), ages=era.ages(w))


def past_standings(w, year):
    out = []
    for lg, name in data.LEAGUES.items():
        rows, up = [], None
        for r in w.con.execute('SELECT * FROM team_season WHERE year=? AND league=? ORDER BY rank', (year, lg)):
            d = dict(r) | dict(id=r['team_id'], g=r['w'] + r['l'] + r['t'], pct=r['w'] / (r['w'] + r['l']), champion=r['rank'] == 1)
            d['gb'] = ((up['w'] - d['w']) + (d['l'] - up['l'])) / 2 if up else None
            rows.append(d)
            up = d
        out.append(dict(league=lg, name=name, rows=rows))
    return out


def draft(w, year):
    ys = [r[0] for r in w.con.execute('SELECT DISTINCT year FROM draft ORDER BY 1')]
    y = int(year) if year else ys[-1] if ys else None
    rows = []
    for r in w.con.execute('SELECT * FROM draft WHERE year=? ORDER BY ord', (y,)):
        p = find(w, r['player_id'])
        t = p.total('pit' if p.pos == 1 else 'bat') if p.status == 'active' else stats.career_of(w, p)
        rows.append(dict(r) | dict(name=p.name, pos=p.pos, role=p.role, origin=p.origin, status=p.status, first=p.first, value=roster.value(p),
                                   g=t['g'], text=stats.career_text(p.pos, t)))
    return dict(year=y, years=ys, rows=rows)
