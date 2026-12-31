"""1試合の計算。1打席ずつ結果を決め、走者・得点・継投・代打を進める

打席の結果は記号で残す(画面での読み方は api.pa_text):
  K 三振 / BB 四球 / HBP 死球 / 1B・2B・3B・HR + 打球の方向 / IH 内野安打
  GO ゴロ / FO 飛球 / LO 直球 / DP 併殺 / FC 走者が封殺 / SF 犠飛 / SH 犠打 / SX 犠打失敗 / E 失策
  SB 盗塁 / CS 盗塁死(打者の欄は走者)
"""
import math

from . import roster
from .model import B, P

# 平均的な打者と投手(能力50どうし)の打席の、結果ごとの対数オッズ
K0, BB0, HBP0, HR0 = -1.42, -2.62, -4.65, -4.37
BIP0 = -0.905            # 本塁打以外の打球が安打になる
# 能力10点あたり、対数オッズに足す値
BAT_K, BAT_BB, BAT_HR, BAT_BIP = (-.22, -.05), (.25, .08), (.10, .46), (.075, .03, .03)
PIT_K, PIT_BB, PIT_HR, PIT_BIP = (.20, .11), .28, (.11, .09, .05), (.03, .025, .035)
DEF_BIP = .095          # 守備力10点あたり、安打を減らす強さ
PLATOON = .05           # 左右の相性(投打が同じ側だと打者が不利)
HOME = .020             # 本拠地の有利
TIRED_PER_PITCH = .013  # 限界を超えた1球ごとに、投手の能力が下がる量(10点を1とする)
RELIEF_BONUS = .22      # 短い回を全力で投げる救援投手の上乗せ(同上)
ERROR = .026            # アウトになる打球が失策になる割合
DP_RATE = .40           # 一塁走者がいて2死でないゴロが併殺になる割合
STEAL = .055            # 盗塁を試みる割合(平均的な走力の一塁走者、1打席あたり)
MAX_INN = 12
INJ_BAT, INJ_SP, INJ_RP = .0028, .010, .0035    # 1試合あたりの故障率

DIR_G = {'R': [(1, 8), (3, 13), (4, 24), (5, 24), (6, 31)], 'L': [(1, 8), (3, 24), (4, 32), (5, 13), (6, 23)]}
DIR_F = {'R': [(7, 28), (8, 31), (9, 23), (3, 4), (4, 5), (5, 4), (6, 5)],
         'L': [(7, 23), (8, 31), (9, 28), (3, 4), (4, 5), (5, 4), (6, 5)]}
DIR_H = {'R': [(7, 38), (8, 34), (9, 28)], 'L': [(7, 28), (8, 34), (9, 38)]}
PULL = {'R': [(7, 60), (8, 25), (9, 15)], 'L': [(7, 15), (8, 25), (9, 60)]}


def cum(table):
    out, s = [], 0
    for pos, n in table:
        s += n
        out.append((s, pos))
    return out


DIR_G, DIR_F, DIR_H, PULL = ({k: cum(v) for k, v in d.items()} for d in (DIR_G, DIR_F, DIR_H, PULL))


def prob(x):
    return 1 / (1 + math.exp(-x))


class PitLine:
    """1人の投手の、この試合の記録"""

    def __init__(self, player, order, lead, runners, limit, throws_bonus):
        self.p, self.order = player, order
        self.s = [0] * len(P)
        self.dec = ''
        self.lead_in, self.runners_in = lead, runners
        self.lead_out = None
        self.blown = False          # 投げている間に同点か逆転を許した
        self.limit = limit
        self.innings = 0            # 投げ始めた回の数
        z = [(getattr(player, k) + player.form - 50) / 10 + throws_bonus for k in ('stu', 'ctl', 'brk')]
        self.z = z

    def offsets(self):
        """(三振, 四球, 本塁打, 安打) の対数オッズに足す値"""
        over = max(0, self.s[P['np']] - self.limit) * TIRED_PER_PITCH
        st, ct, br = (v - over for v in self.z)
        return (PIT_K[0] * st + PIT_K[1] * br, -PIT_BB * ct, -(PIT_HR[0] * st + PIT_HR[1] * ct + PIT_HR[2] * br),
                -(PIT_BIP[0] * st + PIT_BIP[1] * ct + PIT_BIP[2] * br))


class Slot:
    """打順の1枠"""
    __slots__ = ('p', 'pos', 'pending')

    def __init__(self, p, pos):
        self.p, self.pos = p, pos
        self.pending = False        # 代打が出たまま、守備に就く人が決まっていない


class Side:
    def __init__(self, w, team, starter, opp_throws, home):
        self.team, self.home = team, home
        self.style = team.manager.style     # 監督の癖(managers.STYLES)
        order, self.bench = roster.lineup(w, team, opp_throws)
        self.slots = [Slot(p, pos) for p, pos in order]
        self.lines = {}             # 選手 → [打順, 途中出場の順, 守備位置の列, 成績]
        for i, s in enumerate(self.slots):
            self.lines[s.p] = [i + 1, 0, [s.pos], [0] * len(B)]
        self.idx = 0
        self.score, self.hits, self.errors = 0, 0, 0
        self.by_inning = []
        self.pits = []
        self.pen = [p for p in roster.bullpen(team) if p is not starter]
        self.rank = {p: i for i, p in enumerate(self.pen)}
        self.pen = [p for p in self.pen if p.tired < 15 and p.streak < 3]
        self.win = self.loss = None     # 勝利・敗戦投手の候補
        self.offs = {}

    def line(self, p):
        return self.lines[p][3]

    def offsets(self, p, throws):
        """打者の (三振, 四球, 本塁打, 安打) の対数オッズに足す値"""
        key = p, throws
        if key not in self.offs:
            c, w, e, s = ((getattr(p, k) + p.form - 50) / 10 for k in ('con', 'pow', 'eye', 'spd'))
            pl = -PLATOON if p.bats == throws else PLATOON
            h = HOME if self.home else -HOME
            self.offs[key] = (BAT_K[0] * c + BAT_K[1] * e - pl - h, BAT_BB[0] * e + BAT_BB[1] * w + pl + h,
                              BAT_HR[0] * c + BAT_HR[1] * w + pl + h,
                              BAT_BIP[0] * c + BAT_BIP[1] * s + BAT_BIP[2] * w + pl + h)
        return self.offs[key]

    def set_defense(self):
        """守備力。内野・外野・捕手の平均からの差(10点を1とする)"""
        at = {s.pos: s.p for s in self.slots}
        z = {pos: (roster.fielding(at[pos], pos) - 50) / 10 if pos in at else -2.0 for pos in range(2, 10)}
        self.fielder = at
        self.fz = z
        self.dz = (z[4] * 1.3 + z[6] * 1.5 + z[5] + z[3] * .5 + z[8] * 1.5 + z[7] * .9 + z[9] * .9 + z[2] * .6) / 8.2


class Game:
    def __init__(self, w, home, away):
        self.w, self.rng = w, w.rng
        hr, k, hit = w.era['now']       # 時代による出やすさの差
        self.k0, self.hr0, self.bip0 = K0 + k, HR0 + home.pf_hr + hr, BIP0 + home.pf_hit + hit
        hs, as_ = roster.starter(w, home), roster.starter(w, away)
        self.home = Side(w, home, hs, as_.throws, True)
        self.away = Side(w, away, as_, hs.throws, False)
        self.put_pitcher(self.home, hs, 0, 0)
        self.put_pitcher(self.away, as_, 0, 0)
        self.log = []
        self.inn, self.half = 1, 0
        self.save = None
        self.walkoff = None         # サヨナラの打席の記号

    # ---- 投手 ----
    def put_pitcher(self, side, p, lead, runners):
        first = not side.pits
        if not first:
            side.pits[-1].lead_out = lead
        limit = (58 + p.sta * .72 + side.style['hook'] * 6 if first and p.role == 'SP' else 22 + p.sta * .5) + self.rng.gauss(0, 7)
        line = PitLine(p, len(side.pits) + 1, lead, runners, limit, 0 if first else RELIEF_BONUS)
        line.s[P['g']] = 1
        line.s[P['gs']] = int(first)
        side.pits.append(line)
        if p in side.pen:
            side.pen.remove(p)

    def next_pitcher(self, side, lead):
        """場面に合う救援投手。勝ちパターンは序列の上から3人"""
        pen = side.pen
        if not pen:
            return None
        inn, close = self.inn, 0 <= lead <= 3
        by_rank = sorted(pen, key=side.rank.get)
        if inn >= 9 and close and (lead > 0 or side.home):
            return by_rank[0]
        if inn >= 7 and close:
            want = {7: 2, 8: 1}.get(inn, 1)
            return min(by_rank, key=lambda p: (abs(side.rank[p] - want) + (3 if side.rank[p] == 0 else 0), p.tired))
        middle = [p for p in by_rank if side.rank[p] >= 3] or by_rank
        if abs(lead) >= 5:
            middle = middle[::-1]
        return min(middle, key=lambda p: p.tired + side.rank[p] * (1.5 if abs(lead) < 5 else -1.5))

    def check_pitcher(self, side, opp, start, runners=0):
        """回の頭(start)と打席の前に、交代させるかを決める"""
        cur = side.pits[-1]
        s, lead = cur.s, side.score - opp.score
        np, runs = s[P['np']], s[P['r']]
        if cur.order == 1:
            great = runs == 0 or (runs <= 1 and lead >= 3)
            if start:
                left = cur.limit - np
                need = 13 if self.inn <= 6 else 18
                if self.inn >= 9 and 0 < lead <= 3 and not runs == 0:
                    need = 40
                change = left < (need - 14 if great else need) or (runs >= 5 and self.inn >= 5)
            else:
                change = np > cur.limit + (18 if great else 8) or (runs >= 6 and self.inn >= 3) \
                    or (runs >= 4 and self.inn >= 5 and runners) or (self.inn >= 7 and runners >= 2 and np > cur.limit - 12)
        elif start:
            long = abs(lead) >= 5 or len(side.pen) <= 2 or self.inn >= 11
            change = np > (cur.limit - 14 if long else 8) or (cur.s[P['outs']] >= 3 and not long)
        else:
            change = np > cur.limit + 8 or (len(side.pen) > 2 and (runs >= 3 or runs and runners and 0 <= lead <= 2))
        if change:
            p = self.next_pitcher(side, lead)
            if p:
                self.put_pitcher(side, p, lead, runners)

    # ---- 野手の交代 ----
    def pinch_hit(self, off, deff, slot):
        """終盤にリードしていなければ、打力の低い打者に代打を送る"""
        lead = off.score - deff.score
        if self.inn < 7 or lead > 0 or lead < -6 or not off.bench or slot.pending:
            return
        throws = deff.pits[-1].p.throws

        def bat(p):
            return roster.bat_value(p) + p.form * roster.FORM_SEEN + (1.5 if p.bats != throws else -1.5)

        ph = max(off.bench, key=bat)
        if bat(ph) < bat(slot.p) + (4 if self.inn < 9 else 2.5) - off.style['pinch']:
            return
        if slot.pos != 10 and not any(q.apt_at(slot.pos) >= roster.MIN_APT for q in off.bench):
            return
        off.bench.remove(ph)
        slot.p, slot.pending = ph, slot.pos != 10
        i = off.slots.index(slot) + 1
        off.lines[ph] = [i, len(off.lines), ['打'], [0] * len(B)]

    def fix_defense(self, side):
        """代打の後の守備。そのまま守れる代打は残し、守れなければ控えと代える"""
        for s in side.slots:
            if s.pending:
                s.pending = False
                able = [q for q in side.bench if q.apt_at(s.pos) >= roster.MIN_APT]
                if s.p.apt_at(s.pos) >= roster.MIN_APT and (not able or self.rng.random() < .6):
                    side.lines[s.p][2].append(s.pos)
                elif able:
                    q = max(able, key=lambda q: roster.pos_value(q, s.pos))
                    side.bench.remove(q)
                    side.lines[q] = [side.slots.index(s) + 1, len(side.lines), [s.pos], [0] * len(B)]
                    s.p = q
        side.set_defense()

    # ---- 得点 ----
    def score(self, off, deff, runner, batter=None):
        p, resp, earned = runner
        before = off.score - deff.score
        if before > 0 and self.half and self.inn >= 9 and self.res != 'HR':
            return      # サヨナラの1点が入った時点で試合は終わる(本塁打だけは全員が還る)
        off.score += 1
        off.line(p)[B['r']] += 1
        if batter is not None:
            off.line(batter)[B['rbi']] += 1
        resp.s[P['r']] += 1
        if earned and self.outs + self.extra < 3:
            resp.s[P['er']] += 1
        if before == 0:
            off.win, deff.loss = off.pits[-1], resp
        elif before == -1:
            deff.win = off.loss = None
        if before in (0, -1):
            deff.pits[-1].blown = True

    def pick(self, table):
        x = self.rng.random() * table[-1][0]
        for s, pos in table:
            if x < s:
                return pos
        return table[-1][1]

    # ---- 進行 ----
    def play(self):
        while True:
            for self.half in (0, 1):
                off, deff = (self.away, self.home) if self.half == 0 else (self.home, self.away)
                if self.half and self.inn >= 9 and off.score > deff.score:
                    break       # 裏の攻撃なし
                self.half_inning(off, deff)
            if self.inn >= 9 and self.home.score != self.away.score or self.inn >= MAX_INN:
                break
            self.inn += 1
        self.finish()
        return self

    def half_inning(self, off, deff):
        self.outs = self.extra = 0      # extra は、失策がなければ取れていたアウトの数
        self.bases = [None, None, None]
        self.fix_defense(deff)
        self.check_pitcher(deff, off, True)
        deff.pits[-1].innings += 1
        start = off.score
        while self.outs < 3:
            on = sum(b is not None for b in self.bases)
            self.check_pitcher(deff, off, False, on)
            if self.bases[0] and not self.bases[1] and self.steal(off, deff):
                if self.outs >= 3:
                    break
            slot = off.slots[off.idx % 9]
            self.pinch_hit(off, deff, slot)
            off.idx += 1
            self.plate(off, deff, slot.p)
            if self.half and self.inn >= 9 and off.score > deff.score:
                self.walkoff = self.log[-1][4]
                break
        off.by_inning.append(off.score - start)

    def record(self, bat, pit, res, outs, bases, runs):
        self.log.append((self.inn, self.half, bat.id, pit.id, res, outs, bases, runs, self.away.score, self.home.score))

    def bits(self):
        b = self.bases
        return (b[0] is not None) + 2 * (b[1] is not None) + 4 * (b[2] is not None)

    def steal(self, off, deff):
        r = self.bases[0][0]
        z = (r.spd - 50) / 10
        if self.outs == 3 or abs(off.score - deff.score) > 5 or self.rng.random() > STEAL * math.exp(.75 * z + .4 * off.style['speed'] - .08):
            return False
        outs, bases = self.outs, self.bits()
        pit = deff.pits[-1]
        c = deff.fielder.get(2)
        ok = self.rng.random() < prob(.72 + .28 * z - .22 * ((c.arm if c else 30) - 50) / 10)
        if ok:
            off.line(r)[B['sb']] += 1
            self.bases[1], self.bases[0] = self.bases[0], None
        else:
            off.line(r)[B['cs']] += 1
            self.bases[0] = None
            self.outs += 1
            pit.s[P['outs']] += 1
        self.record(r, pit.p, 'SB' if ok else 'CS', outs, bases, 0)
        return True

    def plate(self, off, deff, bat):
        rnd = self.rng.random
        pit = deff.pits[-1]
        s, st = off.line(bat), pit.s
        self.res = ''
        outs0, bases0, score0 = self.outs, self.bits(), off.score
        side = bat.bats if bat.bats != 'S' else ('L' if pit.p.throws == 'R' else 'R')
        s[B['pa']] += 1
        st[P['bf']] += 1
        me = [bat, pit, True]
        b = self.bases

        # 犠打: 無死(まれに1死)で一塁か一・二塁、打力の低い打者、点差が小さいとき
        if bases0 in (1, 3) and outs0 < 2 and abs(off.score - deff.score) <= 3:
            v = roster.bat_value(bat)
            if rnd() < (.80 if outs0 == 0 else .10) * prob((50 - v) / 4 + (.6 if self.inn >= 7 else 0) + .6 * off.style['bunt']):
                self.bunt(off, bat, pit, me)
                self.done(bat, pit, off, outs0, bases0, score0)
                return

        bo, po = off.offsets(bat, pit.p.throws), pit.offsets()
        x = rnd()
        k = prob(self.k0 + bo[0] + po[0])
        bb = prob(BB0 + bo[1] + po[1])
        hbp = prob(HBP0 - .15 * pit.z[1])
        hr = prob(self.hr0 + bo[2] + po[2])
        if x < k:
            s[B['so']] += 1
            s[B['ab']] += 1
            st[P['so']] += 1
            st[P['np']] += 4 + int(rnd() * 2.6)
            self.out(pit)
            self.res = 'K'
        elif x < k + bb + hbp:
            ball = x < k + bb
            s[B['bb' if ball else 'hbp']] += 1
            st[P['bb' if ball else 'hbp']] += 1
            st[P['np']] += 5 + int(rnd() * 2) if ball else 3
            if b[0]:
                if b[1]:
                    if b[2]:
                        self.score(off, deff, b[2], bat)
                    b[2] = b[1]
                b[1] = b[0]
            b[0] = me
            self.res = 'BB' if ball else 'HBP'
        else:
            st[P['np']] += 1 + int(rnd() * 5.4)
            if x < k + bb + hbp + hr:
                s[B['ab']] += 1
                s[B['h']] += 1
                s[B['hr']] += 1
                st[P['h']] += 1
                st[P['hr']] += 1
                off.hits += 1
                self.res = 'HR'
                for i in (2, 1, 0):
                    if b[i]:
                        self.score(off, deff, b[i], bat)
                        b[i] = None
                self.score(off, deff, me, bat)
                self.res = f'HR{self.pick(PULL[side])}'
            elif rnd() < prob(self.bip0 + bo[3] + po[3] - DEF_BIP * deff.dz):
                self.hit(off, deff, bat, pit, me, side)
            else:
                self.ball_in_play(off, deff, bat, pit, me, side)
        self.done(bat, pit, off, outs0, bases0, score0)

    def done(self, bat, pit, off, outs0, bases0, score0):
        self.record(bat, pit.p, self.res, outs0, bases0, off.score - score0)

    def out(self, pit, n=1):
        self.outs += n
        pit.s[P['outs']] += n

    def bunt(self, off, bat, pit, me):
        b, s, x = self.bases, off.line(bat), self.rng.random()
        pit.s[P['np']] += 2
        pos = self.pick([(5, 1), (7, 3), (10, 5)])
        self.out(pit)
        if x < .80:
            s[B['sh']] += 1
            b[2], b[1], b[0] = b[1], b[0], None
            self.res = f'SH{pos}'
        else:   # 失敗。先の走者が封殺されるか、打者が打ち上げる
            s[B['ab']] += 1
            if x < .90:
                if b[1]:
                    b[1] = b[0]
                b[0] = me
            self.res = f'SX{pos}'

    def hit(self, off, deff, bat, pit, me, side):
        rnd, b, s = self.rng.random, self.bases, off.line(bat)
        s[B['ab']] += 1
        s[B['h']] += 1
        pit.s[P['h']] += 1
        off.hits += 1
        two = self.outs == 2
        pw, sp = (bat.pow - 50) / 10, (bat.spd - 50) / 10
        p3 = .018 * math.exp(.5 * sp)
        p2 = .162 * math.exp(.20 * pw + .06 * sp)
        x = rnd()
        run = [((r[0].spd - 50) * .012 if r else 0) for r in b]
        if x < p3:
            for i in (2, 1, 0):
                if b[i]:
                    self.score(off, deff, b[i], bat)
            self.bases = [None, None, me]
            s[B['t']] += 1
            self.res = f'3B{self.pick([(20, 7), (55, 8), (100, 9)])}'
        elif x < p3 + p2:
            for i in (2, 1):
                if b[i]:
                    self.score(off, deff, b[i], bat)
            third = None
            if b[0]:
                if rnd() < (.56 if two else .38) + run[0]:
                    self.score(off, deff, b[0], bat)
                else:
                    third = b[0]
            self.bases = [None, me, third]
            s[B['d']] += 1
            self.res = f'2B{self.pick(PULL[side])}'
        else:
            inf = rnd() < .10 + .02 * sp
            if b[2]:
                self.score(off, deff, b[2], bat)
            second = third = None
            if b[1]:
                if not inf and rnd() < (.74 if two else .50) + run[1]:
                    self.score(off, deff, b[1], bat)
                else:
                    third = b[1]
            if b[0]:
                if not third and not inf and rnd() < (.30 if two else .23) + run[0]:
                    third = b[0]
                else:
                    second = b[0]
            self.bases = [me, second, third]
            self.res = f'IH{self.pick(DIR_G[side])}' if inf else f'1B{self.pick(DIR_H[side])}'

    def ball_in_play(self, off, deff, bat, pit, me, side):
        """安打にならなかった打球: 失策・ゴロ・飛球・直球"""
        rnd, b, s = self.rng.random, self.bases, off.line(bat)
        s[B['ab']] += 1
        x = rnd()
        ground = x < .52
        pos = self.pick((DIR_G if ground else DIR_F)[side])
        fz = deff.fz.get(pos, 0)
        if rnd() < ERROR * (1.45 if ground else .45) * math.exp(-.35 * fz):
            f = deff.fielder.get(pos) if pos != 1 else None
            if f in deff.lines:
                deff.line(f)[B['e']] += 1
            deff.errors += 1
            self.extra += 1
            if b[2]:
                self.score(off, deff, b[2])
            self.bases = [[bat, pit, False], b[0], b[1]]
            self.res = f'E{pos}'
            return
        if ground:
            if b[0] and self.outs < 2:
                if rnd() < DP_RATE - .03 * (bat.spd - 50) / 10 + .02 * fz:
                    s[B['gdp']] += 1
                    self.out(pit, 2)
                    if self.outs < 3 and b[2]:
                        self.score(off, deff, b[2])
                    self.bases = [None, None, b[1]]
                    self.res = f'DP{pos}'
                    return
                if rnd() < .55:     # 一塁走者が二塁で封殺
                    self.out(pit)
                    if b[2]:
                        self.score(off, deff, b[2], bat)
                    self.bases = [me, None, b[1]]
                    self.res = f'FC{pos}'
                    return
            self.out(pit)
            if self.outs < 3:
                third = b[2]
                if third and (b[0] or rnd() < .55):
                    self.score(off, deff, third, bat)
                    third = None
                second = b[1]
                if second and not third and (b[0] or rnd() < .55):
                    second, third = None, second
                if b[0] and not second:
                    second = b[0]
                    self.bases = [None, second, third]
                else:
                    self.bases = [b[0], second, third]
            self.res = f'GO{pos}'
            return
        self.out(pit)
        if x < .60:
            self.res = f'LO{pos}'
        elif pos >= 7 and b[2] and self.outs < 3 and rnd() < .85:
            s[B['ab']] -= 1
            s[B['sf']] += 1
            self.score(off, deff, b[2], bat)
            b[2] = None
            if b[1] and rnd() < .3:
                b[2], b[1] = b[1], None
            self.res = f'SF{pos}'
        else:
            self.res = f'FO{pos}'

    # ---- 試合の後 ----
    def finish(self):
        h, a = self.home, self.away
        h.pits[-1].lead_out, a.pits[-1].lead_out = h.score - a.score, a.score - h.score
        for side in (h, a):
            for _, _, _, s in side.lines.values():
                s[B['g']] = 1
        win = h if h.score > a.score else a if a.score > h.score else None
        if win:
            lose = a if win is h else h
            wp = win.win
            if wp.order == 1 and wp.s[P['outs']] < 15:      # 先発は5回を投げないと勝ちが付かない
                rel = win.pits[1:]
                wp = max(rel, key=lambda x: (x.s[P['outs']] - 2 * x.s[P['r']], x.order)) if rel else wp
            wp.dec, wp.s[P['w']] = '勝', 1
            lose.loss.dec, lose.loss.s[P['l']] = '敗', 1
            last = win.pits[-1]
            o = last.s[P['outs']]
            if last.order > 1 and last is not wp and o and last.lead_in > 0 \
                    and (last.lead_in <= 3 and o >= 3 or last.lead_in <= last.runners_in + 2 or o >= 9):
                last.dec, last.s[P['sv']] = 'S', 1
                self.save = last
        for side in (h, a):
            for x in side.pits[1:]:
                if x.dec or not x.s[P['outs']]:
                    continue
                kept = 0 < x.lead_in <= max(3, x.runners_in + 2) and x.lead_out > 0 and not x.blown and x is not side.pits[-1]
                tied = x.lead_in == 0 and x.s[P['r']] == 0 and x.lead_out >= 0
                if kept or tied:
                    x.dec, x.s[P['hld']] = 'H', 1
            if len(side.pits) == 1:
                x, opp = side.pits[0], a if side is h else h
                x.s[P['cg']], x.s[P['sho']] = 1, int(opp.score == 0)
        self.winner = win
