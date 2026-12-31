"""SQLite のスキーマと接続"""
import json
import sqlite3
import sys

VERSION = 3

# 成績の列
BAT = ('g', 'pa', 'ab', 'r', 'h', 'd', 't', 'hr', 'rbi', 'bb', 'hbp', 'so', 'sb', 'cs', 'sh', 'sf', 'gdp', 'e')
PIT = ('g', 'gs', 'cg', 'sho', 'w', 'l', 'sv', 'hld', 'outs', 'bf', 'np', 'h', 'hr', 'bb', 'hbp', 'so', 'r', 'er')


def _ints(cols):
    return ', '.join(f'{c} INTEGER' for c in cols)


SCHEMA = f"""
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE team(id INTEGER PRIMARY KEY, name TEXT, short TEXT, league TEXT, color TEXT, park TEXT, roof INTEGER,
  pf_hr REAL, pf_hit REAL, w INTEGER, l INTEGER, t INTEGER, rs INTEGER, ra INTEGER, rich REAL, retired TEXT);
CREATE TABLE player(id INTEGER PRIMARY KEY, name TEXT, team_id INTEGER, number INTEGER, pos INTEGER, role TEXT,
  throws TEXT, bats TEXT, birth TEXT, origin TEXT, home TEXT, entry_year INTEGER, height INTEGER, weight INTEGER,
  apt TEXT, pitches TEXT, con REAL, pow REAL, eye REAL, spd REAL, fld REAL, arm REAL,
  stu REAL, ctl REAL, brk REAL, sta REAL, first INTEGER, form REAL, scout REAL, inj_until TEXT, inj_name TEXT,
  demoted TEXT, tired REAL, streak INTEGER, last_pit TEXT, last_start TEXT,
  gap REAL, peak INTEGER, status TEXT, left_year INTEGER,
  salary INTEGER, service INTEGER, days INTEGER, since TEXT, fa INTEGER, fa_year INTEGER, moved INTEGER);
CREATE INDEX player_status ON player(status);
CREATE TABLE game(id INTEGER PRIMARY KEY, year INTEGER, date TEXT, home INTEGER, away INTEGER, inter INTEGER,
  status TEXT, hs INTEGER, aws INTEGER, line TEXT, win INTEGER, lose INTEGER, save INTEGER, orig_date TEXT,
  kind TEXT DEFAULT 'R', series_id INTEGER);
CREATE INDEX game_status ON game(status, date);
CREATE INDEX game_date ON game(date);
CREATE TABLE bat_line(game_id INTEGER, player_id INTEGER, team_id INTEGER, ord INTEGER, sub INTEGER, pos TEXT,
  {_ints(BAT)}, PRIMARY KEY(game_id, player_id)) WITHOUT ROWID;
CREATE INDEX bat_line_player ON bat_line(player_id, game_id);
CREATE TABLE pit_line(game_id INTEGER, player_id INTEGER, team_id INTEGER, ord INTEGER, dec TEXT,
  {_ints(PIT)}, PRIMARY KEY(game_id, player_id)) WITHOUT ROWID;
CREATE INDEX pit_line_player ON pit_line(player_id, game_id);
CREATE TABLE pa(game_id INTEGER, seq INTEGER, inn INTEGER, half INTEGER, bat INTEGER, pit INTEGER, res TEXT,
  outs INTEGER, bases INTEGER, runs INTEGER, aws INTEGER, hs INTEGER, PRIMARY KEY(game_id, seq)) WITHOUT ROWID;
CREATE TABLE season_bat(year INTEGER, player_id INTEGER, lv INTEGER, team_id INTEGER,
  {_ints(BAT)}, PRIMARY KEY(year, player_id, lv, team_id)) WITHOUT ROWID;
CREATE TABLE season_pit(year INTEGER, player_id INTEGER, lv INTEGER, team_id INTEGER,
  {_ints(PIT)}, PRIMARY KEY(year, player_id, lv, team_id)) WITHOUT ROWID;
CREATE INDEX season_bat_player ON season_bat(player_id);
CREATE INDEX season_pit_player ON season_pit(player_id);
CREATE TABLE team_season(year INTEGER, team_id INTEGER, league TEXT, rank INTEGER, w INTEGER, l INTEGER, t INTEGER,
  rs INTEGER, ra INTEGER, PRIMARY KEY(year, team_id));
CREATE TABLE series(id INTEGER PRIMARY KEY, year INTEGER, kind TEXT, league TEXT, high INTEGER, low INTEGER,
  hw INTEGER, lw INTEGER, ties INTEGER, start TEXT, winner INTEGER);
CREATE TABLE award(year INTEGER, league TEXT, kind TEXT, player_id INTEGER, team_id INTEGER, note TEXT);
CREATE INDEX award_player ON award(player_id);
CREATE INDEX award_year ON award(year);
CREATE TABLE move(year INTEGER, date TEXT, kind TEXT, player_id INTEGER, src INTEGER, dst INTEGER, note TEXT);
CREATE INDEX move_player ON move(player_id);
CREATE INDEX move_year ON move(year);
CREATE TABLE hall(year INTEGER, player_id INTEGER, pct REAL, elected INTEGER, PRIMARY KEY(year, player_id));
CREATE INDEX hall_player ON hall(player_id);
CREATE TABLE draft(year INTEGER, ord INTEGER, round INTEGER, team_id INTEGER, player_id INTEGER, bids INTEGER);
CREATE INDEX draft_year ON draft(year);
CREATE INDEX draft_player ON draft(player_id);
CREATE TABLE event(id INTEGER PRIMARY KEY, date TEXT, kind TEXT, text TEXT, team_id INTEGER, player_id INTEGER, game_id INTEGER);
CREATE INDEX event_date ON event(date);
CREATE INDEX event_player ON event(player_id);
"""
# 後から足した表。前からあるセーブには、開いたときに加える
ADDED = """
CREATE TABLE IF NOT EXISTS manager(id INTEGER PRIMARY KEY, name TEXT, player_id INTEGER, birth TEXT, style TEXT, status TEXT,
  team_id INTEGER, since INTEGER, until INTEGER, left_year INTEGER);
CREATE TABLE IF NOT EXISTS manager_season(year INTEGER, team_id INTEGER, manager_id INTEGER, award INTEGER, PRIMARY KEY(year, team_id));
CREATE INDEX IF NOT EXISTS manager_season_manager ON manager_season(manager_id);
CREATE TABLE IF NOT EXISTS manager_hall(year INTEGER, manager_id INTEGER, pct REAL, elected INTEGER, PRIMARY KEY(year, manager_id));
"""


def _open(path):
    con = sqlite3.connect(path, check_same_thread=False)
    con.row_factory = sqlite3.Row
    if sys.platform == 'emscripten':    # ブラウザ版。WAL は使えず、ディスクへの同期も要らない
        con.execute('PRAGMA journal_mode=MEMORY')
        con.execute('PRAGMA synchronous=OFF')
    else:
        con.execute('PRAGMA journal_mode=WAL')
        con.execute('PRAGMA synchronous=NORMAL')
    # 本体への書き戻しはディスクの同期を待つので、回数を減らす(既定は1000ページごと)
    con.execute('PRAGMA wal_autocheckpoint=16000')
    con.execute('PRAGMA cache_size=-65536')
    return con


def create(path):
    con = _open(path)
    con.executescript(SCHEMA + ADDED)
    set_meta(con, version=VERSION)
    return con


def connect(path):
    con = _open(path)
    if get_meta(con).get('version') != VERSION:
        con.close()
        raise ValueError('対応していないセーブデータです')
    con.executescript(ADDED)
    return con


def get_meta(con):
    return {k: json.loads(v) for k, v in con.execute('SELECT key, value FROM meta')}


def set_meta(con, **kw):
    con.executemany('INSERT OR REPLACE INTO meta VALUES(?,?)', [(k, json.dumps(v)) for k, v in kw.items()])
