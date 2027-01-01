"""条件別の成績: 左右、走者、月、相手などに分けた一軍公式戦の成績"""
from . import stats
from .schema import BAT, PIT

HITS = {'1B': None, 'IH': None, '2B': 'd', '3B': 't', 'HR': 'hr'}
OTHER = {'K': 'so', 'BB': 'bb', 'HBP': 'hbp', 'SH': 'sh', 'SF': 'sf'}
NOT_AB = {'BB', 'HBP', 'SH', 'SF'}
RUNNERS = [('走者なし', lambda b: b == 0), ('走者あり', lambda b: b > 0), ('得点圏', lambda b: b >= 2), ('満塁', lambda b: b == 7)]
MONTHS = {3: '3・4月', 4: '3・4月', 9: '9・10月', 10: '9・10月'}
MATCHUPS = 15


def add(d, res, n):
    """打席の結果 n 回分を足す"""
    d['pa'] += n
    d['ab'] += n * (res not in NOT_AB)
    if res in HITS:
        d['h'] += n
    key = HITS.get(res) or OTHER.get(res)
    if key:
        d[key] += n


def blank():
    return dict.fromkeys(BAT, 0)


def splits(w, p, year):
    """year は年か 'all'(通算)。打席の結果で分けたものと、試合ごとの成績で分けたものを返す"""
    pit = p.pos == 1
    line, me, foe, cols = ('pit_line', 'pit', 'bat', PIT) if pit else ('bat_line', 'bat', 'pit', BAT)
    where, args = ('', ()) if year == 'all' else (' AND g.year=?', (year,))
    hand, runner, pairs = {'左': blank(), '右': blank()}, [(name, cond, blank()) for name, cond in RUNNERS], {}
    # 出た試合を先に絞り、その試合の打席だけを読む
    for res, bases, pid, n in w.con.execute(f'''SELECT rtrim(a.res, '0123456789') res, a.bases, a.{foe}, COUNT(*) FROM {line} l
            CROSS JOIN game g ON g.id=l.game_id CROSS JOIN pa a ON a.game_id=g.id
            WHERE l.player_id=? AND g.kind='R' AND a.{me}=? AND a.res NOT IN ('SB', 'CS'){where} GROUP BY 1, 2, 3''', (p.id, p.id, *args)):
        add(pairs.setdefault(pid, blank()), res, n)
        for _, cond, d in runner:
            if cond(bases):
                add(d, res, n)
    names = {}
    for i in range(0, len(pairs), 500):
        ids = list(pairs)[i:i + 500]
        for r in w.con.execute(f'SELECT id, name, throws, bats, team_id FROM player WHERE id IN ({",".join("?" * len(ids))})', ids):
            names[r['id']] = r
    for pid, d in pairs.items():
        r = names[pid]
        # 両打ちは、投手と反対の打席に立つ
        side = r['throws'] if not pit else {'S': 'L' if p.throws == 'R' else 'R'}.get(r['bats'], r['bats'])
        h = hand['左' if side == 'L' else '右']
        for k, v in d.items():
            h[k] += v
    month, place, team = {}, {'本拠地': {}, '敵地': {}}, {}
    for r in w.con.execute(f'''SELECT substr(g.date, 6, 2) m, g.home, g.away, l.* FROM {line} l JOIN game g ON g.id=l.game_id
            WHERE l.player_id=? AND g.kind='R'{where}''', (p.id, *args)):
        at_home, m = r['team_id'] == r['home'], int(r['m'])
        for d in (month.setdefault(min(max(m, 4), 9), {}), place['本拠地' if at_home else '敵地'],
                  team.setdefault(r['away' if at_home else 'home'], {})):
            for c in cols:
                d[c] = d.get(c, 0) + r[c]
    rates = stats.pit_rates if pit else stats.bat_rates
    word = '打者' if pit else '投手'
    return dict(
        hand=[dict(stats.bat_rates(d), label=f'対{k}{word}') for k, d in hand.items() if d['pa']],
        runner=[dict(stats.bat_rates(d), label=name) for name, _, d in runner if d['pa']],
        month=[dict(rates(d), label=MONTHS.get(m, f'{m}月')) for m, d in sorted(month.items())],
        place=[dict(rates(d), label=k) for k, d in place.items() if d],
        team=[dict(rates(d), tid=t) for t, d in sorted(team.items())],
        pairs=[dict(stats.bat_rates(d), id=i, name=names[i]['name'], tid=names[i]['team_id'])
               for i, d in sorted(pairs.items(), key=lambda x: (-x[1]['pa'], -x[1]['h'], x[0]))[:MATCHUPS]])
