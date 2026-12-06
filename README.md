<div align="center">

<h1>claude-synclight-led</h1>

<p><b><a href="https://claude.com/claude-code">Claude Code</a> の動作状況を、Robobloq の <a href="https://quiklight.robobloq.com/sync-lights">SyncLight</a> 対応 LED テープ（モニター背面ライトなど）に表示します。</b></p>

<p>
<a href="https://kotaooka.github.io/claude-synclight-led/"><b>紹介ページ</b></a> ·
<a href="#インストール"><b>インストール</b></a> ·
<a href="#しくみ"><b>しくみ</b></a> ·
<a href="README.en.md"><b>English</b></a>
</p>

<p>
<a href="https://github.com/kotaooka/claude-synclight-led/releases/latest"><img src="https://img.shields.io/github/v/release/kotaooka/claude-synclight-led?style=flat&color=E8833A" alt="Release"></a>
<a href="https://github.com/kotaooka/claude-synclight-led/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/kotaooka/claude-synclight-led/ci.yml?branch=main&style=flat&label=ci" alt="ci"></a>
<img src="https://img.shields.io/badge/Windows-USB%20HID-E8833A?style=flat" alt="Windows USB HID">
<a href="LICENSE"><img src="https://img.shields.io/github/license/kotaooka/claude-synclight-led?style=flat&color=E8833A" alt="License"></a>
</p>

<p>
<img src="docs/led-states.ja.svg" width="720" alt="モニターの背面ライトが、作業中はオレンジにゆっくり明滅し、許可待ちは黄色に点滅し、完了すると緑に 3 分間点灯する様子のイラスト">
</p>

</div>

| Claude Code の状態 | LED |
|---|---|
| 作業中（プロンプト送信・ツール実行） | 🟠 オレンジがゆっくり明滅 |
| 許可待ち | 🟡 黄の点滅 |
| 応答完了（Esc で中断したときも） | 🟢 緑（3分間） |
| 待機中（セッションあり） | 🔵 うす青 |
| セッションなし | 消灯 |

複数のセッションを同時に動かしているときは **許可待ち ＞ 作業中 ＞ 完了 ＞ 待機** の優先順で表示するので、どれかが許可を待っていれば見逃しません。

## しくみ

```mermaid
flowchart TB
    CC["Claude Code<br>（このPCのセッション）"] -->|フック| H["claude_hook.py<br>状態を書くだけ"]
    H --> S[("sessions/*.json<br>セッションごとの状態")]
    H -.->|いなければ起動| D
    S --> D["synclight_daemon.py<br>常駐プログラム"]
    T[("会話の記録")] -->|Esc の中断| D
    D -->|USB HID| L["LED テープ"]
    D -.->|takeover：作業中は終了・あとで起動| SL["SyncLight アプリ"]
```

- **フック**（`claude_hook.py`）：セッションごとの状態をファイルに書くだけなので軽量です（1回あたり約0.1秒）。
- **常駐プログラム**（`synclight_daemon.py`）：全セッションの状態をまとめて LED を描画します。必要なときにフックから自動で起動し、セッションがなくなると自動で終了します。

## 必要なもの

- Windows 10 / 11
- Python 3.8 以上（追加パッケージ不要。`ctypes` で Windows の HID API を直接呼びます）。設定画面には tkinter（python.org の Python に標準で入っています）を使います
- USB HID 接続の SyncLight 対応ライト（VID `1A86` / PID `FE07`）

## インストール

```bash
git clone https://github.com/kotaooka/claude-synclight-led.git
cd claude-synclight-led
python install.py --takeover
```

- ファイルは `~/.claude/synclight/` にコピーされ、スタートメニューに設定画面（Claude SyncLight 設定）が登録され、`~/.claude/settings.json` にフックが追加されます（最初のインストール前の設定は `settings.json.bak` に残り、2 回目以降は上書きしません）。
- フックはインストールに使った Python のフルパスで登録されるので、`python` コマンドが PATH にない環境でも動きます。
- このPCで動くすべての Claude Code セッション（CLI・デスクトップアプリの Code タブ・IDE 拡張）に適用されます。新しく開いたセッションから有効になります。
- クラウドで動くセッション（claude.ai/code のクラウド環境など）は、このPCのUSBに届かないため対象外です。
- 更新するときは `git pull` してから、もう一度 `python install.py` を実行してください。入っている版は `python install.py --version` で、各版の変更点は [Releases](https://github.com/kotaooka/claude-synclight-led/releases) で確かめられます。

アンインストール:

```bash
python install.py --uninstall
```

## SyncLight アプリとの共存

LED は SyncLight アプリと取り合いになるため、次の 2 つのモードがあります。

| モード | 動き |
|---|---|
| `--takeover`（おすすめ） | Claude が作業を始めると SyncLight を自動で終了し、完了（緑）の表示が終わるとタスクトレイに起動し直して画面同期に戻します |
| `--no-takeover`（初期値） | SyncLight が起動している間は LED 表示を止めます。セッション開始時に警告を出します |

## 設定

スタートメニューの **Claude SyncLight 設定** から、設定画面を開けます（`python ~/.claude/synclight/synclight_settings.py` でも開けます）。

<p align="center"><img src="docs/settings.png" width="300" alt="ダークテーマの設定画面。いまの状態、Claude 連動、夜は光らせない、状態の色、その他、バージョンの欄が並ぶ"></p>

Claude 連動のオン／オフ、夜に消灯する時間帯、状態の色、完了の表示秒数、灯数、SyncLight アプリとの自動切り替えを変えられ、「保存」すると 5 秒以内に反映されます（Claude のセッションがあるのに常駐プログラムが止まっていたら、保存のときに起動します）。

- **Claude 連動をオフ**にすると、このツールは LED を光らせず、SyncLight アプリに任せます（自動切り替えで終了させていたら起動し直します）。
- **夜は光らせない**をオンにすると、決めた時間帯（例：23:00〜7:00、日付をまたいでも可）は許可待ちも含めて LED を消します。自動切り替え（`--takeover`）がオンなら SyncLight アプリも終了させて真っ暗にし、終了時刻に起動し直します。開始と終了が同じ時刻なら消灯しません。
  - 常駐プログラムは Claude のセッションがあるときだけ動くので、セッションが一つも無いまま夜になったときは SyncLight アプリを止められません。
- 「初期の色に戻す」で 4 色を初期値に戻せます（保存を押すと反映）。
- 設定画面の「バージョン」欄で、新しい版が出ていないか確かめられます（開いたときと「更新を確かめる」を押したとき）。知らせるだけで、更新は `git pull` してから `python install.py` で行います。

設定は `~/.claude/synclight/config.json` に保存されます。直接編集しても 5 秒以内に反映されます。

| キー | 初期値 | 内容 |
|---|---|---|
| `enabled` | `true` | Claude 連動のオン／オフ |
| `night` | `{"enabled": false, "start": "23:00", "end": "07:00"}` | 夜に消灯する時間帯（時刻は `HH:MM`、PC の時刻で判定） |
| `lamps` | `54` | LED の灯数 |
| `takeover` | `false` | 上記の自動切り替え |
| `done_seconds` | `180` | 完了（緑）を表示する秒数 |
| `colors` | | `working` / `waiting` / `done` / `idle` の RGB |
| `debug` | `false` | `true` にすると、フックが呼ばれた時刻を `hook.log` に記録 |

## 手動で使う

```bash
python synclight_led.py "#ff00ff"   # 任意の色（常駐プログラムが止まっているときに）
python examples/rainbow.py          # 虹のデモ
```

動作ログは `~/.claude/synclight/daemon.log` に出ます。

## 開発

```bash
python -m unittest discover -s tests
```

テストは LED・実際の設定ファイル・SyncLight に触りません。冒頭のイラストは `python docs/make_figures.py` で作り直せます（色は既定の設定と同じ）。[紹介ページ](https://kotaooka.github.io/claude-synclight-led/)は `docs/_page.html` のひな形から `python docs/make_pages.py` で日本語・英語の 2 枚を作ります（文言は `make_pages.py` の中）。`--og` を付けると、SNS でシェアしたときの画像（`docs/og.*.png`）も `docs/_og.html` から Edge か Chrome で撮り直します。GitHub Actions で、PR ごとに Windows（Python 3.8 と最新版）のテストと、秘密情報の漏れの検査が走ります。版番号は `slcommon.py` の `VERSION` の 1 か所にあり、上げた PR を main にマージすると、そのタグと Release が自動で作られます。

## プロトコル

SyncLight の通信を調べて分かった区間点灯コマンドを使っています。

```
"RB" | 全長 | 連番 | 0x86 | [開始LED, R, G, B, 終了LED] × n | チェックサム(全バイト合計 % 256)
```

HID には report ID `0x00` を前置し、64 バイトずつ書き込みます。LED 番号は 1 始まりです。

## 注意

- 非公式ツールです。Robobloq とは関係ありません。
- 動作確認は 54 灯のモニター背面ライト 1 台のみです（[使用した製品](https://ja.aliexpress.com/item/1005009023785106.html)）。
- 使用は自己責任でお願いします。
- 外部への通信は、設定画面での更新の確認だけです。GitHub の API（`api.github.com/repos/kotaooka/claude-synclight-led/releases/latest`）に最新の版番号を問い合わせます。設定や Claude の状態は送りません（GitHub には PC の IP アドレスと、版番号を入れた User-Agent が届きます）。

## License

MIT
