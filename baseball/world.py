"""新しい世界を作る: 12球団と、それぞれの選手"""
import datetime

from . import data, db, names, roster, schedule
from .model import BAT_ABIL, PIT_ABIL, Player, Team, World

# 1球団の人数。守備位置は本職
PITCHERS = {'SP': 16, 'RP': 17}
FIELDERS = {2: 6, 3: 3, 4: 5, 5: 4, 6: 5, 7: 3, 8: 4, 9: 3}
FOREIGN_P, FOREIGN_B = 2, 2     # 上に加える外国人(一軍登録の上限5人・出場選手4人の範囲に収まる数)

AGES = [(18, 22, 25), (23, 26, 28), (27, 30, 23), (31, 34, 16), (35, 39, 8)]
# 年齢ごとの総合力の平均。30歳以降も下がらないのは、力の落ちた選手が球界に残っていないため
LEVEL_BY_AGE = [(18, 28), (20, 33), (22, 37), (24, 41), (27, 44), (30, 45), (39, 45)]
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


def make_player(w, pid, team, pos, role, used, quality, foreign=False):
    rng = w.rng
    if foreign:
        age = rng.randint(26, 34)
        level = rng.gauss(48, 6)
    else:
        lo, hi, _ = rng.choices(AGES, [a[2] for a in AGES])[0]
        age = rng.randint(lo, hi)
        level = rng.gauss(level_mean(age), LEVEL_SD) + quality
        if rng.random() < STAR_RATE:
            level += rng.uniform(5, 11)
    p = Player(id=pid, team_id=team.id, pos=pos, role=role)
    birth_year = w.year - age      # age は今年度に迎える年齢
    p.birth = (datetime.date(birth_year, 4, 2) + datetime.timedelta(rng.randrange(260))).isoformat()
    entry_age = min(age, rng.choices([18, 22, 24], [40, 38, 22])[0])
    if foreign:
        p.name, p.origin, p.home = names.foreigner(rng, used), '外国人', rng.choice(data.COUNTRIES)
        p.entry_year = w.year - rng.choice([0, 0, 1, 1, 2, 3])
    else:
        p.name, p.home = names.person(rng, used), rng.choice(data.PREFS)
        p.origin = '高校' if entry_age < 22 else '大学' if entry_age < 24 else '社会人'
        p.entry_year = birth_year + entry_age
        if entry_age == 18:
            p.entry_year += 1 if p.entry_year < w.year else 0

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
            setattr(p, k, tool(bias + (8 if foreign and k == 'pow' else -5 if foreign and k in ('spd', 'fld') else 0)))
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


def give_numbers(rng, players):
    """背番号。力のある選手ほど小さい番号になりやすい"""
    free = {True: [*range(11, 70)], False: [*range(0, 10), *range(22, 70)]}   # 投手, 野手
    taken = set()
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


def new_world(path, seed):
    w = World(db.create(path), path)
    w.rng.seed(seed)
    db.set_meta(w.con, seed=seed)
    used, pid = set(), 0
    for i, (name, short, league, color, park, roof, pf_hr, pf_hit) in enumerate(data.TEAMS, 1):
        t = w.teams[i] = Team(id=i, name=name, short=short, league=league, color=color, park=park, roof=int(roof),
                              pf_hr=pf_hr, pf_hit=pf_hit)
        quality = w.rng.gauss(0, TEAM_SD)
        jobs = [(1, role, False) for role, n in PITCHERS.items() for _ in range(n)]
        jobs += [(pos, '', False) for pos, n in FIELDERS.items() for _ in range(n)]
        jobs += [(1, w.rng.choice(['SP', 'RP']), True) for _ in range(FOREIGN_P)]
        jobs += [(w.rng.choice([3, 3, 5, 7, 7, 9]), '', True) for _ in range(FOREIGN_B)]
        for pos, role, foreign in jobs:
            pid += 1
            p = w.players[pid] = make_player(w, pid, t, pos, role, used, quality, foreign)
            t.players.append(p)
    even_out(w)
    for t in w.teams.values():
        give_numbers(w.rng, t.players)
        roster.set_first(w, t, opening=True)
    w.date = schedule.make(w) - datetime.timedelta(1)
    w.event('球界', f'{w.year}年シーズンの日程が決まる')
    w.flush()
    return w
