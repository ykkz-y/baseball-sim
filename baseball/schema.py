"""表の定義と、版の読み替え(題材ファイル)。meta 表は db.py が作る"""
import datetime
import json

from . import info

# 成績の列
BAT = ('g', 'pa', 'ab', 'r', 'h', 'd', 't', 'hr', 'rbi', 'bb', 'hbp', 'so', 'sb', 'cs', 'sh', 'sf', 'gdp', 'e')
PIT = ('g', 'gs', 'cg', 'sho', 'w', 'l', 'sv', 'hld', 'outs', 'bf', 'np', 'h', 'hr', 'bb', 'hbp', 'so', 'r', 'er')


def _ints(cols):
    return ', '.join(f'{c} INTEGER' for c in cols)


SCHEMA = f"""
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
# 監督の表。監督がいないころのセーブには無いので、版 3 の読み替えでも作る
MANAGER = """
CREATE TABLE IF NOT EXISTS manager(id INTEGER PRIMARY KEY, name TEXT, player_id INTEGER, birth TEXT, style TEXT, status TEXT,
  team_id INTEGER, since INTEGER, until INTEGER, left_year INTEGER);
CREATE TABLE IF NOT EXISTS manager_season(year INTEGER, team_id INTEGER, manager_id INTEGER, award INTEGER, PRIMARY KEY(year, team_id));
CREATE INDEX IF NOT EXISTS manager_season_manager ON manager_season(manager_id);
CREATE TABLE IF NOT EXISTS manager_hall(year INTEGER, manager_id INTEGER, pct REAL, elected INTEGER, PRIMARY KEY(year, manager_id));
"""
SCHEMA += MANAGER


def _legacy(con):
    """版 3 のセーブ(meta に app が無い)が野球のものなら、一覧に出す日付を返す。違えば ValueError"""
    from .api import day_label      # api は schema を import するので、ここで読む
    date = con.execute("SELECT value FROM meta WHERE key='date'").fetchone()
    if not date or not con.execute("SELECT 1 FROM sqlite_master WHERE name='bat_line'").fetchone():
        raise ValueError('対応していないセーブデータです')
    return day_label(datetime.date.fromisoformat(json.loads(date[0])))


def _migrate3(con):
    label = _legacy(con)
    for sql in MANAGER.split(';'):
        if sql.strip():
            con.execute(sql)
    con.executemany('INSERT OR REPLACE INTO meta VALUES(?,?)', [(k, json.dumps(v)) for k, v in (('app', info.SLUG), ('label', label))])


# 版 n のセーブを n+1 にする手順
MIGRATE = {3: _migrate3}
# meta に app が入る前の形式で、受け付ける版
LEGACY = {3: _legacy}
