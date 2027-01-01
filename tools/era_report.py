"""何十年も回し、能力・成績・戦力の均衡が時代とともに流れないかを見る

使い方: python tools/era_report.py [年数] [世界の数] [最初のシード] [--fast]
--fast は試合を省き、引退・ドラフト・成長だけを回す(順位は戦力と乱数で決める)。能力の調整に使う
世界は並列に計算する(最大4つ。環境変数 SIM_WORKERS で減らせる)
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

from baseball import market, offseason, roster, season, world  # noqa: E402
from baseball.model import BAT_ABIL, PIT_ABIL  # noqa: E402
from checks import check_season  # noqa: E402

mean = statistics.mean


def strength(t):
    """1年の勝ち数に直した戦力。係数は、試合ありで回した球団の力と勝率の回帰から"""
    def top(key, n):
        return mean(sorted((roster.value(p) for p in t.players if (p.role or 'B') == key), reverse=True)[:n])
    return top('SP', 6) * 1.4 + top('RP', 7) * .7 + top('B', 10) * 3.8


def snapshot(w):
    """開幕時点の球界の姿"""
    bat, pit = [], []
    for t in w.teams.values():
        assert 60 <= len(t.players) <= 70, (t.name, len(t.players))
        assert len({p.number for p in t.players}) == len(t.players), '背番号の重複'
        assert sum(p.first for p in t.players) == 31, '一軍の人数'
        bat += sorted((roster.bat_value(p) for p in t.players if p.pos != 1), reverse=True)[:11]
        pit += sorted((roster.value(p) for p in t.players if p.pos == 1), reverse=True)[:13]
    ps = [p for p in w.players.values() if p.status == 'active']
    pay = sorted(p.salary for p in ps)
    count = collections.Counter(p.role or p.pos for p in ps)
    abil = {k: mean(getattr(p, k) for p in ps if p.first and (p.pos == 1) == (k in PIT_ABIL)) for k in BAT_ABIL + PIT_ABIL}
    return dict(abil=abil, bat=mean(bat), batmax=max(bat), pit=mean(pit), pitmax=max(pit), age=mean(map(w.age, ps)),
                firstage=mean(w.age(p) for p in ps if p.first), old=sum(w.age(p) >= 35 for p in ps),
                young=sum(w.age(p) <= 22 and p.first for p in ps),
                size=len(ps) / 12,
                oku=sum(v >= 10000 for v in pay), paymax=pay[-1], paymean=mean(pay),
                abroad=len(w.players) - len(ps),
                rich=statistics.pstdev(t.rich for t in w.teams.values()), count=[count[k] / 12 for k in ('SP', 'RP', 2, 3, 4, 5, 6, 7, 8, 9)],
                sd=statistics.pstdev(map(strength, w.teams.values())))


def run(args):
    seed, years, fast = args
    d = tempfile.mkdtemp(prefix='bblong')
    path = os.path.join(d, 'x.db')
    t0 = time.time()
    w = world.new_world(path, seed)
    rows, q, champs = [], w.con.execute, collections.Counter()
    for _ in range(years):
        row = snapshot(w)
        y = w.year
        if fast:
            avg = mean(map(strength, w.teams.values()))
            for t in w.teams.values():      # 運で6勝ほどぶれる
                t.w = min(110, max(30, round(70 + strength(t) - avg + w.rng.gauss(0, 6))))
                t.l = 140 - t.w
            for lg in 'EW':
                champs[w.standings(lg)[0].id] += 1
                for rank, t in enumerate(w.standings(lg), 1):     # 監督の去就は順位表を見て決まる
                    q('INSERT INTO team_season VALUES(?,?,?,?,?,?,?,0,0)', (y, t.id, lg, rank, t.w, t.l, 0))
            for p in w.players.values():        # 一軍の選手は1年分の登録日数を過ごしたことにする
                p.days, p.since = 145 * p.first, ''
            w.off_from = f'{y}-10-31'
            w.date = datetime.date(y, 10, 31)
            for day, step in sorted(offseason.calendar(w).items()):
                w.date = day
                if step == 'contracts':     # 成績がないので、年俸は力から決める
                    for p in w.players.values():
                        p.salary = market.base_salary(p)
                elif step != 'awards':
                    offseason.STEPS[step](w)
                w.flush()
        else:
            while w.year == y:
                season.advance_day(w)
            check_season(w, y)
            row |= dict(q("""SELECT 1.0*SUM(h)/SUM(ab) avg, SUM(r)/12.0 r, SUM(hr)/12.0 hr, SUM(so)/12.0 so, SUM(bb)/12.0 bb,
                MAX(hr) hrmax, SUM(sb)/12.0 sb FROM season_bat WHERE year=? AND lv=1""", (y,)).fetchone())
            row |= dict(q('SELECT 27.0*SUM(er)/SUM(outs) era, MAX(w) wmax, MAX(so) somax FROM season_pit WHERE year=? AND lv=1', (y,)).fetchone())
            row['top'] = mean(r[0] for r in q('SELECT 1.0*w/(w+l) FROM team_season WHERE year=? AND rank=1', (y,)))
            row['last'] = mean(r[0] for r in q('SELECT 1.0*w/(w+l) FROM team_season WHERE year=? AND rank=6', (y,)))
        rows.append(row)
    out = dict(rows=rows, sec=time.time() - t0)
    out['ages'] = [r[0] for r in q("SELECT p.left_year - CAST(substr(p.birth, 1, 4) AS INT) FROM player p WHERE status='retired' AND origin!='外国人'")]
    out['picks'] = q('SELECT COUNT(*) FROM draft').fetchone()[0] / years / 12
    out['kinds'] = {k: n / years for k, n in q('SELECT kind, COUNT(*) FROM event GROUP BY 1')}
    out['moves'] = {k: n / years for k, n in q('SELECT kind, COUNT(*) FROM move GROUP BY 1')}
    out['hall'] = [tuple(r) for r in q('''SELECT h.year, p.name, p.pos, p.role, h.pct FROM hall h
        JOIN player p ON p.id=h.player_id WHERE elected=1 ORDER BY 1''')]
    out['ballot'] = q('SELECT COUNT(*) FROM hall').fetchone()[0] / years
    out['numbers'] = [len(t.retired) for t in w.teams.values()]
    out['champs'] = [champs[t] for t in w.teams]
    if not fast:
        out['champs'] = [r[0] for r in q("SELECT COUNT(x.rank) FROM team t LEFT JOIN team_season x ON x.team_id=t.id AND x.rank=1 GROUP BY t.id")]
        out['js'] = q("""SELECT COUNT(*) FROM series s JOIN team_season x ON x.year=s.year AND x.team_id=s.winner
            WHERE kind='JS' AND x.rank=1""").fetchone()[0]
        out['cs'] = q("SELECT COUNT(*) FROM series WHERE kind='C2' AND winner=low").fetchone()[0]
        out['tot'] = {}
        for t, ks in (('season_bat', ('g', 'h', 'hr', 'rbi', 'sb')), ('season_pit', ('g', 'w', 'sv', 'so', 'hld'))):
            for k in ks:
                out['tot'][t[7:] + ' ' + k] = [r[0] for r in q(f'SELECT SUM({k}) FROM {t} WHERE lv=1 GROUP BY player_id ORDER BY 1 DESC LIMIT 5')]
        out['rookie'] = q("SELECT note FROM award WHERE kind='新人王' ORDER BY year").fetchall()
        out['rookie'] = [r[0] for r in out['rookie']]
        out['mvp'] = [r[0] for r in q("SELECT note FROM award WHERE kind='MVP' ORDER BY year")]
        out['mvprank'] = [r[0] for r in q("""SELECT x.rank FROM award a JOIN team_season x ON x.year=a.year AND x.team_id=a.team_id
            WHERE kind='MVP'""")]
    w.con.close()
    out['mb'] = os.path.getsize(path) / 1e6
    for f in os.listdir(d):
        os.remove(os.path.join(d, f))
    os.rmdir(d)
    return out


def main():
    args = [a for a in sys.argv[1:] if a != '--fast']
    years, n, s0 = (int(a) for a in args + ['20', '6', '1'][len(args):])
    fast = '--fast' in sys.argv
    workers = min(n, int(os.environ.get('SIM_WORKERS') or 4), max(1, (os.cpu_count() or 2) // 2))
    with concurrent.futures.ProcessPoolExecutor(max(1, workers)) as ex:
        res = list(ex.map(run, [(s, years, fast) for s in range(s0, s0 + n)]))
    print(f'{years}年 × {n}  1世界 {mean(r["sec"] for r in res):.0f}秒  {res[0]["mb"]:.0f}MB')
    keys = [k for k in res[0]['rows'][0] if k not in ('count', 'abil')]
    print('年   ' + ''.join(f'{k:>10}' for k in keys))
    step = max(1, years // 8)
    for i in range(0, years, step):
        rs = [r['rows'][j] for r in res for j in range(i, min(years, i + step))]
        print(f'{i + 1:3}〜' + ''.join(f'{mean(r[k] for r in rs):10.3f}' for k in keys))
    print('一軍の能力の平均  ' + ''.join(f'{k:>6}' for k in BAT_ABIL + PIT_ABIL))
    for i in range(0, years, step):
        rs = [r['rows'][j]['abil'] for r in res for j in range(i, min(years, i + step))]
        print(f'{i + 1:3}〜             ' + ''.join(f'{mean(r[k] for r in rs):6.1f}' for k in BAT_ABIL + PIT_ABIL))
    print('最後の年の人数(先発 救援 捕 一 二 三 遊 左 中 右)', [round(mean(r['rows'][-1]['count'][i] for r in res), 1) for i in range(10)])
    ages = [a for r in res for a in r['ages']]
    print(f'去る年齢 平均{mean(ages):.1f} 最高{max(ages)}  指名 {mean(r["picks"] for r in res):.1f}人/球団')
    print('年あたりのニュース', {k: round(v, 1) for k, v in res[0]['kinds'].items()})
    print('年あたりの移籍', {k: round(mean(r['moves'].get(k, 0) for r in res), 1) for k in res[0]['moves']})
    for r in res:
        print(f'殿堂 {len(r["hall"])}人 候補 年{r["ballot"]:.1f}人 永久欠番', r['numbers'], r['hall'][-3:])
    top = [sorted(r['champs'], reverse=True) for r in res]
    print('優勝回数の平均(多い順)', [round(mean(c[i] for c in top), 1) for i in range(12)])
    if fast:
        return
    for r in res:
        print('優勝回数', sorted(r['champs'], reverse=True), ' 日本一がリーグ1位', r['js'], ' CSの下克上', r['cs'])
    for k in res[0]['tot']:
        print(f'  通算 {k:8}', [r['tot'][k][:3] for r in res])
    print('新人王', res[0]['rookie'][:12])
    print('MVP', res[0]['mvp'][:12], collections.Counter(x for r in res for x in r['mvprank']))


if __name__ == '__main__':
    main()
