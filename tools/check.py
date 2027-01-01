"""全部の検証を1回で行う。1つでも失敗したら、終了コード 1 で終わる

使い方: python tools/check.py
flake8(pip install flake8)と Node.js 22 以降が要る
"""
import glob
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.stdout.reconfigure(encoding='utf-8')


def commands():
    py = sys.executable
    yield [py, '-m', 'flake8', '.']
    for path in sorted(glob.glob('baseball/web/*.js', root_dir=ROOT)):
        yield ['node', '--check', path]
    yield [py, 'tools/replay_check.py']
    yield [py, 'tools/simtest.py', '2', '1']


def main():
    failed = []
    for cmd in commands():
        name = ' '.join(['python' if cmd[0] == sys.executable else cmd[0], *cmd[1:]])
        print(f'== {name}', flush=True)
        if subprocess.run(cmd, cwd=ROOT).returncode:
            failed.append(name)
    print('失敗: ' + ', '.join(failed) if failed else 'OK すべて通りました')
    return 1 if failed else 0


if __name__ == '__main__':
    sys.exit(main())
