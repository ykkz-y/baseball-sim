"""選手・球団・世界のデータ構造と、SQLite への読み書き"""
import datetime
import json
import random

from . import db
from .db import BAT, PIT

B = {k: i for i, k in enumerate(BAT)}
P = {k: i for i, k in enumerate(PIT)}

BAT_ABIL = ['con', 'pow', 'eye', 'spd', 'fld', 'arm']
PIT_ABIL = ['stu', 'ctl', 'brk', 'sta']


class Player:
    # DB の player 表の列と同じ並び。前半は変わらないもの、STATE は日々変わるもの
    BASE = ['id', 'name', 'team_id', 'number', 'pos', 'role', 'throws', 'bats', 'birth', 'origin', 'home', 'entry_year',
            'height', 'weight', 'apt', 'pitches'] + BAT_ABIL + PIT_ABIL
    STATE = ['first', 'form', 'scout', 'inj_until', 'inj_name', 'demoted', 'tired', 'streak', 'last_pit', 'last_start']
    COLS = BASE + STATE
    __slots__ = COLS + ['dirty', 'bat', 'pit', 'fbat', 'fpit']

    def __init__(self, **kw):
        self.first = 0          # 一軍に登録中か
        self.form = 0.0         # 調子(能力に足す点)。週ごとにゆっくり動く
        self.scout = 0.0        # 首脳陣の見立ての誤差。起用だけに効く
        self.inj_until = self.inj_name = ''
        self.demoted = ''       # 登録を抹消された日
        self.tired = 0.0        # 投球の疲れ(球数の換算)
        self.streak = 0         # 連投の日数
        self.last_pit = self.last_start = ''
        self.role = self.pitches = ''
        self.apt = {}
        for k, v in kw.items():
            setattr(self, k, v)
        self.dirty = True
        self.bat, self.pit = [0] * len(BAT), [0] * len(PIT)     # 今季一軍
        self.fbat, self.fpit = [0] * len(BAT), [0] * len(PIT)   # 今季二軍

    def row(self):
        return [json.dumps(self.apt) if c == 'apt' else getattr(self, c) for c in self.COLS]

    @classmethod
    def from_row(cls, row):
        d = {c: row[c] for c in cls.COLS}
        d['apt'] = {int(k): v for k, v in json.loads(d['apt']).items()}
        p = cls(**d)
        p.dirty = False
        return p

    def apt_at(self, pos):
        return 1.0 if pos == 10 else self.apt.get(pos, 0.0)


class Team:
    COLS = ['id', 'name', 'short', 'league', 'color', 'park', 'roof', 'pf_hr', 'pf_hit', 'w', 'l', 't', 'rs', 'ra']
    __slots__ = COLS + ['players']

    def __init__(self, **kw):
        self.w = self.l = self.t = self.rs = self.ra = 0
        self.players = []
        for k, v in kw.items():
            setattr(self, k, v)

    @property
    def games(self):
        return self.w + self.l + self.t

    @property
    def pct(self):
        return self.w / (self.w + self.l) if self.w + self.l else 0.0


class World:
    def __init__(self, con, path):
        self.con, self.path = con, path
        self.rng = random.Random()
        self.year = 2027
        self.date = datetime.date(2027, 3, 25)   # 終わった最後の日
        self.over = False                        # シーズンが終わったか
        self.clinched = {}                       # リーグ → 優勝球団の id
        self.teams, self.players = {}, {}

    def event(self, kind, text, team_id=None, player_id=None, game_id=None):
        self.con.execute('INSERT INTO event(date, kind, text, team_id, player_id, game_id) VALUES(?,?,?,?,?,?)',
                         (self.date.isoformat(), kind, text, team_id, player_id, game_id))

    def standings(self, league):
        return sorted((t for t in self.teams.values() if t.league == league), key=lambda t: (-t.pct, -t.w, t.id))

    def flush(self):
        """書き出して確定する。1日分がまとめて残るか、まったく残らないかのどちらか"""
        self.write()
        self.con.commit()

    def write(self):
        """変わった選手と球団、乱数の状態を書き出す(確定はしない)"""
        ps = [p for p in self.players.values() if p.dirty]
        marks = ','.join('?' * len(Player.COLS))
        self.con.executemany(f'INSERT OR REPLACE INTO player({",".join(Player.COLS)}) VALUES({marks})', [p.row() for p in ps])
        for table, cols, first, farm in (('season_bat', BAT, 'bat', 'fbat'), ('season_pit', PIT, 'pit', 'fpit')):
            rows = [(self.year, p.id, lv, p.team_id, *s) for p in ps
                    for lv, s in ((1, getattr(p, first)), (2, getattr(p, farm))) if s[0]]
            self.con.executemany(f'INSERT OR REPLACE INTO {table} VALUES({",".join("?" * (4 + len(cols)))})', rows)
        for p in ps:
            p.dirty = False
        self.con.executemany(f'INSERT OR REPLACE INTO team VALUES({",".join("?" * len(Team.COLS))})',
                             [[getattr(t, c) for c in Team.COLS] for t in self.teams.values()])
        db.set_meta(self.con, year=self.year, date=self.date.isoformat(), over=self.over, clinched=self.clinched,
                    rng=self.rng.getstate())

    @classmethod
    def load(cls, path):
        con = db.connect(path)
        w = cls(con, path)
        m = db.get_meta(con)
        w.year, w.date, w.over = m['year'], datetime.date.fromisoformat(m['date']), m['over']
        w.clinched = m['clinched']
        v, state, g = m['rng']
        w.rng.setstate((v, tuple(state), g))
        for r in con.execute('SELECT * FROM team'):
            w.teams[r['id']] = Team(**dict(r))
        for r in con.execute('SELECT * FROM player ORDER BY id'):
            p = w.players[r['id']] = Player.from_row(r)
            w.teams[p.team_id].players.append(p)
        for table, cols, first, farm in (('season_bat', BAT, 'bat', 'fbat'), ('season_pit', PIT, 'pit', 'fpit')):
            for r in con.execute(f'SELECT * FROM {table} WHERE year=?', (w.year,)):
                setattr(w.players[r['player_id']], first if r['lv'] == 1 else farm, [r[c] for c in cols])
        return w
