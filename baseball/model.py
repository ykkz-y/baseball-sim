"""選手・球団・世界のデータ構造と、SQLite への読み書き"""
import datetime
import json
import random

from . import db, era, managers
from .schema import BAT, PIT

B = {k: i for i, k in enumerate(BAT)}
P = {k: i for i, k in enumerate(PIT)}

BAT_ABIL = ['con', 'pow', 'eye', 'spd', 'fld', 'arm']
PIT_ABIL = ['stu', 'ctl', 'brk', 'sta']


class Player:
    # DB の player 表の列と同じ並び。前半は変わらないもの、STATE は日々変わるもの
    BASE = ['id', 'name', 'team_id', 'number', 'pos', 'role', 'throws', 'bats', 'birth', 'origin', 'home', 'entry_year',
            'height', 'weight', 'apt', 'pitches'] + BAT_ABIL + PIT_ABIL
    STATE = ['first', 'form', 'scout', 'inj_until', 'inj_name', 'demoted', 'tired', 'streak', 'last_pit', 'last_start',
             'gap', 'peak', 'status', 'left_year', 'salary', 'service', 'days', 'since', 'fa', 'fa_year', 'moved']
    COLS = BASE + STATE
    __slots__ = COLS + ['dirty', 'bat', 'pit', 'fbat', 'fpit', 'past']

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
        self.gap = 0.0          # 伸びしろ。まだ能力になっていない分
        self.peak = 27          # 全盛期に入る年齢
        self.status = 'active'  # 去った選手は 'retired'、海外の球団にいる選手は 'abroad'
        self.left_year = None
        self.salary = 500       # 推定年俸(万円)
        self.service = 0        # 去年までの一軍登録日数(1年は145日まで)
        self.days = 0           # 今季の一軍登録日数。登録中の分は抹消のときに足す
        self.since = ''         # いまの登録が始まった日
        self.fa = 0             # FA を宣言して、行き先を探しているか
        self.fa_year = None     # 最後に FA を宣言した年度
        self.moved = None       # 最後にトレードされた年度
        self.apt = {}
        for k, v in kw.items():
            setattr(self, k, v)
        self.dirty = True
        self.bat, self.pit = [0] * len(BAT), [0] * len(PIT)     # 今季一軍
        self.fbat, self.fpit = [0] * len(BAT), [0] * len(PIT)   # 今季二軍
        self.past = {'bat': [0] * len(BAT), 'pit': [0] * len(PIT)}  # 去年までの一軍の通算

    def total(self, kind):
        """今季までの一軍の通算"""
        return dict(zip(BAT if kind == 'bat' else PIT, map(sum, zip(self.past[kind], getattr(self, kind)))))

    def close_year(self):
        """今季の成績を通算に移し、新しい年のために空にする"""
        for k in ('bat', 'pit'):
            self.past[k] = [a + b for a, b in zip(self.past[k], getattr(self, k))]
        self.bat, self.pit = [0] * len(BAT), [0] * len(PIT)
        self.fbat, self.fpit = [0] * len(BAT), [0] * len(PIT)

    def leave_first(self, date):
        """一軍登録を外れる。登録されていた日数を数える"""
        if self.since:
            self.days += (date - datetime.date.fromisoformat(self.since)).days
        self.first, self.since, self.dirty = 0, '', True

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
    COLS = ['id', 'name', 'short', 'league', 'color', 'park', 'roof', 'pf_hr', 'pf_hit', 'w', 'l', 't', 'rs', 'ra', 'rich', 'retired']
    __slots__ = COLS + ['players', 'manager']

    def __init__(self, **kw):
        self.w = self.l = self.t = self.rs = self.ra = 0
        self.players = []
        self.manager = None     # いまの監督
        self.rich = 0.0         # 資金力。0 が平均で、おおむね -1.5〜1.5
        self.retired = {}       # 永久欠番: 背番号 → 選手の id
        for k, v in kw.items():
            setattr(self, k, v)

    def row(self):
        return [json.dumps(self.retired) if c == 'retired' else getattr(self, c) for c in self.COLS]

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
        self.year = self.start_year = 2027      # 年度(2月に替わる)と、世界の最初の年度
        self.date = datetime.date(2027, 3, 25)  # 終わった最後の日
        self.phase = 'season'   # season = 公式戦 / post = CS と日本シリーズ / off = それ以外
        self.opening = ''       # 今季の開幕日
        self.off_from = ''      # 日本シリーズが終わった日
        self.champion = None    # 日本一の球団の id
        self.last_id = 0
        self.clinched = {}                       # リーグ → 優勝球団の id
        self.teams, self.players = {}, {}
        self.managers = {}      # 監督。退いた人も含む
        self.sabr = {}          # 終わった年のリーグの平均(sabr.context が使う)
        self.streaks = {}       # 終わった年の連続記録の上位(streaks.records が使う)
        self.rates = {}         # 終わった年の成績の水準(era.rates が使う)
        self.era = era.start()  # 時代の変化の状態
        self.watch = {'player': [], 'team': []}     # 利用者が注目に入れた選手と球団。結果には影響しない

    def event(self, kind, text, team_id=None, player_id=None, game_id=None):
        self.con.execute('INSERT INTO event(date, kind, text, team_id, player_id, game_id) VALUES(?,?,?,?,?,?)',
                         (self.date.isoformat(), kind, text, team_id, player_id, game_id))

    def new_id(self):
        self.last_id += 1
        return self.last_id

    def age(self, p):
        """今年度に迎える年齢"""
        return self.year - int(p.birth[:4])

    def used_names(self, foreign=False):
        """新しい選手に使わない名前。去ってから長くたった選手の名前は、また使ってよい"""
        return {r[0] for r in self.con.execute("SELECT name FROM player WHERE status!='retired' OR left_year>?",
                                               (self.year - (5 if foreign else 40),))} \
            | {p.name for p in self.players.values()} | {m.name for m in self.managers.values()}

    def standings(self, league):
        return sorted((t for t in self.teams.values() if t.league == league), key=lambda t: (-t.pct, -t.w, t.id))

    def flush(self):
        """変わった選手と球団、乱数の状態をセーブに書く(確定は app.py がする)"""
        ps = [p for p in self.players.values() if p.dirty]
        marks = ','.join('?' * len(Player.COLS))
        self.con.executemany(f'INSERT OR REPLACE INTO player({",".join(Player.COLS)}) VALUES({marks})', [p.row() for p in ps])
        for table, cols, first, farm in (('season_bat', BAT, 'bat', 'fbat'), ('season_pit', PIT, 'pit', 'fpit')):
            rows = [(self.year, p.id, lv, p.team_id, *s) for p in ps
                    for lv, s in ((1, getattr(p, first)), (2, getattr(p, farm))) if s[0]]
            self.con.executemany(f'INSERT OR REPLACE INTO {table} VALUES({",".join("?" * (4 + len(cols)))})', rows)
        for p in ps:
            p.dirty = False
        self.con.executemany(f'INSERT OR REPLACE INTO team({",".join(Team.COLS)}) VALUES({",".join("?" * len(Team.COLS))})',
                             [t.row() for t in self.teams.values()])
        db.set_meta(self.con, year=self.year, date=self.date.isoformat(), phase=self.phase, clinched=self.clinched,
                    off_from=self.off_from, champion=self.champion, last_id=self.last_id, start_year=self.start_year, opening=self.opening,
                    era=self.era, rng=self.rng.getstate())

    @classmethod
    def load(cls, path):
        con = db.connect(path)
        try:
            return cls._read(con, path)
        except BaseException:
            con.close()
            raise

    @classmethod
    def _read(cls, con, path):
        w = cls(con, path)
        m = db.get_meta(con)
        w.date = datetime.date.fromisoformat(m['date'])
        for k in ('year', 'phase', 'clinched', 'off_from', 'champion', 'last_id', 'start_year', 'opening'):
            setattr(w, k, m[k])
        w.watch, w.era = m.get('watch', w.watch), m.get('era', w.era)
        v, state, g = m['rng']
        w.rng.setstate((v, tuple(state), g))
        for r in con.execute('SELECT * FROM team'):
            w.teams[r['id']] = Team(**dict(r) | dict(retired={int(k): v for k, v in json.loads(r['retired']).items()}))
        for r in con.execute('SELECT * FROM player WHERE status IN (\'active\', \'abroad\') ORDER BY id'):
            p = w.players[r['id']] = Player.from_row(r)
            if p.status == 'active':
                w.teams[p.team_id].players.append(p)
        for table, cols, first, farm in (('season_bat', BAT, 'bat', 'fbat'), ('season_pit', PIT, 'pit', 'fpit')):
            for r in con.execute(f'SELECT * FROM {table} WHERE year=?', (w.year,)):
                p = w.players.get(r['player_id'])
                if p and p.status == 'active' and p.team_id == r['team_id']:
                    setattr(p, first if r['lv'] == 1 else farm, [r[c] for c in cols])
            # 今季の今の球団での分を除いた残りが、去年まで(と、今季の前の球団)の通算
            for r in con.execute(f'SELECT player_id, {",".join(f"SUM({c})" for c in cols)} FROM {table} WHERE lv=1 GROUP BY 1'):
                p = w.players.get(r[0])
                if p:
                    p.past[first] = [a - b for a, b in zip(list(r)[1:], getattr(p, first))]
        managers.load(w)
        return w
