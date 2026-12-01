"""#1 状態ファイルの書き込みと読み込みが、同時に起きても失敗しないこと。"""
import json
import threading
import time
import unittest

from helpers import C, TempHomeTestCase
import claude_hook as H
import synclight_daemon as D


class ConcurrentWriteTest(TempHomeTestCase):
    def test_writes_succeed_while_daemon_reads(self):
        path = C.SESSIONS / "s1.json"
        H.write_state(path, "working")
        D.read_sessions(time.time())  # 常駐プログラムは一度読めた状態から始まる
        stop = threading.Event()
        counts = []

        def reader():
            while not stop.is_set():
                counts.append(len(D.read_sessions(time.time())))

        t = threading.Thread(target=reader)
        t.start()
        try:
            for i in range(1000):
                H.write_state(path, "done" if i % 2 else "working")
        finally:
            stop.set()
            t.join()
        self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["state"], "done")
        self.assertEqual(list(C.SESSIONS.glob("*.tmp")), [])
        # 書きかけを読んでも、セッションが一瞬消えたようには見えない
        self.assertTrue(counts)
        self.assertEqual(set(counts), {1})

    def test_unreadable_file_keeps_last_known_state(self):
        reader = D.SessionReader()
        path = C.SESSIONS / "s1.json"
        H.write_state(path, "working")
        now = time.time()
        self.assertEqual([s["state"] for s in reader.read(now)], ["working"])
        path.write_text("{broken", encoding="utf-8")  # 書きかけ・壊れたファイル
        self.assertEqual([s["state"] for s in reader.read(now)], ["working"])


if __name__ == "__main__":
    unittest.main()
