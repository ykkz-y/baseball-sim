"""画面からの要求を受けて、世界を開き、時間を進め、セーブを扱う

手元用のサーバー(server.py)とブラウザ版(browser.py)の両方から使う。
時間を進める計算は1日ごとに区切った手順(ジェネレーター)にしてあり、進め方は呼ぶ側が決める。
"""
import datetime
import json
import os
import shutil
import sqlite3
import threading
import time
import traceback

from . import api, managers, season, stats, streaks, world, yearbook
from .model import World

FIRST_YEAR = 2027       # 見始める年度。前史を作るときは、その分だけ前から始める
EXTS = ('', '-wal', '-shm')
WATCH_MAX = 30          # 注目に入れられる数(選手と球団のそれぞれ)


class UserError(Exception):
    """画面にそのまま見せるエラー"""


class App:
    def __init__(self, save_dir, start):
        """start には、時間を進める手順を渡す関数を入れる。1日ごとに区切られているので、最後まで next を呼ぶ"""
        self.start = start
        self.lock = threading.RLock()
        self.dir = save_dir
        self.w = None
        self.job = None
        os.makedirs(save_dir, exist_ok=True)

    def path(self, name, new=False):
        name = (name or '').strip()
        if not name or name.startswith('.') or any(c in name for c in '\\/:*?"<>|'):
            raise UserError('セーブの名前が正しくありません(\\ / : * ? " < > | は使えません)')
        path = os.path.join(self.dir, name if name.endswith('.db') else name + '.db')
        if new == os.path.exists(path):
            raise UserError(f'{os.path.basename(path)} は{"すでにあります。別の名前にしてください" if new else "ありません"}')
        return path

    def idle(self):
        if self.job and not self.job['finished']:
            raise UserError('時間を進めています。終わるか、停止してからにしてください')

    def open(self, path):
        w = World.load(path)        # 読めないセーブなら、いま開いているものはそのまま
        self.close()
        self.w = w

    def close(self):
        if self.w is not None:
            self.w.con.execute('PRAGMA wal_checkpoint(TRUNCATE)')
            self.w.con.close()
            self.w = None

    def advance(self, until, years=1):
        self.idle()
        w = self.w
        start, phase = w.date, w.phase
        if until == 'phase':
            # 区切りまで。オフは開幕の前日まで
            days = {'season': (datetime.date(w.year, 10, 1) - start).days, 'post': 30, 'off': 150}[phase]
        else:
            days = {'day': 1, 'week': 7, 'month': 30}.get(until) or \
                (start.replace(year=start.year + years, day=min(start.day, 28)) - start).days
        job = self.job = dict(done=0, total=max(1, days), label='', stop=False, finished=False, error=None)

        def eve():
            tomorrow = (w.date + datetime.timedelta(1)).isoformat()
            return w.phase == 'off' and w.con.execute("SELECT 1 FROM game WHERE status='予定' AND date=?", (tomorrow,)).fetchone()

        def reached():
            if until == 'phase':
                return w.phase != phase or eve()
            if until == 'before':
                return w.year == FIRST_YEAR and eve()
            return job['done'] >= days

        def run():
            try:
                while not job['stop']:
                    with self.lock:
                        (season.advance_step if until == 'day' else season.advance_day)(w)
                        job['done'] = 1 if until == 'day' else (w.date - start).days
                        if reached():
                            break
                    job['label'] = api.day_label(w.date)
                    yield
            except Exception as e:  # noqa: BLE001
                traceback.print_exc()
                job['error'] = f'{type(e).__name__}: {e}'
                with self.lock:     # 途中の1日を捨て、最後に書き出した日に戻す
                    w.con.rollback()
                    self.open(w.path)
            finally:
                job['finished'] = True
        self.start(run())

    def saves(self):
        cur = os.path.basename(self.w.path) if self.w else None
        out = []
        for f in os.listdir(self.dir):
            if not f.endswith('.db'):
                continue
            path = os.path.join(self.dir, f)
            info = dict(file=f, size=os.path.getsize(path), mtime=max(os.path.getmtime(path + e) for e in EXTS if os.path.exists(path + e)))
            try:
                con = sqlite3.connect(path, timeout=2)
                try:
                    info['date'] = json.loads(con.execute("SELECT value FROM meta WHERE key='date'").fetchone()[0])
                finally:
                    con.close()
            except (sqlite3.Error, TypeError):
                info['broken'] = True
            info['modified'] = time.strftime('%Y/%m/%d %H:%M', time.localtime(info['mtime']))
            out.append(info)
        return dict(files=sorted(out, key=lambda x: -x['mtime']), current=cur)

    # ---- 画面からの要求 ----
    def get(self, ep, q):
        if ep == 'job':
            return dict(job=self.job)
        with self.lock:
            if ep == 'saves':
                return self.saves()
            if self.w is None:
                return dict(no_world=True)
            w = self.w
            if ep == 'leaders':
                return api.leaders(w, q.get('kind'), 2 if q.get('lv') == '2' else 1, q.get('year'))
            if ep == 'news':
                kind = q.get('kind')
                return dict(rows=api.news(w, 'kind=?' if kind else '1', (kind,) if kind else (), 300))
            if ep == 'standings':
                y = int(q.get('year') or w.year)
                now = y == w.year
                return dict(year=y, years=api.years(w), live=now, race=api.race(w, y), leagues=api.standings(w) if now else api.past_standings(w, y),
                            series=api.series(w, y))
            if ep == 'titles':
                return api.titles(w, q.get('year'))
            if ep == 'draft':
                return api.draft(w, q.get('year'))
            if ep == 'moves':
                return api.market_year(w, q.get('year'))
            if ep == 'hall':
                return api.hall(w, q.get('year'))
            if ep == 'records':
                return dict(rows=stats.records(w))
            if ep == 'streaks':
                return dict(rows=streaks.records(w, q.get('kind') if q.get('kind') in streaks.KINDS else 'bat'), live=w.phase == 'season')
            if ep == 'calendar':
                return api.calendar(w, q.get('month') or api.month_now(w))
            if ep == 'managers':
                return managers.index(w)
            simple = {'status': api.status, 'home': api.home, 'history': api.history}
            if ep in simple:
                return simple[ep](w)
            if ep == 'yearbook':
                try:
                    return yearbook.book(w, q.get('year'))
                except (KeyError, ValueError):
                    raise UserError('見つかりません') from None
            if ep == 'splits':
                try:
                    return api.player_splits(w, int(q['id']), q.get('year'))
                except (KeyError, ValueError):
                    raise UserError('見つかりません') from None
            one = {'day': (api.day, 'date', str), 'game': (api.game, 'id', int), 'team': (api.team, 'id', int),
                   'player': (api.player, 'id', int), 'manager': (api.manager, 'id', int), 'search': (api.search, 'q', str)}
            if ep in one:
                fn, key, kind = one[ep]
                try:
                    return fn(w, kind(q[key])) if ep != 'search' else dict(rows=fn(w, q.get(key, '')), managers=managers.search(w, q.get(key, '')))
                except (KeyError, IndexError, ValueError):
                    raise UserError('見つかりません') from None
        raise UserError('見つかりません')

    def post(self, ep, b):
        if ep == 'stop':
            if self.job:
                self.job['stop'] = True
            return dict(ok=True)
        with self.lock:
            self.idle()
            if ep == 'new':
                path = self.path(b.get('name'), new=True)
                try:
                    seed = int(b.get('seed') or time.time_ns() // 1000 % 1000000)
                except ValueError:
                    raise UserError('シードは整数で入れてください') from None
                try:
                    before = int(b.get('before') or 0)
                except ValueError:
                    before = -1
                if not 0 <= before <= 50:
                    raise UserError('前史の年数は0〜50で入れてください')
                w = world.new_world(path, seed, FIRST_YEAR - before)
                self.close()
                self.w = w
                if before:
                    self.advance('before', before)
            elif ep == 'load':
                try:
                    self.open(self.path(b.get('file')))
                except (sqlite3.Error, ValueError, KeyError):
                    raise UserError('このセーブは開けません') from None
            elif self.w is None:
                raise UserError('セーブが開かれていません')
            elif ep == 'advance':
                if b.get('until') not in ('day', 'week', 'month', 'phase', 'year'):
                    raise UserError('進める長さが正しくありません')
                years = b.get('years', 1)
                if type(years) is not int or not 1 <= years <= 100:
                    raise UserError('年数は1〜100で入れてください')
                self.advance(b['until'], years)
            elif ep == 'copy':
                dst = self.path(b.get('name'), new=True)
                self.w.con.execute('PRAGMA wal_checkpoint(TRUNCATE)')
                shutil.copy(self.w.path, dst)
            elif ep == 'watch':
                kind, key, on = b.get('kind'), b.get('id'), bool(b.get('on'))
                if kind not in self.w.watch or type(key) is not int:
                    raise UserError('見つかりません')
                try:
                    api.find(self.w, key) if kind == 'player' else self.w.teams[key]
                except KeyError:
                    raise UserError('見つかりません') from None
                if on and len(self.w.watch[kind]) >= WATCH_MAX:
                    raise UserError(f'注目に入れられるのは{WATCH_MAX}件までです')
                api.set_watch(self.w, kind, key, on)
            elif ep == 'team_names':
                names = {int(k): str(v).strip() for k, v in b['names'].items()}
                if set(names) - set(self.w.teams) or not all(0 < len(v) <= 20 for v in names.values()):
                    raise UserError('球団名は1〜20文字で入れてください')
                for i, name in names.items():
                    self.w.teams[i].name = name
                self.w.flush()
            else:
                raise UserError('見つかりません')
        return dict(ok=True)
