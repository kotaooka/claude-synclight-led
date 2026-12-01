"""#2 Esc で中断したセッションを「完了」として扱うこと。

中断の印の形は、手元の Claude Code の会話の記録（~/.claude/projects/*/*.jsonl）で確かめたもの。
"""
import json
import os
import time
import unittest

from helpers import C, TempHomeTestCase  # noqa: F401
import claude_hook as H
import synclight_daemon as D


def user_text(text):
    return {"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": text}]}}


def tool_result(text):
    return {"type": "user", "message": {"role": "user", "content": [
        {"type": "tool_result", "tool_use_id": "x", "content": text}]}}


ASSISTANT = {"type": "assistant", "message": {"role": "assistant", "content": [{"type": "text", "text": "ok"}]}}
META = [{"type": "last-prompt"}, {"type": "data-flow-records"}, {"type": "bridge-session"}]


class InterruptTest(TempHomeTestCase):
    def transcript(self, entries, mtime=None):
        p = self.tmp / "t.jsonl"
        p.write_text("\n".join(json.dumps(e) for e in entries) + "\n", encoding="utf-8")
        if mtime is not None:
            os.utime(p, (mtime, mtime))
        return p

    def test_plain_interrupt_followed_by_metadata(self):
        p = self.transcript([user_text("hi"), ASSISTANT, user_text("[Request interrupted by user]")] + META)
        self.assertIsNotNone(D.interrupted_at(str(p), since=time.time() - 60))

    def test_interrupt_during_tool_use(self):
        p = self.transcript([ASSISTANT, user_text("[Request interrupted by user for tool use]")])
        self.assertIsNotNone(D.interrupted_at(str(p), since=time.time() - 60))

    def test_marker_inside_tool_result_is_not_interrupt(self):
        p = self.transcript([ASSISTANT, tool_result("grep found: [Request interrupted by user]")])
        self.assertIsNone(D.interrupted_at(str(p), since=time.time() - 60))

    def test_last_message_from_assistant_is_not_interrupt(self):
        p = self.transcript([user_text("[Request interrupted by user]"), user_text("next"), ASSISTANT])
        self.assertIsNone(D.interrupted_at(str(p), since=time.time() - 60))

    def test_transcript_older_than_last_hook_is_not_interrupt(self):
        # 新しいプロンプトを送った直後：フックが先に書き、記録はまだ前の中断で終わっている
        p = self.transcript([user_text("[Request interrupted by user]")], mtime=time.time() - 10)
        self.assertIsNone(D.interrupted_at(str(p), since=time.time() - 5))

    def test_missing_or_empty_path(self):
        self.assertIsNone(D.interrupted_at("", since=0))
        self.assertIsNone(D.interrupted_at(str(self.tmp / "none.jsonl"), since=0))

    def test_interrupted_session_becomes_done(self):
        p = self.transcript([user_text("[Request interrupted by user]")])
        now = time.time()
        s = {"state": "working", "ts": now - 30, "transcript": str(p)}
        r = D.resolve_interrupt(s)
        self.assertEqual(r["state"], "done")
        self.assertEqual(D.overall_state([r], now, {"done_seconds": 180}), "done")
        # 作業中でないセッションはそのまま
        idle = {"state": "idle", "ts": now, "transcript": str(p)}
        self.assertIs(D.resolve_interrupt(idle), idle)


class LateNotificationTest(TempHomeTestCase):
    """許可待ちの通知は遅れて届く。Esc で中断したあとに届いたら無視する。"""

    transcript = InterruptTest.transcript

    def test_notification_after_interrupt_is_ignored(self):
        p = self.transcript([ASSISTANT, user_text("[Request interrupted by user for tool use]")] + META)
        data = {"notification_type": "permission_prompt", "transcript_path": str(p)}
        self.assertIsNone(H.state_for("Notification", data))

    def test_notification_without_interrupt_still_waits(self):
        p = self.transcript([user_text("do it"), ASSISTANT])
        data = {"notification_type": "permission_prompt", "transcript_path": str(p)}
        self.assertEqual(H.state_for("Notification", data), "waiting")


if __name__ == "__main__":
    unittest.main()
