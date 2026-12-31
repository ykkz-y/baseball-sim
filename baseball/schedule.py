"""1年の日程を作る。同じリーグの5球団と25試合ずつ、交流戦で18試合、あわせて143試合"""
import datetime

DAY = datetime.timedelta(1)
GAMES = 143


def round_robin(ids):
    """6球団の総当たり5節。各節は (ホーム, ビジター) が3組"""
    a = list(range(6))
    rounds = []
    for _ in range(5):
        pairs = [sorted((a[i], a[5 - i])) for i in range(3)]
        # 番号の和が奇数なら小さいほうがホーム。どの球団もホームが2回か3回になる
        rounds.append([(ids[x], ids[y]) if (x + y) % 2 else (ids[y], ids[x]) for x, y in pairs])
        a = [a[0], a[5], *a[1:5]]
    return rounds


def longest_run(series, ids):
    """ホームまたはビジターの連戦が3カード以上続いたときの罰点と、同じ相手との連戦の罰点"""
    cost, last, run, opp = 0, {}, dict.fromkeys(ids, 0), {}
    for games in series:
        for h, a in games:
            for me, side, other in ((h, 1, a), (a, 0, h)):
                run[me] = run[me] + 1 if last.get(me) == side else 1
                cost += max(0, run[me] - 2) ** 2 + (4 if opp.get(me) == other else 0)
                last[me], opp[me] = side, other
    return cost


def league_series(rng, ids):
    """3連戦を40節(5節×8回り、ホームとビジターを交互に)と、1試合だけの5節"""
    best = None
    for _ in range(150):
        order = rng.sample(ids, 6)
        base = round_robin(order)
        series = []
        for cycle in range(8):
            rs = [[(a, h) for h, a in r] if cycle % 2 else r for r in base]
            series += rng.sample(rs, 5)
        cost = longest_run(series, ids)
        if best is None or cost < best[0]:
            best = cost, series, rng.sample(base, 5)
    return best[1], best[2]


def make(w):
    """日程を game 表に入れ、開幕日を返す"""
    rng = w.rng
    ids = {lg: [t.id for t in w.teams.values() if t.league == lg] for lg in 'EW'}
    first = datetime.date(w.year, 3, 25)
    while first.weekday() != 4:     # 3月25日以降の最初の金曜日
        first += DAY
    # 3連戦の枠。金曜からと火曜からを交互に
    slots = [first + DAY * (7 * (i // 2) + 4 * (i % 2)) for i in range(48)]
    allstar = next(i for i, d in enumerate(slots) if d >= datetime.date(w.year, 7, 23))
    del slots[allstar]
    inter_at = next(i for i, d in enumerate(slots) if d >= datetime.date(w.year, 5, 31))
    inter_slots = slots[inter_at:inter_at + 6]
    del slots[inter_at:inter_at + 7]    # 交流戦の後は1枠あける
    games = []      # (日付, ホーム, ビジター, 交流戦か)
    swap = w.year % 2
    e, x = rng.sample(ids['E'], 6), rng.sample(ids['W'], 6)
    for r, d0 in enumerate(inter_slots):
        for i in range(6):
            h, a = (e[i], x[(i + r) % 6]) if (r + swap) % 2 else (x[(i + r) % 6], e[i])
            games += [(d0 + DAY * k, h, a, 1) for k in range(3)]
    single0 = slots[39] + DAY * 7
    for lg in 'EW':
        series, singles = league_series(rng, ids[lg])
        for d0, pairs in zip(slots, series):
            games += [(d0 + DAY * k, h, a, 0) for h, a in pairs for k in range(3)]
        # 残りの1試合ずつは、9月に日をあけて置く(すき間に中止の振替が入る)
        for i, pairs in enumerate(singles):
            games += [(single0 + DAY * (i * 4), h, a, 0) for h, a in pairs]
    games.sort()
    w.con.executemany("INSERT INTO game(year, date, home, away, inter, status) VALUES(?,?,?,?,?,'予定')",
                      [(w.year, d.isoformat(), h, a, x) for d, h, a, x in games])
    w.opening = first.isoformat()
    return first


def postpone(w, game):
    """雨天中止。両球団とも試合のない、9月以降の最初の日に回す"""
    d = max(w.date + DAY, datetime.date(w.year, 9, 6))
    while w.con.execute("SELECT 1 FROM game WHERE date=? AND status!='中止' AND kind='R' AND (home IN (?,?) OR away IN (?,?))",
                        (d.isoformat(), game['home'], game['away'], game['home'], game['away'])).fetchone():
        d += DAY
    w.con.execute("UPDATE game SET status='中止' WHERE id=?", (game['id'],))
    w.con.execute("INSERT INTO game(year, date, home, away, inter, status, orig_date) VALUES(?,?,?,?,?,'予定',?)",
                  (w.year, d.isoformat(), game['home'], game['away'], game['inter'], game['date']))
    return d
