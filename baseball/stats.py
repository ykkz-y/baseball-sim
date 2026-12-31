"""成績の集計: 率の計算、個人成績の一覧、タイトル"""
from . import schedule

BAT_SQL = """SELECT s.*, p.name, p.pos, p.bats, t.short team, t.color, t.league, t.w + t.l + t.t tg
  FROM season_bat s JOIN player p ON p.id=s.player_id JOIN team t ON t.id=s.team_id"""
PIT_SQL = BAT_SQL.replace('season_bat', 'season_pit').replace('p.bats', 'p.throws, p.role')


def div(a, b):
    return a / b if b else None


def bat_rates(r):
    d = dict(r)
    tb = d['h'] + d['d'] + 2 * d['t'] + 3 * d['hr']
    d['avg'] = div(d['h'], d['ab'])
    d['obp'] = div(d['h'] + d['bb'] + d['hbp'], d['ab'] + d['bb'] + d['hbp'] + d['sf'])
    d['slg'] = div(tb, d['ab'])
    d['ops'] = d['obp'] + d['slg'] if d['ab'] else None
    return d


def pit_rates(r):
    d = dict(r)
    d['era'] = div(d['er'] * 27, d['outs'])
    d['whip'] = div((d['h'] + d['bb']) * 3, d['outs'])
    d['k9'] = div(d['so'] * 27, d['outs'])
    d['bb9'] = div(d['bb'] * 27, d['outs'])
    d['wpct'] = div(d['w'], d['w'] + d['l'])
    d['hp'] = d['hld'] + d.get('rw', 0)
    return d


def relief_wins(w, year):
    """救援での勝利数(ホールドポイントに使う)"""
    return dict(w.con.execute("""SELECT l.player_id, COUNT(*) FROM pit_line l JOIN game g ON g.id=l.game_id
        WHERE g.year=? AND l.w=1 AND l.gs=0 GROUP BY 1""", (year,)).fetchall())


def batting(w, year, lv=1, league=None):
    rows = [bat_rates(r) for r in w.con.execute(BAT_SQL + ' WHERE s.year=? AND s.lv=?', (year, lv))]
    for r in rows:
        r['q'] = r['pa'] >= int(r['tg'] * 3.1)
    return [r for r in rows if league in (None, r['league'])]


def pitching(w, year, lv=1, league=None):
    rw = relief_wins(w, year) if lv == 1 else {}
    rows = [pit_rates(dict(r) | dict(rw=rw.get(r['player_id'], 0))) for r in w.con.execute(PIT_SQL + ' WHERE s.year=? AND s.lv=?', (year, lv))]
    for r in rows:
        r['q'] = r['outs'] >= r['tg'] * 3
    return [r for r in rows if league in (None, r['league'])]


def rate3(v):
    return f'{v:.3f}'.lstrip('0')


TITLES_BAT = [('首位打者', 'avg', lambda r: r['q'], lambda r: rate3(r['avg'])),
              ('最多本塁打', 'hr', None, lambda r: f"{r['hr']}本"),
              ('最多打点', 'rbi', None, lambda r: f"{r['rbi']}打点"),
              ('最多盗塁', 'sb', None, lambda r: f"{r['sb']}盗塁"),
              ('最多安打', 'h', None, lambda r: f"{r['h']}安打"),
              ('最高出塁率', 'obp', lambda r: r['q'], lambda r: rate3(r['obp']))]
TITLES_PIT = [('最優秀防御率', '-era', lambda r: r['q'], lambda r: f"{r['era']:.2f}"),
              ('最多勝利', 'w', None, lambda r: f"{r['w']}勝"),
              ('最高勝率', 'wpct', lambda r: r['w'] >= round(r['tg'] * 13 / schedule.GAMES), lambda r: rate3(r['wpct'])),
              ('最多奪三振', 'so', None, lambda r: f"{r['so']}奪三振"),
              ('最多セーブ', 'sv', None, lambda r: f"{r['sv']}セーブ"),
              ('最優秀中継ぎ', 'hp', None, lambda r: f"{r['hp']}HP")]


def titles(w, year, league):
    """(タイトル, 選手の成績, 表示) の一覧。同じ成績なら全員"""
    out = []
    for rows, table in ((batting(w, year, 1, league), TITLES_BAT), (pitching(w, year, 1, league), TITLES_PIT)):
        for name, key, cond, text in table:
            k, sign = key.lstrip('-'), -1 if key[0] == '-' else 1
            cands = [r for r in rows if r[k] is not None and (cond is None or cond(r))]
            if not cands:
                continue
            best = max(sign * r[k] for r in cands)
            if best:
                out += [(name, r, text(r)) for r in cands if sign * r[k] == best]
    return out
