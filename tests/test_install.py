"""#6・#7 インストーラーが利用者の settings.json を壊さないこと。"""
import json
import unittest

from helpers import C, TempHomeTestCase
import install as I

OURS = '"C:/Python/python.exe" -I "C:/Users/u/.claude/synclight/claude_hook.py"'
OLD = 'python -I "C:/Users/u/.claude/hooks/synclight_led.py" working'


def hook(cmd):
    return {"type": "command", "command": cmd}


class InstallerTestCase(TempHomeTestCase):
    def setUp(self):
        super().setUp()
        self.settings = self.tmp / "claude" / "settings.json"
        self.settings.parent.mkdir()
        for name, value in (("SETTINGS", self.settings),):
            old = getattr(I, name)
            setattr(I, name, value)
            self.addCleanup(setattr, I, name, old)
        old = C.daemon_running
        C.daemon_running = lambda: False  # 本物の常駐プログラムには触らない
        self.addCleanup(setattr, C, "daemon_running", old)

    def write(self, obj, bom=False):
        text = json.dumps(obj, ensure_ascii=False)
        self.settings.write_text(("\ufeff" if bom else "") + text, encoding="utf-8")

    def read(self):
        return json.loads(self.settings.read_text(encoding="utf-8"))


class StripTest(InstallerTestCase):
    """#6 このツールのフックだけを、フックの単位で消す。"""

    def test_unrelated_hooks_mentioning_synclight_are_kept(self):
        s = {"hooks": {"Stop": [{"hooks": [hook("echo synclight-memo"), hook("my-hook")]}]}}
        self.assertEqual(I.strip(json.loads(json.dumps(s))), s)

    def test_only_our_entry_is_removed_from_a_shared_group(self):
        s = {"hooks": {"Stop": [{"hooks": [hook(OURS), hook("my-hook")]}],
                       "PostToolUse": [{"matcher": "*", "hooks": [hook(OURS)]}],
                       "Notification": [{"hooks": [hook(OLD)]}]}}
        out = I.strip(s)
        self.assertEqual(out, {"hooks": {"Stop": [{"hooks": [hook("my-hook")]}]}})

    def test_unexpected_shapes_are_left_alone(self):
        s = {"hooks": {"Stop": "not-a-list", "SessionEnd": ["str", {"hooks": "x"}, {"hooks": [hook(OURS)]}]},
             "other": 1}
        out = I.strip(s)
        self.assertEqual(out, {"hooks": {"Stop": "not-a-list", "SessionEnd": ["str", {"hooks": "x"}]}, "other": 1})

    def test_hooks_not_an_object(self):
        self.assertEqual(I.strip({"hooks": []}), {"hooks": []})


if __name__ == "__main__":
    unittest.main()
