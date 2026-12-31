"""画面なしでシーズンを回し、整合性を確かめて、実際のプロ野球と統計を比べる

使い方: python tools/simtest.py [世界の数] [最初のシード]
世界は CPU の数に合わせて並列に計算する
"""
import collections
import concurrent.futures
import datetime
import os
import statistics
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.stdout.reconfigure(encoding='utf-8')

from baseball import api, sabr, season, stats, world, yearbook  # noqa: E402
from baseball.db import BAT, PIT  # noqa: E402
from baseball.model import World  # noqa: E402

# 実際の 2023〜2025年の、1球団1年あたりの平均(NPB 公式サイトの球団別成績から)
REAL = {'avg': .244, 'r': 476, 'd': 193, 't': 21, 'hr': 90, 'bb': 389, 'hbp': 50, 'so': 1028, 'sb': 72, 'cs': 31,
        'sh': 101, 'sf': 31, 'gdp': 94, 'era': 3.06, 'cg': 7, 'sho': 16, 'sv': 38, 'hld': 122}


def check_season(w, year):
    """終わったシーズンの記録に食い違いがないか"""
    q = w.con.execute
    for r in q('SELECT * FROM team_season WHERE year=?', (year,)):
        assert r['w'] + r['l'] + r['t'] == 143, dict(r)
        n = q("SELECT COUNT(*) FROM game WHERE year=? AND kind='R' AND status='終了' AND home=?", (year, r['team_id'])).fetchone()[0]
        assert n in (71, 72), n
    assert not q("""SELECT 1 FROM (SELECT date, home x FROM game WHERE year=:y AND status='終了' UNION ALL
        SELECT date, away FROM game WHERE year=:y AND status='終了') GROUP BY date, x HAVING COUNT(*)>1""", dict(y=year)).fetchall(), '同じ日に2試合'
    # 打者の得点・投手の失点・スコアが一致する
    assert not q("""SELECT g.id FROM game g WHERE year=? AND status='終了' AND (
        hs != (SELECT SUM(r) FROM bat_line b WHERE b.game_id=g.id AND b.team_id=g.home) OR
        hs != (SELECT SUM(r) FROM pit_line b WHERE b.game_id=g.id AND b.team_id=g.away) OR
        aws != (SELECT SUM(r) FROM bat_line b WHERE b.game_id=g.id AND b.team_id=g.away) OR
        hs+aws != (SELECT SUM(runs) FROM pa b WHERE b.game_id=g.id) OR
        (hs=aws) != (win IS NULL) OR (hs=aws) != (lose IS NULL))""", (year,)).fetchall(), '得点の食い違い'
    # 公式戦の1試合ごとの記録の合計が、シーズン成績と一致する
    for table, line, cols in (('season_bat', 'bat_line', BAT), ('season_pit', 'pit_line', PIT)):
        sums = ','.join(f'SUM(l.{c})' for c in cols)
        rows = q(f"""SELECT player_id,team_id,{sums} FROM game g JOIN {line} l ON l.game_id=g.id
            WHERE g.year=? AND g.kind='R' GROUP BY 1, 2""", (year,))
        a = {tuple(r)[:2]: tuple(r)[2:] for r in rows}
        b = {tuple(r)[:2]: tuple(r)[2:] for r in q(f'SELECT player_id,team_id,{",".join(cols)} FROM {table} WHERE lv=1 AND year=?', (year,))}
        assert a == b, line
    assert not q('SELECT 1 FROM season_bat WHERE year=? AND lv=1 AND (pa != ab+bb+hbp+sh+sf OR h > ab)', (year,)).fetchall(), '打席の内訳'
    assert not q('SELECT 1 FROM season_pit WHERE year=? AND er > r', (year,)).fetchall(), '自責点が失点より多い'
    # WAR の合計は、控えだけの球団との差の決まった数になる(球場の補正の分だけわずかにずれる)
    war = sum(r['war'] or 0 for kind, rows in (('bat', stats.batting(w, year)), ('pit', stats.pitching(w, year))) for r in sabr.add(w, kind, rows))
    assert abs(war - sabr.REPLACE * 143 * 12) < .5, f'WAR の合計 {war}'
    # 条件別の成績を足すと、シーズン成績に戻る
    for table, keys in (('season_bat', {k: k for k in ('pa', 'ab', 'h', 'd', 't', 'hr', 'bb', 'so')}),
                        ('season_pit', {'pa': 'bf', 'h': 'h', 'hr': 'hr', 'bb': 'bb', 'so': 'so'})):
        for r in q(f'''SELECT *, SUM(g) FROM {table} WHERE year=? AND lv=1 GROUP BY player_id
                HAVING COUNT(*)=1 ORDER BY g DESC LIMIT 30''', (year,)).fetchall():
            d = api.player_splits(w, r['player_id'], year)
            for rows in (d['hand'], d['runner'][:2]):
                if [x['label'] for x in rows] in (['対左投手', '対右投手'], ['対左打者', '対右打者'], ['走者なし', '走者あり']):
                    assert all(sum(x[k] for x in rows) == r[v] for k, v in keys.items()), (r['player_id'], '条件別の成績')
            for rows in (d['month'], d['place'], d['team']):
                assert sum(x['g'] for x in rows) == r['g'] and sum(x['h'] for x in rows) == r['h'], (r['player_id'], '条件別の成績')
    book = yearbook.book(w, year)
    assert len(book['classics']) == yearbook.CLASSICS and len(book['war']) == yearbook.WAR_TOP, '年鑑'
    # どの球団にも、その年の監督が1人ずついる
    assert q('SELECT COUNT(*), COUNT(DISTINCT manager_id) FROM manager_season WHERE year=?', (year,)).fetchone()[:] == (12, 12), '監督'
    # ポストシーズンまで終わっていれば、5つのシリーズすべてに勝者がいる
    ss = q('SELECT * FROM series WHERE year=?', (year,)).fetchall()
    if w.year > year or w.phase == 'off':
        assert len(ss) == 5 and all(s['winner'] for s in ss), [dict(s) for s in ss]


def run(seed):
    path = os.path.join(tempfile.mkdtemp(prefix='bbsim'), 'test.db')
    t0 = time.time()
    w = world.new_world(path, seed)
    firsts = []
    while w.phase == 'season':
        season.advance_day(w)
        for t in w.teams.values():
            n = sum(p.first for p in t.players)
            firsts.append(n)
        assert w.date < datetime.date(w.year, 11, 15), '日程が終わらない'
    sec = time.time() - t0
    check_season(w, w.year)
    q = w.con.execute
    out = {'sec': sec, 'first': (min(firsts), max(firsts)), 'end': w.date.isoformat()}
    out['bat'] = [dict(r) for r in q(f'SELECT team_id,{",".join(f"SUM({c}) {c}" for c in BAT)} FROM bat_line GROUP BY 1')]
    out['pit'] = [dict(r) for r in q(f'SELECT team_id,{",".join(f"SUM({c}) {c}" for c in PIT)} FROM pit_line GROUP BY 1')]
    out['pct'] = [[t.pct for t in w.standings(lg)] for lg in 'EW']
    out['sho'] = q("SELECT SUM((hs=0) + (aws=0) - 2 * (hs+aws=0)) / 12.0 FROM game WHERE status='終了'").fetchone()[0]
    out['ties'] = sum(t.t for t in w.teams.values()) / 2
    out['titles'] = [(n, text, r['name']) for lg in 'EW' for n, r, text in stats.titles(w, w.year, lg)]
    out['q'] = [(sum(r['q'] for r in stats.batting(w, w.year, 1, lg)), sum(r['q'] for r in stats.pitching(w, w.year, 1, lg))) for lg in 'EW']
    out['events'] = collections.Counter(r[0] for r in q('SELECT kind FROM event'))
    out['home'] = q("SELECT AVG(hs>aws)/AVG(hs!=aws) FROM game WHERE status='終了'").fetchone()[0]
    out['starter'] = q('SELECT AVG(outs)/3, AVG(np) FROM pit_line WHERE gs=1').fetchone()[:]
    out['relief_max'] = q('SELECT MAX(g) FROM season_pit WHERE lv=1').fetchone()[0]
    out['used'] = q('SELECT COUNT(DISTINCT player_id)/12.0 FROM bat_line').fetchone()[0]
    out['ph'] = q("SELECT COUNT(*)/143.0/12 FROM bat_line WHERE pos LIKE '打%'").fetchone()[0]
    out['farm'] = (q('SELECT 1.0*SUM(h)/SUM(ab) FROM season_bat WHERE lv=2').fetchone()[0],
                   q('SELECT 27.0*SUM(er)/SUM(outs) FROM season_pit WHERE lv=2').fetchone()[0])
    w.con.close()
    out['mb'] = os.path.getsize(path) / 1e6
    w2 = World.load(path)
    assert {p.id: p.row() for p in w2.players.values()} == {p.id: p.row() for p in w.players.values()}, 'セーブとロードで選手が変わる'
    assert w2.rng.getstate() == w.rng.getstate() and all(w2.players[i].bat == p.bat for i, p in w.players.items())
    w2.con.close()
    for f in os.listdir(os.path.dirname(path)):
        os.remove(os.path.join(os.path.dirname(path), f))
    os.rmdir(os.path.dirname(path))
    return out


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 6
    s0 = int(sys.argv[2]) if len(sys.argv) > 2 else 1
    with concurrent.futures.ProcessPoolExecutor(min(n, max(1, (os.cpu_count() or 2) // 2))) as ex:
        res = list(ex.map(run, range(s0, s0 + n)))
    bat, pit = [t for r in res for t in r['bat']], [t for r in res for t in r['pit']]
    sim = {k: statistics.mean(t[k] for t in bat) for k in BAT} | {k: statistics.mean(t[k] for t in pit) for k in ('cg', 'sv', 'hld')}
    sim['sho'] = statistics.mean(r['sho'] for r in res)     # 継投も含む完封勝
    sim['avg'] = sum(t['h'] for t in bat) / sum(t['ab'] for t in bat)
    sim['era'] = sum(t['er'] for t in pit) * 27 / sum(t['outs'] for t in pit)
    print(f'{n}シーズン  1シーズン {statistics.mean(r["sec"] for r in res):.1f}秒  {res[0]["mb"]:.1f}MB  整合性 OK')
    print('1球団1年の平均   計算 / 実際(2023〜25年)')
    for k, v in REAL.items():
        print(f'  {k:4} {sim[k]:8.3f} / {v}' if v < 10 else f'  {k:4} {sim[k]:8.0f} / {v}')
    print(f'  失策 {sim["e"]:.0f}  得点の標準偏差 {statistics.pstdev(t["r"] for t in bat):.0f}(実際は約60)')
    for i in range(6):
        ps = [p[i] for r in res for p in r['pct']]
        print(f'  {i + 1}位の勝率 {statistics.mean(ps):.3f} ({min(ps):.3f}〜{max(ps):.3f})')
    print('引き分け', statistics.mean(r['ties'] for r in res), ' 本拠地の勝率', f"{statistics.mean(r['home'] for r in res):.3f}")
    print('先発の平均 回・球数', [f'{x:.1f}' for x in res[0]['starter']], ' 最多登板', [r['relief_max'] for r in res],
          ' 出場野手/球団', f"{res[0]['used']:.1f}", ' 代打/試合', f"{res[0]['ph']:.2f}")
    print('規定到達(打者, 投手)', [x for r in res for x in r['q']], ' 一軍の人数', [r['first'] for r in res], ' 終了日', [r['end'] for r in res])
    print('二軍の打率と防御率', [f'{x:.3f}' for x in res[0]['farm']], ' ニュース', dict(res[0]['events']))
    by = collections.defaultdict(list)
    for r in res:
        for name, text, _ in r['titles']:
            by[name].append(text)
    for name, xs in by.items():
        print(f'  {name}: {" ".join(xs)}')


if __name__ == '__main__':
    main()
