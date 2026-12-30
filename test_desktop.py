import sys
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent / "desktop"))
import desktop as m
import base as h
from base import chat, core
import worker as w
import time


class DesktopTests(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.addCleanup(self.d.cleanup)
        chat.root = Path(self.d.name) / "antigravity/brain"
        h.RUNTIME = Path(self.d.name) / "runtime"
        core.atomic(h.runtime() / "heartbeat", dict(time=time.time()))
        self.c = "a" * 36
        self.p = chat.log_path(self.c)
        self.p.parent.mkdir(parents=True)
        self.model = "gemini-4-neon-xhigh"
        self.req = dict(
            conversationId=self.c,
            rootConversationId=self.c,
            modelName=self.model,
            transcriptPath=str(self.p),
        )
        self.rows = []
        self.add("USER_INPUT", "USER_EXPLICIT", "北门蓝色，J17 暂缓")

    def add(self, kind, source, content="", **kw):
        self.rows.append(
            dict(
                step_index=len(self.rows),
                source=source,
                status="DONE",
                type=kind,
                content=content,
                **kw,
            )
        )
        with self.p.open("a") as f:
            print(core.dump(self.rows[-1]), file=f)

    def pre(self, **kw):
        return m.hook(dict(self.req, hookEventName="PreInvocation", **kw))

    def post(self):
        return m.hook(dict(self.req, hookEventName="PostInvocation"))

    def planner(self, n=409600):
        self.add(
            "PLANNER_RESPONSE",
            "MODEL",
            "OK",
            model=self.model,
            input_tokens=n - 500,
            cache_read_tokens=500,
        )

    def note(self, q=core.IDLE, body=""):
        if not h.state(self.p):
            self.planner()
            m.prepare(
                self.p,
                self.c,
                core.read(self.p, True),
                "work" if q == core.WORK else "idle",
            )
        self.add(
            "SYSTEM_MESSAGE",
            "SYSTEM_SDK",
            "PostInvocation hook:\n" + q + "\n</SYSTEM_MESSAGE>",
        )
        self.add(
            "PLANNER_RESPONSE",
            "MODEL",
            body or core.TAG + "\nGoal: 门牌\nConstraints: J17 暂缓\nProgress: 仓库验收未完成",
            model=self.model,
            input_tokens=412000,
        )
        return self.post()

    def cp(self):
        self.add("CHECKPOINT", "SYSTEM", "new")

    def test_limit(self):
        self.planner(409599)
        self.assertFalse(self.post())
        self.planner()
        self.assertIn("force_continue", str(self.post()))

    def test_scope(self):
        self.planner()
        self.assertTrue(self.pre())
        self.assertFalse(self.pre(rootConversationId="b" * 36))
        self.assertFalse(self.pre(modelName="other"))
        self.assertFalse(
            self.pre(
                transcriptPath=str(self.p).replace("antigravity/brain", "antigravity-cli/brain")
            )
        )

    def test_resume_once(self):
        self.assertFalse(self.note())
        self.assertEqual((self.p.parent / core.NOTE).stat().st_mode & 0o777, 0o600)
        self.add("USER_INPUT", "USER_EXPLICIT", "J17 恢复且限北门")
        self.planner()
        self.assertFalse(self.post())
        self.cp()
        out = self.pre()
        self.assertIn("恢复且限北门", str(out))
        self.assertIn(core.RESTORE, str(out))
        self.assertFalse(self.pre())

    def test_in_progress(self):
        self.assertFalse(self.note(core.WORK))
        self.assertFalse(self.pre())
        self.planner()
        self.assertFalse(self.post())

    def test_dirty(self):
        self.note()
        (self.p.parent / core.NOTE).write_text("{}")
        self.cp()
        self.assertFalse(self.pre())

    def legacy_checkpoint(self):
        self.planner()
        self.add(
            "SYSTEM_MESSAGE",
            "SYSTEM_SDK",
            "PostInvocation hook:\n"
            + core.IDLE.replace("[AGY-SMART-COMPACT PREPARE]", "[AGY-PREPARE B]").replace(
                core.TAG, "[AGY-HANDOFF B]"
            )
            + "\n</SYSTEM_MESSAGE>",
        )
        self.add(
            "PLANNER_RESPONSE",
            "MODEL",
            "[AGY-HANDOFF B]\nGoal: 北门\nConstraints: 暂停\nProgress: 待验收",
        )
        note = chat.record(core.read(self.p))
        self.assertEqual(note["mode"], "idle")
        core.atomic(self.p.parent / ".agy-desktop-b.json", note)
        self.add("USER_INPUT", "USER_EXPLICIT", "/compact")
        self.cp()

    def test_legacy_checkpoint_restores_once(self):
        self.legacy_checkpoint()
        self.assertIn("待验收", str(self.pre()))
        self.assertFalse(self.pre())

    def test_intermediate_format_read_once_and_saved_under_current_name(self):
        self.planner()
        prompt = core.IDLE.replace("AGY-SMART-COMPACT", "AGY-INTENT-KEEPER")
        self.add(
            "SYSTEM_MESSAGE",
            "SYSTEM_SDK",
            "PostInvocation hook:\n" + prompt + "\n</SYSTEM_MESSAGE>",
        )
        self.add(
            "PLANNER_RESPONSE",
            "MODEL",
            "[AGY-INTENT-KEEPER HANDOFF]\nGoal: 北门\nConstraints: 暂停\nProgress: 待验收",
        )
        note = chat.record(core.read(self.p))
        self.assertEqual(note["mode"], "idle")
        core.atomic(self.p.parent / ".agy-intent-keeper.json", note)
        self.cp()
        self.assertIn("[AGY-SMART-COMPACT RESTORE]", str(self.pre()))
        self.assertTrue((self.p.parent / ".agy-smart-compact-seen").exists())
        self.assertFalse(self.pre())

    def test_legacy_dedup_survives_upgrade(self):
        self.legacy_checkpoint()
        core.atomic(self.p.parent / ".agy-desktop-b-seen", dict(id=self.c, checkpoint=5, step=3))
        self.assertFalse(self.pre())

    def test_legacy_marker_survives_upgrade(self):
        self.legacy_checkpoint()
        self.add("SYSTEM_MESSAGE", "SYSTEM", "[AGY-HANDOFF-RESTORE B] restored")
        self.assertFalse(self.pre())

    def test_bad_new_note_cannot_resurrect_an_old_one(self):
        self.legacy_checkpoint()
        core.atomic(self.p.parent / core.NOTE, {})
        self.assertFalse(self.pre())

    def test_skip(self):
        self.note(body=core.TAG + "\nGoal: ok\nConstraints: password=demo\nProgress: yes")
        self.cp()
        self.assertFalse(self.pre())

    def test_intervening_task(self):
        self.note()
        self.add("USER_INPUT", "USER_EXPLICIT", "新任务：查找文件")
        self.cp()
        self.assertFalse(self.pre())

    def test_missing_checkpoint(self):
        self.note()
        self.cp()
        self.cp()
        self.assertFalse(self.pre())

    def test_late(self):
        self.note()
        self.cp()
        self.planner(22000)
        self.add("USER_INPUT", "USER_EXPLICIT", "继续")
        self.assertIn(core.RESTORE, str(self.pre()))

    def test_disk_error(self):
        self.planner()
        self.pre()
        with patch.object(core, "atomic", side_effect=OSError):
            self.assertIn(core.RESUME, str(self.note(core.WORK)))
        self.cp()
        self.assertFalse(self.pre())

    def test_rearm(self):
        self.note()
        self.cp()
        self.pre()
        self.add("USER_INPUT", "USER_EXPLICIT", "继续")
        self.planner()
        self.assertIn("force_continue", str(self.post()))

    def stop(self, **kw):
        req = dict(
            self.req,
            hookEventName="Stop",
            terminationReason="NO_TOOL_CALL",
            fullyIdle=True,
        )
        req.update(kw)
        return m.hook(req)

    def job(self):
        return h.RUNTIME / ("job-" + self.c)

    def queue(self, q=core.WORK):
        self.note(q)
        self.stop()
        self.assertTrue(self.job().exists())

    def send(self, delay=2):
        class Client:
            def __init__(self):
                self.calls = []

            def info(self, cid):
                return dict(name="compact")

            def compact(self, cid, info):
                self.calls.append((cid, info["name"]))

        client = Client()
        with patch.object(time, "time", return_value=time.time() + delay):
            w.dispatch(self.job(), client)
            w.dispatch(self.job(), client)
        return client.calls

    def test_work(self):
        self.queue()
        self.assertEqual(self.send(), [(self.c, "compact")])
        self.add("USER_INPUT", "USER_EXPLICIT", "/compact")
        self.cp()
        with patch.object(time, "time", return_value=time.time() + 3):
            self.assertEqual(
                self.stop(terminationReason="TERMINAL_CUSTOM_HOOK").get("decision"),
                "continue",
            )
            self.assertFalse(self.stop(terminationReason="TERMINAL_CUSTOM_HOOK"))
            self.assertIn(core.RESTORE, str(self.pre()))
            self.assertFalse(self.pre())

    def test_second_cycle_without_user(self):
        self.queue()
        self.assertEqual(self.send(), [(self.c, "compact")])
        self.add("USER_INPUT", "USER_EXPLICIT", "/compact")
        self.cp()
        with patch.object(time, "time", return_value=time.time() + 3):
            self.assertEqual(
                self.stop(terminationReason="TERMINAL_CUSTOM_HOOK").get("decision"),
                "continue",
            )
            self.assertIn(core.RESTORE, str(self.pre()))
            self.planner(21280)
            self.assertFalse(self.pre())
            self.planner(409601)
            self.assertIn(core.WORK.replace("\n", "\\n")[:12], str(self.pre()))

    def test_no_background(self):
        self.note()
        self.stop(fullyIdle=False)
        self.stop(error=True)
        self.stop(terminationReason="CANCEL")
        self.assertFalse(self.job().exists())

    def test_fault(self):
        self.planner()
        self.pre()
        with patch.object(core, "atomic", side_effect=OSError):
            self.assertIn(core.RESUME, str(self.note(core.WORK)))
        self.stop()
        self.assertFalse(self.job().exists())

    def test_edit_after_queue(self):
        self.queue()
        self.add("USER_INPUT", "USER_EXPLICIT", "取消，等待")
        self.assertFalse(self.send())

    def test_tamper_after_queue(self):
        self.queue()
        (self.p.parent / core.NOTE).write_text("{}")
        self.assertFalse(self.send())

    def test_old_job(self):
        self.queue()
        self.assertFalse(self.send(23))

    def test_settle(self):
        self.queue()
        self.assertFalse(self.send(0.05))
        self.assertTrue(self.job().exists())

    def test_dead_sidecar(self):
        self.planner()
        (h.RUNTIME / "heartbeat").unlink()
        self.assertFalse(self.pre())
        self.assertFalse(self.post())

    def test_manual_compact(self):
        self.note(core.WORK)
        self.add("USER_INPUT", "USER_EXPLICIT", "/compact")
        self.cp()
        self.assertFalse(self.stop(terminationReason="TERMINAL_CUSTOM_HOOK"))

    def test_no_retry(self):
        self.queue()
        client = unittest.mock.Mock()
        client.info.return_value = dict(name="compact")
        client.compact.side_effect = TimeoutError()
        with patch.object(time, "time", return_value=time.time() + 2):
            with self.assertRaises(TimeoutError):
                w.dispatch(self.job(), client)
            w.dispatch(self.job(), client)
        self.assertEqual(client.compact.call_count, 1)

    def test_disabled(self):
        self.queue()
        (h.RUNTIME / "disabled").touch()
        self.assertFalse(self.send())

    def test_wrong_job(self):
        self.queue()
        s = core.get(self.job())
        s["id"] = "b" * 36
        core.atomic(self.job(), s)
        self.assertFalse(self.send())

    def test_bad_address(self):
        with patch.dict("os.environ", dict(ANTIGRAVITY_LS_ADDRESS="https://example.org")):
            with self.assertRaises(ValueError):
                w.Native()


if __name__ == "__main__":
    unittest.main()
