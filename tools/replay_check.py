"""同じシードなら同じ結果になり、途中でセーブを開き直しても変わらないことを確かめる

使い方: python tools/replay_check.py [シード]
"""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.stdout.reconfigure(encoding='utf-8')

from baseball import season, world  # noqa: E402
from baseball.model import World  # noqa: E402

TABLES = ('player', 'team', 'game', 'pa', 'event', 'season_bat', 'season_pit', 'series', 'award', 'draft', 'team_season', 'move', 'hall',
          'manager', 'manager_season', 'manager_hall')


def run(path, seed, reopen):
    w = world.new_world(path, seed)
    n = 0
    while w.year == w.start_year or w.phase == 'off':     # 2年目の開幕まで
        season.advance_day(w)
        n += 1
        if reopen and n % 40 == 0:
            w.con.close()
            w = World.load(path)
    rows = [[tuple(r) for r in w.con.execute(f'SELECT * FROM {t}')] for t in TABLES]
    w.con.close()
    return rows


def main():
    seed = int(sys.argv[1]) if len(sys.argv) > 1 else 1
    with tempfile.TemporaryDirectory() as d:
        a = run(os.path.join(d, 'a.db'), seed, False)
        b = run(os.path.join(d, 'b.db'), seed, True)
    assert a == b, '結果が一致しない'
    print('OK 開き直しても同じ結果')


if __name__ == '__main__':
    main()
