"""claude-synclight-led を ~/.claude/synclight に入れ、Claude Code のフックを登録する。

  python install.py               インストール（再実行で更新）
  python install.py --takeover    Claude作業中はSyncLightを自動で終了し、終わったら起動し直す
  python install.py --no-takeover 上の自動切り替えをやめる
  python install.py --uninstall   フックを削除して常駐プログラムを止める
  python install.py --version     版番号を表示する
最初のインストール前の ~/.claude/settings.json は settings.json.bak に残す（2 回目以降は上書きしない）。
"""
import json
import os
import shutil
import sys
import time
from pathlib import Path

SRC = Path(__file__).resolve().parent
sys.path.insert(0, str(SRC))
import slcommon as C  # noqa: E402

SETTINGS = Path.home() / ".claude" / "settings.json"
FILES = ["synclight_led.py", "slcommon.py", "synclight_daemon.py", "claude_hook.py"]
EVENTS = ["SessionStart", "UserPromptSubmit", "PostToolUse", "PermissionRequest", "Notification", "Stop", "SessionEnd"]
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
    say(f"インストールしました: {C.HOME}")
    say(f"フックを登録しました: {SETTINGS}")
    say(f"設定ファイル: {C.CONFIG}（takeover = {cfg['takeover']}）")


def uninstall():
    save(strip(load()))
    stop_daemon()
    say(f"フックを削除し、常駐プログラムを止めました（{C.HOME} は残しています）")


if __name__ == "__main__":
    args = sys.argv[1:]
    if "--version" in args:
        print("claude-synclight-led v" + C.VERSION)
    elif "--uninstall" in args:
        uninstall()
    else:
        install(True if "--takeover" in args else False if "--no-takeover" in args else None)
