"""#3 設定の誤りを補い、想定外の例外で常駐プログラムが落ちないこと。"""
import json
import time
import unittest

from helpers import C, FakeDevice, TempHomeTestCase
import claude_hook as H
import synclight_daemon as D


class LoadConfigTest(TempHomeTestCase):
    def write(self, obj):
        C.CONFIG.write_text(obj if isinstance(obj, str) else json.dumps(obj), encoding="utf-8")

    def test_wrong_types_fall_back_or_are_coerced(self):
        self.write({"lamps": "x", "takeover": "yes", "done_seconds": "90",
                    "colors": {"working": "#ff0000", "waiting": "zzz", "done": [1, 2], "idle": [0, 0, 300]}})
        cfg = C.load_config()
        self.assertEqual(cfg["lamps"], 54)
        self.assertIs(cfg["takeover"], False)
        self.assertEqual(cfg["done_seconds"], 90)
        self.assertEqual(cfg["colors"]["working"], [255, 0, 0])
        self.assertEqual(cfg["colors"]["waiting"], C.DEFAULT_CONFIG["colors"]["waiting"])
        self.assertEqual(cfg["colors"]["done"], C.DEFAULT_CONFIG["colors"]["done"])
        self.assertEqual(cfg["colors"]["idle"], [0, 0, 255])

    def test_non_object_json_gives_defaults(self):
        for text in ("[]", '"x"', "{broken", "\ufeff{}"):
            self.write(text)
            self.assertEqual(C.load_config(), C.DEFAULT_CONFIG, text)

    def test_non_finite_numbers_fall_back(self):
        for text in ('{"done_seconds": "inf"}', '{"lamps": NaN}', '{"done_seconds": 1e400}',
                     '{"lamps": -Infinity}', '{"colors": {"working": [1e999, 0, 0]}}'):
            self.write(text)
            self.assertEqual(C.load_config(), C.DEFAULT_CONFIG, text)

    def test_colors_not_object(self):
        self.write({"colors": "red", "done_seconds": -5})
        cfg = C.load_config()
        self.assertEqual(cfg["colors"], C.DEFAULT_CONFIG["colors"])
        self.assertEqual(cfg["done_seconds"], 0)


class FakeWorld:
    """SyncLight の操作を記録するだけの偽物。"""

    def __init__(self, running=False):
        self.running = running
        self.kills = 0
        self.launches = []

    def install(self, test):
        for name, fn in (("synclight_running", lambda: self.running),
                         ("kill_synclight", self.kill),
                         ("launch_synclight", self.launch)):
            old = getattr(C, name)
            setattr(C, name, fn)
            test.addCleanup(setattr, C, name, old)

    def kill(self):
        self.kills += 1
        self.running = False
        return r"C:\SyncLight\SyncLight.exe"

    def launch(self, path):
        self.launches.append(path)
        self.running = True
        return True, path


def make_daemon(test, **world):
    w = FakeWorld(**world)
    w.install(test)
    d = D.Daemon(device_factory=FakeDevice, sleep=lambda s: None)
    return d, w


class LoopGuardTest(TempHomeTestCase):
    def test_unexpected_error_is_logged_and_loop_continues(self):
        d, w = make_daemon(self)
        H.write_state(C.SESSIONS / "a.json", "working")

        def boom(*a, **k):
            raise RuntimeError("boom")
        d.render = boom
        delay = d.safe_step(time.time())
        self.assertIsNotNone(delay)
        self.assertIn("boom", C.LOG.read_text(encoding="utf-8"))

    def test_bad_color_in_config_does_not_crash(self):
        C.CONFIG.write_text(json.dumps({"colors": {"working": "#00ff00"}}), encoding="utf-8")
        d, w = make_daemon(self)
        H.write_state(C.SESSIONS / "a.json", "working")
        d.safe_step(time.time())
        self.assertTrue(d.dev.colors)
        r, g, b = d.dev.colors[-1]
        self.assertEqual((r, b), (0, 0))


class StubbornSyncLight(FakeWorld):
    """管理者として実行されていて、終了させられない SyncLight。"""

    def kill(self):
        self.kills += 1
        return r"C:\SyncLight\SyncLight.exe"


class KillFailureTest(TempHomeTestCase):
    """#4 SyncLight を終了できないとき、何度も試さずに譲ること。"""

    def test_kill_failure_is_tried_once_and_yields(self):
        C.CONFIG.write_text(json.dumps({"takeover": True}), encoding="utf-8")
        w = StubbornSyncLight(running=True)
        w.install(self)
        d = D.Daemon(device_factory=FakeDevice, sleep=lambda s: None)
        H.write_state(C.SESSIONS / "a.json", "working")
        now = time.time()
        for i in range(10):
            d.safe_step(now + i * 0.1)
        self.assertEqual(w.kills, 1)
        self.assertFalse(C.KILLED_MARK.exists())
        self.assertEqual(d.dev.colors, [])
        log = C.LOG.read_text(encoding="utf-8")
        self.assertEqual(log.count("終了できませんでした"), 1)
        H.write_state(C.SESSIONS / "a.json", "idle")
        d.safe_step(now + 5)
        self.assertEqual(w.launches, [])

    def test_kill_success_still_works(self):
        C.CONFIG.write_text(json.dumps({"takeover": True}), encoding="utf-8")
        d, w = make_daemon(self, running=True)
        H.write_state(C.SESSIONS / "a.json", "working")
        now = time.time()
        d.safe_step(now)
        self.assertEqual(w.kills, 1)
        self.assertTrue(C.KILLED_MARK.exists())
        H.write_state(C.SESSIONS / "a.json", "idle")
        d.safe_step(now + 1)
        self.assertEqual(len(w.launches), 1)
        self.assertFalse(C.KILLED_MARK.exists())


class LampsTest(TempHomeTestCase):
    """#5 灯数の変更が反映され、範囲外の値は補正されること。"""

    def test_lamps_out_of_range_are_clamped(self):
        for raw, want in ((300, 253), (30.7, 30), ("12", 12), (0, 1), (-4, 1)):
            C.CONFIG.write_text(json.dumps({"lamps": raw}), encoding="utf-8")
            self.assertEqual(C.load_config()["lamps"], want, raw)

    def test_lamps_change_applies_on_reload(self):
        d, w = make_daemon(self)
        H.write_state(C.SESSIONS / "a.json", "working")
        now = time.time()
        d.safe_step(now)
        self.assertEqual(d.dev.lamps, 54)
        C.CONFIG.write_text(json.dumps({"lamps": 30}), encoding="utf-8")
        d.safe_step(now + 6)
        self.assertEqual(d.dev.lamps, 30)


class ExitRaceTest(TempHomeTestCase):
    """#9 終了を決めた直後に来たセッションがあれば、終了を取りやめること。"""

    def test_exit_after_off_period_unless_a_session_arrives(self):
        d, w = make_daemon(self)
        now = time.time()
        self.assertIsNotNone(d.safe_step(now))
        self.assertIsNone(d.safe_step(now + D.EXIT_AFTER_OFF + 1))
        self.assertTrue(d.confirm_exit(now + D.EXIT_AFTER_OFF + 1))
        H.write_state(C.SESSIONS / "new.json", "idle")
        self.assertFalse(d.confirm_exit(now + D.EXIT_AFTER_OFF + 2))
        self.assertIsNotNone(d.safe_step(now + D.EXIT_AFTER_OFF + 3))


class SlowSyncLight(FakeWorld):
    """終了まで少し時間がかかる SyncLight（終了後、2 回確かめるまでは動いて見える）。"""

    def __init__(self):
        super().__init__(running=True)
        self.left = None

    def is_running(self):
        if self.left is None:
            return self.running
        self.left -= 1
        if self.left <= 0:
            self.running = False
        return self.running

    def install(self, test):
        super().install(test)
        C.synclight_running = self.is_running

    def kill(self):
        self.kills += 1
        self.left = 3
        return r"C:\SyncLight\SyncLight.exe"


class KillTimingTest(TempHomeTestCase):
    """#4 終了に時間がかかっても成功と見なし、失敗したら時間をおいてもう一度試す。"""

    def setUp(self):
        super().setUp()
        C.CONFIG.write_text(json.dumps({"takeover": True}), encoding="utf-8")
        H.write_state(C.SESSIONS / "a.json", "working")

    def test_slow_kill_counts_as_success(self):
        w = SlowSyncLight()
        w.install(self)
        d = D.Daemon(device_factory=FakeDevice, sleep=lambda s: None)
        d.safe_step(time.time())
        self.assertEqual(w.kills, 1)
        self.assertTrue(C.KILLED_MARK.exists())

    def test_failed_kill_is_retried_after_cooldown(self):
        w = StubbornSyncLight(running=True)
        w.install(self)
        d = D.Daemon(device_factory=FakeDevice, sleep=lambda s: None)
        now = time.time()
        d.safe_step(now)
        H.write_state(C.SESSIONS / "a.json", "working")
        d.safe_step(now + D.KILL_RETRY_AFTER - 1)
        self.assertEqual(w.kills, 1)
        d.safe_step(now + D.KILL_RETRY_AFTER + 1)
        self.assertEqual(w.kills, 2)


class LeftoverMarkTest(TempHomeTestCase):
    """SyncLight がすでに動いていれば、印が残っていても二重に起動しないこと（二重起動するとウィンドウが出る）。"""

    def setUp(self):
        super().setUp()
        C.CONFIG.write_text(json.dumps({"takeover": True}), encoding="utf-8")
        C.KILLED_MARK.write_text(r"C:\SyncLight\SyncLight.exe", encoding="utf-8")

    def test_running_synclight_is_not_launched_again(self):
        d, w = make_daemon(self, running=True)
        H.write_state(C.SESSIONS / "a.json", "idle")
        d.safe_step(time.time())
        self.assertEqual(w.launches, [])
        self.assertEqual(w.kills, 0)
        self.assertFalse(C.KILLED_MARK.exists())
        self.assertEqual(d.killed_path, "")

    def test_stopped_synclight_is_launched(self):
        d, w = make_daemon(self, running=False)
        H.write_state(C.SESSIONS / "a.json", "idle")
        d.safe_step(time.time())
        self.assertEqual(len(w.launches), 1)
        self.assertFalse(C.KILLED_MARK.exists())

    def test_shutdown_does_not_launch_running_synclight(self):
        d, w = make_daemon(self, running=True)
        d.shutdown()
        self.assertEqual(w.launches, [])
        self.assertFalse(C.KILLED_MARK.exists())

    def test_shutdown_launches_stopped_synclight(self):
        d, w = make_daemon(self, running=False)
        d.shutdown()
        self.assertEqual(len(w.launches), 1)
        self.assertFalse(C.KILLED_MARK.exists())


if __name__ == "__main__":
    unittest.main()
