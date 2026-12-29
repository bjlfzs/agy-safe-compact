import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import recovery as hook

HERE = Path(__file__).resolve().parent


def event(kind, source="MODEL", **extra):
    return dict(type=kind, source=source, status="DONE", **extra)


USER = event("USER_INPUT", "USER_EXPLICIT", content="<USER_REQUEST>初始任务</USER_REQUEST>")
CP = event("CHECKPOINT", "SYSTEM")
NOTICE = event("SYSTEM_MESSAGE", "SYSTEM", content="NEVER_NOTICE")
ACTION = event("PLANNER_RESPONSE", tool_calls=[
    {"name": "update_steps", "args": {"steps": [{"status": "pending", "title": "待办"}]}}
])
TOOL = event("GENERIC", content="NEVER_RESULT\nOK")
FINAL = event("PLANNER_RESPONSE", content="NEVER_FINAL")


class DelayedTests(unittest.TestCase):
    def tail(self, *events, invocation=1, count=None):
        lines = [hook.encode(dict(step_index=i, **row)).encode() for i, row in enumerate(events)]
        req = dict(invocationNum=invocation, initialNumSteps=len(lines) if count is None else count)
        return hook.pending(io.BytesIO(b"\n".join(lines)), req)

    def test_checkpoint_still_immediate(self):
        for inv in (0, 1, None):
            self.assertEqual(self.tail(USER, CP, USER, NOTICE, invocation=inv), 1)
            self.assertEqual(self.tail(USER, CP, invocation=inv), 1)

    def test_one_delayed_planner_plus_tools(self):
        self.assertEqual(self.tail(USER, CP, ACTION, TOOL, NOTICE), 1)
        self.assertEqual(self.tail(USER, CP, ACTION), 1)
        self.assertEqual(self.tail(USER, CP, FINAL, NOTICE), 1)
        calls = event("PLANNER_RESPONSE", tool_calls=[{"name": "read_file"}, {"name": "search"}])
        result = event("VIEW_FILE", content="NEVER_TOOL")
        self.assertEqual(self.tail(USER, CP, NOTICE, calls, result, TOOL), 1)
        self.assertEqual(self.tail(USER, CP, ACTION, {**TOOL, "status": "ERROR"}), 1)

    def test_first_user_after_direct_compact_answer(self):
        self.assertEqual(self.tail(USER, CP, FINAL, USER, invocation=0), 1)
        self.assertEqual(self.tail(USER, CP, NOTICE, FINAL, NOTICE, USER, NOTICE, invocation=0), 1)
        self.assertEqual(self.tail(USER, CP, {**FINAL, "tool_calls": []}, USER, invocation=0), 1)
        compact = event("USER_INPUT", "USER_EXPLICIT", content="<USER_REQUEST>/compact 补充要求</USER_REQUEST>")
        next_turn = event("USER_INPUT", "USER_EXPLICIT", content="<USER_REQUEST>改做新任务</USER_REQUEST>")
        rows = [USER] + [NOTICE] * 16 + [compact, NOTICE, CP, FINAL, next_turn]
        log = io.BytesIO(b"\n".join(hook.encode(dict(step_index=i, **r)).encode()
                                    for i, r in enumerate(rows)))
        idx = hook.pending(log, dict(invocationNum=0, initialNumSteps=22))
        self.assertEqual(idx, 19)
        msg = hook.build(log, idx)["injectSteps"][0]["systemMessage"]["systemMessage"]
        self.assertIn("不延续旧任务", msg)
        self.assertIn("改做新任务", msg)
        self.assertIn("补充要求", msg)
        self.assertNotIn("NEVER_", msg)

    def test_reject_stale_or_ambiguous_next_user(self):
        seen = event("SYSTEM_MESSAGE", "SYSTEM_SDK", content="PreInvocation hook:\\n" + hook.MARK.format(1))
        for later in ((USER, FINAL, USER), (FINAL, USER, FINAL, USER), (FINAL, FINAL, USER),
                      (ACTION, USER), (ACTION, TOOL, USER), (FINAL, TOOL, USER),
                      (FINAL, USER, USER), (FINAL, {**USER, "source": "MODEL"}),
                      (FINAL, {**USER, "content": "/compact"}), (FINAL, {**USER, "status": "ERROR"}),
                      (FINAL, {**TOOL, "status": "FAILED"}, USER), ({**FINAL, "content": ""}, USER),
                      (seen, FINAL, USER), (FINAL, seen, USER), (FINAL, USER, seen)):
            self.assertIsNone(self.tail(USER, CP, *later, invocation=0), later)
        for inv in (None, "0", False, -1, 1):
            self.assertIsNone(self.tail(USER, CP, FINAL, USER, invocation=inv))
        for count in (0, 3, 5, True, "4"):
            self.assertIsNone(self.tail(USER, CP, FINAL, USER, invocation=0, count=count))

    def test_no_revival_after_user_turn_or_model_turn(self):
        for later in ((ACTION, TOOL, USER), (USER, ACTION, TOOL), (FINAL, USER),
                      (ACTION, TOOL, ACTION, TOOL), (ACTION, TOOL, FINAL), (FINAL, FINAL),
                      (ACTION, TOOL, TOOL), (TOOL,), (FINAL, TOOL)):
            self.assertIsNone(self.tail(USER, CP, *later), later)
        for inv in (0, None, -1, "1", True):
            self.assertIsNone(self.tail(USER, CP, ACTION, TOOL, invocation=inv))
        self.assertIsNone(self.tail(USER, CP, ACTION, TOOL, count=9))

    def test_marker_and_multiple_compactions(self):
        seen = event("SYSTEM_MESSAGE", "SYSTEM", content=hook.MARK.format(1))
        sdk = event("SYSTEM_MESSAGE", "SYSTEM_SDK", content="PreInvocation hook:\n" + hook.MARK.format(1))
        benign_sdk = event("SYSTEM_MESSAGE", "SYSTEM_SDK", content="Another hook")
        self.assertIsNone(self.tail(USER, CP, sdk))
        self.assertIsNone(self.tail(USER, CP, sdk, ACTION, TOOL))
        self.assertEqual(self.tail(USER, CP, ACTION, TOOL, benign_sdk, count=4), 1)
        self.assertIsNone(self.tail(USER, CP, seen, ACTION, TOOL))
        self.assertIsNone(self.tail(USER, CP, ACTION, TOOL, seen))
        self.assertEqual(self.tail(USER, CP, seen, ACTION, TOOL, CP, ACTION, TOOL), 5)
        self.assertEqual(self.tail(USER, CP, ACTION, TOOL, CP, ACTION, TOOL), 4)

    def test_short_ordinary_path_even_in_tool_loop(self):
        rows = [USER, CP, ACTION, TOOL, ACTION, TOOL]
        body = [hook.encode(dict(step_index=i, **r)).encode() for i, r in enumerate(rows)]
        stream = io.BytesIO(b"x" * (hook.TAIL * 3) + b"\n" + b"\n".join(body))
        with patch.object(stream, "read", wraps=stream.read) as read:
            self.assertIsNone(hook.pending(stream, dict(invocationNum=3, initialNumSteps=6)))
            read.assert_called_once_with(hook.TAIL)

    def test_cli_delayed_latest_plan_and_deduplication(self):
        with tempfile.TemporaryDirectory(dir=HERE) as tmp:
            folder = Path(tmp) / "chat-1" / ".system_generated" / "logs"
            folder.mkdir(parents=True)
            log = folder / hook.NAMES[0]
            rows = [USER, CP, ACTION, TOOL]
            log.write_text("".join(hook.encode(dict(step_index=i, **r)) + "\n"
                                   for i, r in enumerate(rows)))
            fields = dict(hookEventName="PreInvocation", conversationId="chat-1",
                          rootConversationId="chat-1", transcriptPath=str(log),
                          invocationNum=2, initialNumSteps=len(rows))
            def invoke():
                out = subprocess.run([sys.executable, "-B", str(HERE / "recovery.py")],
                                     input=hook.encode(fields).encode(), check=True, timeout=5,
                                     capture_output=True)
                self.assertEqual(out.stderr, b"")
                return json.loads(out.stdout)
            text = invoke()["injectSteps"][0]["systemMessage"]["systemMessage"]
            self.assertIn("初始任务", text)
            self.assertIn("待办", text)
            self.assertIn(hook.MARK.format(1), text)
            self.assertNotIn("NEVER_", text)
            self.assertEqual(invoke(), {})


if __name__ == "__main__":
    unittest.main()
