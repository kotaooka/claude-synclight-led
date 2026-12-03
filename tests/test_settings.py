"""設定画面の値と設定の変換、いまの状態の表示（SPEC.md）。画面そのものは開かない。"""
import datetime as dt
import json
import time
import unittest

from helpers import C, TempHomeTestCase
import claude_hook as H
import synclight_settings as S


class FormTest(TempHomeTestCase):
    def test_round_trip_keeps_everything(self):
        cfg = C.load_config()
        self.assertEqual(S.apply_form(cfg, S.form_values(cfg)), cfg)

    def test_other_keys_are_kept(self):
        C.CONFIG.write_text(json.dumps({"synclight_exe": r"C:\SL\SyncLight.exe", "debug": True}),
                            encoding="utf-8")
        cfg = C.load_config()
        form = S.form_values(cfg)
        form["enabled"] = False
        new = S.apply_form(cfg, form)
        self.assertEqual(new["synclight_exe"], r"C:\SL\SyncLight.exe")
        self.assertIs(new["debug"], True)
        self.assertIs(new["enabled"], False)
        self.assertIs(cfg["enabled"], True)  # 元の設定は変えない

    def test_values_are_written_and_read_back(self):
        cfg = C.load_config()
        form = S.form_values(cfg)
        form.update(night_enabled=True, start="22:30", end="06:00", done_seconds=" 90 ", lamps="60",
                    takeover=True)
        form["colors"]["working"] = "#ff0000"
        C.save_config(S.apply_form(cfg, form))
        got = C.load_config()
        self.assertEqual(got["night"], {"enabled": True, "start": "22:30", "end": "06:00"})
        self.assertEqual((got["done_seconds"], got["lamps"], got["takeover"]), (90, 60, True))
        self.assertEqual(got["colors"]["working"], [255, 0, 0])

    def test_bad_numbers_are_rejected(self):
        cfg = C.load_config()
        for key, bad in (("lamps", "0"), ("lamps", "254"), ("lamps", "abc"), ("lamps", "1.5"),
                         ("done_seconds", "-1"), ("done_seconds", ""), ("done_seconds", "nan")):
            form = S.form_values(cfg)
            form[key] = bad
            with self.assertRaises(ValueError, msg=(key, bad)):
                S.apply_form(cfg, form)

    def test_values_load_config_accepts_round_trip_unchanged(self):
        # 画面を開いて何も変えずに閉じても「保存しますか？」と聞かない（レビューの指摘 1）
        C.CONFIG.write_text(json.dumps({"done_seconds": 0.5, "night": {"start": "23:15"}}), encoding="utf-8")
        cfg = C.load_config()
        self.assertFalse(S.has_changes(cfg, S.form_values(cfg)))
        C.CONFIG.write_text(json.dumps({"done_seconds": 100000}), encoding="utf-8")
        cfg = C.load_config()
        self.assertFalse(S.has_changes(cfg, S.form_values(cfg)))
        form = S.form_values(cfg)
        form["lamps"] = "60"
        self.assertTrue(S.has_changes(cfg, form))
        form["lamps"] = "abc"
        self.assertTrue(S.has_changes(cfg, form))  # 読めない値も「変更あり」として保存時に知らせる

    def test_time_choices_include_off_grid_value(self):
        self.assertEqual(S.time_choices("23:15")[:2], ["00:00", "00:30"])
        self.assertIn("23:15", S.time_choices("23:15"))
        self.assertEqual(S.time_choices("23:15"), sorted(S.time_choices("23:15")))
        self.assertEqual(S.time_choices("23:00"), S.TIMES)

    def test_default_colors(self):
        self.assertEqual(S.default_colors(), {"working": "#ff5a14", "waiting": "#ffc800",
                                              "done": "#00c83c", "idle": "#000028"})

    def test_time_choices(self):
        self.assertEqual(len(S.TIMES), 48)
        self.assertEqual((S.TIMES[0], S.TIMES[1], S.TIMES[-1]), ("00:00", "00:30", "23:30"))


class WakeDaemonTest(TempHomeTestCase):
    """保存したとき、セッションがあるのに常駐プログラムが止まっていたら起こす（すぐ反映するため）。"""

    def wake(self):
        started = []
        S.wake_daemon(time.time(), start=lambda: started.append(1))
        return len(started)

    def test_starts_when_sessions_exist(self):
        H.write_state(C.SESSIONS / "a.json", "idle")
        self.assertEqual(self.wake(), 1)

    def test_does_nothing_without_sessions(self):
        self.assertEqual(self.wake(), 0)

    def test_start_failure_is_not_fatal(self):
        H.write_state(C.SESSIONS / "a.json", "idle")

        def boom():
            raise OSError("no powershell")
        S.wake_daemon(time.time(), start=boom)  # 例外で保存を止めない


class StatusTest(unittest.TestCase):
    def cfg(self, **kw):
        cfg = json.loads(json.dumps(C.DEFAULT_CONFIG))
        cfg.update(kw)
        return cfg

    def test_states(self):
        noon = dt.datetime(2026, 12, 3, 12, 0)
        self.assertEqual(S.status(self.cfg(), "working", noon), ("作業中", "#ff5a14"))
        self.assertEqual(S.status(self.cfg(), "off", noon)[1], None)
        self.assertIn("連動オフ", S.status(self.cfg(enabled=False), "waiting", noon)[0])
        night = self.cfg(night={"enabled": True, "start": "23:00", "end": "07:00"})
        self.assertIn("23:00〜07:00", S.status(night, "waiting", dt.datetime(2026, 12, 3, 2, 0))[0])
        self.assertEqual(S.status(night, "waiting", noon)[0], "許可待ち")
        both = self.cfg(enabled=False, night={"enabled": True, "start": "23:00", "end": "07:00"})
        self.assertIn("夜の消灯中", S.status(both, "off", dt.datetime(2026, 12, 3, 2, 0))[0])


if __name__ == "__main__":
    unittest.main()
