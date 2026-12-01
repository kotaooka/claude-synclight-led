"""今の動きの確認（パケットの組み立て・状態の優先順位・フックの状態の判定）。"""
import unittest

from helpers import C  # noqa: F401  (sys.path の設定を兼ねる)
import claude_hook as H
import synclight_daemon as D
import synclight_led as L

CFG = {"done_seconds": 180}


class PacketTest(unittest.TestCase):
    def test_section_packet_layout_and_checksum(self):
        # 期待値は README のプロトコルの説明から手で組み立てたもの
        pkt = L.build_section_packet([(1, 255, 0, 0, 54), (55, 0, 0, 0, 254)], seq=7)
        expected = bytearray(b"RB") + bytes([16, 7, 0x86, 1, 255, 0, 0, 54, 55, 0, 0, 0, 254, 0])
        expected[-1] = sum(expected) % 256
        self.assertEqual(pkt, bytes(expected))
        self.assertEqual(len(pkt), 16)


class OverallStateTest(unittest.TestCase):
    now = 10_000.0

    def s(self, state, age=0):
        return {"state": state, "ts": self.now - age}

    def test_priority_waiting_over_working_over_done(self):
        st = D.overall_state([self.s("done"), self.s("working"), self.s("waiting")], self.now, CFG)
        self.assertEqual(st, "waiting")
        self.assertEqual(D.overall_state([self.s("done"), self.s("working")], self.now, CFG), "working")
        self.assertEqual(D.overall_state([self.s("idle"), self.s("done")], self.now, CFG), "done")

    def test_done_expires_to_idle_and_no_sessions_is_off(self):
        self.assertEqual(D.overall_state([self.s("done", age=181)], self.now, CFG), "idle")
        self.assertEqual(D.overall_state([], self.now, CFG), "off")

    def test_stale_working_is_ignored(self):
        self.assertEqual(D.overall_state([self.s("working", age=D.STALE_WORKING + 1)], self.now, CFG), "idle")


class HookStateTest(unittest.TestCase):
    def test_event_mapping(self):
        self.assertEqual(H.state_for("UserPromptSubmit", {}), "working")
        self.assertEqual(H.state_for("PostToolUse", {}), "working")
        self.assertEqual(H.state_for("PermissionRequest", {}), "waiting")
        self.assertEqual(H.state_for("Notification", {"notification_type": "permission_prompt"}), "waiting")
        self.assertIsNone(H.state_for("Notification", {"notification_type": "idle_prompt", "message": "waiting"}))
        self.assertEqual(H.state_for("Stop", {}), "done")
        self.assertEqual(H.state_for("SessionStart", {}), "idle")


if __name__ == "__main__":
    unittest.main()
