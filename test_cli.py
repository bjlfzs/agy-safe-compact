import os
import sys
import time
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.resolve() / "cli"))
import handoff as h
import interactive as w


@unittest.skipUnless(Path("/private/tmp").is_dir(), "needs the macOS private temporary directory")
class CliTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="agy-b-", dir="/private/tmp")
        self.d = d = Path(self.tmp.name)
        env = patch.dict(os.environ, {h.RUN: str(d)})
        env.start()
        self.addCleanup(env.stop)
        h.ROOT = d / "brain"
        self.cid = c = "a" * 36
        self.p = h.log_path(c)
        self.p.parent.mkdir(parents=True)
        self.req = dict(
            conversationId=c,
            rootConversationId=c,
            modelName="gemini-4-neon-medium",
            transcriptPath=str(self.p),
            invocationNum=1,
            fullyIdle=True,
            terminationReason="NO_TOOL_CALL",
        )
        self.add("USER_INPUT", "USER_EXPLICIT", "确认北门杏黄，南门取消。")
        self.add(
            "PLANNER_RESPONSE", "MODEL", "ok", model=self.req["modelName"], input_tokens=409600
        )
        self.arm()

    def arm(self, pct=22, ok=True):
        h.atomic(self.d / "armed", dict(id=self.cid, step=0))
        h.atomic(self.d / "status", dict(id=self.cid, pct=pct, time=time.time(), clear=ok, ok=ok))

    def tearDown(self):
        self.tmp.cleanup()

    def add(self, t, src, content="", **kw):
        i = len(self.p.read_bytes().splitlines()) if self.p.exists() else 0
        with self.p.open("a") as f:
            print(
                h.dump(
                    dict(step_index=i, source=src, status="DONE", type=t, content=content, **kw)
                ),
                file=f,
            )

    def prepare(self, q=h.WORK, txt=None):
        self.add("SYSTEM_MESSAGE", "SYSTEM", "PreInvocation hook:\n" + q + "\n</SYSTEM_MESSAGE>")
        self.add(
            "PLANNER_RESPONSE",
            "MODEL",
            txt or (h.TAG + "\nGoal: 验收\nConstraints: 南门取消\nProgress: 尚待汇报"),
        )

    def invoke(self, evt, **kw):
        return h.hook({**self.req, "hookEventName": evt, **kw})

    def test_threshold(self):
        r = h.read(self.p)
        self.assertTrue(h.due(r, self.d, self.cid))
        r[-1]["input_tokens"] = 409599
        self.assertFalse(h.due(r, self.d, self.cid))
        self.arm(79.999)
        self.assertFalse(h.due(r, self.d, self.cid))
        self.arm(80)
        self.assertTrue(h.due(r, self.d, self.cid))
        self.assertFalse(h.due(r, self.d, "b" * 36))
        r[-1]["model"] = "other"
        self.assertFalse(h.due(r, self.d, self.cid))

    def test_stale_ui_after_checkpoint(self):
        self.arm(83.33)
        self.add("CHECKPOINT", "SYSTEM")
        self.invoke("Stop", terminationReason="TERMINAL_CUSTOM_HOOK")
        self.add("PLANNER_RESPONSE", "MODEL", "ok", model=self.req["modelName"], input_tokens=20000)
        self.assertFalse(h.due(h.read(self.p), self.d, self.cid))
        import subprocess

        sample = h.dump(
            dict(
                conversation_id=self.cid,
                agent_state="idle",
                context_window=dict(used_percentage=5.22),
            )
        ).encode()
        self.assertEqual(
            subprocess.check_output(
                [sys.executable, "-I", "-B", "-S", w.__file__, "--b-statusline-private"],
                input=sample,
            ),
            sample,
        )
        self.assertFalse(h.due(h.read(self.p), self.d, self.cid))
        self.arm(80.1)
        self.assertTrue(h.due(h.read(self.p), self.d, self.cid))

    def test_ineligible(self):
        self.assertTrue(self.invoke("PreInvocation"))
        self.assertFalse(self.invoke("PreInvocation", rootConversationId="b" * 36))
        self.assertFalse(self.invoke("PreInvocation", modelName="other"))
        self.assertFalse(self.invoke("PreInvocation", transcriptPath="/never"))
        self.arm(99, False)
        self.assertFalse(self.invoke("PreInvocation"))
        self.arm()
        w.Guard(self.d).update()
        g = w.Guard(self.d)
        g.turn = self.cid
        g.key(b"new draft")
        self.assertFalse(self.invoke("PostInvocation"))

    def test_valid(self):
        self.prepare()
        self.assertFalse(self.invoke("PostInvocation"))
        self.assertTrue(h.validated(self.p, 3)[0])
        self.assertFalse(self.invoke("Stop", fullyIdle=False))
        self.assertFalse(h.get(self.d / "event"))
        self.invoke("Stop")
        self.assertEqual(h.get(self.d / "event")["kind"], "saved")
        self.add("USER_INPUT", "USER_EXPLICIT", "/compact")
        self.add("CHECKPOINT", "SYSTEM")
        self.assertFalse(self.invoke("Stop", terminationReason="TERMINAL_CUSTOM_HOOK"))
        h.atomic(self.d / "sent", dict(id=self.cid, step=3, time=time.time()))
        self.assertEqual(
            self.invoke("Stop", terminationReason="TERMINAL_CUSTOM_HOOK")["decision"], "continue"
        )
        self.assertIn(h.RESTORE, str(self.invoke("PreInvocation")))
        self.assertFalse(self.invoke("PreInvocation"))

    def test_reject(self):
        self.prepare(txt=h.TAG + "\nGoal: ok\nConstraints: token=abc\nProgress: no")
        self.assertIn("force_continue", str(self.invoke("PostInvocation")))
        self.invoke("Stop")
        self.assertFalse(h.get(self.d / "event"))
        self.assertFalse((self.p.parent / h.NOTE).exists())

    def test_save_fault(self):
        self.prepare()
        with patch.object(h, "atomic", side_effect=OSError):
            self.assertIn("force_continue", str(self.invoke("PostInvocation")))
        self.invoke("Stop")
        self.assertFalse(h.get(self.d / "event"))

    def test_forged(self):
        self.add("PLANNER_RESPONSE", "MODEL", h.TAG + "\nGoal: ok\nConstraints: none\nProgress: ok")
        self.invoke("Stop")
        self.assertFalse(h.get(self.d / "event"))

    def test_replaced(self):
        self.prepare()
        self.invoke("PostInvocation")
        p = self.p.parent / h.NOTE
        p.rename(self.p.parent / "other")
        p.symlink_to("other")
        self.assertFalse(h.validated(self.p, 3)[0])
        self.invoke("Stop")
        self.assertFalse(h.get(self.d / "event"))

    def test_menu(self):
        m = b"/compact  Compact the conversation now  Select  Complete  \x1b[?25h"
        self.assertTrue(w.menu(m))
        self.assertFalse(w.menu(m + b" Allow once"))
        self.assertFalse(w.menu(m[8:]))
        self.assertFalse(w.menu(b"/compact"))


if __name__ == "__main__":
    unittest.main()
