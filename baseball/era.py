"""時代の変化: 本塁打や三振の出やすさが、何年もかけて移り変わる

時代には種類があり、それぞれが打席の確率に足す値(対数オッズ)を持つ。公式球が変わるとすぐに、
打ち方や投げ方の流行ならゆっくりと、その値へ近づいていく。年度替わりに1年分動かし、シーズン中は変えない。
"""
# 種類 → (呼び方, 本塁打・三振・安打に足す値, 1年に近づく割合, 始まりを伝えるニュース)
KINDS = {
    'even': ('均衡の時代', (0, 0, 0), .5, '公式球の規格が見直され、投打のつり合いが戻る見通し'),
    'live': ('飛ぶボールの時代', (.27, 0, .01), .75, '公式球が新しくなる。これまでより打球が飛び、本塁打が増える見通し'),
    'dead': ('飛ばないボールの時代', (-.32, 0, -.01), .75, '公式球が新しくなる。これまでより打球が飛ばず、投手に有利になる見通し'),
    'power': ('強振の時代', (.22, .14, 0), .3, '三振を恐れずに強く振る打撃が、各球団に広まり始める'),
    'breaking': ('変化球の時代', (-.12, .16, -.01), .3, '新しい握りの変化球が流行し、三振を奪う投手が増え始める'),
    'contact': ('つなぐ野球の時代', (-.14, -.18, .02), .3, '三振を減らして走者を進める打撃が、各球団に広まり始める')}
YEARS = (8, 14)         # 1つの時代が続く年数
FIRST = 2               # 新しい世界で、最初の時代が動き出すまでの年数
WOBBLE = .02            # 時代とは別の、年ごとのゆれ

# 時代の影響がないときの、1打席あたりの平均。成績をその年の平均と比べて直すときの基準
BASE = {'hr': .0172, 'h': .2178, 'rbi': .0904, 'so': .1915}


def start():
    """時代の状態。log は [始まった年, 種類] の一覧"""
    return dict(kind='even', left=FIRST, now=[0.0, 0.0, 0.0], log=[])


def new_year(w):
    """年度替わり。時代が終わっていれば次を選び、出やすさを1年分動かす"""
    e, rng = w.era, w.rng
    kind, left, log = e['kind'], e['left'] - 1, e['log']
    if left <= 0:
        # 同じ向きの時代が続かないよう、いまと本塁打の出やすさが離れた時代ほど選ばれやすくする
        others = [k for k in KINDS if k != kind]
        kind = rng.choices(others, [.1 + abs(KINDS[k][1][0] - e['now'][0]) + abs(KINDS[k][1][1] - e['now'][1]) for k in others])[0]
        left, log = rng.randint(*YEARS), log + [[w.year, kind]]
        w.event('時代', KINDS[kind][3])
    goal, speed = KINDS[kind][1:3]
    now = [round(x + (g - x) * speed + rng.gauss(0, WOBBLE) * bool(i < 2), 4) for i, (x, g) in enumerate(zip(e['now'], goal))]
    w.era = dict(kind=kind, left=left, now=now, log=log)


def ages(w):
    """(始まった年, 終わった年か None, 呼び方) の一覧"""
    log = [[w.start_year, 'even'], *w.era['log']]
    ends = [y - 1 for y, _ in log[1:]] + [None]
    return [dict(start=y, end=end, name=KINDS[k][0]) for (y, k), end in zip(log, ends) if end is None or end >= y]


def rates(w):
    """年 → 成績の列 → その年の平均が、時代の影響がないときの何倍か。オフに使う(その年の公式戦は終わっている)"""
    have = max(w.rates, default=w.start_year - 1)
    if have < w.year:
        for r in w.con.execute(f'''SELECT year, SUM(pa) pa, {", ".join(f"SUM({k}) {k}" for k in BASE)} FROM season_bat
                WHERE lv=1 AND year>? GROUP BY year''', (have,)):
            if r['pa']:
                w.rates[r['year']] = {k: r[k] / r['pa'] / v for k, v in BASE.items()}
    return w.rates
