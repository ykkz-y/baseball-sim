"""この題材の名前と版(ほかのモジュールは import しない)"""

SLUG = 'baseball-sim'               # ブラウザの鍵の名前。同じ公開元のアプリどうしで重ならないようにする
TITLE = 'プロ野球シミュレーター'    # 画面の外(コンソール)に出す名前。画面の見出しは web/index.html
PORT = 8370                         # 手元版の番号。Windows 以外は +20000
VERSION = 4                         # セーブの版。表を変えたら上げて、schema.py の MIGRATE に読み替えを足す
BROWSER_SAVE = '/save'              # ブラウザ版の保存先。公開中のセーブがあるので変えない
