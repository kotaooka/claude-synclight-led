"""#6・#7・#15 インストーラーが利用者の settings.json を壊さず、最後まで動くこと。"""
import io
import json
import sys
import unittest

from helpers import C, TempHomeTestCase
import install as I

def ours():
    """このツールが登録するフック（C.HOME はテストごとの一時フォルダ）。"""
    return f'"C:/Python/python.exe" -I "{(C.HOME / "claude_hook.py").as_posix()}"'


def old():
    """旧版が登録していたフック。"""
    return f'python -I "{I.LEGACY_HOOK.as_posix()}" working'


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
        if not isinstance(self, ConsoleEncodingTest):  # 表示のテスト以外は、テストの出力を汚さない
            old_say = I.say
            I.say = lambda msg: None
            self.addCleanup(setattr, I, "say", old_say)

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
        s = {"hooks": {"Stop": [{"hooks": [hook(ours()), hook("my-hook")]}],
                       "PostToolUse": [{"matcher": "*", "hooks": [hook(ours())]}],
                       "Notification": [{"hooks": [hook(old())]}]}}
        out = I.strip(s)
        self.assertEqual(out, {"hooks": {"Stop": [{"hooks": [hook("my-hook")]}]}})

    def test_users_own_hook_with_the_same_file_name_is_kept(self):
        mine = 'python "D:/tools/.claude/hooks/claude_hook.py"'
        s = {"hooks": {"Stop": [{"hooks": [hook(mine)]}]}}
        self.assertEqual(I.strip(json.loads(json.dumps(s))), s)

    def test_custom_home_folder_is_recognised(self):
        C.set_home(self.tmp / "mylights")  # CLAUDE_SYNCLIGHT_HOME で別の名前にした場合
        s = {"hooks": {"Stop": [{"hooks": [hook(ours())]}]}}
        self.assertEqual(I.strip(s), {})

    def test_unexpected_shapes_are_left_alone(self):
        s = {"hooks": {"Stop": "not-a-list", "SessionEnd": ["str", {"hooks": "x"}, {"hooks": [hook(ours())]}]},
             "other": 1}
        out = I.strip(s)
        self.assertEqual(out, {"hooks": {"Stop": "not-a-list", "SessionEnd": ["str", {"hooks": "x"}]}, "other": 1})

    def test_hooks_not_an_object(self):
        self.assertEqual(I.strip({"hooks": []}), {"hooks": []})


class InstallTest(InstallerTestCase):
    """#7 最初のバックアップを残す・BOM 付きでも読める・読めなければ何も変えない。"""

    def test_first_backup_is_kept_across_installs(self):
        original = {"theme": "dark", "hooks": {"Stop": [{"hooks": [hook("my-hook")]}]}}
        self.write(original)
        I.install(None)
        I.install(None)
        I.uninstall()
        backup = json.loads(self.settings.with_suffix(".json.bak").read_text(encoding="utf-8"))
        self.assertEqual(backup, original)
        self.assertEqual(self.read(), original)  # アンインストールで元に戻る

    def test_install_registers_each_event_once(self):
        self.write({})
        I.install(True)
        I.install(None)
        hooks = self.read()["hooks"]
        self.assertEqual(set(hooks), set(I.EVENTS))
        for ev in I.EVENTS:
            self.assertEqual(len(hooks[ev]), 1, ev)
        self.assertTrue(C.load_config()["takeover"])

    def test_bom_settings_are_readable(self):
        self.write({"theme": "dark"}, bom=True)
        I.install(None)
        self.assertEqual(self.read()["theme"], "dark")

    def test_hooks_not_an_object_change_nothing(self):
        self.write({"hooks": []})
        before = self.settings.read_text(encoding="utf-8")
        with self.assertRaises(SystemExit):
            I.install(None)
        self.assertEqual(self.settings.read_text(encoding="utf-8"), before)
        self.assertFalse((C.HOME / "claude_hook.py").exists())
        self.assertFalse(C.CONFIG.exists())

    def test_unreadable_settings_change_nothing(self):
        self.settings.write_text("{broken", encoding="utf-8")
        with self.assertRaises(SystemExit):
            I.install(None)
        self.assertEqual(self.settings.read_text(encoding="utf-8"), "{broken")
        self.assertFalse((C.HOME / "claude_hook.py").exists())


class ConsoleEncodingTest(InstallerTestCase):
    """#15 日本語に対応していないコンソールでも最後まで動く。"""

    def test_install_and_uninstall_on_cp1252_console(self):
        buf = io.TextIOWrapper(io.BytesIO(), encoding="cp1252")
        old = sys.stdout
        sys.stdout = buf
        try:
            self.write({})
            I.install(None)
            I.uninstall()
        finally:
            sys.stdout = old
        buf.seek(0)
        self.assertTrue(buf.read())  # 何かしら表示されている


if __name__ == "__main__":
    unittest.main()
