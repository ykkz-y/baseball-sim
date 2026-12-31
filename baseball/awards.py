"""年間表彰: MVP、新人王、ベストナイン、最優秀投手"""
from . import data, managers, stats

# 打撃の得点への貢献(1つあたり)。最後の OUT は凡打1つで失う分
WEIGHT = {'bb': .32, 'hbp': .34, 'd': .30, 't': .60, 'hr': .92, 'sb': .18, 'cs': -.40}
SINGLE, OUT = .47, -.25
SPARE = .9              # 控えの投手の防御率は、リーグの平均よりこれだけ悪いとみなす
BASE = -.0123           # 時代の影響がない年の、1打席あたりの貢献の平均
# 守る位置の負担。1シーズンあたりの得点に直した目安
POS_RUNS = {2: 12, 3: -10, 4: 4, 5: 2, 6: 9, 7: -6, 8: 5, 9: -5, 10: -15}
MVP_RANK = {1: 14, 2: 5, 3: 2}      # 上位球団の選手ほど選ばれやすい
ROOKIE_PA, ROOKIE_OUTS = 60, 90     # 新人王の資格: 前年までの一軍の打席(以内)と投球回(30回以内)
ROOKIE_YEARS = 5                    # 入団から何年目までか


def main_pos(w, year):
    """選手 → その年いちばん多く守った位置と試合数"""
    code = {v: k for k, v in data.POS.items()}
    out = {}
    for pid, c, n in w.con.execute("""SELECT l.player_id, substr(l.pos, 1, 1) c, COUNT(*) n FROM bat_line l JOIN game g ON g.id=l.game_id
            WHERE g.year=? AND g.kind='R' AND l.sub=0 GROUP BY 1, 2 ORDER BY n""", (year,)):
        out[pid] = code[c], n
    return out


def contributions(w, year, lg):
    """リーグの各選手の働き(得点に直した貢献)と、表彰に添える成績。(働き, 成績, 守った位置, 投手の成績) を返す"""
    pos = main_pos(w, year)
    bat, pit = stats.batting(w, year, 1, lg), stats.pitching(w, year, 1, lg)
    era = sum(r['er'] for r in pit) * 27 / sum(r['outs'] for r in pit)
    value, line = {}, {}

    def hitting(r):
        return sum(r[k] * v for k, v in WEIGHT.items()) + r['h'] * SINGLE + (r['ab'] - r['h']) * OUT
    # 打高の年の打者や投高の年の投手が得をしないよう、リーグの平均との差で見る(投手は防御率の平均と比べている)
    shift = sum(map(hitting, bat)) / sum(r['pa'] for r in bat) - BASE
    for r in bat:
        pid = r['player_id']
        if pid not in w.players or not r['pa']:
            continue
        at = pos[pid][0] if pid in pos else r['pos']
        runs = hitting(r) - shift * r['pa']
        runs += (r['pa'] / 600) * (20 + POS_RUNS[at] + (w.players[pid].fld - 50) * (.35 if at not in (3, 10) else .1))
        value[pid] = runs
        line[pid] = r, f'{stats.rate3(r["avg"] or 0)} {r["hr"]}本 {r["rbi"]}打点'
    for r in pit:
        pid = r['player_id']
        if pid not in w.players or not r['outs']:
            continue
        relief = r['sv'] * .45 + r['hld'] * .25
        value[pid] = (era + SPARE - r['era']) * r['outs'] / 27 + relief + r['w'] * .5
        rec = f'{r["w"]}勝{r["l"]}敗' + (f' {r["sv"]}S' if r['sv'] >= 10 else f' {r["hp"]}HP' if r['gs'] < 5 else '')
        line[pid] = r, f'{rec} 防御率{r["era"]:.2f}'
    return value, line, pos, pit


def decide(w):
    """表彰を決めて award 表に入れ、ニュースにする"""
    year = w.year
    prior = {}
    for table, col in (('season_bat', 'pa'), ('season_pit', 'outs')):
        prior[col] = dict(w.con.execute(f'SELECT player_id, SUM({col}) FROM {table} WHERE lv=1 AND year<? GROUP BY 1', (year,)).fetchall())
    for lg, name in data.LEAGUES.items():
        rank = {t.id: i for i, t in enumerate(w.standings(lg), 1)}
        value, line, pos, pit = contributions(w, year, lg)
        # 出番の少ない選手は表彰の対象にしない
        value = {p: v for p, v in value.items() if line[p][0].get('pa', 0) >= 100 and p in pos or line[p][0].get('outs', 0) >= 60}

        def give(kind, pid, news=True):
            r, text = line[pid]
            w.con.execute('INSERT INTO award VALUES(?,?,?,?,?,?)', (year, lg, kind, pid, r['team_id'], text))
            if news:
                w.event('表彰', f'{name} {kind}: {r["name"]}({r["team"]}) {text}', r['team_id'], pid)

        managers.prize(w, lg)
        give('MVP', max(value, key=lambda p: value[p] + MVP_RANK.get(rank[line[p][0]['team_id']], 0)))
        rookies = [p for p in value if w.players[p].origin != '外国人' and prior['pa'].get(p, 0) <= ROOKIE_PA
                   and prior['outs'].get(p, 0) <= ROOKIE_OUTS and year - w.players[p].entry_year < ROOKIE_YEARS
                   and w.players[p].entry_year >= w.start_year - 1]
        if rookies:
            best = max(rookies, key=value.get)
            if value[best] >= 12:
                give('新人王', best)
            else:
                w.event('表彰', f'{name} 新人王: 該当者なし')
        starters = [r['player_id'] for r in pit if r['q'] and r['player_id'] in value]
        if starters:
            give('最優秀投手', max(starters, key=value.get))
        pitchers = {r['player_id'] for r in pit}
        give('ベストナイン 投手', max((p for p in value if p in pitchers), key=value.get), False)
        for at, n in ((2, 1), (3, 1), (4, 1), (5, 1), (6, 1), (7, 3), (10, 1)):
            here = [p for p in value if p not in pitchers and (pos[p][0] == at or at == 7 and pos[p][0] in (8, 9))]
            for p in sorted(here, key=value.get, reverse=True)[:n]:
                give('ベストナイン ' + ('外野手' if at == 7 else data.POS_LONG[at]), p, False)
