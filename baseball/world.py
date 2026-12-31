"""新しい世界を作る: 12球団と、それぞれの選手"""
import datetime

from . import data, db, managers, market, names, roster, schedule
from .model import BAT_ABIL, PIT_ABIL, Player, Team, World

# 1球団の人数。守備位置は本職
PITCHERS = {'SP': 16, 'RP': 17}
FIELDERS = {2: 6, 3: 3, 4: 5, 5: 4, 6: 5, 7: 3, 8: 4, 9: 3}
FOREIGN_P, FOREIGN_B = 2, 2     # 上に加える外国人(一軍登録の上限5人・出場選手4人の範囲に収まる数)

AGES = [(19, 22, 25), (23, 26, 28), (27, 30, 23), (31, 34, 16), (35, 39, 8)]
# 年齢ごとの総合力の平均。30歳以降も下がらないのは、力の落ちた選手が球界に残っていないため
LEVEL_BY_AGE = [(19, 28), (20, 32), (22, 37), (24, 41), (27, 44), (30, 45), (39, 45)]
LEVEL_SD = 6.0
TOOL_SD = 7.5
TEAM_SD = 0.8       # 球団ごとの選手層の差
STAR_RATE = .05     # 飛び抜けた選手の割合
EVEN = .35          # 偶然できた一軍の戦力差を、この割合だけ縮める

# 本職ごとの能力のかたより: ミート, 長打, 選球眼, 走力, 守備, 肩
POS_BIAS = {
    2: (-3, -2, 0, -9, 4, 6), 3: (2, 9, 2, -8, -2, -5), 4: (1, -6, 0, 5, 5, -1), 5: (1, 5, 0, -3, 1, 4),
    6: (-2, -6, -1, 6, 8, 5), 7: (3, 6, 1, 1, -3, -2), 8: (1, -3, 1, 9, 6, 2), 9: (2, 5, 1, 2, 1, 5),
}


def clamp(v, lo=1.0, hi=99.0):
    return round(max(lo, min(hi, v)), 1)


def level_mean(age):
    for (a0, v0), (a1, v1) in zip(LEVEL_BY_AGE, LEVEL_BY_AGE[1:]):
        if age <= a1:
            return v0 + (v1 - v0) * (age - a0) / (a1 - a0)
    return LEVEL_BY_AGE[-1][1]


def make_player(w, team_id, pos, role, name, origin, age, level, gap, entry_year, home=None):
    """選手を1人作る。level は総合力、gap は伸びしろ、age は今年度に迎える年齢"""
    rng, foreign = w.rng, origin == '外国人'
    p = Player(id=None, team_id=team_id, pos=pos, role=role, name=name, origin=origin, entry_year=entry_year, number=None)
    p.birth = (datetime.date(w.year - age, 4, 2) + datetime.timedelta(rng.randrange(260))).isoformat()
    p.home = home or rng.choice(data.PREFS)
    p.gap, p.peak = round(gap, 1), round(rng.gauss(27.2, 1.3))

    def tool(bias=0.0):
        return clamp(level + bias + rng.gauss(0, TOOL_SD))

    if pos == 1:
        p.throws = 'L' if rng.random() < .30 else 'R'
        p.bats = 'L' if p.throws == 'L' or rng.random() < .25 else 'R'
        short = role == 'RP'
        p.stu, p.brk = tool(3 if short else 0), tool()
        p.ctl = tool(-2 if short else 1)
        p.sta = clamp(rng.gauss(30, 8) if short else level + rng.gauss(12, 9))
        p.con, p.pow, p.eye, p.spd = (clamp(rng.gauss(10, 5)) for _ in range(4))
        p.fld, p.arm = clamp(rng.gauss(45, 9)), clamp(rng.gauss(60, 8))
        p.apt = {1: 1.0}
        kinds = rng.choices([2, 3, 4, 5], [2, 4, 3, 1])[0]
        p.pitches = '、'.join(['スライダー'] * (rng.random() < .7)
                             + rng.sample(data.PITCHES[1:], kinds))
    else:
        p.throws = 'L' if pos in (3, 7, 8, 9) and rng.random() < .22 else 'R'
        r = rng.random()
        p.bats = 'L' if p.throws == 'L' or r < .36 else 'S' if r < .40 else 'R'
        for k, bias in zip(('con', 'pow', 'eye', 'spd', 'fld', 'arm'), POS_BIAS[pos]):
            early = gap * .7 if k in ('spd', 'arm') else 0      # 走力と肩は、伸びしろの大半が最初から出ている
            setattr(p, k, tool(bias + early + (8 if foreign and k == 'pow' else -5 if foreign and k in ('spd', 'fld') else 0)))
        p.stu = p.ctl = p.brk = p.sta = 1.0
        p.apt = {pos: 1.0}
        for q, (prob, lo, hi) in data.SUB_POS[pos].items():
            if rng.random() < prob:
                p.apt[q] = round(rng.uniform(lo, hi), 2)
    p.height = round(rng.gauss(186 if foreign else 180 if pos in (1, 3, 7, 9) else 176, 5))
    p.weight = round(p.height - 97 + rng.gauss(2, 6))
    p.scout = round(rng.gauss(0, 2.0), 1)
    p.form = round(rng.gauss(0, 3.0), 2)
    return p


def make_foreigner(w, team, pit, used, entry_year, better=0, pos=None):
    """外国人選手。better は力に足す点、pos は決まっていればその守備位置"""
    rng = w.rng
    pos, role = (1, rng.choice(['SP', 'RP'])) if pit else (pos or rng.choice([3, 3, 5, 7, 7, 9]), '')
    p = make_player(w, team.id, pos, role, names.foreigner(rng, used), '外国人', rng.randint(26, 33), rng.gauss(48, 6) + better, 0, entry_year,
                    rng.choice(data.COUNTRIES))
    p.id = w.new_id()
    p.salary = market.pay(max(4000, market.base_salary(p) * 1.3))
    return p


def make_native(w, team, pos, role, used, quality):
    """世界の最初からいる日本人選手。年齢に見合った力と伸びしろを持つ"""
    rng = w.rng
    lo, hi, _ = rng.choices(AGES, [a[2] for a in AGES])[0]
    age = rng.randint(lo, hi)
    level = rng.gauss(level_mean(age), LEVEL_SD) + quality
    if rng.random() < STAR_RATE:
        level += rng.uniform(5, 11)
    origin, drafted = rng.choices([('高校', 18), ('大学', 22), ('社会人', 24)], [40, 38, 22])[0]
    if age <= drafted:
        origin, drafted = ('高校', 18) if age < 23 else ('大学', 22)
    gap = max(0.0, rng.gauss((27 - age) * 1.8, 4)) if age < 27 else 0.0
    p = make_player(w, team.id, pos, role, names.person(rng, used), origin, age, level, gap, w.year - age + drafted + 1)
    p.id = w.new_id()
    return p


def give_numbers(rng, players, mates=(), retired=()):
    """背番号。力のある選手ほど小さい番号になりやすい。mates はすでに番号のある同僚、retired は永久欠番"""
    free = {True: [*range(11, 70)], False: [*range(0, 10), *range(22, 70)]}   # 投手, 野手
    taken = {p.number for p in mates} | set(retired)
    for p in sorted(players, key=lambda p: -roster.value(p) + rng.gauss(0, 6)):
        cands = [n for n in free[p.pos == 1] if n not in taken] or [n for n in range(100) if n not in taken]
        p.number = cands[min(len(cands) - 1, int(rng.expovariate(1 / 5)))]
        taken.add(p.number)


def even_out(w):
    """一軍級28人の平均を比べ、球団どうしの差を縮める"""
    top = {t: sum(sorted(map(roster.value, t.players))[-28:]) / 28 for t in w.teams.values()}
    mean = sum(top.values()) / len(top)
    for t, v in top.items():
        for p in t.players:
            for k in PIT_ABIL if p.pos == 1 else BAT_ABIL:
                setattr(p, k, clamp(getattr(p, k) + (mean - v) * EVEN))


def new_world(path, seed, start_year=2027):
    w = World(db.create(path), path)
    w.rng.seed(seed)
    w.year = w.start_year = start_year
    db.set_meta(w.con, seed=seed)
    used = set()
    for i, (name, short, league, color, park, roof, pf_hr, pf_hit) in enumerate(data.TEAMS, 1):
        t = w.teams[i] = Team(id=i, name=name, short=short, league=league, color=color, park=park, roof=int(roof),
                              pf_hr=pf_hr, pf_hit=pf_hit)
        quality = w.rng.gauss(0, TEAM_SD)
        t.players = [make_native(w, t, 1, role, used, quality) for role, n in PITCHERS.items() for _ in range(n)]
        t.players += [make_native(w, t, pos, '', used, quality) for pos, n in FIELDERS.items() for _ in range(n)]
        t.players += [make_foreigner(w, t, pit, used, w.year - w.rng.choice([0, 0, 1, 1, 2]))
                      for pit, n in ((True, FOREIGN_P), (False, FOREIGN_B)) for _ in range(n)]
        w.players.update({p.id: p for p in t.players})
    even_out(w)
    w.date = schedule.make(w) - datetime.timedelta(1)
    managers.begin(w)
    for t in w.teams.values():
        t.rich = round(w.rng.gauss(0, .7), 3)
        give_numbers(w.rng, t.players)
        for p in t.players:
            market.estimate_past(w, p)
        roster.set_first(w, t, opening=True)
    w.event('球界', f'{w.year}年シーズンの日程が決まる')
    w.flush()
    return w
