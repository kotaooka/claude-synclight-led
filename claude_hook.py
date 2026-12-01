"""Claude Code のフックから呼ばれる。セッションの状態をファイルに書き、
常駐プログラムが動いていなければ起動する。USBには触らないので軽い。"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import slcommon as C  # noqa: E402


def state_for(event, data):
    if event in ("UserPromptSubmit", "PostToolUse"):
        return "working"
    if event == "PermissionRequest":  # 許可ダイアログの表示と同時に呼ばれる
        return "waiting"
    if event == "Notification":  # 許可待ちの通知は少し遅れて届くので保険として使う
        kind = data.get("notification_type", "")
        msg = data.get("message", "").lower()
        if kind == "permission_prompt" or "permission" in msg:
            if C.transcript_interrupted(data.get("transcript_path")) is not None:
                return None  # Esc で中断したあとに遅れて届いた通知（Issue #2）
            return "waiting"
        return None  # 入力待ちのリマインドなどは無視
    if event == "Stop":
        return "done"
    if event == "SessionStart":
        return "idle"
    return None


STATE_FILE_SIZE = 4096


def write_state(path, state, extra=None):
    """状態ファイルをその場で書き換える。

    一時ファイルからの os.replace は、常駐プログラムが読んでいる最中だと
    Windows に拒否される（Issue #1）。常駐プログラムは削除・書き込みを共有して
    開くので、その場での書き換えなら読んでいる最中でも通る。書きかけを読まれても、
    常駐プログラムは壊れた内容を捨てて直前の値を使う。
    """
    data = {"state": state, "ts": time.time()}
    if extra:
        data.update(extra)
    text = json.dumps(data)
    # 常に同じ長さで書く。同じセッションのフックが同時に書いても、短い中身のうしろに
    # 長い中身の残りが付いて壊れることがない（末尾の空白は json が読み飛ばす）
    text = text.ljust(max(STATE_FILE_SIZE, len(text)))
    for attempt in range(50):  # ほかのプログラム（ウイルス対策など）が掴んでいたら最大で約1秒待つ
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
            return
        except PermissionError:
            if attempt == 49:
                raise
            time.sleep(0.02)


CMD_ENV = "CLAUDE_SYNCLIGHT_DAEMON_CMD"


def daemon_launch(cmdline):
    """常駐プログラムを WMI 経由で起動する PowerShell の引数と環境変数を返す。

    フックは Claude Code の「ジョブ」の中で動いており、普通に起動した子プロセスは
    Claude のプロセスが終わると道連れで強制終了される（ジョブからの離脱も禁止されている）。
    WMI 経由で起動すると、ジョブの外・同じユーザー・同じデスクトップで動く。
    パスはスクリプトに埋め込まず環境変数で渡す。PowerShell は ’ ‘ なども引用符として
    扱うため、文字列に埋め込むと壊れることがある（Issue #8）。
    """
    script = ("Invoke-CimMethod -ClassName Win32_Process -MethodName Create "
              "-Arguments @{CommandLine=$env:" + CMD_ENV + "} | Out-Null")
    env = dict(os.environ)
    env[CMD_ENV] = cmdline
    return ["powershell", "-NoProfile", "-NonInteractive", "-Command", script], env


def ensure_daemon():
    if C.daemon_running():
        return
    exe = Path(sys.executable)
    pyw = exe.with_name("pythonw.exe")
    cmdline = f'"{pyw if pyw.exists() else exe}" -I "{Path(__file__).with_name("synclight_daemon.py")}"'
    args, env = daemon_launch(cmdline)
    popen = dict(close_fds=True, stdin=subprocess.DEVNULL,
                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        # PowerShellは DETACHED_PROCESS だと何もせず終了するので、CREATE_NO_WINDOW で起動する
        subprocess.Popen(args, env=env, creationflags=C.NO_WINDOW | 0x200, **popen)
    except OSError:  # PowerShellがない環境では従来どおり（Claude終了時に一緒に止まる）
        subprocess.Popen(cmdline, creationflags=C.DETACHED, **popen)


def main():
    try:
        data = json.loads(sys.stdin.read() or "{}")
    except ValueError:
        data = {}
    event = data.get("hook_event_name", sys.argv[1] if len(sys.argv) > 1 else "")
    sid = "".join(ch for ch in str(data.get("session_id", "default")) if ch.isalnum() or ch in "-_") or "default"
    C.SESSIONS.mkdir(parents=True, exist_ok=True)
    path = C.SESSIONS / f"{sid}.json"
    if C.load_config().get("debug"):  # 調査用: フックが呼ばれた時刻を記録
        with open(C.HOME / "hook.log", "a", encoding="utf-8") as f:
            f.write(f"{time.strftime('%H:%M:%S')}.{int(time.time() * 1000) % 1000:03d} {event} {sid[:8]}\n")

    if event == "SessionEnd":
        path.unlink(missing_ok=True)
        return
    state = state_for(event, data)
    if state is None:
        return
    extra = {"transcript": data["transcript_path"]} if data.get("transcript_path") else None
    write_state(path, state, extra)  # 会話の記録の場所は Esc の中断の判定に使う（Issue #2）
    ensure_daemon()

    if event == "SessionStart" and not C.load_config()["takeover"] and C.synclight_running():
        print(json.dumps({"systemMessage":
                          "SyncLight が起動中のため、LED表示は SyncLight を終了するまで停止します。"
                          "（config.json の takeover を true にすると自動で切り替えます）"},
                         ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception as e:  # フックの失敗で Claude を止めない
        print(f"claude-synclight: {e}", file=sys.stderr)
    sys.exit(0)
