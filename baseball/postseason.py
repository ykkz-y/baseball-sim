"""クライマックスシリーズ(CS)と日本シリーズ

シリーズは series 表に置き、1試合終わるごとに、決着していなければ次の試合を game 表に足す。
kind は C1(CSファースト)・C2(CSファイナル)・JS(日本シリーズ)。
"""
import datetime

from . import data
from .model import B, P

NAMES = {'C1': 'CSファースト', 'C2': 'CSファイナル', 'JS': '日本シリーズ'}
NEED = {'C1': 2, 'C2': 4, 'JS': 4}      # 勝ち抜けに要る勝ち数(C2 は優勝球団の1勝を含む)
GAMES = {'C1': 3, 'C2': 6}              # 最大の試合数。引き分けで終われば上位球団の勝ち抜け
JS_DAYS = [0, 1, 3, 4, 5, 7, 8]         # 日本シリーズの試合日(初日からの日数)。8試合目以降は1日ずつ後


def next_weekday(d, weekday):
    return d + datetime.timedelta((weekday - d.weekday()) % 7)


def begin(w):
    """レギュラーシーズンの後に、両リーグの CS ファーストを組む"""
    start = next_weekday(w.date + datetime.timedelta(4), 5)
    for lg in data.LEAGUES:
        ts = w.standings(lg)
        add(w, 'C1', lg, ts[1].id, ts[2].id, start)


def add(w, kind, league, high, low, start):
    cur = w.con.execute('INSERT INTO series(year, kind, league, high, low, hw, lw, ties, start) VALUES(?,?,?,?,?,?,0,0,?)',
                        (w.year, kind, league, high, low, int(kind == 'C2'), start.isoformat()))
    schedule_next(w, cur.lastrowid)


def schedule_next(w, sid):
    s = w.con.execute('SELECT * FROM series WHERE id=?', (sid,)).fetchone()
    n = s['hw'] + s['lw'] + s['ties'] - int(s['kind'] == 'C2')      # 済んだ試合数
    home, away, day = s['high'], s['low'], n
    if s['kind'] == 'JS':
        day = JS_DAYS[n] if n < 7 else 9 + n - 7
        if n in (2, 3, 4):
            home, away = away, home
    d = datetime.date.fromisoformat(s['start']) + datetime.timedelta(day)
    w.con.execute("INSERT INTO game(year, date, home, away, inter, status, kind, series_id) VALUES(?,?,?,?,0,'予定',?,?)",
                  (w.year, d.isoformat(), home, away, s['kind'], sid))


def after_game(w, g, winner_id):
    """試合の結果をシリーズに反映する。決着したら次の段階へ"""
    col = 'ties' if winner_id is None else 'hw' if winner_id == q(w, g['series_id'])['high'] else 'lw'
    w.con.execute(f'UPDATE series SET {col} = {col} + 1 WHERE id=?', (g['series_id'],))
    s = q(w, g['series_id'])
    kind, need = s['kind'], NEED[s['kind']]
    played = s['hw'] + s['lw'] + s['ties'] - int(kind == 'C2')
    left = GAMES.get(kind, 99) - played
    if s['hw'] >= need or s['lw'] + left <= s['hw']:
        won = s['high']
    elif s['lw'] >= need or s['lw'] > s['hw'] + left:
        won = s['low']
    else:
        return schedule_next(w, s['id'])
    w.con.execute('UPDATE series SET winner=? WHERE id=?', (won, s['id']))
    t, lost = w.teams[won], w.teams[s['low'] if won == s['high'] else s['high']]
    a, b = (s['hw'], s['lw']) if won == s['high'] else (s['lw'], s['hw'])
    score = f'{a}勝{b}敗' + (f'{s["ties"]}分' if s['ties'] else '')
    if kind == 'C1':
        w.event('CS', f'{t.name}がCSファーストを突破({lost.name}に{score})', won)
        if done(w, 'C1'):
            # 両リーグのファイナルを同じ日に始める。ファーストが第3戦までもつれても中2日は空く
            first = datetime.date.fromisoformat(s['start']) + datetime.timedelta(4)
            for lg in data.LEAGUES:
                w1 = w.con.execute("SELECT winner FROM series WHERE year=? AND kind='C1' AND league=?", (w.year, lg)).fetchone()[0]
                add(w, 'C2', lg, w.clinched[lg], w1, first)
    elif kind == 'C2':
        w.event('CS', f'{t.name}がCSを制し、日本シリーズへ({lost.name}に{score}、優勝の1勝を含む)' if won == s['high'] else
                f'{t.name}が下克上で日本シリーズへ({lost.name}に{score})', won)
        if done(w, 'C2'):
            east, west = (w.con.execute("SELECT winner FROM series WHERE year=? AND kind='C2' AND league=?", (w.year, lg)).fetchone()[0]
                          for lg in 'EW')
            high, low = (east, west) if w.year % 2 else (west, east)    # 第1戦の本拠地は1年ごとに交代
            start = next_weekday(datetime.date.fromisoformat(s['start']) + datetime.timedelta(8), 5)
            add(w, 'JS', '', high, low, start)
    else:
        w.event('日本一', f'{t.name}が日本一に輝く({lost.name}に{score})', won)
        mvp(w, s['id'], won)
        w.champion = won


def q(w, sid):
    return w.con.execute('SELECT * FROM series WHERE id=?', (sid,)).fetchone()


def done(w, kind):
    return w.con.execute('SELECT COUNT(*) FROM series WHERE year=? AND kind=? AND winner IS NOT NULL', (w.year, kind)).fetchone()[0] == 2


def mvp(w, sid, team_id):
    """日本シリーズの最優秀選手。日本一になった球団で、いちばん働いた選手"""
    score = {}
    for table, cols, weights in (('bat_line', B, dict(h=.5, d=.3, t=.6, hr=1.0, bb=.3, rbi=.35, ab=-.12)),
                                 ('pit_line', P, dict(outs=.28, er=-1.0, h=-.15, w=.8, sv=.7))):
        assert set(weights) <= set(cols)
        total = '+'.join(f'SUM(l.{k})*{v}' for k, v in weights.items())
        for pid, v in w.con.execute(f'SELECT l.player_id, {total} FROM {table} l JOIN game g ON g.id=l.game_id '
                                    'WHERE g.series_id=? AND l.team_id=? GROUP BY 1', (sid, team_id)):
            score[pid] = v
    best = max(score, key=score.get)
    p = w.players[best]
    w.con.execute('INSERT INTO award VALUES(?,?,?,?,?,?)', (w.year, '', '日本シリーズMVP', best, team_id, ''))
    w.event('表彰', f'日本シリーズの最優秀選手に{p.name}({w.teams[team_id].name})', team_id, best)
