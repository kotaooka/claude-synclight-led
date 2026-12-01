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
        self.assertIsNotNone(delay)          # 終了しない
        self.assertIn("boom", C.LOG.read_text(encoding="utf-8"))

    def test_bad_color_in_config_does_not_crash(self):
        C.CONFIG.write_text(json.dumps({"colors": {"working": "#00ff00"}}), encoding="utf-8")
        d, w = make_daemon(self)
        H.write_state(C.SESSIONS / "a.json", "working")
        d.safe_step(time.time())
        self.assertTrue(d.dev.colors)
        r, g, b = d.dev.colors[-1]
        self.assertEqual((r, b), (0, 0))


if __name__ == "__main__":
    unittest.main()
