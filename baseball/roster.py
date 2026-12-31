"""首脳陣の判断のうち、試合の外のもの: 一軍登録、先発ローテーション、打順と守備位置"""
import datetime

from . import managers, market

FIRST_SP, FIRST_RP, FIRST_FIELDERS = 6, 8, 17   # 一軍登録31人の内訳(ベンチ入りは、休みの先発5人を除く26人)
FIRST_FOREIGN = 4       # 一軍に登録する外国人の上限
DEMOTE_DAYS = 10        # 抹消から再登録できるまでの日数
KEEP_BONUS = 3.0        # いま一軍にいる選手をどれだけ優先するか。小さいと入れ替えが増える
FORM_SEEN = 0.6         # 首脳陣が調子をどれだけ見抜くか
REST_START = 6          # 先発の間隔(中5日 = 6)
BAT_W = {'con': .32, 'pow': .38, 'eye': .18, 'spd': .12}
SP_W = {'stu': .34, 'ctl': .32, 'brk': .20, 'sta': .14}
RP_W = {'stu': .42, 'ctl': .33, 'brk': .25}
# 守備力1点が、打力の何点分に当たるか
FIELD_W = {2: .32, 3: .08, 4: .28, 5: .20, 6: .36, 7: .12, 8: .30, 9: .16, 10: 0}
MIN_APT = .6            # これ未満の適性では守らせない


def bat_value(p):
    return sum(getattr(p, k) * v for k, v in BAT_W.items())


def fielding(p, pos):
    """その位置での守備力。捕手と三塁・遊撃・右翼は肩も問われる"""
    a = {2: .5, 5: .25, 6: .25, 9: .25}.get(pos, .1)
    return (p.fld * (1 - a) + p.arm * a) * p.apt_at(pos)


def pos_value(p, pos):
    return bat_value(p) + (fielding(p, pos) - 45) * FIELD_W[pos]


def value(p):
    if p.pos == 1:
        w = SP_W if p.role == 'SP' else RP_W
        return sum(getattr(p, k) * v for k, v in w.items())
    return pos_value(p, p.pos)


def seen(p):
    """首脳陣から見た今の力"""
    return value(p) + p.form * FORM_SEEN + p.scout


def set_first(w, t, opening=False):
    """一軍の31人を選び直す。入れ替えた選手の (上げた, 下げた) を返す"""
    limit = (w.date - datetime.timedelta(DEMOTE_DAYS)).isoformat()
    score = {p: seen(p) + managers.lean(w, t, p) + (KEEP_BONUS if p.first else 0) for p in t.players
             if not p.inj_until and (opening or p.first or not p.demoted or p.demoted <= limit)}
    order = sorted(score, key=score.get, reverse=True)
    foreign = [p for p in order if market.is_foreign(p)]
    order = [p for p in order if p not in foreign[FIRST_FOREIGN:]]
    chosen = [p for p in order if p.role == 'SP'][:FIRST_SP] + [p for p in order if p.role == 'RP'][:FIRST_RP]
    fielders = [p for p in order if p.pos != 1]
    pick = [p for p in fielders if p.pos == 2][:3]
    for pos, n in ((6, 2), (8, 2), (4, 2), (5, 2)):     # 守れる人が足りなくならないように先に確保する
        have = sum(p.apt_at(pos) >= MIN_APT for p in pick)
        pick += [p for p in fielders if p not in pick and p.apt_at(pos) >= MIN_APT][:max(0, n - have)]
    pick += [p for p in fielders if p not in pick and p.pos != 2][:FIRST_FIELDERS - len(pick)]
    chosen = set(chosen + pick)
    up, down = [], []
    for p in t.players:
        now = p in chosen
        if now != bool(p.first):
            (up if now else down).append(p)
            if now:
                # 登録日数は公式戦の間だけ数える
                p.first, p.since = 1, '' if w.phase == 'post' else max(w.date.isoformat(), w.opening)
            else:
                p.leave_first(w.date)
            p.demoted = '' if now or opening else w.date.isoformat()
            p.dirty = True
    return up, down


def starter(w, t):
    """今日の先発。間隔のあいた投手のうち、最後の登板が古い順"""
    cands = [p for p in t.players if p.first and p.role == 'SP' and not p.inj_until]
    limit = (w.date - datetime.timedelta(REST_START)).isoformat()
    ready = [p for p in cands if p.last_start <= limit]
    if ready and w.phase == 'post':     # 短期決戦では、使える中で一番良い投手
        return max(ready, key=seen)
    if ready:
        return min(ready, key=lambda p: (p.last_start, -seen(p)))
    # 全員が間隔不足なら、中継ぎの中で一番長く投げられて疲れていない投手に任せる
    relief = [p for p in t.players if p.first and p.role == 'RP' and not p.inj_until and p.tired < 15]
    return max(relief, key=lambda p: p.sta) if relief else min(cands, key=lambda p: p.last_start)


def bullpen(t):
    return sorted((p for p in t.players if p.first and p.role == 'RP' and not p.inj_until), key=seen, reverse=True)


def lineup(w, t, throws):
    """今日の打順 [(選手, 守備位置)] と控え。相手先発の左右と、休養・日々の判断のゆれを加味する"""
    rng = w.rng
    cands = [p for p in t.players if p.first and p.pos != 1 and not p.inj_until]
    adj = {}
    change = t.manager.style['change']     # 打線を組み替えたがる度合い
    for p in cands:
        a = p.form * FORM_SEEN + p.scout + managers.lean(w, t, p) + rng.gauss(0, 2.0 + .6 * change)
        a += (1.2 + .5 * change) * (1 if p.bats == 'S' or p.bats != throws else -1)
        if rng.random() < (.18 if p.pos == 2 else .09):     # 休養日
            a -= 12
        adj[p] = a
    val = {}
    for p in cands:
        for pos in range(2, 11):
            val[p, pos] = pos_value(p, pos) + adj[p] if p.apt_at(pos) >= MIN_APT else -200.0
    at = {}
    for pos in (2, 6, 8, 4, 5, 9, 7, 3, 10):
        at[pos] = max((p for p in cands if p not in at.values()), key=lambda p: val[p, pos])
    better = True
    while better:   # 入れ替えて良くなるうちは直す
        better = False
        rest = [p for p in cands if p not in at.values()]
        for pos in range(2, 11):
            for q in rest:
                if val[q, pos] > val[at[pos], pos] + 1e-9:
                    rest[rest.index(q)], at[pos] = at[pos], q
                    better = True
                    break
            for o in range(pos + 1, 11):
                a, b = at[pos], at[o]
                if val[b, pos] + val[a, o] > val[a, pos] + val[b, o] + 1e-9:
                    at[pos], at[o] = b, a
                    better = True
    return order(at), [p for p in cands if p not in at.values()]


def order(at):
    """打順。上位の強打者を3〜5番、出塁して走れる選手を1・2番に置く"""
    rest = {p: pos for pos, p in at.items()}
    slots = [None] * 9

    def put(i, key):
        p = max(rest, key=key)
        slots[i] = (p, rest.pop(p))

    def slug(p):
        return p.pow * .7 + p.con * .3

    best = sorted(rest, key=bat_value, reverse=True)[:4]
    put(3, lambda p: slug(p) if p in best else -1)
    put(2, bat_value)
    put(4, slug)
    put(0, lambda p: p.con * .4 + p.eye * .3 + p.spd * .5)
    put(1, lambda p: p.con * .5 + p.eye * .35 + p.spd * .15)
    for i in range(5, 9):
        put(i, bat_value)
    return slots
