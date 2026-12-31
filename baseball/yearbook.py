"""年鑑: 1年の出来事を1ページにまとめる。保存はせず、記録から見るたびに作る"""
from . import api, data, era, managers, postseason, sabr, stats, streaks

CLASSICS = 6            # 名勝負に選ぶ試合の数
WAR_TOP = 10
LEAVERS = 12            # 引退した選手を載せる数
FEATS = ('ノーヒットノーラン', '完全試合', 'サイクル安打', '継投で無安打')      # 名勝負に数える記録
STAGE = {'C1': 3, 'C2': 4, 'JS': 6}     # 大きな舞台ほど選ばれやすい


def drama(g, plays):
    """試合の盛り上がりを点数にし、見どころの短い説明を付ける。plays は点の入った打席 (回, 裏か, 結果, 点, ビジター, ホーム, 打者)"""
    won = g['hs'] > g['aws']
    score, tags = 0, []
    lead = worst = changes = 0          # lead は、最後に勝った側から見た点差
    decider = before = None
    for p in plays:
        now = (p['hs'] - p['aws']) * (1 if won else -1)
        if lead <= 0 < now:
            decider, before = p, lead
        if lead * now < 0 or (lead and not now):
            changes += 1
        worst = min(worst, now)
        lead = now
    margin = abs(g['hs'] - g['aws'])
    inn = g['inn']
    late = decider['inn'] if decider else 0
    walkoff = won and decider and decider['half'] and late >= 9
    homer = decider and decider['res'].startswith('HR')
    if walkoff:
        score += 6 + 3 * homer + 5 * (before < 0)
        tags.append(('逆転' if before < 0 else '') + 'サヨナラ' + ('満塁' if homer and decider['runs'] == 4 else '') + ('本塁打' if homer else ''))
    elif late >= 8:
        score += 4 + 2 * (late >= 9) + 2 * homer
        tags.append(f'{late}回に決着')
    if worst <= -3:
        score += 1.6 * (-worst - 1)
        tags.append(f'{-worst}点差を逆転')
    if changes >= 4:
        tags.append('追いつ追われつ')
    score += 1.2 * changes + max(0, 3 - margin)
    if inn > 9:
        score += 1 + .5 * (inn - 9)
        tags.append(f'延長{inn}回')
    if g['hs'] + g['aws'] == 1:
        score += 2
        tags.append('1-0の投手戦')
    return score, tags, decider


def classics(w, year, events):
    """その年の名勝負"""
    q = w.con.execute
    plays = {}
    for r in q('''SELECT a.game_id, a.inn, a.half, a.res, a.runs, a.aws, a.hs, a.bat FROM game g CROSS JOIN pa a ON a.game_id=g.id
            WHERE g.year=? AND a.runs>0 ORDER BY a.game_id, a.seq''', (year,)):
        plays.setdefault(r['game_id'], []).append(r)
    clinch = {(e['date'], e['team_id']) for e in events if e['kind'] == '優勝'}
    feats = {}
    for e in events:
        if e['kind'] == '記録' and e['game_id']:
            feats.setdefault(e['game_id'], []).extend(f for f in FEATS if f in e['text'])
    # シリーズ → 決着した試合と、最後までもつれたか(両者あと1勝だったか)
    last = {r[0]: (r[1], r[2] == 1) for r in q('''SELECT g.series_id, MAX(g.id), MAX(s.hw, s.lw) - MIN(s.hw, s.lw) FROM game g
        JOIN series s ON s.id=g.series_id WHERE g.year=? AND s.winner IS NOT NULL GROUP BY 1''', (year,))}
    number = {}         # シリーズの何試合目か
    out = []
    for g in q('''SELECT id, date, home, away, hs, aws, kind, series_id, json_array_length(line, '$.a') inn FROM game
            WHERE year=? AND status='終了' ORDER BY date, id''', (year,)).fetchall():
        n = number[g['series_id']] = number.get(g['series_id'], 0) + 1
        if g['hs'] == g['aws']:
            continue
        score, tags, decider = drama(g, plays[g['id']])
        winner = g['home'] if g['hs'] > g['aws'] else g['away']
        for f in feats.get(g['id'], []):
            score += 9
            tags.insert(0, f)
        if (g['date'], winner) in clinch:
            score += 6
            tags.insert(0, '優勝を決めた試合')
        if g['kind'] != 'R':
            score += STAGE[g['kind']]
            name = postseason.NAMES[g['kind']]
            end, full = last.get(g['series_id'], (None, False))
            if end == g['id']:
                score += (8 if g['kind'] == 'JS' else 3) + 4 * full
                name += '決着'
            tags.insert(0, f'{name} 第{n}戦')
        out.append((score, g['id'], tags, decider, g['kind']))
    out.sort(key=lambda x: (-x[0], x[1]))
    best = out[:CLASSICS]
    stage = next((x for x in out if x[4] != 'R'), None)
    if stage and stage not in best:     # ポストシーズンからも1試合は選ぶ
        best[-1] = stage
    rows = {g['id']: g for g in api.games(w, f'WHERE g.id IN ({",".join("?" * len(best))})', [b[1] for b in best])}
    res = []
    for _, gid, tags, d, _ in best:
        key = None
        if d:
            key = dict(inn=d['inn'], half=d['half'], id=d['bat'], name=api.find(w, d['bat']).name, text=api.pa_text(d['res'], True), runs=d['runs'])
        res.append(dict(game=rows[gid], tags=tags, key=key))
    return res


def feat(w, year, wins, what):
    """「3年ぶり5度目」のような言い方。wins はそれまでの年も含む、果たした年の一覧"""
    past = [y for y in wins if y < year]
    if not past:
        return f'記録に残る{year - w.start_year + 1}年で初の{what}' if year > w.start_year else what
    gap = year - max(past)
    run = 1
    while year - run in past:
        run += 1
    return f'{f"{run}年連続" if run > 1 else f"{gap}年ぶり"}{len(past) + 1}度目の{what}'


def leavers(w, year):
    """この年を最後に退いた選手を、通算の WAR の多い順に"""
    out = []
    rows = w.con.execute("SELECT id, name, pos, team_id, birth FROM player WHERE status='retired' AND left_year=?", (year,)).fetchall()
    for kind, table in (('bat', 'season_bat'), ('pit', 'season_pit')):
        ids = {r['id']: r for r in rows if (r['pos'] == 1) == (kind == 'pit')}
        rates, mine = stats.pit_rates if kind == 'pit' else stats.bat_rates, {}
        for r in w.con.execute(f'''SELECT s.* FROM player p CROSS JOIN {table} s ON s.player_id=p.id
                WHERE p.status='retired' AND p.left_year=? AND s.lv=1''', (year,)):
            if r['player_id'] in ids:
                mine.setdefault(r['player_id'], []).append(rates(r))
        sabr.add(w, kind, [r for rs in mine.values() for r in rs])
        for pid, rs in mine.items():
            p = ids[pid]
            sums = {k: sum(r[k] for r in rs) for k in ('g', 'h', 'hr', 'w', 'l', 'sv', 'so', 'rbi') if k in rs[0]}
            out.append(dict(id=pid, name=p['name'], pos=p['pos'], tid=p['team_id'], age=year - int(p['birth'][:4]),
                            war=sabr.total(kind, rs)['war'] or 0, text=stats.career_text(p['pos'], sums)))
    return sorted(out, key=lambda r: -r['war'])[:LEAVERS], len(rows)


def years(w):
    return [r[0] for r in w.con.execute('SELECT DISTINCT year FROM team_season ORDER BY 1')]


def book(w, year):
    ys = years(w)
    if not ys:
        return dict(year=None, years=[])
    y = int(year) if year else ys[-1]
    if y not in ys:
        raise KeyError(y)
    q = w.con.execute
    events = [dict(r) for r in q(api.NEWS_SQL + 'date>=? AND date<? ORDER BY date, id', (f'{y}-02-01', f'{y + 1}-02-01'))]
    awards = [dict(r) for r in q('''SELECT a.*, p.name FROM award a JOIN player p ON p.id=a.player_id WHERE a.year=? ORDER BY a.rowid''', (y,))]
    # 見出し: 優勝と日本一
    lead = []
    for lg, name in data.LEAGUES.items():
        won = q('SELECT year, team_id, w, l, t FROM team_season WHERE league=? AND rank=1', (lg,)).fetchall()
        r = next(r for r in won if r['year'] == y)
        date = next((e['date'] for e in events if e['kind'] == '優勝' and e['team_id'] == r['team_id']), None)
        wins = [x['year'] for x in won if x['team_id'] == r['team_id']]
        lead.append(dict(what=f'{name}優勝', tid=r['team_id'], date=date, text=feat(w, y, wins, 'リーグ優勝'),
                         note=f'{r["w"]}勝{r["l"]}敗{r["t"]}分'))
    js = {r['year']: r for r in q("SELECT * FROM series WHERE kind='JS' AND winner IS NOT NULL")}
    if y in js:
        s = js[y]
        score = sorted((s['hw'], s['lw']), reverse=True)
        wins = [k for k, r in js.items() if r['winner'] == s['winner']]
        lead.insert(0, dict(what='日本一', tid=s['winner'], date=None, text=feat(w, y, wins, '日本一'),
                            note=f'日本シリーズ {score[0]}勝{score[1]}敗' + (f'{s["ties"]}分' if s['ties'] else ''),
                            loser=s['low'] if s['winner'] == s['high'] else s['high']))
    war = []
    for kind, rows in (('bat', stats.batting(w, y)), ('pit', stats.pitching(w, y))):
        mine = {}
        for r in sabr.add(w, kind, rows):
            mine.setdefault(r['player_id'], []).append(r)
        for rs in mine.values():
            r = rs[-1]
            v = sabr.total(kind, rs)['war']
            if v is not None:
                keys = ('w', 'l', 'sv', 'er', 'outs') if kind == 'pit' else ('h', 'ab', 'hr', 'rbi')
                t = {k: sum(x[k] for x in rs) for k in keys}
                text = (f'{t["w"]}勝{t["l"]}敗{t["sv"]}S 防御率{t["er"] * 27 / t["outs"]:.2f}' if kind == 'pit' and t['outs'] else
                        f'{stats.rate3(t["h"] / t["ab"])} {t["hr"]}本 {t["rbi"]}打点' if kind == 'bat' and t['ab'] else '')
                war.append(dict(id=r['player_id'], name=r['name'], pos=r['pos'], tid=r['team_id'], war=v, text=text))
    titles = {t[0] for t in stats.TITLES_BAT + stats.TITLES_PIT}
    gone, count = leavers(w, y)
    moves = api.moves(w, 'm.year=?', (y,))
    led, then = managers.of_year(w, y), managers.of_year(w, y + 1)
    if y == w.year:     # 年度が替わる前は、いま決まっている次の監督
        then = {t.id: dict(id=t.manager.id, name=t.manager.name) for t in w.teams.values()}
    eras = {r['year']: r for r in api.eras(w)}
    return dict(
        year=y, years=ys, lead=lead, standings=api.past_standings(w, y), race=api.race(w, y), off=y == w.year,
        prizes=[r for r in awards if r['kind'] not in titles and not r['kind'].startswith('ベストナイン')],
        titles=[r for r in awards if r['kind'] in titles],
        war=sorted(war, key=lambda r: -r['war'])[:WAR_TOP], classics=classics(w, y, events),
        streaks=[r for g in streaks.KINDS for r in streaks.of_year(w, y, g)],
        records=[e for e in events if e['kind'] == '記録'], leavers=gone, left=count,
        moves=[m for m in moves if m['kind'] in ('FA', '海外', '海外から復帰')], trades=sum(m['kind'] == 'トレード' for m in moves) // 2,
        draft=[dict(r) for r in q('''SELECT d.team_id, d.player_id, d.bids, p.name, p.pos, p.role, p.origin FROM draft d
            JOIN player p ON p.id=d.player_id WHERE d.year=? AND d.round=1 ORDER BY d.ord''', (y,))],
        hall=[dict(r) for r in q('''SELECT h.player_id id, h.pct, p.name, p.team_id tid FROM hall h JOIN player p ON p.id=h.player_id
            WHERE h.year=? AND h.elected=1 ORDER BY h.pct DESC''', (y + 1,))],
        managers=[dict(tid=t, old=led[t], new=then[t]) for t in w.teams if t in led and t in then and led[t]['id'] != then[t]['id']],
        best=[dict(league=lg, tid=t, **led[t]) for lg in data.LEAGUES for t in led if led[t]['award'] and w.teams[t].league == lg],
        age=next((a for a in era.ages(w) if a['start'] <= y and (a['end'] is None or y <= a['end'])), None) if w.era['log'] else None,
        era=eras.get(y), before=eras.get(y - 1))
