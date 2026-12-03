"""claude-synclight-led を ~/.claude/synclight に入れ、Claude Code のフックを登録する。

  python install.py               インストール（再実行で更新）
  python install.py --takeover    Claude作業中はSyncLightを自動で終了し、終わったら起動し直す
  python install.py --no-takeover 上の自動切り替えをやめる
  python install.py --uninstall   フックとスタートメニューの登録を削除し、常駐プログラムを止める
  python install.py --version     版番号を表示する
設定画面（synclight_settings.py）をスタートメニューに「Claude SyncLight 設定」として登録する。
最初のインストール前の ~/.claude/settings.json は settings.json.bak に残す（2 回目以降は上書きしない）。
"""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

SRC = Path(__file__).resolve().parent
sys.path.insert(0, str(SRC))
import slcommon as C  # noqa: E402

SETTINGS = Path.home() / ".claude" / "settings.json"
FILES = ["synclight_led.py", "slcommon.py", "synclight_daemon.py", "claude_hook.py", "synclight_settings.py"]
EVENTS = ["SessionStart", "UserPromptSubmit", "PostToolUse", "PermissionRequest", "Notification", "Stop", "SessionEnd"]
START_MENU = Path(os.environ.get("APPDATA", str(Path.home() / "AppData" / "Roaming"))) /     "Microsoft" / "Windows" / "Start Menu" / "Programs"
SHORTCUT_NAME = "Claude SyncLight 設定.lnk"
# 値は環境変数で渡す（パスの引用符・日本語をコマンドに埋め込まない）
SHORTCUT_PS = (
    "$s = (New-Object -ComObject WScript.Shell).CreateShortcut($env:SL_LNK);"
    "$s.TargetPath = $env:SL_TARGET; $s.Arguments = $env:SL_ARGS;"
    "$s.WorkingDirectory = $env:SL_DIR; $s.Description = 'claude-synclight-led settings'; $s.Save()"
)
LEGACY_HOOK = Path.home() / ".claude" / "hooks" / "synclight_led.py"  # 旧版はこれを直接呼んでいた


def say(msg):
    """表示する。コンソールが日本語に対応していなくても落ちない（Issue #15）。"""
    try:
        print(msg)
    except UnicodeEncodeError:
        enc = getattr(sys.stdout, "encoding", None) or "ascii"
        print(msg.encode(enc, "replace").decode(enc))


def load():
    """settings.json を読む。読めなければ何も変えずに終了する（Issue #7）。"""
    if not SETTINGS.exists():
        return {}
    try:
        data = json.loads(SETTINGS.read_text(encoding="utf-8-sig"))  # BOM 付きでも読む
    except (OSError, ValueError) as e:
        sys.exit(f"{SETTINGS} を読めませんでした（何も変更していません）: {e}")
    if not isinstance(data, dict):
        sys.exit(f"{SETTINGS} の中身が JSON のオブジェクトではありません（何も変更していません）")
    if "hooks" in data and not isinstance(data["hooks"], dict):
        sys.exit(f"{SETTINGS} の hooks がオブジェクトではありません（何も変更していません）")
    return data


def save(settings):
    """最初の設定を .bak に残し（2 回目以降は上書きしない）、一時ファイル経由で書き換える。"""
    SETTINGS.parent.mkdir(parents=True, exist_ok=True)
    bak = SETTINGS.with_suffix(".json.bak")
    if SETTINGS.exists() and not bak.exists():
        shutil.copy2(SETTINGS, bak)
    tmp = SETTINGS.with_name(SETTINGS.name + ".tmp")
    tmp.write_text(json.dumps(settings, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, SETTINGS)


def our_paths():
    """このツールのフックが呼ぶスクリプトのパス（小文字・スラッシュ区切り）。"""
    paths = [C.HOME / "claude_hook.py", C.HOME / "synclight_led.py", LEGACY_HOOK]
    return [p.as_posix().lower() for p in paths]


def is_ours(h):
    """このツールが登録したフックか。コマンドがこのツールのスクリプトの実際のパスを
    呼んでいるものだけ。同じ名前の利用者自身のスクリプトは対象にしない（Issue #6）。"""
    if not isinstance(h, dict):
        return False
    cmd = str(h.get("command", "")).replace("\\", "/").lower()
    return any(p in cmd for p in our_paths())


def strip(settings):
    """このツールのフックだけを、フックの単位で取り除く。想定外の形のエントリーは触らない。"""
    hooks = settings.get("hooks")
    if not isinstance(hooks, dict):
        return settings
    for ev in list(hooks):
        groups = hooks[ev]
        if not isinstance(groups, list):
            continue
        kept = []
        for g in groups:
            if isinstance(g, dict) and isinstance(g.get("hooks"), list) and any(map(is_ours, g["hooks"])):
                rest = [h for h in g["hooks"] if not is_ours(h)]
                if rest:
                    kept.append(dict(g, hooks=rest))
            else:
                kept.append(g)
        if kept:
            hooks[ev] = kept
        else:
            del hooks[ev]
    if not hooks:
        settings.pop("hooks", None)
    return settings


def run_powershell(script, env):
    subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                   env=dict(os.environ, **env), check=True, timeout=60,
                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, creationflags=C.NO_WINDOW)


def has_tkinter():
    try:
        import tkinter  # noqa: F401
        return True
    except ImportError:
        return False


def make_shortcut():
    """設定画面をスタートメニューに登録する。失敗してもインストールは続ける。"""
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")  # 黒いコンソール画面を出さずに開く
    script = C.HOME / "synclight_settings.py"
    lnk = START_MENU / SHORTCUT_NAME
    try:
        START_MENU.mkdir(parents=True, exist_ok=True)
        run_powershell(SHORTCUT_PS, {"SL_LNK": str(lnk), "SL_TARGET": str(pythonw if pythonw.exists() else exe),
                                     "SL_ARGS": f'-I "{script}"', "SL_DIR": str(C.HOME)})
        say(f"スタートメニューに登録しました: {lnk.stem}")
        if not has_tkinter():  # 無いと pythonw は何も表示せずに終わる
            say("この Python には tkinter が入っていないため、設定画面は開けません。"
                "Python のインストーラーで「tcl/tk and IDLE」を入れてください（LED の表示には影響しません）")
    except (OSError, subprocess.SubprocessError) as e:
        say(f"スタートメニューに登録できませんでした（python \"{script}\" で開けます）: {e}")


def remove_shortcut():
    try:
        (START_MENU / SHORTCUT_NAME).unlink(missing_ok=True)
    except OSError as e:
        say(f"スタートメニューの登録を消せませんでした: {e}")


def stop_daemon():
    if C.daemon_running():
        C.HOME.mkdir(parents=True, exist_ok=True)
        C.STOP_FLAG.touch()
        for _ in range(40):
            if not C.daemon_running():
                break
            time.sleep(0.1)


def install(takeover):
    settings = strip(load())  # 先に読む。読めなければ何も変えずに終わる
    stop_daemon()  # 更新時は古い常駐プログラムを止める
    C.HOME.mkdir(parents=True, exist_ok=True)
    for f in FILES:
        shutil.copy2(SRC / f, C.HOME / f)
    cfg = C.load_config()
    if takeover is not None:
        cfg["takeover"] = takeover
    C.save_config(cfg)

    hooks = settings.setdefault("hooks", {})
    cmd = f'"{Path(sys.executable).as_posix()}" -I "{(C.HOME / "claude_hook.py").as_posix()}"'
    for ev in EVENTS:
        group = {"hooks": [{"type": "command", "command": cmd, "timeout": 5}]}
        if ev in ("PostToolUse", "PermissionRequest"):  # ツール単位のイベントは全ツール対象
            group = {"matcher": "*", **group}
        hooks.setdefault(ev, []).append(group)
    save(settings)
    make_shortcut()
    say(f"インストールしました: {C.HOME}")
    say(f"フックを登録しました: {SETTINGS}")
    say(f"設定ファイル: {C.CONFIG}（takeover = {cfg['takeover']}）")


def uninstall():
    save(strip(load()))
    stop_daemon()
    remove_shortcut()
    say(f"フックとスタートメニューの登録を削除し、常駐プログラムを止めました（{C.HOME} は残しています）")


if __name__ == "__main__":
    args = sys.argv[1:]
    if "--version" in args:
        print("claude-synclight-led v" + C.VERSION)
    elif "--uninstall" in args:
        uninstall()
    else:
        install(True if "--takeover" in args else False if "--no-takeover" in args else None)
