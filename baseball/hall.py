"""殿堂: 引退から数年たった選手を、毎年1月の投票で選ぶ"""
import math

from . import data, era, stats

WAIT = 5                # 引退から候補になるまでの年数
KEEP = 12               # 候補でいられる年数
PASS = 75               # 殿堂入りに要る得票率(%)
DROP = 3                # 得票率がこれ未満なら、翌年から候補を外れる
LINE = 71               # この点数で得票率がおよそ半分になる
RETIRE_NUMBER = 108     # 引退のときにこの点数を超え、1球団で過ごした選手は背番号が永久欠番になる
AWARD = {'MVP': 6, '新人王': 1.5, '最優秀投手': 4, '日本シリーズMVP': 2}
TITLE, BEST_NINE = 1.6, 1.6


def score(w, p):
    """通算成績とタイトルから見た偉大さ。安打や三振は、その年の出やすさで割って数える"""
    c, table, rates = stats.career_of(w, p), 'season_pit' if p.pos == 1 else 'season_bat', era.rates(w)
    for k in ('so',) if p.pos == 1 else ('h', 'hr', 'rbi'):
        c[k] = sum(n / rates[y][k] for y, n in w.con.execute(
            f'SELECT year, SUM({k}) FROM {table} WHERE player_id=? AND lv=1 GROUP BY year', (p.id,)) if n)
    if p.pos == 1:
        s = c['w'] / 180 * 52 + c['sv'] / 250 * 34 + c['hld'] / 350 * 20 + c['so'] / 2200 * 15
    else:
        s = c['h'] / 2000 * 42 + c['hr'] / 400 * 24 + c['rbi'] / 1300 * 10 + c['sb'] / 400 * 9 + (5 if p.pos in (2, 6) else 0) * c['g'] / 1500
    for (kind,) in w.con.execute('SELECT kind FROM award WHERE player_id=?', (p.id,)):
        s += BEST_NINE if kind.startswith('ベストナイン') else AWARD.get(kind, TITLE)
    return s


def one_club(w, p):
    """すべての年を1つの球団で過ごしたか"""
    return not w.con.execute('SELECT 1 FROM move WHERE player_id=?', (p.id,)).fetchone()


def retire_number(w, p):
    """大選手が引退したら、背番号を永久欠番にする"""
    t = w.teams[p.team_id]
    if one_club(w, p) and score(w, p) >= RETIRE_NUMBER and p.number not in t.retired:
        t.retired[p.number] = p.id
        w.event('殿堂', f'{t.name}が{p.name}の背番号{p.number}を永久欠番に', t.id, p.id)


def vote(w):
    """投票。今年の1月に行う分は、前の年度(w.year)の後の投票として残す"""
    from .model import Player
    year = w.date.year
    out = {r[0] for r in w.con.execute('SELECT player_id FROM hall WHERE elected=1 OR pct<?', (DROP,))}
    rows = w.con.execute("SELECT * FROM player WHERE status='retired' AND left_year BETWEEN ? AND ? ORDER BY id",
                         (year - WAIT - KEEP, year - WAIT)).fetchall()
    for r in rows:
        if r['id'] in out:
            continue
        p = Player.from_row(r)
        s = score(w, p)
        if s < 38:      # 候補に載らない
            continue
        waited = year - WAIT - p.left_year
        pct = 100 / (1 + math.exp(-(s + waited * .4 - LINE) / 8)) + w.rng.gauss(0, 4)
        pct = round(max(0.0, min(99.5, pct)), 1)
        elected = pct >= PASS
        w.con.execute('INSERT INTO hall VALUES(?,?,?,?)', (year, p.id, pct, int(elected)))
        if elected:
            t = w.teams[p.team_id]
            text = stats.career_text(p.pos, stats.career_of(w, p))
            w.event('殿堂', f'{p.name}(元{t.name}、{data.POS_LONG[p.pos]})が得票率{pct}%で殿堂入り。{text}', t.id, p.id)
