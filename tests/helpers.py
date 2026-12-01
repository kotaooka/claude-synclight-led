"""テスト共通の道具。LED・実際の設定ファイル・SyncLight には触らない。"""
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import slcommon as C  # noqa: E402


class TempHomeTestCase(unittest.TestCase):
    """設定・状態ファイルの置き場所を一時フォルダに差し替える。"""

    def setUp(self):
        self._old_home = C.HOME
        self.tmp = Path(tempfile.mkdtemp(prefix="synclight-test-"))
        C.set_home(self.tmp / "synclight")
        C.HOME.mkdir(parents=True)
        C.SESSIONS.mkdir()

    def tearDown(self):
        C.set_home(self._old_home)
        shutil.rmtree(self.tmp, ignore_errors=True)


class FakeDevice:
    """LED の代わり。送られた色を記録する。"""

    def __init__(self, lamps=54):
        self.lamps = lamps
        self.colors = []
        self.closed = 0

    def color(self, rgb):
        self.colors.append(tuple(rgb))

    def close(self):
        self.closed += 1
