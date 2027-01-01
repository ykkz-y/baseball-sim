"""成績の集計: 率の計算、個人成績の一覧、タイトル"""
from . import sabr, schedule
from .schema import BAT, PIT

BAT_SQL = """SELECT s.*, p.name, p.pos, p.bats, t.short team, t.color, t.league,
  COALESCE((SELECT x.w + x.l + x.t FROM team_season x WHERE x.year=s.year AND x.team_id=t.id), t.w + t.l + t.t) tg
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
    """救援での勝利数(ホールドポイントに使う)。(選手, 球団) ごと"""
    return {(p, t): n for p, t, n in w.con.execute("""SELECT l.player_id, l.team_id, COUNT(*) FROM game g CROSS JOIN pit_line l ON l.game_id=g.id
        WHERE g.year=? AND g.kind='R' AND l.w=1 AND l.gs=0 GROUP BY 1, 2""", (year,))}


def batting(w, year, lv=1, league=None):
    rows = [bat_rates(r) for r in w.con.execute(BAT_SQL + ' WHERE s.year=? AND s.lv=?', (year, lv))]
    for r in rows:
        r['q'] = r['pa'] >= int(r['tg'] * 3.1)
    return [r for r in rows if league in (None, r['league'])]


def pitching(w, year, lv=1, league=None):
    rw = relief_wins(w, year) if lv == 1 else {}
    rows = [pit_rates(dict(r) | dict(rw=rw.get((r['player_id'], r['team_id']), 0)))
            for r in w.con.execute(PIT_SQL + ' WHERE s.year=? AND s.lv=?', (year, lv))]
    for r in rows:
        r['q'] = r['outs'] >= r['tg'] * 3
    return [r for r in rows if league in (None, r['league'])]


def career(w, kind):
    """一軍の通算成績。引退した選手も含む"""
    table, cols, rates = ('season_pit', PIT, pit_rates) if kind == 'pit' else ('season_bat', BAT, bat_rates)
    sums = ', '.join(f'SUM(s.{c}) {c}' for c in cols)
    return [rates(r) for r in w.con.execute(f"""SELECT s.player_id, p.name, p.pos, p.role, p.throws, p.bats, p.status, p.team_id, {sums},
        MIN(s.year) y0, MAX(s.year) y1 FROM {table} s JOIN player p ON p.id=s.player_id WHERE s.lv=1 GROUP BY s.player_id""")]


def with_sabr(w, kind):
    """全選手の年ごとの成績と通算に、指標を書き足して返す"""
    rows = sabr.add(w, kind, [r for y in range(w.start_year, w.year + 1) for r in (pitching if kind == 'pit' else batting)(w, y)])
    mine = {}
    for r in rows:
        mine.setdefault(r['player_id'], []).append(r)
    return rows, [r | sabr.total(kind, mine[r['player_id']]) for r in career(w, kind)]


def career_of(w, p):
    """1人の一軍の通算"""
    table, cols = ('season_pit', PIT) if p.pos == 1 else ('season_bat', BAT)
    sums = ', '.join(f'COALESCE(SUM({c}), 0) {c}' for c in cols)
    return dict(w.con.execute(f'SELECT {sums} FROM {table} WHERE player_id=? AND lv=1', (p.id,)).fetchone())


# 記録の画面に載せるもの: (見出し, 列, 並べる向き)。率の記録は十分な出番のある選手だけ
RECORDS = {
    'bat': [('安打', 'h', -1), ('本塁打', 'hr', -1), ('打点', 'rbi', -1), ('盗塁', 'sb', -1), ('打率', 'avg', -1), ('OPS', 'ops', -1),
            ('OPS+', 'opsp', -1), ('WAR', 'war', -1)],
    'pit': [('勝利', 'w', -1), ('奪三振', 'so', -1), ('セーブ', 'sv', -1), ('ホールド', 'hld', -1), ('防御率', 'era', 1), ('登板', 'g', -1),
            ('ERA+', 'erap', -1), ('FIP', 'fip', 1), ('WAR', 'war', -1)]}
RATE_KEYS = {'avg', 'ops', 'opsp', 'era', 'erap', 'fip'}
CAREER_MIN = {'bat': ('pa', 3000), 'pit': ('outs', 3000)}   # 通算の率の記録に要る打席と、投球回(1000回)


def records(w, limit=20):
    out = []
    for kind, items in RECORDS.items():
        years, total = with_sabr(w, kind)
        col, need = CAREER_MIN[kind]
        for name, key, sign in items:
            rate = key in RATE_KEYS
            a = [r for r in total if r[key] and (not rate or r[col] >= need)]
            # 途中のシーズンの率は比べられないので、終わった年だけを見る
            b = [r for r in years if r[key] and (not rate or r['q'] and (r['year'] < w.year or w.phase != 'season'))]
            out.append(dict(kind=kind, name=name, key=key, career=[
                dict(id=r['player_id'], name=r['name'], tid=r['team_id'], v=r[key], active=r['status'] == 'active', y0=r['y0'], y1=r['y1'])
                for r in sorted(a, key=lambda r: sign * r[key])[:limit]], season=[
                dict(id=r['player_id'], name=r['name'], tid=r['team_id'], v=r[key], year=r['year'])
                for r in sorted(b, key=lambda r: sign * r[key])[:limit]]))
    return out


def career_text(pos, c):
    """通算成績を1行で"""
    if pos == 1:
        return f'通算{c["g"]}登板 {c["w"]}勝{c["l"]}敗{c["sv"]}S {c["so"]}奪三振' if c['g'] else '一軍登板なし'
    return f'通算{c["g"]}試合 {c["h"]}安打 {c["hr"]}本塁打 {c["rbi"]}打点' if c['g'] else '一軍出場なし'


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
