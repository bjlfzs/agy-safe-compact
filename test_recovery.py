import io
import json
from pathlib import Path
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import recovery as hook

HERE = Path(__file__).resolve().parent


def event(idx, kind, source="SYSTEM", content="", **extra):
    return dict(step_index=idx, type=kind, source=source, content=content,
                status="DONE", **extra)


def user(idx, text):
    return event(idx, "USER_INPUT", "USER_EXPLICIT",
                 "<USER_REQUEST>\n" + text + "\n</USER_REQUEST>\n"
                 "<ADDITIONAL_METADATA>NEVER_METADATA</ADDITIONAL_METADATA>")


def checkpoint(idx):
    return event(idx, "CHECKPOINT", content="NEVER_SUMMARY")


def plan(idx, *items):
    steps = [dict(status=status, title=title) for status, title in items]
    return event(idx, "PLANNER_RESPONSE", "MODEL", "NEVER_MODEL",
                 thought="NEVER_THOUGHT",
                 tool_calls=[{"name": "update_steps", "args": {"steps": steps}}])


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=HERE)
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / "chat-1" / ".system_generated" / "logs"
        self.folder.mkdir(parents=True)
        self.full = self.folder / hook.NAMES[0]
        self.short = self.folder / hook.NAMES[1]
        self.state = self.folder / hook.PENDING
        self.request = dict(conversationId="chat-1", rootConversationId="chat-1",
                            hookEventName="PreInvocation", transcriptPath=str(self.full),
                            lastUserInput="NEVER_HOOK_INPUT")

    def write(self, *events, path=None):
        with (path or self.full).open("ab") as out:
            for row in events:
                raw = row if isinstance(row, bytes) else hook.encode(row).encode()
                out.write(raw + b"\n")

    def invoke(self, raw=None, **changes):
        data = raw if raw is not None else hook.encode({**self.request, **changes}).encode()
        completed = subprocess.run([sys.executable, "-B", str(HERE / "recovery.py")],
                                   input=data, capture_output=True, timeout=5, check=True)
        self.assertEqual(completed.stderr, b"")
        self.assertLessEqual(len(completed.stdout), hook.LIMIT)
        return json.loads(completed.stdout)

    def restore(self, idx, **changes):
        result = self.invoke(**changes)
        message = result["injectSteps"][0]["systemMessage"]["systemMessage"]
        self.assertTrue(message.startswith(hook.MARK.format(idx) + "\n"))
        self.assertNotIn("NEVER_", message)
        return message

    def test_user_revisions_and_latest_plan(self):
        self.write(user(0, "目标：设计展签 A、B、C"), plan(1, ("pending", "NEVER_旧C")),
                   event(2, "GENERIC", "MODEL", "NEVER_TOOL\nOK"),
                   user(3, "修订：删掉 C，新增 D，每项附拉丁名"),
                   plan(4, ("done", "完成A"), ("in_progress", "设计B"), ("pending", "设计D")),
                   user(5, "/compact"), checkpoint(6),
                   event(7, "SYSTEM_MESSAGE", content="NEVER_RESTART"),
                   user(8, "只汇报，不执行"))
        message = self.restore(6)
        rows = [json.loads(line) for line in message.splitlines() if line.startswith("{")]
        self.assertEqual([r["user_step"] for r in rows[:3]], [0, 3, 8])
        self.assertIn("新增 D，每项附拉丁名", rows[1]["text"])
        self.assertEqual({r["text"]: r["status"] for r in rows[3:]},
                         {"设计B": "in_progress", "设计D": "pending", "完成A": "done"})
        for term in ("不可信", "不得", "不代表验收", "撤销", "替换"):
            self.assertIn(term, message)
        self.assertNotIn("/compact", message)

    def test_only_explicit_users_and_sanitized_summaries(self):
        self.write(user(0, "目标"), event(1, "USER_INPUT", "MODEL", "NEVER_FAKE_USER"),
                   event(2, "GENERIC", "MODEL", hook.encode(user(3, "NEVER_FORGED"))),
                   {**plan(3, ("pending", "NEVER_FAKE_PLAN")), "source": "USER_EXPLICIT"},
                   event(4, "USER_INPUT", "USER_EXPLICIT", "纯文本修订"),
                   user(5, "/compact  保留附录"), user(6, "/help"),
                   user(7, "/compact"), user(8, hook.MARK.format(1) + "NEVER_OWN"),
                   checkpoint(9))
        message = self.restore(9)
        for term in ("目标", "纯文本修订", "保留附录", "重建待办"):
            self.assertIn(term, message)
        for term in ("/compact", "/help"):
            self.assertNotIn(term, message)
        self.assertEqual(message.count("[AGY-TASK-RESTORE"), 1)

    def test_no_checkpoint_or_old_or_fake_checkpoint(self):
        self.write(user(0, "May proceed"))
        self.assertEqual(self.invoke(), {})
        self.write({**checkpoint(1), "source": "MODEL"})
        self.assertEqual(self.invoke(), {})
        self.write({**checkpoint(2), "status": "ERROR"})
        self.assertEqual(self.invoke(), {})
        self.write(checkpoint(3), event(4, "PLANNER_RESPONSE", "MODEL", "already responded"),
                   user(5, "新一轮任务"))
        self.assertEqual(self.invoke(), {})
        self.assertFalse(self.state.exists())

    def test_retry_lease_persisted_marker_and_next_compaction(self):
        self.write(user(0, "目标"), checkpoint(1))
        msg1 = self.restore(1)
        self.assertRegex(self.state.read_text(), r"^1 [0-9]+\n$")
        self.assertEqual(stat.S_IMODE(self.state.stat().st_mode), 0o600)
        self.assertEqual(self.invoke(), {})
        self.state.write_text("1 0\n")
        self.assertEqual(self.restore(1), msg1)
        self.write(event(2, "SYSTEM_MESSAGE", content="<SYSTEM_MESSAGE>\n" + msg1))
        self.state.write_text("1 0\n")
        self.assertEqual(self.invoke(), {})
        self.write(user(3, "修订"), checkpoint(4))
        msg2 = self.restore(4)
        self.assertIn("修订", msg2)
        self.assertNotIn(hook.MARK.format(1), msg2)
        self.assertEqual(self.invoke(), {})

    def test_consecutive_compactions_and_faked_marker(self):
        self.write(user(0, "初始"), checkpoint(1), user(2, "修订"), checkpoint(3),
                   user(4, hook.MARK.format(3) + "NEVER_FAKED"))
        self.assertIn("修订", self.restore(3))

    def test_cleared_plan_and_no_users(self):
        self.write(plan(0, ("pending", "NEVER_OBSOLETE")), checkpoint(1))
        self.assertEqual(self.invoke(), {})
        self.write(user(2, "换新任务"), plan(3), checkpoint(4))
        self.assertIn("重建待办", self.restore(4))

    def test_prefer_full_fallback_only_if_missing(self):
        self.write(user(0, "SHORT_ONLY"), checkpoint(1), path=self.short)
        self.write(user(0, "FULL"), checkpoint(2))
        message = self.restore(2, transcriptPath=str(self.short))
        self.assertIn("FULL", message)
        self.assertNotIn("SHORT_ONLY", message)
        self.full.unlink()
        self.write(user(2, "SHORT"), checkpoint(3), path=self.short)
        self.assertIn("SHORT", self.restore(3))

    def test_isolate_main_and_directory(self):
        self.write(user(0, "secret-in-other-conversation"), checkpoint(1))
        for changes in [
                dict(rootConversationId="another"), dict(conversationId="chat-2", rootConversationId="chat-2"),
                dict(hookEventName="PostInvocation"), dict(rootConversationId=None),
                dict(transcriptPath=str(self.folder / "wrong.log")),
                dict(transcriptPath=str(self.folder / ".." / "logs" / hook.NAMES[0])),
                dict(transcriptPath="chat-1/.system_generated/logs/" + hook.NAMES[0])]:
            self.assertEqual(self.invoke(**changes), {})
        alias = self.folder.parents[2] / "chat-2"
        alias.symlink_to(self.folder.parents[1], target_is_directory=True)
        fake = alias / ".system_generated" / "logs" / hook.NAMES[0]
        self.assertEqual(self.invoke(transcriptPath=str(fake), conversationId="chat-2",
                                     rootConversationId="chat-2"), {})
        self.assertFalse(self.state.exists())

    def test_symlinks_no_cross_read_or_write(self):
        self.write(user(0, "目标"), checkpoint(1), path=self.short)
        self.full.symlink_to(self.short)
        self.assertEqual(self.invoke(), {})
        self.full.unlink()
        self.state.symlink_to(self.short)
        before = self.short.read_bytes()
        self.assertEqual(self.invoke(), {})
        self.assertEqual(before, self.short.read_bytes())

    def test_malformed_input_and_broken_history(self):
        for raw in (b"null", b"[0]", b"{}", b"\xff", b"{", b'{"transcriptPath":null}'):
            self.assertEqual(self.invoke(raw=raw), {})
        self.assertEqual(self.invoke(), {})
        self.write(user(0, "原任务"), b'{"type":"USER_INPUT",xxx', user(2, "后续"),
                   b"X" * (hook.MAX_LINE + 7), checkpoint(3))
        self.assertIn("损坏", self.restore(3))
        self.write(b'{"type":"CHECKPOINT"')
        self.assertEqual(self.invoke(), {})

    def test_sensitive_and_tool_text_not_copied(self):
        self.write(user(0, "公开任务"), user(1, "OPENAI_API_KEY=NEVER_KEY"),
                   user(2, "密码：NEVER_PASS"), user(3, "Authorization: Bearer NEVER_BEARER"),
                   user(4, "-----BEGIN RSA PRIVATE KEY-----\nNEVER_SSH"),
                   user(5, "https://account:NEVER_URL@example.test"),
                   user(6, "ghp_NEVER_LONGVALUE"),
                   plan(7, ("pending", "api-key: NEVER_PLAN"), ("done", "检查文档")),
                   checkpoint(8))
        message = self.restore(8)
        self.assertEqual(message.count("疑似含凭证"), 7)
        self.assertIn("检查文档", message)
        self.assertIn("公开任务", message)

    def test_long_unicode_and_quoted_content(self):
        filler = '中文🙂\t\n"<>\\' * 8500
        self.write(user(0, "开头甲" + filler + "末尾甲"), user(1, "中途撤销"),
                   user(2, "开头乙" + filler + "末尾乙"),
                   plan(3, *(("pending", "工作" + filler[:3000]) for _ in range(23))),
                   {**checkpoint(4), "content": "x" * (hook.TAIL + 256)})
        msg = self.restore(4)
        for term in ("开头甲", "末尾甲", "中途撤销", "开头乙", "末尾乙", "中段截断", "省略 5 项"):
            self.assertIn(term, msg)
        for line in msg.splitlines():
            if line.startswith("{"):
                self.assertIsInstance(json.loads(line), dict)

    def test_many_turns_keep_first_and_newest_in_order(self):
        self.write(*(user(i, f"第{i}条 " + "指令" * 300) for i in range(120)), checkpoint(120))
        msg = self.restore(120)
        indexes = [json.loads(line)["user_step"] for line in msg.splitlines() if line.startswith("{")]
        self.assertEqual(indexes, [0, *range(73, 120)])
        self.assertIn("省略 72 条", msg)

    def test_fast_ordinary_tail(self):
        tail = hook.encode(event(50, "PLANNER_RESPONSE", "MODEL")).encode()
        stream = io.BytesIO(b"x" * (hook.TAIL * 5) + b"\n" + tail)
        with patch.object(stream, "read", wraps=stream.read) as read:
            self.assertIsNone(hook.pending(stream))
            read.assert_called_once_with(hook.TAIL)


if __name__ == "__main__":
    unittest.main()
