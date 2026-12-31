"""連続記録: 連続試合安打、連続無失点、連勝など。公式戦だけを数え、シーズンをまたがない

保存はせず、1試合ごとの記録から見るたびに求める。終わった年の上位だけを World.streaks に覚えておく。
"""
# 種類 → (見出し, 続いた長さの単位, 載せる短さの下限)
KINDS = {
    'bat': {'hit': ('連続試合安打', '試合', 5), 'base': ('連続試合出塁', '試合', 8), 'hr': ('連続試合本塁打', '試合', 2)},
    'pit': {'app': ('連続試合無失点', '登板', 5), 'inn': ('連続イニング無失点', '回', 30)},
    'team': {'win': ('連勝', '連勝', 3), 'lose': ('連敗', '連敗', 3)}}
KEEP = 20       # 年ごとに覚えておく数。歴代の上位を選ぶのに足りる分
LIVE = 10


def runs_of(rows):
    """(続いたか, 誰, 球団, 日付, 長さ) を日付順に読み、(終わった記録, 続いている記録) を返す。記録は [誰, 球団, 長さ, 始まり, 終わり]"""
    now, done = {}, []
    for ok, who, team, date, n in rows:
        r = now.get(who)
        if ok:
            if r is None:
                now[who] = [who, team, n, date, date]
            else:
                r[1], r[4] = team, date
                r[2] += n
        elif r is not None:
            done.append(now.pop(who))
    return done, list(now.values())


SPAN = "FROM game g CROSS JOIN {} l ON l.game_id=g.id WHERE g.year=? AND g.kind='R'"
BAT = f'SELECT l.player_id, l.team_id, g.date, l.h, l.hr, l.h + l.bb + l.hbp, l.ab + l.sf, l.pa > l.sh {SPAN.format("bat_line")}'
PIT = f'SELECT l.player_id, l.team_id, g.date, l.r = 0, l.outs {SPAN.format("pit_line")}'
# 引き分けでは途切れない
GAMES = """SELECT {}, home, home, date, 1 FROM game WHERE year=:y AND kind='R' AND status='終了' AND hs!=aws
    UNION ALL SELECT {}, away, away, date, 1 FROM game WHERE year=:y AND kind='R' AND status='終了' AND hs!=aws ORDER BY 4"""


def season(w, year, group):
    """1年分を調べ、種類 → (終わった記録, 続いている記録) を返す"""
    con = w.con.cursor()
    con.row_factory = None      # 行を組で受け取るほうが速い
    if group == 'team':
        return {'win': runs_of(con.execute(GAMES.format('hs>aws', 'aws>hs'), dict(y=year))),
                'lose': runs_of(con.execute(GAMES.format('hs<aws', 'aws<hs'), dict(y=year)))}
    # 試合は日付順に入っているとは限らない(振替があるため)
    rows = sorted(con.execute(BAT if group == 'bat' else PIT, (year,)), key=lambda r: r[2])
    if group == 'pit':
        return {'app': runs_of((ok, p, t, d, 1) for p, t, d, ok, _ in rows), 'inn': runs_of((ok, p, t, d, outs) for p, t, d, ok, outs in rows)}
    # 四死球と犠打だけの試合では、安打と本塁打の記録は途切れない
    return {'hit': runs_of((h, p, t, d, 1) for p, t, d, h, _, _, at, _ in rows if at),
            'base': runs_of((on, p, t, d, 1) for p, t, d, _, _, on, _, pa in rows if pa),
            'hr': runs_of((hr, p, t, d, 1) for p, t, d, _, hr, _, at, _ in rows if at)}


def best(runs, least, limit=KEEP):
    return sorted((r for r in runs if r[2] >= least), key=lambda r: (-r[2], r[4]))[:limit]


def year_best(w, year, group):
    """その年の上位と、続いている記録。種類ごとの一覧を2つ返す"""
    kinds, live = KINDS[group], {k: [] for k in KINDS[group]}
    got = w.streaks.get((year, group))
    if got is None:
        runs = season(w, year, group)
        got = {k: best([*runs[k][0], *runs[k][1]], v[2]) for k, v in kinds.items()}
        if year < w.year:
            w.streaks[year, group] = got
        elif w.phase == 'season':
            live = {k: best(runs[k][1], v[2], LIVE) for k, v in kinds.items()}
    return got, live


def named(w, group, rows):
    """画面に渡す形にする"""
    ids = [] if group == 'team' else sorted({r[0] for r in rows})
    names = dict(tuple(r) for r in w.con.execute(f'SELECT id, name FROM player WHERE id IN ({",".join("?" * len(ids))})', ids))
    return [dict(id=who, tid=team, n=n, start=start, end=end, name=names.get(who)) for who, team, n, start, end in rows]


def records(w, group):
    """歴代の上位と、いま続いている記録"""
    top, live = {k: [] for k in KINDS[group]}, {}
    for y in range(w.start_year, w.year + 1):
        got, live = year_best(w, y, group)
        for k in top:
            top[k] += got[k]
    return [dict(key=k, name=title, unit=unit, live=named(w, group, live[k]), best=named(w, group, best(top[k], least)))
            for k, (title, unit, least) in KINDS[group].items()]


def of_year(w, year, group):
    """その年のいちばん長い記録(同じ長さなら全員)"""
    got, _ = year_best(w, year, group)
    return [dict(key=k, group=group, name=v[0], unit=v[1], rows=named(w, group, [r for r in got[k] if r[2] == got[k][0][2]]))
            for k, v in KINDS[group].items() if got[k]]
