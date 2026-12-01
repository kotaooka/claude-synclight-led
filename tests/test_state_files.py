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


class FixedSizeWriteTest(TempHomeTestCase):
    """同じセッションのフックが同時に書いても、書き残しのゴミが残らないこと。

    その場での書き換えは「切り詰め → 書き込み」なので、長さの違う中身が交互に書かれると
    短い中身のうしろに長い中身の残りが付くことがある。常に同じ長さで書けば起きない。
    """

    def test_every_write_has_the_same_length(self):
        path = C.SESSIONS / "s1.json"
        sizes = set()
        for state, extra in (("working", None), ("done", {"transcript": "C:/x/" + "y" * 300 + ".jsonl"}),
                             ("idle", None), ("waiting", {"transcript": ""})):
            H.write_state(path, state, extra)
            sizes.add(path.stat().st_size)
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["state"], state)
        self.assertEqual(len(sizes), 1)


class ConfirmExitTest(TempHomeTestCase):
    def test_unreadable_new_session_file_prevents_exit(self):
        d = D.Daemon(device_factory=lambda lamps: None, sleep=lambda s: None)
        self.assertTrue(d.confirm_exit(time.time()))
        (C.SESSIONS / "new.json").write_text("", encoding="utf-8")  # 書きかけ
        self.assertFalse(d.confirm_exit(time.time()))


if __name__ == "__main__":
    unittest.main()
