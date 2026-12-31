"""シーズンの後の球界: 引退と戦力外、ドラフト、外国人の入れ替え、年度替わり(成長と衰え)"""
import datetime

from . import data, era, hall, managers, market, roster, schedule, stats, world
from .model import BAT_ABIL, PIT_ABIL

LIMIT = market.LIMIT
DRAFT_TARGET = 69       # ドラフトの後の人数の目安
FOREIGN_MAX = 5         # 途中の補強も含めた外国人の上限
MID_HIRE = .06          # 補強が要る球団が、1週間のうちに外国人を獲る割合
MIN_OPEN = 7            # ドラフトのために空ける枠(外国人を除く)
SAFE_YEARS = 3          # 入団からこの年数までは戦力外にしない(高校出は1年長い)

# 能力の変わり方。伸びしろ(gap)の一部が毎年能力になり、全盛期を PRIME 年過ぎると衰える
GROW, GROW_SD = .27, .14
GROW_W = {'spd': .3, 'arm': .3, 'sta': .7}   # 走力と肩は若いうちからほぼ出来上がっている(world.make_player で先に足す)
PRIME = 2
FALL, FALL_STEP = .7, .42           # 衰え始めの年の下がり幅と、1年ごとに増える分
YEAR_SD, TOOL_SD = 1.1, 1.0         # 1年ごとのぶれ(全体, 能力ごと)
FALL_W = {'con': .9, 'pow': .9, 'eye': .3, 'spd': 1.6, 'fld': 1.1, 'arm': .9, 'stu': 1.3, 'ctl': .3, 'brk': .7, 'sta': 1.0}

# ドラフト候補: (経歴, 割合, 指名される年の年齢, 総合力の平均, 伸びしろの平均, 伸びしろのばらつき)
CLASSES = [('高校', 45, 18, 26.5, 17, 6), ('大学', 32, 22, 34.5, 9.5, 4.5), ('社会人', 23, 24, 38, 6, 3)]
POOL = 150
POOL_POS = [(1, 49), (2, 12), (3, 4), (4, 7), (5, 7), (6, 11), (7, 3), (8, 7), (9, 4)]
STAR_RATE = .05
# 一軍の平均的な力がこの値から離れたら、新人の質で少しずつ戻す(何十年も回して打高・投高に流れないように)
LEVEL_TARGET = {'bat': 49.3, 'pit': 48.8}
LEVEL_PULL = 1.2


# ---------------------------------------------------------------- 引退・戦力外

def leave(w, p, kind, text):
    p.status, p.left_year, p.first, p.dirty = 'retired', w.year, 0, True
    p.inj_until = p.inj_name = ''
    t = w.teams[p.team_id]
    t.players.remove(p)
    w.event(kind, text, t.id, p.id)


def career(p):
    """引退のニュースに添える通算成績"""
    return stats.career_text(p.pos, p.total('pit' if p.pos == 1 else 'bat'))


def departures(w):
    """引退、戦力外、外国人の退団。離れた選手のうち力のある者は、必要とする球団が拾う"""
    rng, pool = w.rng, []
    for t in w.teams.values():
        first = sorted((roster.value(p) for p in t.players), reverse=True)[27]      # 一軍に残れる力の目安
        for p in list(t.players):
            age, v = w.age(p), roster.value(p)
            if p.origin == '外国人':
                if age >= 38 or rng.random() < (.12 if v > first + 4 else .5 if v > first else .9):
                    pool.append((p, t))
            elif age >= 33:
                chance = .04 * (age - 33) + (.20 if v < first - 3 else 0) + (.25 if v < first - 8 else 0) + (.25 if age >= 40 else 0)
                if rng.random() < chance:
                    leave(w, p, '引退', f'{p.name}({t.name}、{age}歳)が現役を引退。{career(p)}')
                    hall.retire_number(w, p)
        native = [p for p in t.players if p.origin != '外国人']
        safe = [p for p in native if w.year - p.entry_year < SAFE_YEARS + (p.origin == '高校')]
        cut = sorted((p for p in native if p not in safe),
                     key=lambda p: market.grade(p) - max(0, w.age(p) - 27) * .8 + rng.gauss(0, 1.5))
        room = LIMIT - world.FOREIGN_P - world.FOREIGN_B
        pool += [(p, t) for p in cut[:max(0, len(native) - (room - MIN_OPEN))]]
    for p, t in pool:
        t.players.remove(p)
    moved = market.pick_up(w, pool)
    for p, t in pool:
        if p not in moved:
            t.players.append(p)     # leave が球団から外す
            if p.origin == '外国人':
                leave(w, p, '退団', f'{p.name}({t.name})が退団。{career(p)}')
            else:
                leave(w, p, '戦力外', f'{p.name}({t.name}、{w.age(p)}歳)が戦力外となり、球界を去る。{career(p)}')


# ---------------------------------------------------------------- ドラフト

def level_gap(w):
    """一軍級の選手の平均が、目標からどれだけ下がっているか"""
    out = {}
    for key, pit, n in (('bat', False, 11), ('pit', True, 13)):
        top = [v for t in w.teams.values()
               for v in sorted(((roster.value if pit else roster.bat_value)(p) for p in t.players if (p.pos == 1) == pit), reverse=True)[:n]]
        out[key] = LEVEL_TARGET[key] - sum(top) / len(top)
    return out


def candidates(w):
    rng, used, short = w.rng, w.used_names(), level_gap(w)
    out = []
    for _ in range(POOL):
        origin, _, age, level, gap, sd = rng.choices(CLASSES, [c[1] for c in CLASSES])[0]
        pos = rng.choices([p for p, _ in POOL_POS], [n for _, n in POOL_POS])[0]
        role = ('SP' if rng.random() < .72 else 'RP') if pos == 1 else ''
        level = rng.gauss(level, 4.5) + max(-4, min(4, short['pit' if pos == 1 else 'bat'] * LEVEL_PULL))
        gap = max(0.0, rng.gauss(gap, sd))
        if rng.random() < STAR_RATE:
            up = rng.uniform(6, 14)
            level, gap = level + up * .4, gap + up * .6
        name = world.names.person(rng, used)
        out.append(world.make_player(w, None, pos, role, name, origin, age, level, gap, w.year + 1))
    return out


def draft(w):
    rng, pool = w.rng, candidates(w)
    # 指名順: 下位の球団から。リーグの先後は1年ごとに交代
    low = {lg: w.standings(lg)[::-1] for lg in 'EW'}
    a, b = ('E', 'W') if w.year % 2 else ('W', 'E')
    order = [t for pair in zip(low[a], low[b]) for t in pair]
    count = {t: {} for t in order}
    for t in order:
        for p in t.players:
            key = p.role or p.pos
            count[t][key] = count[t].get(key, 0) + 1
    want = {**world.PITCHERS, **world.FIELDERS}
    noise = {}

    def score(t, p):
        if (t, p) not in noise:
            noise[t, p] = rng.gauss(0, 2.2)
        lack = want[p.role or p.pos] - count[t].get(p.role or p.pos, 0)
        return market.grade(p) + noise[t, p] + (min(8, lack * 2.5) if lack > 0 else lack * 2.5 - 2)

    n = 0

    def take(t, p, rnd, bids=1):
        nonlocal n
        n += 1
        pool.remove(p)
        p.id, p.team_id = w.new_id(), t.id
        p.dirty = True
        world.give_numbers(rng, [p], t.players, t.retired)
        p.salary = {1: 1500, 2: 1100, 3: 900}.get(rnd, 700)
        w.players[p.id] = p
        t.players.append(p)
        count[t][p.role or p.pos] = count[t].get(p.role or p.pos, 0) + 1
        w.con.execute('INSERT INTO draft VALUES(?,?,?,?,?,?)', (w.year, n, rnd, t.id, p.id, bids))
        what = data.POS_LONG[p.pos]
        w.event('ドラフト', f'{t.name} {rnd}位 {p.name}({what}、{p.origin})' + (f' {bids}球団が競合' if bids > 1 else ''), t.id, p.id)

    # 1位は入札。重なったら抽選し、外れた球団だけで入札をやり直す
    waiting = list(order)
    while waiting:
        bids = {}
        for t in waiting:
            bids.setdefault(max(pool, key=lambda p: score(t, p)), []).append(t)
        for p, ts in bids.items():
            t = rng.choice(ts)
            waiting.remove(t)
            take(t, p, 1, len(ts))
    # 2位以降は順番に。偶数順位は下位から、奇数順位は上位から
    target = {t: DRAFT_TARGET - max(world.FOREIGN_P + world.FOREIGN_B, sum(map(market.is_foreign, t.players))) + rng.choice([-1, 0, 0, 1])
              for t in order}
    going = set(order)
    for rnd in range(2, 11):
        for t in order if rnd % 2 == 0 else order[::-1]:
            native = sum(not market.is_foreign(p) for p in t.players)
            if t in going and native < target[t]:
                take(t, max(pool, key=lambda p: score(t, p)), rnd)
            else:
                going.discard(t)


def foreigners(w):
    """外国人選手を補強し、投手2人・野手2人に戻す"""
    for t in w.teams.values():
        for pit, n in ((True, world.FOREIGN_P), (False, world.FOREIGN_B)):
            lack = n - sum(market.is_foreign(p) and (p.pos == 1) == pit for p in t.players)
            for _ in range(min(lack, LIMIT - len(t.players))):
                hire(w, t, pit, w.year + 1)


def hire(w, t, pit, entry_year):
    p = world.make_foreigner(w, t, pit, w.used_names(foreign=True), entry_year, *market.wanted(w, t, pit))
    w.players[p.id] = p
    world.give_numbers(w.rng, [p], t.players, t.retired)
    t.players.append(p)
    w.event('入団', f'{t.name}が{p.name}({data.POS_LONG[p.pos]}、{p.home}出身)と契約。推定年俸{market.money(p.salary)}', t.id, p.id)


def midseason(w):
    """シーズン途中の補強(7月まで): 長く休む外国人や、力の足りない外国人の代わりと、トレード"""
    rng = w.rng
    if (w.date.month, w.date.day) > market.TRADE_DEADLINE:
        return
    limit = (w.date + datetime.timedelta(50)).isoformat()
    for t in w.teams.values():
        if len(t.players) >= LIMIT or sum(market.is_foreign(p) for p in t.players) >= FOREIGN_MAX:
            continue
        bad = [p for p in t.players if market.is_foreign(p) and (p.inj_until > limit or not p.first and w.date.month >= 5)]
        if bad and rng.random() < MID_HIRE:
            hire(w, t, bad[0].pos == 1, w.year)
    if rng.random() < market.TRADE_WEEKLY:
        market.try_trade(w, season=True)


# ---------------------------------------------------------------- 年度替わり

def develop(w, p):
    """1年分の成長と衰え"""
    rng, age = w.rng, w.age(p)
    up = p.gap * max(0.0, min(.7, rng.gauss(GROW, GROW_SD)))
    p.gap = round(p.gap - up, 1)
    late = age - (p.peak + PRIME)
    down = FALL + FALL_STEP * late if late >= 0 else 0
    common = rng.gauss(0, YEAR_SD)
    for k in PIT_ABIL if p.pos == 1 else BAT_ABIL:
        grown = up * GROW_W.get(k, 1)
        setattr(p, k, world.clamp(getattr(p, k) + grown + common - down * FALL_W[k] + rng.gauss(0, TOOL_SD)))


def to_relief(w, t):
    """先発が余っている球団は、力の足りない先発を救援に回す。救援が余っていれば何もしない"""
    sp = [p for p in t.players if p.role == 'SP' and w.age(p) >= 23]
    extra = sum(p.role == 'SP' for p in t.players) - world.PITCHERS['SP'] - 1
    for p in sorted(sp, key=roster.value)[:max(0, extra)]:
        p.role = 'RP'
        p.stu, p.sta = world.clamp(p.stu + 3), world.clamp(min(p.sta, 30 + p.sta * .15))


def new_year(w):
    """2月1日。年度を進め、選手を1年分変化させ、成績を空にして新しい日程を組む"""
    w.year += 1
    for i in [i for i, p in w.players.items() if p.status == 'retired']:    # 去った選手は DB にだけ残す
        del w.players[i]
    for p in w.players.values():
        if p.status == 'abroad':
            develop(w, p)
            p.dirty = True
    opening = schedule.make(w)
    market.new_rich(w)
    era.new_year(w)
    managers.open_year(w)
    for t in w.teams.values():
        t.w = t.l = t.t = t.rs = t.ra = 0
        for p in t.players:
            develop(w, p)
            p.close_year()
            market.close_service(p)
            p.scout, p.form = round(w.rng.gauss(0, 2.0), 1), round(w.rng.gauss(0, 3.0), 2)
            p.tired, p.streak, p.last_pit, p.last_start, p.demoted, p.first, p.since = 0.0, 0, '', '', '', 0, ''
            p.inj_until = p.inj_name = ''
            p.dirty = True
        to_relief(w, t)
        roster.set_first(w, t, opening=True)
    w.clinched, w.champion = {}, None
    w.event('球界', f'{w.year}年シーズンの日程が決まる。開幕は{opening.month}月{opening.day}日')


def fa_sign(w):
    market.fa_sign(w)
    market.returns(w)


def vote(w):
    hall.vote(w)
    managers.vote(w)


STEPS = {'managers': managers.personnel, 'departures': departures, 'draft': draft, 'fa_declare': market.fa_declare, 'fa_sign': fa_sign,
         'contracts': market.contracts, 'foreigners': foreigners, 'trades': market.trades, 'hall': vote, 'new_year': new_year}


def calendar(w):
    """日本シリーズの後の予定: 日付 → 行うこと"""
    y = w.date.year if w.date.month > 6 else w.date.year - 1
    end = datetime.date.fromisoformat(w.off_from)
    draft_day = end + datetime.timedelta(8 + (2 - end.weekday()) % 7)      # 8日以上あとの木曜
    # 表彰は、去る選手がまだ球団にいるうちに決める
    return {end + datetime.timedelta(3): 'awards', end + datetime.timedelta(5): 'managers',
            end + datetime.timedelta(6): 'departures', draft_day: 'draft', draft_day + datetime.timedelta(6): 'fa_declare',
            draft_day + datetime.timedelta(16): 'fa_sign',
            datetime.date(y, 12, 10): 'contracts', datetime.date(y, 12, 20): 'trades', datetime.date(y + 1, 1, 15): 'hall',
            datetime.date(y, 12, 15): 'foreigners', datetime.date(y + 1, 2, 1): 'new_year'}
