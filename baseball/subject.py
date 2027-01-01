"""app.py から呼ばれる題材側の窓口(題材ファイル)"""
import datetime

from . import api, managers, season, stats, streaks, world, yearbook
from .core import Progress, UserError
from .model import World

FIRST_YEAR = 2027       # 見始める年度。前史を作るときは、その分だけ前から始める
UNTIL = ('day', 'week', 'month', 'phase', 'year')
WATCH_MAX = 30          # 注目に入れられる数(選手と球団のそれぞれ)
load = World.load


def options(body):
    try:
        before = int(body.get('before') or 0)
    except ValueError:
        before = -1
    if not 0 <= before <= 50:
        raise UserError('前史の年数は0〜50で入れてください')
    return dict(before=before)


def create(path, seed, options):
    before = options['before']
    w = world.new_world(path, seed, FIRST_YEAR - before)
    try:
        w.con.commit()
        if before:
            for p in steps(w, 'before', before):
                w.flush()
                w.con.commit()      # 作っている途中の世界は別名のファイルなので、ここでは確定してよい
                yield p
    except BaseException:           # 中止されたときも接続を閉じる
        w.con.close()
        raise
    return w


def label(w):
    return api.day_label(w.date)


def status(w):
    return api.status(w)


def steps(w, until, years):
    """1日(オフは動きのある日まで)ずつ進め、続きがある間は進み具合を返す。before は前史"""
    start, phase = w.date, w.phase
    if until == 'phase':    # 区切りまで。オフは開幕の前日まで
        total = {'season': (datetime.date(w.year, 10, 1) - start).days, 'post': 30, 'off': 150}[phase]
    else:
        total = {'day': 1, 'week': 7, 'month': 30}.get(until) or \
            (start.replace(year=start.year + years, day=min(start.day, 28)) - start).days
    total, done = max(1, total), 0

    def eve():
        tomorrow = (w.date + datetime.timedelta(1)).isoformat()
        return w.phase == 'off' and w.con.execute("SELECT 1 FROM game WHERE status='予定' AND date=?", (tomorrow,)).fetchone()

    def reached():
        if until == 'phase':
            return w.phase != phase or eve()
        if until == 'before':
            return w.year == FIRST_YEAR and eve()
        return done >= total

    while True:
        (season.advance_step if until == 'day' else season.advance_day)(w)
        done = 1 if until == 'day' else (w.date - start).days
        if reached():
            return
        yield Progress(done, total, api.day_label(w.date))


def advance(w, until, years):
    return steps(w, until, years)


# ---- 画面の読み出し ----
def news(w, q):
    kind = q.get('kind')
    return dict(rows=api.news(w, 'kind=?' if kind else '1', (kind,) if kind else (), 300))


def standings(w, q):
    year = int(q.get('year') or w.year)
    now = year == w.year
    return dict(year=year, years=api.years(w), live=now, race=api.race(w, year),
                leagues=api.standings(w) if now else api.past_standings(w, year), series=api.series(w, year))


def streak_records(w, q):
    kind = q.get('kind') if q.get('kind') in streaks.KINDS else 'bat'
    return dict(rows=streaks.records(w, kind), live=w.phase == 'season')


def search(w, q):
    text = q.get('q', '')
    return dict(rows=api.search(w, text), managers=managers.search(w, text))


GET = {
    'home': lambda w, q: api.home(w),
    'history': lambda w, q: api.history(w),
    'news': news,
    'standings': standings,
    'leaders': lambda w, q: api.leaders(w, q.get('kind'), 2 if q.get('lv') == '2' else 1, q.get('year')),
    'titles': lambda w, q: api.titles(w, q.get('year')),
    'draft': lambda w, q: api.draft(w, q.get('year')),
    'moves': lambda w, q: api.market_year(w, q.get('year')),
    'hall': lambda w, q: api.hall(w, q.get('year')),
    'records': lambda w, q: dict(rows=stats.records(w)),
    'streaks': streak_records,
    'calendar': lambda w, q: api.calendar(w, q.get('month') or api.month_now(w)),
    'managers': lambda w, q: managers.index(w),
    'yearbook': lambda w, q: yearbook.book(w, q.get('year')),
    'splits': lambda w, q: api.player_splits(w, int(q['id']), q.get('year')),
    'day': lambda w, q: api.day(w, q['date']),
    'game': lambda w, q: api.game(w, int(q['id'])),
    'team': lambda w, q: api.team(w, int(q['id'])),
    'player': lambda w, q: api.player(w, int(q['id'])),
    'manager': lambda w, q: api.manager(w, int(q['id'])),
    'search': search,
}


# ---- 世界を変える操作 ----
def watch(w, b):
    """注目に入れる・外す"""
    kind, key, on = b.get('kind'), b.get('id'), bool(b.get('on'))
    if kind not in w.watch or type(key) is not int:
        raise UserError('見つかりません')
    try:
        api.find(w, key) if kind == 'player' else w.teams[key]
    except KeyError:
        raise UserError('見つかりません') from None
    if on and len(w.watch[kind]) >= WATCH_MAX:
        raise UserError(f'注目に入れられるのは{WATCH_MAX}件までです')
    api.set_watch(w, kind, key, on)


def team_names(w, b):
    """球団名を変える。本文は {球団の id: 名前}"""
    names = {int(k): str(v).strip() for k, v in b.items()}
    if set(names) - set(w.teams) or not all(0 < len(v) <= 20 for v in names.values()):
        raise UserError('球団名は1〜20文字で入れてください')
    for i, name in names.items():
        w.teams[i].name = name


POST = {'watch': watch, 'team_names': team_names}
