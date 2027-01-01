"""tools の各スクリプトに渡す、題材ごとの内容(題材ファイル)"""
from baseball import api, sabr, stats, yearbook
from baseball.schema import BAT, PIT

# replay_check.py: 世界を作る指定、進め方の並び、質問への答え、比べない表
# 1年目の公式戦、ポストシーズン、オフ、2年目の開幕までを、区切りごとに開き直して通る
OPTIONS = dict(before=0)
STEPS = [('day', 1)] * 5 + [('week', 1)] * 2 + [('month', 1)] * 13
SKIP_TABLES = ()

# check.py: 行の長さは見逃す。1年の計算が重いので、simtest は1年だけ回す
LINT_IGNORE = 'E741,E501'
QUICK = (2, 1)


def answerer():
    """質問から答えを選ぶ関数を作る(このシミュレーターは尋ねない)"""
    return lambda q: q['options'][0][0]


# simtest.py・longtest.py: 1年の進め方と、比べる指標
YEAR = ('year', 1)
# 実際の 2023〜2025年の、1球団1年あたりの平均(NPB 公式サイトの球団別成績から)。REAL_TEAM は season_report.py が使う
REAL_TEAM = {'avg': .244, 'r': 476, 'd': 193, 't': 21, 'hr': 90, 'bb': 389, 'hbp': 50, 'so': 1028, 'sb': 72, 'cs': 31,
             'sh': 101, 'sf': 31, 'gdp': 94, 'era': 3.06, 'cg': 7, 'sho': 16, 'sv': 38, 'hld': 122}
REAL = {k: REAL_TEAM[k] for k in ('avg', 'r', 'hr', 'so', 'era')}


def check(w):
    """1年終わるごとに、記録に食い違いがないかを確かめる"""
    check_season(w, w.year - 1)


def measure(w):
    """直前の年の指標。列の名前は REAL とそろえる"""
    year = w.year - 1
    bat = w.con.execute('SELECT 1.0*SUM(h)/SUM(ab), SUM(r)/12.0, SUM(hr)/12.0, SUM(so)/12.0 FROM season_bat WHERE year=? AND lv=1',
                        (year,)).fetchone()
    era = w.con.execute('SELECT 27.0*SUM(er)/SUM(outs) FROM season_pit WHERE year=? AND lv=1', (year,)).fetchone()[0]
    return dict(zip(REAL, (*bat, era)))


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
