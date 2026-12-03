"""Claude 連動のオン／オフと夜の消灯（SPEC.md）。"""
import datetime as dt
import json
import time
import unittest

from helpers import C, FakeDevice, TempHomeTestCase
import claude_hook as H
import synclight_daemon as D
from test_config_and_loop import make_daemon


def at(hhmm):
    h, m = map(int, hhmm.split(":"))
    return dt.datetime(2026, 12, 3, h, m)


class NightConfigTest(TempHomeTestCase):
    def write(self, obj):
        C.CONFIG.write_text(json.dumps(obj), encoding="utf-8")

    def test_defaults(self):
        cfg = C.load_config()
        self.assertIs(cfg["enabled"], True)
        self.assertEqual(cfg["night"], {"enabled": False, "start": "23:00", "end": "07:00"})

    def test_valid_values_are_read(self):
        self.write({"enabled": False, "night": {"enabled": True, "start": "22:30", "end": "6:00"}})
        cfg = C.load_config()
        self.assertIs(cfg["enabled"], False)
        self.assertEqual(cfg["night"], {"enabled": True, "start": "22:30", "end": "06:00"})

    def test_wrong_types_fall_back(self):
        self.write({"enabled": "no", "night": {"enabled": 1, "start": "25:00", "end": 7}})
        cfg = C.load_config()
        self.assertIs(cfg["enabled"], True)
        self.assertEqual(cfg["night"], C.DEFAULT_CONFIG["night"])
        for bad in ("7時", "07:60", "", "-1:00", "12:5x", None, [23, 0]):
            self.write({"night": {"enabled": True, "start": bad}})
            self.assertEqual(C.load_config()["night"]["start"], "23:00", bad)

    def test_night_not_object(self):
        self.write({"night": "always"})
        self.assertEqual(C.load_config()["night"], C.DEFAULT_CONFIG["night"])


class InNightTest(unittest.TestCase):
    """時間帯の判定。開始は含み、終了は含まない。"""

    def night(self, start, end, enabled=True):
        return {"enabled": True, "night": {"enabled": enabled, "start": start, "end": end}}

    def test_table(self):
        # (開始, 終了, 時刻, 消灯か) を手で決めた表
        table = [
            ("23:00", "07:00", "22:59", False),
            ("23:00", "07:00", "23:00", True),
            ("23:00", "07:00", "00:00", True),
            ("23:00", "07:00", "06:59", True),
            ("23:00", "07:00", "07:00", False),
            ("23:00", "07:00", "12:00", False),
            ("01:00", "05:30", "00:59", False),
            ("01:00", "05:30", "01:00", True),
            ("01:00", "05:30", "05:29", True),
            ("01:00", "05:30", "05:30", False),
            ("08:00", "08:00", "08:00", False),  # 開始＝終了は消灯しない
            ("08:00", "08:00", "20:00", False),
        ]
        for start, end, now, want in table:
            self.assertIs(C.lights_out(self.night(start, end), at(now)), want, (start, end, now))

    def test_night_disabled(self):
        self.assertIs(C.lights_out(self.night("00:00", "23:59", enabled=False), at("12:00")), False)

    def test_link_off_is_always_out(self):
        cfg = {"enabled": False, "night": {"enabled": False, "start": "23:00", "end": "07:00"}}
        self.assertIs(C.lights_out(cfg, at("12:00")), True)


class DaemonBlackoutTest(TempHomeTestCase):
    """消灯中は黒を送り、SyncLight アプリを終了させない。"""

    def config(self, **kw):
        C.CONFIG.write_text(json.dumps(kw), encoding="utf-8")

    def test_link_off_sends_black_while_working_and_waiting(self):
        self.config(enabled=False)
        d, w = make_daemon(self)
        now = time.time()
        for state in ("working", "waiting", "done", "idle"):
            H.write_state(C.SESSIONS / "a.json", state)
            d.safe_step(now)
            self.assertEqual(d.dev.colors[-1], (0, 0, 0), state)
            now += 4  # 同じ色でも 3 秒ごとに送り直す

    def test_night_sends_black(self):
        n = dt.datetime.now()
        start = n.replace(minute=0).strftime("%H:%M")
        end = (n.replace(minute=0) + dt.timedelta(hours=2)).strftime("%H:%M")
        self.config(night={"enabled": True, "start": start, "end": end})
        d, w = make_daemon(self)
        H.write_state(C.SESSIONS / "a.json", "working")  # 作業中は明滅しても黒にはならない
        d.safe_step(time.time())
        self.assertEqual(d.dev.colors, [(0, 0, 0)])

    def test_takeover_does_not_kill_synclight_while_out(self):
        self.config(enabled=False, takeover=True)
        d, w = make_daemon(self, running=True)
        H.write_state(C.SESSIONS / "a.json", "working")
        d.safe_step(time.time())
        self.assertEqual(w.kills, 0)

    def test_killed_synclight_is_relaunched_when_lights_go_out(self):
        self.config(takeover=True)
        d, w = make_daemon(self, running=True)
        H.write_state(C.SESSIONS / "a.json", "working")
        now = time.time()
        d.safe_step(now)
        self.assertEqual(w.kills, 1)
        self.config(enabled=False, takeover=True)
        d.safe_step(now + 6)  # 設定は 5 秒ごとに読み直す
        self.assertEqual(len(w.launches), 1)

    def test_daemon_does_not_overwrite_settings_saved_meanwhile(self):
        # 設定画面で保存した直後に SyncLight を終了させても、保存した設定を古い値で戻さない（レビューの指摘 2）
        self.config(takeover=True)
        d, w = make_daemon(self, running=True)
        now = time.time()
        d.safe_step(now)  # ここで設定を読む。次に読み直すのは 5 秒後
        cfg = C.load_config()
        cfg["night"] = {"enabled": True, "start": "01:00", "end": "02:00"}
        cfg["colors"]["working"] = [1, 2, 3]
        C.save_config(cfg)  # 常駐プログラムはまだ読み直していない
        H.write_state(C.SESSIONS / "a.json", "working")
        d.safe_step(now + 1)
        self.assertEqual(w.kills, 1)
        got = C.load_config()
        self.assertEqual(got["night"]["start"], "01:00")
        self.assertEqual(got["colors"]["working"], [1, 2, 3])
        self.assertEqual(got["synclight_exe"], r"C:\SyncLight\SyncLight.exe")

    def night_daemon(self, running=True):
        self.config(takeover=True, night={"enabled": True, "start": "23:00", "end": "07:00"})
        return make_daemon(self, running=running)

    def test_night_with_takeover_closes_synclight_even_when_idle(self):
        # 夜は SyncLight アプリも止めて真っ暗にする（ユーザーの手元で、アプリが光ったままだった）
        d, w = self.night_daemon()
        H.write_state(C.SESSIONS / "a.json", "idle")
        night = dt.datetime(2026, 12, 3, 23, 30).timestamp()
        d.safe_step(night)
        self.assertEqual(w.kills, 1)
        self.assertEqual(d.dev.colors[-1], (0, 0, 0))
        for i in range(1, 5):  # 夜の間は起動し直さない
            d.safe_step(night + i * 600)
        self.assertEqual(w.launches, [])
        morning = dt.datetime(2026, 12, 4, 7, 0).timestamp()
        d.safe_step(morning)  # 終了時刻になったら起動し直す
        self.assertEqual(len(w.launches), 1)

    def test_night_keeps_daemon_alive_until_morning(self):
        d, w = self.night_daemon()
        night = dt.datetime(2026, 12, 3, 23, 30).timestamp()
        d.safe_step(night)  # セッションが無くても、動いている間に夜になればアプリを止める
        self.assertEqual(w.kills, 1)
        self.assertIsNotNone(d.safe_step(night + D.EXIT_AFTER_OFF + 1))  # 朝に起動し直すまで終わらない
        morning = dt.datetime(2026, 12, 4, 7, 0).timestamp()
        d.safe_step(morning)
        self.assertEqual(len(w.launches), 1)

    def test_night_without_takeover_leaves_synclight_alone(self):
        self.config(night={"enabled": True, "start": "23:00", "end": "07:00"})
        d, w = make_daemon(self, running=True)
        H.write_state(C.SESSIONS / "a.json", "working")
        d.safe_step(dt.datetime(2026, 12, 3, 23, 30).timestamp())
        self.assertEqual(w.kills, 0)

    def test_night_applies_even_with_link_off(self):
        self.config(enabled=False, takeover=True, night={"enabled": True, "start": "23:00", "end": "07:00"})
        d, w = make_daemon(self, running=True)
        d.safe_step(dt.datetime(2026, 12, 3, 23, 30).timestamp())
        self.assertEqual(w.kills, 1)

    def test_daemon_still_exits_without_sessions(self):
        self.config(enabled=False)
        d, w = make_daemon(self)
        now = time.time()
        self.assertIsNotNone(d.safe_step(now))
        self.assertIsNone(d.safe_step(now + D.EXIT_AFTER_OFF + 1))

    def test_link_on_still_lights(self):
        d, w = make_daemon(self)
        H.write_state(C.SESSIONS / "a.json", "done")
        d.safe_step(time.time())
        self.assertEqual(list(d.dev.colors[-1]), C.DEFAULT_CONFIG["colors"]["done"])


if __name__ == "__main__":
    unittest.main()
