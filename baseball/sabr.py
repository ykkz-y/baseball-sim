"""進んだ指標: OPS+、ERA+、FIP、WAR。年・リーグ・球場の差をならして比べるための数字

試合の計算や表彰には使わない。保存もせず、シーズンの成績から見るたびに計算する。
"""
import math

from . import data

# 出来事1つで変わる得点の見込み。このシミュレーターの打席の記録から求めた値
RUNS = {'d': .34, 't': .60, 'hr': 1.03, 'bb': .30, 'hbp': .30, 'sb': .19, 'cs': -.36}   # 長打は単打に足す分
SINGLE, OUT, ERROR = .42, -.21, -.55
# 守る位置の負担(1シーズンあたりの得点)。この世界での位置ごとの打力の差と、実際の野球での目安との中間
POS_RUNS = {'捕': 6, '一': -6, '二': 4, '三': 0, '遊': 10, '左': -6, '中': 3, '右': -4, '指': -10, '打': -10}
PARK_HR, PARK_HIT = .27, .85        # 球場の出やすさ(対数オッズ)が、入る点の割合に効く大きさ
# 控え選手だけの球団の勝率を .294 とみなし、平均の球団との差を WAR の合計とする。野手と投手で分ける
REPLACE, BAT_SHARE = .5 - .294, .57
RELIEF = .25                        # 救援の1回に割り当てる控えとの差。先発を1とする
STARTER_INN = 6                     # 先発と救援の両方をした投手の投球回を分けるときの、先発1回分の重み
PA_PER_GAME = 37.5                  # 1球団が1試合に立つ打席

LW = ' + '.join(f'{v} * s.{k}' for k, v in RUNS.items()) + f' + {SINGLE} * s.h + {OUT} * (s.ab - s.h)'


def parks(w):
    """球団 → 本拠地と敵地を合わせた、点の入りやすさ(平均が1)"""
    raw = {t.id: math.exp(PARK_HR * t.pf_hr + PARK_HIT * t.pf_hit) for t in w.teams.values()}
    out = {}
    for t in w.teams.values():
        same = [raw[o.id] for o in w.teams.values() if o.league == t.league]
        mean = sum(same) / len(same)
        away = (sum(same) - raw[t.id]) / (len(same) - 1)
        out[t.id] = (raw[t.id] + away) / 2 / mean
    return out


def load(w, y0, y1):
    """y0〜y1年の、リーグごとの平均と、選手ごとの守備位置の負担を求める"""
    q, out = w.con.execute, {}
    span = '''FROM {} s JOIN team t ON t.id=s.team_id WHERE s.lv=1 AND s.year BETWEEN ? AND ? GROUP BY s.year, t.league'''
    bat = {(r['year'], r['league']): r for r in q(f'''SELECT s.year, t.league, SUM(s.pa) pa, SUM(s.ab) ab, SUM(s.h) h, SUM(s.bb + s.hbp) bb,
        SUM(s.sf) sf, SUM(s.h + s.d + 2 * s.t + 3 * s.hr) tb, SUM({LW}) lw ''' + span.format('season_bat'), (y0, y1))}
    rows = q(f'''SELECT s.year, t.league, SUM(s.outs) outs, SUM(s.er) er, SUM(s.r) r,
        SUM(13 * s.hr + 3 * (s.bb + s.hbp) - 2 * s.so) f, SUM(s.gs) gs,
        SUM(s.outs * ({RELIEF} + {1 - RELIEF} * s.gs * {STARTER_INN} / (s.gs * {STARTER_INN} + s.g - s.gs))) share ''' + span.format('season_pit'),
             (y0, y1))
    pit = {(r['year'], r['league']): r for r in rows if r['outs']}
    pos, total, errors = {}, {}, {}
    # 試合の表から先に絞ると、1年分だけのときも速い
    rows = q('''SELECT g.year, t.league, l.player_id, l.team_id, substr(l.pos, -1), SUM(l.pa), SUM(l.e) FROM game g
        CROSS JOIN bat_line l ON l.game_id=g.id JOIN team t ON t.id=l.team_id
        WHERE g.year BETWEEN ? AND ? AND g.kind='R' GROUP BY 1, 3, 4, 5''', (y0, y1)).fetchall()
    for y, lg, _, _, at, pa, e in rows:
        x = errors.setdefault((y, lg, at), [0, 0])
        x[0] += e
        x[1] += pa
    for y, lg, p, t, at, pa, _ in rows:
        e, n = errors[y, lg, at]
        # 失策は、同じ位置の平均より多いか少ないかで見る。ここでは平均の分を足し、選手ごとの分は add で引く
        runs = (POS_RUNS[at] / 600 - ERROR * e / n) * pa if n else 0
        mine = pos.setdefault(y, {})
        mine[p, t] = mine.get((p, t), 0) + runs
        total[y, lg] = total.get((y, lg), 0) + POS_RUNS[at] / 600 * pa
    for y in range(y0, y1 + 1):
        out[y] = dict(pos=pos.get(y, {}))
        for lg in data.LEAGUES:
            b, p = bat.get((y, lg)), pit.get((y, lg))
            if not b or not p or not b['ab'] or not p['er'] or not b['h']:
                continue
            games = p['gs']             # 先発は1試合に1人なので、球団の試合数の合計になる
            wins = REPLACE * games
            fip = p['er'] * 27 / p['outs'] - p['f'] * 3 / p['outs']
            out[y][lg] = dict(
                obp=(b['h'] + b['bb']) / (b['ab'] + b['bb'] + b['sf']), slg=b['tb'] / b['ab'],
                bat=(b['lw'] + total.get((y, lg), 0)) / b['pa'], bat_rep=wins * BAT_SHARE / b['pa'],
                era=p['er'] * 27 / p['outs'], fip=fip, ra=p['r'] / p['er'], pit_rep=wins * (1 - BAT_SHARE) / p['share'],
                rpw=1.5 * p['r'] * 27 / p['outs'] + 3)      # 1勝に当たる得点
    return out


def context(w, years):
    """年 → リーグの平均など。終わった年の分は覚えておく"""
    years = {y for y in years if y}
    need = [y for y in years if y not in w.sabr]
    if need:
        got = load(w, min(need), max(need))
        w.sabr.update((y, v) for y, v in got.items() if y < w.year)
    else:
        got = {}
    return {y: got.get(y) or w.sabr[y] for y in years}


def add(w, kind, rows):
    """一軍の年ごとの成績(選手と球団ごと)に指標を書き足す"""
    ctx, park = context(w, {r['year'] for r in rows}), parks(w)
    for r in rows:
        c, pf = ctx[r['year']].get(w.teams[r['team_id']].league), park[r['team_id']]
        r['war'] = None
        if kind == 'pit':
            r['fip'] = r['erap'] = r['xer'] = None
            if not c or not r['g']:
                continue
            allowed = (13 * r['hr'] + 3 * (r['bb'] + r['hbp']) - 2 * r['so']) / 9 + c['fip'] * r['outs'] / 27   # FIP の示す自責点
            r['fip'] = allowed * 27 / r['outs'] if r['outs'] else None
            r['xer'] = c['era'] * pf * r['outs'] / 27      # 平均の投手が同じ回を投げたときの自責点
            r['erap'] = 100 * r['xer'] / r['er'] if r['er'] else None
            start = r['gs'] * STARTER_INN / (r['gs'] * STARTER_INN + r['g'] - r['gs'])
            runs = (r['xer'] - allowed) * c['ra']
            r['war'] = runs / c['rpw'] + c['pit_rep'] * r['outs'] * (RELIEF + (1 - RELIEF) * start)
        else:
            r['opsp'] = None
            if not c or not r['g']:
                continue
            if r['ab']:
                r['opsp'] = 100 * (r['obp'] / c['obp'] + r['slg'] / c['slg'] - 1) / pf
            runs = sum(r[k] * v for k, v in RUNS.items()) + SINGLE * r['h'] + OUT * (r['ab'] - r['h']) + ERROR * r['e']
            runs += ctx[r['year']]['pos'].get((r['player_id'], r['team_id']), 0) - c['bat'] * r['pa']
            runs -= (pf - 1) * c['era'] * c['ra'] * r['pa'] / PA_PER_GAME       # 球場のおかげで増えた分
            r['war'] = runs / c['rpw'] + c['bat_rep'] * r['pa']
    return rows


def total(kind, rows):
    """何年か(何球団か)の指標を1つにまとめる"""
    war = [r['war'] for r in rows if r['war'] is not None]
    out = dict(war=sum(war) if war else None)
    if kind == 'pit':
        rs = [r for r in rows if r['fip'] is not None]
        outs, er, xer = sum(r['outs'] for r in rs), sum(r['er'] for r in rs), sum(r['xer'] for r in rs)
        return out | dict(fip=sum(r['fip'] * r['outs'] for r in rs) / outs if outs else None, erap=100 * xer / er if er else None)
    rs = [r for r in rows if r['opsp'] is not None]
    pa = sum(r['pa'] for r in rs)
    return out | dict(opsp=sum(r['opsp'] * r['pa'] for r in rs) / pa if pa else None)
