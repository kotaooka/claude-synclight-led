"""#12 版番号を 1 か所に持ち、install.py --version で表示できること。"""
import re
import subprocess
import sys
import unittest

from helpers import C, ROOT


class VersionTest(unittest.TestCase):
    def test_version_is_semver(self):
        self.assertRegex(C.VERSION, r"^\d+\.\d+\.\d+$")

    def test_install_version_prints_it_without_installing(self):
        out = subprocess.run([sys.executable, "-I", str(ROOT / "install.py"), "--version"],
                             capture_output=True, timeout=60)
        self.assertEqual(out.returncode, 0)
        self.assertEqual(out.stdout.decode("ascii").strip(), "claude-synclight-led v" + C.VERSION)

    def test_release_workflow_reads_the_same_place(self):
        # release.yml が slcommon.py の VERSION 行から番号を取り出せること
        line = next(l for l in (ROOT / "slcommon.py").read_text(encoding="utf-8").splitlines()
                    if l.startswith("VERSION"))
        self.assertEqual(re.sub(r'^VERSION[ ]*=[ ]*"([^"]*)".*', r"\1", line), C.VERSION)


if __name__ == "__main__":
    unittest.main()
