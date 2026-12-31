"""ブラウザ版のページを組み立てる(GitHub Pages に置くもの)

使い方: python tools/build_site.py [出力先のフォルダ] [--serve]
--serve を付けると、できたページを手元で開けるようにする
"""
import functools
import hashlib
import http.server
import os
import shutil
import sys
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(ROOT, 'baseball', 'web')
SKIP = {'server.py'}        # ブラウザ版では使わない


def build(out):
    if os.path.exists(out):
        if not os.path.exists(os.path.join(out, 'app.zip')) and os.listdir(out):
            sys.exit(f'{out} は、このスクリプトで作ったフォルダではないので上書きしません')
        shutil.rmtree(out)
    shutil.copytree(WEB, out)
    src = os.path.join(ROOT, 'baseball')
    with zipfile.ZipFile(os.path.join(out, 'app.zip'), 'w', zipfile.ZIP_DEFLATED) as z:
        for f in sorted(os.listdir(src)):
            if f.endswith('.py') and f not in SKIP:
                z.write(os.path.join(src, f), f'baseball/{f}')
    # 更新の直後に新旧のファイルが混ざらないよう、中身から決まる印を URL に付ける
    h = hashlib.sha256()
    for d in (src, WEB):
        for f in sorted(os.listdir(d)):
            if os.path.isfile(os.path.join(d, f)):
                with open(os.path.join(d, f), 'rb') as fp:
                    h.update(fp.read())
    v = '?v=' + h.hexdigest()[:10]
    page = os.path.join(out, 'index.html')
    with open(page, encoding='utf-8') as fp:
        s = fp.read()
    old = '<script src="app.js"></script>'
    assert old in s and 'href="style.css"' in s
    s = s.replace(old, f'<script src="browser.js{v}"></script>\n<script src="app.js{v}"></script>').replace('style.css', 'style.css' + v)
    with open(page, 'w', encoding='utf-8', newline='\n') as fp:
        fp.write(s)


def main():
    args = [a for a in sys.argv[1:] if a != '--serve']
    out = os.path.abspath(args[0] if args else os.path.join(ROOT, '_site'))
    build(out)
    print('できました:', out)
    if '--serve' in sys.argv:
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=out)
        srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), handler)       # 空いている番号を使う
        print(f'http://127.0.0.1:{srv.server_port}/  (終了は Ctrl+C)', flush=True)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == '__main__':
    main()
