"""移籍と契約: FA、トレード、海外挑戦と復帰、他球団による獲得、年俸"""
import datetime
import math

from . import data, roster, world

LIMIT = 70              # 支配下登録の上限
YEAR_DAYS = 145         # 一軍登録がこの日数で1年と数える
FA_YEARS = {'高校': 8, '大学': 7, '社会人': 7}
FA_AGAIN = 4            # FA を宣言してから、次に権利を得るまでの年数
FA_RATE = .10           # 権利のある主力が宣言する割合
FA_MAX = 2              # 1球団が1年に獲得できる FA 選手
PROTECT = 28            # 人的補償で守れる人数
ABROAD_LEVEL = 63       # 海外の球団が関心を持つ力
POSTING_RATE = .14      # FA の前に海外挑戦を認められる割合(1年あたり)
TRADE_DEADLINE = (7, 31)
TRADE_WEEKLY = .12      # シーズン中の1週間に、トレードが試みられる割合
TRADES_OFF = 4          # オフにトレードを試みる回数
STARTERS = {'SP': 6, 'RP': 7, 2: 1, 3: 1, 4: 1, 5: 1, 6: 1, 7: 1, 8: 1, 9: 1}
FOREIGN_POS = (3, 5, 7, 9)        # 外国人の野手が守る位置
HELP_FOREIGN, HELP_FA, HELP_TRADE = 1.5, 1.5, 1.0       # 主力の手薄さ(lack)1点の重み。大きいほど戦力差が縮む
RICH_KEEP, RICH_SD = .7, .4       # 資金力は1年ごとに前の値の RICH_KEEP 倍に戻り、RICH_SD だけぶれる


def key(p):
    return p.role or p.pos


def grade(p):
    """将来性も含めた評価"""
    return roster.value(p) + p.gap * .55


def need(t, p):
    """この選手が入ると、その役割の一番下の主力がどれだけ良くなるか"""
    k = key(p)
    same = sorted((roster.value(q) for q in t.players if key(q) == k and q is not p), reverse=True)
    n = STARTERS[k]
    return roster.value(p) - (same[n - 1] if len(same) >= n else 38)


def force(t, pit):
    """主力(投手13人か野手10人)の平均の力"""
    top = sorted((roster.value(p) for p in t.players if (p.pos == 1) == pit), reverse=True)[:13 if pit else 10]
    return sum(top) / len(top)


def lack(w, t, pit):
    """主力の手薄さ。12球団の平均より何点弱いか"""
    return sum(force(o, pit) for o in w.teams.values()) / len(w.teams) - force(t, pit)


def wanted(w, t, pit):
    """外国人の補強の (力に足す点, 守備位置)。主力が手薄なほど力を入れ、野手は一番弱い位置を埋める"""
    best = {pos: max((roster.value(p) for p in t.players if p.pos == pos), default=0) for pos in FOREIGN_POS}
    return max(-5.0, min(5.0, lack(w, t, pit) * HELP_FOREIGN)), None if pit else min(best, key=best.get)


def is_foreign(p):
    """外国人枠に数えるか。国内 FA にあたる年数を過ごした選手は数えない"""
    return p.origin == '外国人' and p.service + min(p.days, YEAR_DAYS) < 8 * YEAR_DAYS


def fa_years(p):
    return FA_YEARS.get(p.origin, 99)


def has_fa(w, p):
    """FA の権利があるか"""
    return p.service + min(p.days, YEAR_DAYS) >= fa_years(p) * YEAR_DAYS and (p.fa_year is None or w.year - p.fa_year >= FA_AGAIN)


def served(w, p):
    """今日までの一軍登録日数(1年は145日まで)"""
    now = max(0, (w.date - datetime.date.fromisoformat(p.since)).days + 1) if p.since else 0
    return p.service + min(p.days + now, YEAR_DAYS)


def money(man):
    """万円を「1億2000万円」の形に"""
    return (f'{man // 10000}億' if man >= 10000 else '') + (f'{man % 10000}万' if man % 10000 else '') + '円'


def pay(man):
    """年俸の端数をそろえる(万円)"""
    return max(500, int(round(man, -2 if man < 10000 else -3)))


def transfer(w, p, t, kind, note=''):
    """選手を球団 t に移す。今季の成績は前の球団のものとして残し、通算に移す"""
    old = w.teams[p.team_id]
    w.flush()       # 前の球団での成績を書いておく
    p.close_year()
    if p in old.players:
        old.players.remove(p)
    p.leave_first(w.date)
    p.team_id, p.demoted = t.id, ''
    world.give_numbers(w.rng, [p], t.players, t.retired)
    t.players.append(p)
    t.players.sort(key=lambda q: q.id)      # 開き直したときと同じ並びにする
    record(w, p, kind, old.id, t.id, note)


def record(w, p, kind, src, dst, note=''):
    w.con.execute('INSERT INTO move VALUES(?,?,?,?,?,?,?)', (w.year, w.date.isoformat(), kind, p.id, src, dst, note))


# ---------------------------------------------------------------- 他球団による獲得(戦力外・自由契約)

def pick_up(w, pool):
    """球団を離れる選手 [(選手, 元の球団)] のうち、必要とする球団があれば移す。移った選手の集合を返す"""
    moved = set()
    for p, old in sorted(pool, key=lambda x: (-roster.value(x[0]), x[0].id)):
        best = None
        for t in w.teams.values():
            if t is old or len(t.players) >= LIMIT - 5:
                continue
            if is_foreign(p) and sum(is_foreign(q) and (q.pos == 1) == (p.pos == 1) for q in t.players) >= 2:
                continue
            gain = need(t, p) + w.rng.gauss(0, 2.0) - max(0, w.age(p) - 33) * .8
            if best is None or gain > best[0]:
                best = gain, t
        if best and best[0] > (1.5 if is_foreign(p) else 2.5):
            t = best[1]
            transfer(w, p, t, '獲得', f'{old.name}を退団')
            p.salary = pay(p.salary * .6)
            w.event('移籍', f'{t.name}が、{old.name}を離れた{p.name}({data.POS_LONG[p.pos]}、{w.age(p)}歳)を獲得', t.id, p.id)
            moved.add(p)
    return moved


# ---------------------------------------------------------------- FA と海外挑戦

def burden(w, t):
    """年俸の総額が、12球団の平均より何割多いか"""
    mine, total = (sum(p.salary for p in ps) for ps in (t.players, (p for o in w.teams.values() for p in o.players)))
    return mine * len(w.teams) / total - 1


def appeal(w, t):
    """選手に示せる条件の良さ。資金力があるほど良く、すでに年俸の総額が大きいほど悪い"""
    return t.rich * .9 - burden(w, t) * 3


def fa_declare(w):
    rng = w.rng
    for t in w.teams.values():
        line = sorted((roster.value(p) for p in t.players), reverse=True)[24]
        for p in list(t.players):
            v, age = roster.value(p), w.age(p)
            if p.origin != '外国人' and v >= ABROAD_LEVEL and 25 <= age <= 30 and not has_fa(w, p):
                if rng.random() < POSTING_RATE + (v - ABROAD_LEVEL) * .03:
                    go_abroad(w, p, 'ポスティングで海外の球団へ')
                continue
            if not has_fa(w, p) or v < line or age > 38:
                continue
            chance = FA_RATE + max(0, v - 57) * .05 - lack(w, t, p.pos == 1) * .05 + max(-.05, burden(w, t) * .2)
            chance += .06 if need(t, p) < 1 else 0
            if rng.random() < chance:
                p.fa_year, p.fa, p.dirty = w.year, 1, True
                w.event('FA', f'{p.name}({t.name})が FA 権の行使を宣言', t.id, p.id)


def fa_sign(w):
    """宣言した選手の行き先を決める。良い選手から順に"""
    rng, count = w.rng, {}
    for p in sorted((p for p in w.players.values() if p.fa), key=lambda p: (-roster.value(p), p.id)):
        p.fa, p.dirty = 0, True
        old, v = w.teams[p.team_id], roster.value(p)
        if v >= ABROAD_LEVEL - 2 and w.age(p) <= 33 and rng.random() < .30:
            go_abroad(w, p, 'FA で海外の球団へ')
            continue
        pit = p.pos == 1
        offers = {old: appeal(w, old) + .6 + lack(w, old, pit) * HELP_FA + rng.gauss(0, 1)}
        pay_rank = sorted((q.salary for q in old.players if q.origin != '外国人'), reverse=True).index(p.salary) + 1
        for t in w.teams.values():
            gain = need(t, p)
            if t is old or gain < 1.5 or count.get(t, 0) >= FA_MAX or len(t.players) >= LIMIT and pay_rank > 10:
                continue
            offers[t] = appeal(w, t) + min(8, gain) * .5 + lack(w, t, pit) * HELP_FA + rng.gauss(0, 1)
        t = max(offers, key=offers.get)
        if t is old:
            p.salary = pay(p.salary * 1.1)
            w.event('FA', f'FA 宣言の{p.name}は{old.name}に残留', old.id, p.id)
            continue
        count[t] = count.get(t, 0) + 1
        transfer(w, p, t, 'FA')
        p.salary = pay(p.salary * (1.15 + max(0, t.rich) * .1))
        rank = 'A' if pay_rank <= 3 else 'B' if pay_rank <= 10 else 'C'
        w.event('FA', f'{p.name}が{old.name}から{t.name}へ FA 移籍(推定年俸{money(p.salary)})', t.id, p.id)
        if rank != 'C':
            compensate(w, p, t, old, must=len(t.players) > LIMIT)


def compensate(w, star, t, old, must):
    """人的補償。移籍先が守る28人から外れた選手を1人選ぶか、金銭で済ませる"""
    pool = [q for q in t.players if q is not star and q.origin != '外国人' and q.entry_year < w.year + 1]
    free = sorted(pool, key=grade, reverse=True)[PROTECT:]
    q = max(free, key=lambda q: grade(q) + min(4, max(-4, need(old, q) * .4)))
    if must or need(old, q) > -3 and w.rng.random() < .4:
        transfer(w, q, old, '人的補償', f'{star.name}の FA 移籍にともなう')
        w.event('FA', f'{star.name}の人的補償で{q.name}が{t.name}から{old.name}へ', old.id, q.id)
    else:
        w.event('FA', f'{star.name}の移籍で、{old.name}は金銭による補償を選ぶ', old.id, star.id)


def go_abroad(w, p, how):
    t = w.teams[p.team_id]
    w.flush()
    p.close_year()
    p.status, p.left_year, p.first, p.fa, p.dirty = 'abroad', w.year, 0, 0, True
    t.players.remove(p)
    record(w, p, '海外', t.id, None, how)
    w.event('海外', f'{p.name}({t.name})が{how}', t.id, p.id)


def returns(w):
    """海外にいる選手の復帰と引退。古巣を選びやすい"""
    rng = w.rng
    for p in [p for p in w.players.values() if p.status == 'abroad' and p.left_year < w.year]:
        age, v, old = w.age(p), roster.value(p), w.teams[p.team_id]
        if rng.random() > .10 + (.25 if v < ABROAD_LEVEL - 3 else 0) + max(0, age - 33) * .12:
            continue
        rooms = {t: appeal(w, t) + min(6, need(t, p)) * .3 + (2.5 if t is old else 0) + rng.gauss(0, 1)
                 for t in w.teams.values() if len(t.players) < LIMIT and need(t, p) > 0}
        if rooms and age < 41:
            t = max(rooms, key=rooms.get)
            p.status, p.left_year = 'active', None
            transfer(w, p, t, '海外から復帰')
            w.event('海外', f'{p.name}が海外から復帰し、{t.name}{"に戻る" if t is old else "と契約"}', t.id, p.id)
        elif age >= 36:
            p.status, p.left_year, p.dirty = 'retired', w.year, True
            w.event('引退', f'海外でプレーした{p.name}({age}歳)が現役を引退', old.id, p.id)


# ---------------------------------------------------------------- トレード

def worth(w, t, p, short):
    """球団 t から見た交換の価値。short は (野手, 投手) の手薄さ"""
    return grade(p) + short[p.pos == 1] * HELP_TRADE + max(-3.0, min(6.0, need(t, p))) * .6 - max(0, w.age(p) - 30) * .5


def try_trade(w, season=False):
    """1対1の交換。どちらの球団から見ても得になる組み合わせを探す。シーズン中は別のリーグとだけ"""
    rng = w.rng
    a = rng.choice(list(w.teams.values()))
    others = [t for t in w.teams.values() if t is not a and (not season or t.league != a.league)]

    def movable(t):
        core = set(sorted(t.players, key=grade, reverse=True)[:9])
        return [p for p in t.players if p not in core and p.origin != '外国人' and not p.inj_until and not p.fa
                and p.entry_year < w.year - 1 and p.moved != w.year and roster.value(p) > 40]
    best = None
    mine = movable(a)
    short = {t: (lack(w, t, False), lack(w, t, True)) for t in w.teams.values()}
    for b in rng.sample(others, 4):
        theirs = movable(b)
        wa, wb = ({p: worth(w, t, p, short[t]) for p in mine + theirs} for t in (a, b))
        for p in mine:
            for q in theirs:
                ga, gb = wa[q] - wa[p], wb[p] - wb[q]
                if min(ga, gb) > .8 and abs(p.salary - q.salary) < 12000 and (best is None or min(ga, gb) > best[0]):
                    best = min(ga, gb), p, q, b
    if best is None:
        return
    _, p, q, b = best
    for x, t, y in ((p, b, q), (q, a, p)):
        transfer(w, x, t, 'トレード', f'{y.name}と交換')
        x.moved = w.year
    w.event('トレード', f'{p.name}({a.name}・{data.POS_LONG[p.pos]})と{q.name}({b.name}・{data.POS_LONG[q.pos]})の交換トレードが成立', a.id, p.id)
    w.event('トレード', f'{q.name}が{b.name}から{a.name}へ({p.name}と交換)', b.id, q.id)


def trades(w):
    for _ in range(TRADES_OFF):
        try_trade(w)


# ---------------------------------------------------------------- 年俸

def base_salary(p):
    """力から見た年俸の目安(万円)。成績のない選手や、世界を作るときに使う"""
    return pay(600 + 95 * max(0.0, roster.value(p) - 43) ** 1.6)


def contracts(w):
    """契約更改。今季の働き(得点への貢献)から来季の年俸を決める"""
    from . import awards
    worked = {}
    for lg in data.LEAGUES:
        for pid, v in awards.contributions(w, w.year, lg)[0].items():
            worked[pid] = worked.get(pid, 0) + v
    ups = []
    for p in w.players.values():
        if p.status != 'active' or p.entry_year > w.year or p.fa_year == w.year:
            continue
        old, runs = p.salary, max(0.0, worked.get(p.id, 0.0))
        target = 600 + 90 * runs ** 1.5
        if target > old:
            new = old + (target - old) * (.5 if old < 10000 else .45)
        else:       # 減額制限: 1億円を超えていれば40%、そのほかは25%まで
            new = max(old * (.6 if old > 10000 else .75), old + (target - old) * .5)
        p.salary, p.dirty = pay(new), True
        t = w.teams[p.team_id]
        if old < 10000 <= p.salary and p.origin != '外国人':
            w.event('契約', f'{p.name}({t.name})が初の1億円に到達。推定年俸{money(p.salary)}', t.id, p.id)
        ups.append((p.salary - old, p.id, p))
    d, _, p = max(ups)
    w.event('契約', f'今オフの最大の昇給は{p.name}({w.teams[p.team_id].name})の{money(d)}増。推定年俸{money(p.salary)}', p.team_id, p.id)


def new_rich(w):
    for t in w.teams.values():
        t.rich = round(t.rich * RICH_KEEP + w.rng.gauss(0, RICH_SD) + (.15 if w.champion == t.id else 0), 3)


def estimate_past(w, p):
    """世界の最初からいる選手の、それまでの一軍登録日数と年俸を見積もる"""
    if p.origin == '外国人':
        years = max(0, w.year - p.entry_year)
        p.salary = pay(max(5000, base_salary(p) * 1.3))
    else:
        used = max(0.0, min(1.0, (roster.value(p) - 40) / 9))
        years = max(0, w.age(p) - max(21, p.entry_year - int(p.birth[:4]))) * used
        p.salary = pay(base_salary(p) * min(1, .35 + years * .13))
    p.service = math.floor(years * YEAR_DAYS)


def close_service(p):
    """年度の終わりに、今季の登録日数を通算に足す"""
    p.service += min(p.days, YEAR_DAYS)
    p.days = 0
