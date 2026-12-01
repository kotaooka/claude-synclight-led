"""Claude Code の状態をLEDに描画し続ける常駐プログラム。

フック (claude_hook.py) が sessions/<session_id>.json に状態を書き、
ここで全セッションをまとめて 待ち > 作業中 > 完了 > 待機 の優先順で表示する。
  作業中: オレンジがゆっくり明暗   待ち: 黄の点滅
  完了: 緑（done_seconds 秒）→ 待機: うす青   セッションなし: 消灯して終了
"""
import json
import math
import os
import sys
import time
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import slcommon as C  # noqa: E402
import synclight_led as L  # noqa: E402

FPS = 30
STALE_WORKING = 30 * 60      # この秒数イベントがない作業中/待ちは止まったとみなす
STALE_SESSION = 12 * 3600    # この秒数更新のないセッションは削除
EXIT_AFTER_OFF = 60          # 何もない状態がこの秒数続いたら終了


def log(msg):
    try:
        C.HOME.mkdir(parents=True, exist_ok=True)
        with open(C.LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + msg + "\n")
    except OSError:
        pass


class SessionReader:
    """セッションの状態ファイルを読む。一時的に読めないファイルは直前の値を使う。"""

    def __init__(self):
        self.cache = {}

    def read(self, now):
        out, seen = [], set()
        for p in C.SESSIONS.glob("*.json"):
            seen.add(p.name)
            try:
                s = json.loads(C.read_text_shared(p))
                if not isinstance(s, dict) or "state" not in s:
                    raise ValueError("bad session")
                self.cache[p.name] = s
            except (OSError, ValueError):
                s = self.cache.get(p.name)
                if s is None:
                    continue
            if now - _num(s.get("ts"), 0) > STALE_SESSION:
                p.unlink(missing_ok=True)
                self.cache.pop(p.name, None)
                continue
            out.append(s)
        for name in list(self.cache):
            if name not in seen:
                del self.cache[name]
        return out


def _num(v, default):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else default


INTERRUPT_MARK = "[Request interrupted by user"
TAIL_BYTES = 256 * 1024
_interrupt_cache = {}


def interrupted_at(transcript, since):
    """会話の記録の最後の発言が Esc による中断の印なら、記録の更新時刻を返す（Issue #2）。

    Esc で中断しても Stop フックは呼ばれないため、記録から判断する。
    記録が since（フックが最後に書いた時刻）より古ければ中断とは見なさない。
    """
    if not transcript:
        return None
    try:
        st = os.stat(transcript)
    except OSError:
        return None
    if st.st_mtime < since:
        return None
    key = (transcript, st.st_mtime, st.st_size)
    if key in _interrupt_cache:
        return _interrupt_cache[key]
    result = None
    try:
        with open(transcript, "rb") as f:
            f.seek(max(0, st.st_size - TAIL_BYTES))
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
        content = (e.get("message") or {}).get("content")
        if e.get("type") == "user":
            if isinstance(content, str):
                text = content
            elif isinstance(content, list) and content and isinstance(content[0], dict) \
                    and content[0].get("type") == "text":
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


def resolve_interrupt(s):
    """中断された作業中・許可待ちのセッションを「完了」として扱った写しを返す。"""
    if s.get("state") not in ("working", "waiting"):
        return s
    t = interrupted_at(s.get("transcript"), since=_num(s.get("ts"), 0))
    if t is None:
        return s
    return dict(s, state="done", ts=t)


_reader = SessionReader()


def read_sessions(now):
    return _reader.read(now)


def overall_state(sessions, now, cfg):
    fresh = lambda s: now - s.get("ts", 0) < STALE_WORKING  # noqa: E731
    if any(s["state"] == "waiting" and fresh(s) for s in sessions):
        return "waiting"
    if any(s["state"] == "working" and fresh(s) for s in sessions):
        return "working"
    if any(s["state"] == "done" and now - s.get("ts", 0) < cfg["done_seconds"] for s in sessions):
        return "done"
    return "idle" if sessions else "off"


def render(state, t, cfg):
    c = cfg["colors"]
    if state == "working":
        k = 0.3 + 0.7 * (0.5 + 0.5 * math.sin(2 * math.pi * t / 2.4))
        return tuple(v * k for v in c["working"])
    if state == "waiting":
        return tuple(c["waiting"]) if (t % 0.9) < 0.55 else (0, 0, 0)
    if state in ("done", "idle"):
        return tuple(c[state])
    return (0, 0, 0)


class Daemon:
    """ループの 1 回分（step）を持つ。LED と SyncLight の操作はテストで差し替えられる。"""

    def __init__(self, device_factory=None, sleep=time.sleep):
        self.device_factory = device_factory or L.Device
        self.sleep = sleep
        self.cfg = C.load_config()
        self.cfg_time = 0.0
        self.dev = None
        self.last_rgb, self.last_send = None, 0.0
        self.off_since = None
        self.last_error = ("", 0.0)
        self.kill_failed = False
        # 自分（または前に動いていた常駐プログラム）が終了させたSyncLightのパス
        try:
            self.killed_path = C.KILLED_MARK.read_text(encoding="utf-8").strip()
        except OSError:
            self.killed_path = ""
        if self.killed_path:
            log(f"前回終了させたSyncLightを引き継ぎ: {self.killed_path}")

    def render(self, state, t):
        return render(state, t, self.cfg)

    def step(self, now):
        """1 回分の処理。次までの待ち秒数を返す。終了してよければ None。"""
        if now - self.cfg_time > 5:
            self.cfg, self.cfg_time = C.load_config(), now
        if self.dev is None:
            self.dev = self.device_factory(self.cfg["lamps"])
        elif self.dev.lamps != self.cfg["lamps"]:  # 設定の灯数の変更を反映する（Issue #5）
            self.dev.lamps = self.cfg["lamps"]
            self.last_rgb = None
        sessions = [resolve_interrupt(s) for s in read_sessions(now)]
        state = overall_state(sessions, now, self.cfg)
        active = state in ("working", "waiting", "done")

        # ---- SyncLight との共存 ----
        running = C.synclight_running()
        if not running:
            self.kill_failed = False  # 次に起動されたら、また終了を試してよい
        if self.cfg["takeover"] and active and running and not self.kill_failed:
            path = C.kill_synclight()
            self.sleep(1.0)
            if C.synclight_running():
                # 管理者として実行されている等で終了できない。何度も試さずに譲る（Issue #4）
                self.kill_failed = True
                log(f"SyncLightを終了できませんでした（動いている間はLEDを譲ります）: {path}")
            else:
                self.killed_path = path or self.cfg.get("synclight_exe") or self.killed_path or "?"
                C.KILLED_MARK.write_text(self.killed_path, encoding="utf-8")
                if path and path != self.cfg.get("synclight_exe"):
                    self.cfg["synclight_exe"] = path
                    C.save_config({k: v for k, v in self.cfg.items()})
                log(f"SyncLightを終了: {path}")
            self.last_rgb = None
        if self.killed_path and not active:  # 完了表示が終わったらすぐSyncLightに戻す
            self.dev.close()
            ok, info = C.launch_synclight(self.cfg.get("synclight_exe") or self.killed_path)
            log(f"SyncLightを再起動: {info}" if ok else f"SyncLightを起動できませんでした: {info}")
            self.killed_path = ""  # 失敗しても何度も試さない
            C.KILLED_MARK.unlink(missing_ok=True)

        if C.synclight_running():  # SyncLightが動いている間はLEDを譲る
            self.dev.close()
            self.last_rgb = None
        else:
            rgb = tuple(int(v) for v in self.render(state, now))
            if rgb != self.last_rgb or now - self.last_send > 3:
                try:
                    self.dev.color(rgb)
                    self.last_rgb, self.last_send = rgb, now
                except Exception as e:  # 抜けている等。少し待って再試行
                    log(f"送信失敗: {e}")
                    self.sleep(2)

        if state == "off" and not self.killed_path:
            self.off_since = self.off_since or now
            if now - self.off_since > EXIT_AFTER_OFF:
                return None
        else:
            self.off_since = None
        return 1 / FPS if state in ("working", "waiting") else 0.25

    def safe_step(self, now):
        """想定外の例外でも落ちずに記録して続ける（Issue #3）。同じエラーは 1 分に 1 回だけ記録する。"""
        try:
            return self.step(now)
        except Exception as e:
            msg = f"{type(e).__name__}: {e}"
            if msg != self.last_error[0] or now - self.last_error[1] > 60:
                log("想定外のエラー（続行します）: " + traceback.format_exc().strip())
                self.last_error = (msg, now)
            return 1.0

    def confirm_exit(self, now):
        """終了してよいか最後に確かめる。終了を決めた直後に来たセッションがあれば取りやめる（Issue #9）。

        終了するまでは多重起動防止のミューテックスを持っているので、その間に来たフックは
        常駐プログラムを起動しない。ここで読み直せば、そのセッションを取りこぼさない。
        """
        if read_sessions(now):
            self.off_since = None
            log("終了の直前に新しいセッションが来たので続けます")
            return False
        return True

    def shutdown(self):
        """終了時の後片付け。LED を消し、終了させた SyncLight を起動し直す。"""
        if self.dev and not C.synclight_running():
            try:
                self.dev.color((0, 0, 0))
            except Exception:
                pass
            self.dev.close()
        if self.killed_path:
            ok, info = C.launch_synclight(self.cfg.get("synclight_exe") or self.killed_path)
            log(f"SyncLightを再起動: {info}" if ok else f"SyncLightを起動できませんでした: {info}")
            C.KILLED_MARK.unlink(missing_ok=True)


def main():
    mutex = C.acquire_daemon_mutex()
    if mutex is None:
        return 0  # すでに動いている
    C.STOP_FLAG.unlink(missing_ok=True)
    log("start")
    try:
        d = Daemon()
    except Exception:  # 想定外の設定などで作れないときも、記録して終わる（Issue #3）
        log("起動できませんでした: " + traceback.format_exc().strip())
        return 1
    try:
        while not C.STOP_FLAG.exists():
            delay = d.safe_step(time.time())
            if delay is None:
                if d.confirm_exit(time.time()):
                    break
                delay = 0.25
            time.sleep(delay)
    finally:
        try:
            d.shutdown()
        finally:
            C.STOP_FLAG.unlink(missing_ok=True)
            log("exit")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        log(traceback.format_exc())
        raise
