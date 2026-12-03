"""設定画面の値と設定の変換、いまの状態の表示（SPEC.md）。画面そのものは開かない。"""
import datetime as dt
import json
import unittest

from helpers import C, TempHomeTestCase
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
                         ("done_seconds", "-1"), ("done_seconds", "")):
            form = S.form_values(cfg)
            form[key] = bad
            with self.assertRaises(ValueError, msg=(key, bad)):
                S.apply_form(cfg, form)

    def test_time_choices(self):
        self.assertEqual(len(S.TIMES), 48)
        self.assertEqual((S.TIMES[0], S.TIMES[1], S.TIMES[-1]), ("00:00", "00:30", "23:30"))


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


if __name__ == "__main__":
    unittest.main()
