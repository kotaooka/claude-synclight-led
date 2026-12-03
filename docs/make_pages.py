"""紹介ページ（GitHub Pages）を作り直す。

docs/_page.html のひな形に日本語・英語の文言を差し込み、
docs/index.html（日本語）と docs/en/index.html（英語）を書き出す。

    python docs/make_pages.py

--og を付けると、SNS でシェアしたときの画像（docs/og.ja.png・docs/og.en.png、1200×630）も
docs/_og.html から作り直す。Microsoft Edge か Google Chrome のヘッドレス表示で撮る。

    python docs/make_pages.py --og
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
SITE = "https://kotaooka.github.io/claude-synclight-led/"
LEDS = "".join('<i style="--n:%d"></i>' % n for n in range(24))


def lines(*parts):
    """見出しを行ごとに包み、1 行ずつせり上がるようにする。"""
    return "".join('<span class="ln"><span>%s</span></span>' % p for p in parts)


def specs(items):
    return "".join("<li><b>%s</b> %s</li>" % kv for kv in items)


JA = {
    "lang": "ja",
    "out": "index.html",
    "url": SITE,
    "og_locale": "ja_JP",
    "og_image": SITE + "og.ja.png",
    "og_alt": "モニターの背面ライトが Claude Code の状態に合わせて光る様子と、作業中・許可待ち・完了・待機の 4 色",
    "og": {
        "h1": "Claude の作業を、<br><em>背面ライト</em>で知る。",
        "size": "60px",
        "sub": "作業中・許可待ち・完了を、<br>モニター裏の LED の色で。",
        "term": '<span class="p">&gt;</span> テストを直して<br><span class="hl">●</span> Edit(tests/…)<br><span class="hl">✻ 作業中…</span> <span class="cur"></span>',
    },
    "title": "claude-synclight-led — Claude Code の状態をモニターの背面ライトに",
    "description": "Claude Code の作業中・許可待ち・完了を、SyncLight 対応の LED テープの色で知らせる Windows 用ツール。Python 標準ライブラリだけで動きます。",
    "redirect": "try{if(!localStorage.getItem('lang')&&!/^ja(-|$)/i.test(navigator.language||''))location.replace('en/')}catch(e){}",
    "lang_label": "言語 / Language",
    "ja_href": "./", "en_href": "en/", "ja_cur": ' aria-current="page"', "en_cur": "",
    "readme": "https://github.com/kotaooka/claude-synclight-led/blob/main/README.md",
    "nav_states": "状態", "nav_how": "しくみ", "nav_install": "インストール", "nav_config": "設定",
    "h1": lines("Claude の作業を、", "<em>背面ライト</em>で知る。"),
    "lead": "作業中か、許可を待っているか、終わったか。モニターの裏の LED が色で教えるので、別の窓で作業していても許可待ちを見逃しません。",
    "cta_install": "インストール",
    "specs": specs([("Windows", "10 / 11"), ("Python", "3.8+ 標準ライブラリのみ"), ("USB HID", "SyncLight 対応ライト"), ("MIT", "License")]),
    "demo_label": "LED の見え方のデモ",
    "switch_label": "状態を切り替える",
    "st_working": "作業中", "st_waiting": "許可待ち", "st_done": "完了", "st_idle": "待機", "st_off": "なし",
    "hint": "押すと、その状態の光り方を見られます。",
    "states_h": "5 つの状態を、色と光り方で",
    "states_p": "どのセッションが何をしているかを、画面を見ずに目の端でつかめます。",
    "d_working": "プロンプトの送信やツールの実行中は、オレンジがゆっくり明滅します。",
    "d_waiting": "ツールの実行に許可が必要になると、黄色が点滅して呼びます。",
    "d_done": "応答が終わると緑に 3 分間点灯します。Esc で中断したときも同じです。",
    "d_idle": "セッションが開いているあいだは、うす青で控えめに点きます。",
    "d_off": "セッションがひとつもなければ消灯します。",
    "priority": '複数のセッションがあるときは <span style="--c:var(--waiting)">許可待ち</span><span class="gt">›</span><span style="--c:var(--working)">作業中</span><span class="gt">›</span><span style="--c:var(--done)">完了</span><span class="gt">›</span><span style="--c:var(--idle)">待機</span> の順に表示します。',
    "feat_h": "入れたら、あとは何もしない",
    "feat_p": "フックと常駐プログラムが、必要なときだけ動きます。",
    "f1_h": "軽いフック", "f1_p": "フックはセッションごとの状態をファイルに書くだけ。1 回あたり約 0.1 秒で、Claude Code の動きを遅くしません。",
    "f2_h": "すべてのセッションに", "f2_p": "CLI、デスクトップアプリの Code タブ、IDE 拡張。この PC で動く Claude Code ならどれでも光ります。",
    "f3_h": "SyncLight と交代", "f3_p": "作業が始まると SyncLight アプリを終了し、完了の表示が終わるとタスクトレイに起動し直して、画面同期に戻します。",
    "f4_h": "自動で起動・終了", "f4_p": "常駐プログラムはフックから必要なときに立ち上がり、セッションがなくなれば自分で終わります。",
    "f5_h": "追加パッケージなし", "f5_p": "Python 3.8 以上の標準ライブラリだけ。<code>ctypes</code> で Windows の HID API を直接呼びます。",
    "f7_h": "設定画面", "f7_p": "スタートメニューの「Claude SyncLight 設定」から、色や表示の秒数、Claude 連動のオン／オフを変えられます。新しい版が出たかも確かめられます。",
    "f8_h": "夜は光らせない", "f8_p": "決めた時間帯は、許可待ちも含めて消灯します。自動切り替えがオンなら SyncLight アプリも止めて真っ暗にし、朝に戻します。",
    "assets": "",
    "shot_alt": "ダークテーマの設定画面。いまの状態、Claude 連動、夜は光らせない、状態の色、その他、バージョンの欄が並ぶ",
    "shot_cap": "設定画面（スタートメニューの「Claude SyncLight 設定」）",
    "f6_h": "設定を壊さない", "f6_p": "インストール時は <code>settings.json</code> のほかのフックを残し、書き換える前の設定を <code>.bak</code> に保存します。",
    "how_h": "しくみ",
    "how_p": "状態を書く係と、光らせる係を分けているので、フックは軽いまま。",
    "p1_h": "セッションがフックを呼ぶ", "p1_p": "プロンプト送信・ツール実行・許可待ち・応答完了のたびに呼ばれます。",
    "p2_h": "状態を書くだけ", "p2_p": "<code>sessions/*.json</code> にセッションごとの状態を書き、常駐プログラムがいなければ起動します。",
    "p3_h": "全部まとめて色を決める", "p3_p": "全セッションの状態と、会話の記録にある Esc の中断から、いま出す色を選びます。",
    "p4_h": "LED テープが光る", "p4_p": "SyncLight 対応ライトを、区間点灯コマンドで光らせます。",
    "inst_h": "3 行で入ります",
    "inst_p": "新しく開いたセッションから有効になります。",
    "copy": "コピー", "copied": "コピーしました",
    "s1_h": "取ってくる", "s1_p": "リポジトリを clone します。",
    "s2_h": "インストールする", "s2_p": "<code>~/.claude/synclight/</code> にコピーし、<code>~/.claude/settings.json</code> にフックを足します。",
    "s3_h": "Claude Code を開く", "s3_p": "新しいセッションを始めると、ライトが反応します。",
    "u_update": "更新", "u_version": "入っている版", "u_uninstall": "アンインストール",
    "modes_h": "SyncLight アプリとの共存",
    "modes_p": "LED はひとつなので、SyncLight アプリと取り合いになります。動き方を 2 つから選べます。",
    "recommended": "おすすめ",
    "m1_p": "Claude が作業を始めると SyncLight を自動で終了し、完了（緑）の表示が終わるとタスクトレイに起動し直して、画面同期に戻します。",
    "m2_p": "初期値。SyncLight が起動している間は LED の表示を止めます。セッションを始めたときに警告を出します。",
    "conf_h": "設定",
    "conf_p": "スタートメニューの「Claude SyncLight 設定」で変えられます。中身は <code>~/.claude/synclight/config.json</code> で、直接編集しても 5 秒以内に反映されます。",
    "th_key": "キー", "th_default": "初期値", "th_desc": "内容",
    "c_enabled": "Claude 連動のオン／オフ（オフの間は SyncLight アプリに任せる）",
    "c_night": "夜に消灯する時間帯（<code>enabled</code>・<code>start</code>・<code>end</code>、初期値はオフ・23:00〜07:00）。許可待ちも光らせず、自動切り替えがオンなら SyncLight アプリも止めます",
    "c_lamps": "LED の灯数", "c_takeover": "SyncLight アプリとの自動切り替え", "c_done": "完了（緑）を表示する秒数",
    "c_colors": "<code>working</code> / <code>waiting</code> / <code>done</code> / <code>idle</code> の RGB",
    "c_debug": "<code>true</code> にすると、フックが呼ばれた時刻を <code>hook.log</code> に記録",
    "proto_h": "プロトコル（区間点灯コマンド）",
    "proto": '"RB" | 全長 | 連番 | 0x86 | [開始LED, R, G, B, 終了LED] × n | チェックサム(全バイト合計 % 256)\n<span class="c"># HID には report ID 0x00 を前置し、64 バイトずつ書き込む。LED 番号は 1 始まり。</span>',
    "close_h": "許可待ちを、もう見逃さない。",
    "footer_note": "MIT License · 非公式ツールです。Robobloq とは関係ありません。動作確認は 54 灯のライト 1 台のみ、使用は自己責任で。",
    "term": {
        "working": '<span class="p">&gt;</span> テストを直して<br><span class="hl">●</span> Edit(tests/test_install.py)<br><span class="hl">✻ 作業中…</span> <span class="cursor"></span>',
        "waiting": '<span class="p">&gt;</span> テストを直して<br><span class="hl">●</span> Bash(python -m unittest)<br><span class="hl">? 実行を許可しますか？</span>  1. Yes  2. No <span class="cursor"></span>',
        "done": '<span class="p">&gt;</span> テストを直して<br><span class="hl">✓</span> 34 件のテストが通りました。<br><span class="p">&gt;</span> <span class="cursor"></span>',
        "idle": '<span class="hl">✻</span> Welcome to Claude Code<br><br><span class="p">&gt;</span> <span class="cursor"></span>',
        "off": '<span class="p">PS C:\\&gt;</span> <span class="cursor"></span>',
    },
}

EN = {
    "lang": "en",
    "out": os.path.join("en", "index.html"),
    "url": SITE + "en/",
    "og_locale": "en_US",
    "og_image": SITE + "og.en.png",
    "og_alt": "A monitor backlight glowing with Claude Code's state, and the four colors for working, waiting, done and idle",
    "og": {
        "h1": "See what Claude<br>is doing, in your<br><em>backlight</em>.",
        "size": "58px",
        "sub": "Working, waiting or done,<br>in the LEDs behind your monitor.",
        "term": '<span class="p">&gt;</span> fix the tests<br><span class="hl">●</span> Edit(tests/…)<br><span class="hl">✻ Working…</span> <span class="cur"></span>',
    },
    "title": "claude-synclight-led — Claude Code status on your monitor backlight",
    "description": "A Windows tool that shows whether Claude Code is working, waiting for permission, or done on a SyncLight LED strip. Pure Python standard library.",
    "redirect": "try{if(!localStorage.getItem('lang')&&/^ja(-|$)/i.test(navigator.language||''))location.replace('../')}catch(e){}",
    "lang_label": "Language / 言語",
    "ja_href": "../", "en_href": "./", "ja_cur": "", "en_cur": ' aria-current="page"',
    "readme": "https://github.com/kotaooka/claude-synclight-led/blob/main/README.en.md",
    "nav_states": "States", "nav_how": "How it works", "nav_install": "Install", "nav_config": "Config",
    "h1": lines("See what Claude is doing,", "in your <em>backlight</em>."),
    "lead": "Working, waiting for permission, or done? The LEDs behind your monitor tell you in color, so you never miss a permission prompt while you're busy in another window.",
    "cta_install": "Install",
    "specs": specs([("Windows", "10 / 11"), ("Python", "3.8+, stdlib only"), ("USB HID", "SyncLight light"), ("MIT", "License")]),
    "demo_label": "Demo of how the LEDs look",
    "switch_label": "Switch state",
    "st_working": "Working", "st_waiting": "Waiting", "st_done": "Done", "st_idle": "Idle", "st_off": "Off",
    "hint": "Press a state to see how it lights up.",
    "states_h": "Five states, in color and motion",
    "states_p": "Know what every session is up to from the corner of your eye, without looking at the screen.",
    "d_working": "While a prompt is sent or tools are running, orange breathes slowly.",
    "d_waiting": "When a tool needs your permission, yellow blinks to call you.",
    "d_done": "When the response finishes, green stays on for 3 minutes. Also when you interrupt with Esc.",
    "d_idle": "A dim blue while a session is open.",
    "d_off": "The strip turns off when no sessions remain.",
    "priority": 'With several sessions, the strip shows <span style="--c:var(--waiting)">Waiting</span><span class="gt">›</span><span style="--c:var(--working)">Working</span><span class="gt">›</span><span style="--c:var(--done)">Done</span><span class="gt">›</span><span style="--c:var(--idle)">Idle</span> in that order.',
    "feat_h": "Install it, then forget it",
    "feat_p": "A hook and a daemon run only when they are needed.",
    "f1_h": "A light hook", "f1_p": "The hook only writes each session's state to a file. About 0.1 s per call, so Claude Code never slows down.",
    "f2_h": "Every session", "f2_p": "The CLI, the Code tab in the desktop app, IDE extensions: any Claude Code session on this PC lights it up.",
    "f3_h": "Takes turns with SyncLight", "f3_p": "Quits the SyncLight app when work starts, then relaunches it in the tray after the green light, back to screen sync.",
    "f4_h": "Starts and stops itself", "f4_p": "The hook starts the daemon on demand, and the daemon exits by itself once no sessions remain.",
    "f5_h": "No extra packages", "f5_p": "Only the standard library of Python 3.8+. It calls the Windows HID API directly through <code>ctypes</code>.",
    "f7_h": "Settings window", "f7_p": "Open “Claude SyncLight 設定” from the Start menu to change colors, timings and the Claude link, and to check for a new version. The window is in Japanese.",
    "f8_h": "Dark at night", "f8_p": "Pick hours when the LEDs stay off, even for permission prompts. With takeover, the SyncLight app is closed too, and comes back in the morning.",
    "assets": "../",
    "shot_alt": "The dark settings window, with boxes for the current state, the Claude link, night hours, state colors, other options and the version",
    "shot_cap": "The settings window (“Claude SyncLight 設定” in the Start menu, Japanese only)",
    "f6_h": "Keeps your settings", "f6_p": "The installer leaves your other hooks in <code>settings.json</code> alone and saves the original as <code>.bak</code> first.",
    "how_h": "How it works",
    "how_p": "Writing the state and drawing the lights are separate jobs, so the hook stays light.",
    "p1_h": "Sessions call the hook", "p1_p": "On prompt submit, tool use, permission requests and when a response finishes.",
    "p2_h": "The hook only writes state", "p2_p": "Each session's state goes to <code>sessions/*.json</code>, and the daemon is started if it isn't running.",
    "p3_h": "The daemon picks one color", "p3_p": "From every session's state, plus Esc interrupts found in the transcript.",
    "p4_h": "The strip lights up", "p4_p": "A SyncLight light is driven with the range-fill command.",
    "inst_h": "Three lines to install",
    "inst_p": "It takes effect in newly opened sessions.",
    "copy": "Copy", "copied": "Copied",
    "s1_h": "Get it", "s1_p": "Clone the repository.",
    "s2_h": "Install", "s2_p": "Copies files to <code>~/.claude/synclight/</code> and adds hooks to <code>~/.claude/settings.json</code>.",
    "s3_h": "Open Claude Code", "s3_p": "Start a new session and the light responds.",
    "u_update": "Update", "u_version": "Installed version", "u_uninstall": "Uninstall",
    "modes_h": "Living with the SyncLight app",
    "modes_p": "There is only one strip, so this tool and the SyncLight app compete for it. Choose one of two modes.",
    "recommended": "Recommended",
    "m1_p": "When Claude starts working, SyncLight is closed automatically. After the green light ends, it is relaunched in the tray and goes back to screen sync.",
    "m2_p": "The default. The LEDs are not driven while SyncLight is running, and a warning is shown when a session starts.",
    "conf_h": "Configuration",
    "conf_p": "Change settings from “Claude SyncLight 設定” in the Start menu (the window is in Japanese). They live in <code>~/.claude/synclight/config.json</code>; direct edits also apply within 5 seconds.",
    "th_key": "Key", "th_default": "Default", "th_desc": "Description",
    "c_enabled": "Turn the Claude link on or off (when off, the SyncLight app takes over)",
    "c_night": "Night hours with the LEDs off (<code>enabled</code>, <code>start</code>, <code>end</code>; off by default, 23:00–07:00), even for permission prompts. With takeover, the SyncLight app is closed too",
    "c_lamps": "Number of LEDs", "c_takeover": "Switch with the SyncLight app automatically", "c_done": "Seconds the green light stays on",
    "c_colors": "RGB for <code>working</code> / <code>waiting</code> / <code>done</code> / <code>idle</code>",
    "c_debug": "When <code>true</code>, logs the time of each hook call to <code>hook.log</code>",
    "proto_h": "Protocol (range-fill command)",
    "proto": '"RB" | length | seq | 0x86 | [start LED, R, G, B, end LED] × n | checksum(sum of all bytes % 256)\n<span class="c"># Prefix HID report ID 0x00 and write 64 bytes at a time. LEDs are numbered from 1.</span>',
    "close_h": "Never miss a permission prompt again.",
    "footer_note": "MIT License · Unofficial, not affiliated with Robobloq. Tested with one 54-LED light only. Use at your own risk.",
    "term": {
        "working": '<span class="p">&gt;</span> fix the tests<br><span class="hl">●</span> Edit(tests/test_install.py)<br><span class="hl">✻ Working…</span> <span class="cursor"></span>',
        "waiting": '<span class="p">&gt;</span> fix the tests<br><span class="hl">●</span> Bash(python -m unittest)<br><span class="hl">? Do you want to proceed?</span>  1. Yes  2. No <span class="cursor"></span>',
        "done": '<span class="p">&gt;</span> fix the tests<br><span class="hl">✓</span> All 34 tests passed.<br><span class="p">&gt;</span> <span class="cursor"></span>',
        "idle": '<span class="hl">✻</span> Welcome to Claude Code<br><br><span class="p">&gt;</span> <span class="cursor"></span>',
        "off": '<span class="p">PS C:\\&gt;</span> <span class="cursor"></span>',
    },
}


def render(template, strings):
    values = dict(strings)
    values["leds"] = LEDS
    values.pop("og")
    values["term_json"] = json.dumps(values.pop("term"), ensure_ascii=False)
    values["copied_json"] = json.dumps(values["copied"], ensure_ascii=False)
    out = re.sub(r"\{\{(\w+)\}\}", lambda m: values[m.group(1)], template)
    out = re.sub(r"<!-- docs/make_pages\.py.*?-->\n", "", out, count=1)
    return out


def find_browser():
    candidates = [
        os.path.expandvars(r"%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%ProgramFiles%\Microsoft\Edge\Application\msedge.exe"),
        os.path.expandvars(r"%ProgramFiles%\Google\Chrome\Application\chrome.exe"),
    ]
    for name in ("msedge", "chrome", "google-chrome", "chromium"):
        found = shutil.which(name)
        if found:
            candidates.append(found)
    for path in candidates:
        if path and os.path.isfile(path):
            return path
    sys.exit("Microsoft Edge か Google Chrome が見つかりません")


def make_og(strings):
    with open(os.path.join(HERE, "_og.html"), encoding="utf-8") as f:
        template = f.read()
    values = dict(strings["og"])
    for key in ("lang", "st_working", "st_waiting", "st_done", "st_idle"):
        values[key] = strings[key]
    values["leds"] = "<i></i>" * 12
    html = re.sub(r"\{\{(\w+)\}\}", lambda m: values[m.group(1)], template)
    out = os.path.join(HERE, "og.%s.png" % strings["lang"])
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "og.html")
        with open(src, "w", encoding="utf-8") as f:
            f.write(html)
        subprocess.run([
            find_browser(), "--headless=new", "--disable-gpu", "--hide-scrollbars",
            "--force-device-scale-factor=1", "--window-size=1200,630",
            "--user-data-dir=" + os.path.join(tmp, "profile"),
            "--screenshot=" + out, "file:///" + src.replace(os.sep, "/"),
        ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=60)
    print("wrote", os.path.relpath(out, HERE))


def main():
    with open(os.path.join(HERE, "_page.html"), encoding="utf-8") as f:
        template = f.read()
    for strings in (JA, EN):
        path = os.path.join(HERE, strings["out"])
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(render(template, strings))
        print("wrote", os.path.relpath(path, HERE))
        if "--og" in sys.argv[1:]:
            make_og(strings)


if __name__ == "__main__":
    main()
