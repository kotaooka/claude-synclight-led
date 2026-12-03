"""フックと常駐プログラムで共有する設定・パス・プロセス操作。"""
import ctypes
import ctypes.wintypes as wt
import json
import math
import os
import re
import subprocess
from pathlib import Path

VERSION = "1.1.0"  # 版番号はここだけに書く。上げた PR を main にマージすると Release が作られる


def set_home(path):
    """設定・状態ファイルの置き場所を決める（テストでは一時フォルダに差し替える）。"""
    global HOME, SESSIONS, CONFIG, STOP_FLAG, LOG, KILLED_MARK
    HOME = Path(path)
    SESSIONS = HOME / "sessions"
    CONFIG = HOME / "config.json"
    STOP_FLAG = HOME / "stop"
    LOG = HOME / "daemon.log"
    KILLED_MARK = HOME / "synclight_killed"  # 常駐プログラムがSyncLightを終了させた印（中身はパス）


set_home(os.environ.get("CLAUDE_SYNCLIGHT_HOME", Path.home() / ".claude" / "synclight"))
MUTEX_NAME = "Local\\ClaudeSyncLightDaemon"
SYNCLIGHT_EXE_NAME = "SyncLight.exe"

DEFAULT_CONFIG = {
    "lamps": 54,               # LEDの灯数
    "takeover": False,         # True: Claude作業中はSyncLightを終了し、終わったら起動し直す
    "done_seconds": 180,       # 完了(緑)を表示する秒数。その後は待機色
    "synclight_exe": "",       # SyncLight.exe のパス（空なら終了時に記録したものを使う）
    "enabled": True,           # False: Claude と連動しない（LED を消したままにする）
    "night": {"enabled": False, "start": "23:00", "end": "07:00"},  # この時間帯は LED を消す
    "colors": {
        "working": [255, 90, 20],
        "waiting": [255, 200, 0],
        "done": [0, 200, 60],
        "idle": [0, 0, 40],
    },
}

k32 = ctypes.WinDLL("kernel32", use_last_error=True)
k32.CreateMutexW.restype = wt.HANDLE
k32.CreateMutexW.argtypes = [ctypes.c_void_p, wt.BOOL, wt.LPCWSTR]
k32.OpenMutexW.restype = wt.HANDLE
k32.OpenMutexW.argtypes = [wt.DWORD, wt.BOOL, wt.LPCWSTR]
k32.CloseHandle.argtypes = [wt.HANDLE]
k32.CreateToolhelp32Snapshot.restype = wt.HANDLE
k32.CreateToolhelp32Snapshot.argtypes = [wt.DWORD, wt.DWORD]
k32.OpenProcess.restype = wt.HANDLE
k32.OpenProcess.argtypes = [wt.DWORD, wt.BOOL, wt.DWORD]
k32.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ctypes.POINTER(wt.DWORD)]

NO_WINDOW = 0x08000000
DETACHED = 0x00000008 | 0x00000200  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP


def _number(v):
    """有限の数値か数値の文字列なら float、それ以外（NaN・無限大を含む）は None。"""
    if isinstance(v, bool):
        return None
    try:
        if isinstance(v, (int, float)):
            n = float(v)
        elif isinstance(v, str):
            n = float(v.strip())
        else:
            return None
    except (ValueError, OverflowError):
        return None
    return n if math.isfinite(n) else None


def _color(v):
    """[R, G, B] か "#RRGGBB" を 0〜255 の整数3つに。読めなければ None。"""
    if isinstance(v, str):
        s = v.strip().lstrip("#")
        if len(s) == 6:
            try:
                return [int(s[i:i + 2], 16) for i in (0, 2, 4)]
            except ValueError:
                return None
        return None
    if isinstance(v, (list, tuple)) and len(v) == 3:
        nums = [_number(x) for x in v]
        if all(n is not None for n in nums):
            return [max(0, min(255, int(n))) for n in nums]
    return None


def _hhmm(v):
    """"H:MM" か "HH:MM" を "HH:MM" に。読めなければ None。"""
    if not isinstance(v, str):
        return None
    m = re.fullmatch(r"\s*(\d{1,2}):(\d{2})\s*", v)
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        return None
    return "%02d:%02d" % (int(m.group(1)), int(m.group(2)))


def lights_out(cfg, when):
    """連動オフか、夜の消灯の時間帯なら True。when は datetime。"""
    return not cfg.get("enabled", True) or night_now(cfg, when)


def night_now(cfg, when):
    """夜の消灯の時間帯（開始を含み、終了を含まない）なら True。連動のオン／オフには関係しない。"""
    night = cfg.get("night") or {}
    if not night.get("enabled"):
        return False
    to_min = lambda t: int(t[:2]) * 60 + int(t[3:])  # noqa: E731
    start, end = to_min(night["start"]), to_min(night["end"])
    now = when.hour * 60 + when.minute
    if start == end:
        return False
    if start < end:
        return start <= now < end
    return now >= start or now < end  # 日付をまたぐ


def load_config():
    """config.json を読み、型の違う値は補正するか既定値に戻す（Issue #3・#5）。"""
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    try:
        user = json.loads(CONFIG.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return cfg
    if not isinstance(user, dict):
        return cfg
    n = _number(user.get("lamps"))
    if n is not None:
        cfg["lamps"] = max(1, min(253, int(n)))  # 254 は消灯の区間の終わりに使う
    if isinstance(user.get("takeover"), bool):
        cfg["takeover"] = user["takeover"]
    n = _number(user.get("done_seconds"))
    if n is not None:
        cfg["done_seconds"] = max(0.0, n) if n != int(n) else max(0, int(n))
    if isinstance(user.get("synclight_exe"), str):
        cfg["synclight_exe"] = user["synclight_exe"]
    if isinstance(user.get("enabled"), bool):
        cfg["enabled"] = user["enabled"]
    night = user.get("night")
    if isinstance(night, dict):
        if isinstance(night.get("enabled"), bool):
            cfg["night"]["enabled"] = night["enabled"]
        for k in ("start", "end"):
            t = _hhmm(night.get(k))
            if t is not None:
                cfg["night"][k] = t
    colors = user.get("colors")
    if isinstance(colors, dict):
        for k in cfg["colors"]:
            c = _color(colors.get(k))
            if c is not None:
                cfg["colors"][k] = c
    for k, v in user.items():  # 知らないキー（debug など）はそのまま残す
        if k not in cfg:
            cfg[k] = v
    return cfg


k32.CreateFileW.restype = wt.HANDLE
k32.CreateFileW.argtypes = [wt.LPCWSTR, wt.DWORD, wt.DWORD, ctypes.c_void_p, wt.DWORD, wt.DWORD, wt.HANDLE]
k32.ReadFile.argtypes = [wt.HANDLE, ctypes.c_void_p, wt.DWORD, ctypes.POINTER(wt.DWORD), ctypes.c_void_p]
INVALID_HANDLE = wt.HANDLE(-1).value


def read_text_shared(path, limit=1 << 20):
    """ほかのプロセスが読んでいる最中でも置き換え・削除できるように開いて読む。

    Python の open() は削除の共有を許さないため、読んでいる間にフックの
    os.replace が PermissionError になる（Issue #1）。
    """
    h = k32.CreateFileW(str(path), 0x80000000, 0x7, None, 3, 0x80, None)  # GENERIC_READ, 共有 RWD, OPEN_EXISTING
    if h == INVALID_HANDLE or h is None:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        chunks, total = [], 0
        buf = ctypes.create_string_buffer(65536)
        while total < limit:
            n = wt.DWORD()
            if not k32.ReadFile(h, buf, len(buf), ctypes.byref(n), None):
                raise ctypes.WinError(ctypes.get_last_error())
            if n.value == 0:
                break
            chunks.append(buf.raw[:n.value]); total += n.value
        return b"".join(chunks).decode("utf-8-sig")
    finally:
        k32.CloseHandle(h)


INTERRUPT_MARK = "[Request interrupted by user"
_TAIL_BYTES = 256 * 1024
_interrupt_cache = {}


def transcript_interrupted(transcript):
    """会話の記録（jsonl）の最後の発言が Esc による中断の印なら、記録の更新時刻を返す。

    中断すると、最後の会話の行に [Request interrupted by user]（ツールの実行中は
    [Request interrupted by user for tool use]）が書かれ、そのあとは管理用の行だけになる。
    ツールの結果の中にこの文字列があるだけのものは中断と見なさない。
    """
    if not transcript:
        return None
    try:
        st = os.stat(transcript)
    except OSError:
        return None
    key = (transcript, st.st_mtime, st.st_size)
    if key in _interrupt_cache:
        return _interrupt_cache[key]
    result = None
    try:
        with open(transcript, "rb") as f:
            f.seek(max(0, st.st_size - _TAIL_BYTES))
            lines = f.read().decode("utf-8", "replace").splitlines()
    except OSError:
        lines = []
    for line in reversed(lines):
        try:
            e = json.loads(line)
        except ValueError:
            continue
        if not isinstance(e, dict) or e.get("type") not in ("user", "assistant"):
            continue  # 管理用の行は飛ばす
        if e.get("type") == "user":
            content = (e.get("message") or {}).get("content")
            if isinstance(content, str):
                text = content
            elif isinstance(content, list) and content and isinstance(content[0], dict)                     and content[0].get("type") == "text":
                text = str(content[0].get("text", ""))
            else:
                text = ""
            if text.startswith(INTERRUPT_MARK):
                result = st.st_mtime
        break  # 最後の発言だけを見る
    if len(_interrupt_cache) > 64:
        _interrupt_cache.clear()
    _interrupt_cache[key] = result
    return result


def save_config(cfg):
    HOME.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG.with_name(f"config.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, CONFIG)


def daemon_running():
    h = k32.OpenMutexW(0x00100000, False, MUTEX_NAME)  # SYNCHRONIZE
    if h:
        k32.CloseHandle(h)
        return True
    return False


def acquire_daemon_mutex():
    """常駐プログラムの多重起動防止。取れなければ None。"""
    ctypes.set_last_error(0)
    h = k32.CreateMutexW(None, False, MUTEX_NAME)
    if not h or ctypes.get_last_error() == 183:  # ERROR_ALREADY_EXISTS
        return None
    return h


# ---------- SyncLight プロセス ----------
class PROCESSENTRY32W(ctypes.Structure):
    _fields_ = [("dwSize", wt.DWORD), ("cntUsage", wt.DWORD), ("th32ProcessID", wt.DWORD),
                ("th32DefaultHeapID", ctypes.c_void_p), ("th32ModuleID", wt.DWORD),
                ("cntThreads", wt.DWORD), ("th32ParentProcessID", wt.DWORD),
                ("pcPriClassBase", ctypes.c_long), ("dwFlags", wt.DWORD),
                ("szExeFile", ctypes.c_wchar * 260)]


k32.Process32FirstW.argtypes = [wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
k32.Process32NextW.argtypes = [wt.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]


def synclight_pids():
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)  # TH32CS_SNAPPROCESS
    pids = []
    try:
        e = PROCESSENTRY32W(); e.dwSize = ctypes.sizeof(e)
        ok = k32.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            if e.szExeFile.lower() == SYNCLIGHT_EXE_NAME.lower():
                pids.append(e.th32ProcessID)
            ok = k32.Process32NextW(snap, ctypes.byref(e))
    finally:
        k32.CloseHandle(snap)
    return pids


def process_path(pid):
    h = k32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(1024); n = wt.DWORD(1024)
        return buf.value if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)) else ""
    finally:
        k32.CloseHandle(h)


def synclight_running():
    return bool(synclight_pids())


def kill_synclight():
    """SyncLightを終了し、実行ファイルのパスを返す。"""
    pids = synclight_pids()
    path = next((p for p in map(process_path, pids) if p), "")
    if pids:
        try:
            subprocess.run(["taskkill", "/F", "/T", "/IM", SYNCLIGHT_EXE_NAME],
                           capture_output=True, creationflags=NO_WINDOW, timeout=10)
        except (OSError, subprocess.SubprocessError):
            pass  # 管理者権限で動いている等。常駐側はSyncLightに譲る
    return path


def find_synclight_exe():
    """アンインストール情報（レジストリ）から SyncLight.exe の場所を探す。"""
    import winreg
    roots = [(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
             (winreg.HKEY_LOCAL_MACHINE, r"Software\Microsoft\Windows\CurrentVersion\Uninstall"),
             (winreg.HKEY_LOCAL_MACHINE, r"Software\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall")]
    for root, sub in roots:
        try:
            base = winreg.OpenKey(root, sub)
        except OSError:
            continue
        with base:
            for i in range(winreg.QueryInfoKey(base)[0]):
                try:
                    with winreg.OpenKey(base, winreg.EnumKey(base, i)) as k:
                        if "synclight" not in str(winreg.QueryValueEx(k, "DisplayName")[0]).lower():
                            continue
                        cands = []
                        for name in ("DisplayIcon", "InstallLocation"):
                            try:
                                cands.append(str(winreg.QueryValueEx(k, name)[0]))
                            except OSError:
                                pass
                except OSError:
                    continue
                for c in cands:
                    c = c.split(",")[0].strip().strip('"')
                    p = Path(c)
                    if p.is_dir():
                        p = p / SYNCLIGHT_EXE_NAME
                    if p.name.lower() == SYNCLIGHT_EXE_NAME.lower() and p.exists():
                        return str(p)
    return ""


def launch_synclight(path):
    """SyncLight を起動する。失敗しても例外は投げず、(成否, 内容) を返す。"""
    try:
        candidates = [p for p in (path, find_synclight_exe()) if p]
    except Exception:
        candidates = [path] if path else []
    error = f"SyncLight.exe が見つかりません（候補: {candidates}）"
    for p in candidates:
        if not Path(p).exists():
            continue
        try:
            # "--startup 1" はSyncLight自身の自動起動と同じ引数。ウィンドウを出さずトレイに常駐する
            subprocess.Popen([p, "--startup", "1"], cwd=str(Path(p).parent), creationflags=DETACHED,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, close_fds=True)
            return True, p
        except OSError as e:
            error = f"{p}: {e}"
    return False, error
