"""#8 パスに特殊な引用符があっても、常駐プログラムを起動するコマンドが壊れないこと。"""
import os
import subprocess
import unittest

from helpers import C  # noqa: F401
import claude_hook as H

TRICKY = r'"C:\Users\O’Brien‘ ‚x‛\Python\pythonw.exe" -I "C:\Users\O’Brien\.claude\synclight\synclight_daemon.py"'


class LaunchCommandTest(unittest.TestCase):
    def test_path_is_passed_outside_the_script(self):
        args, env = H.daemon_launch(TRICKY)
        script = args[-1]
        self.assertNotIn("O’Brien", " ".join(args))
        self.assertEqual(env[H.CMD_ENV], TRICKY)
        self.assertIn("$env:" + H.CMD_ENV, script)

    def test_powershell_receives_the_exact_command_line(self):
        # 実際の PowerShell で、環境変数の値がそのまま読めることを確かめる（起動はしない）
        args, env = H.daemon_launch(TRICKY)
        echo = ["powershell", "-NoProfile", "-NonInteractive", "-Command",
                "[Console]::OutputEncoding = [Text.Encoding]::UTF8; [Console]::Out.Write($env:" + H.CMD_ENV + ")"]
        out = subprocess.run(echo, env=env, capture_output=True, timeout=60)
        self.assertEqual(out.stdout.decode("utf-8"), TRICKY)

    def test_env_keeps_the_callers_environment(self):
        _, env = H.daemon_launch(TRICKY)
        self.assertEqual(env.get("PATH"), os.environ.get("PATH"))


if __name__ == "__main__":
    unittest.main()
