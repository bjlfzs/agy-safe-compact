import contextlib
import io
import json
from pathlib import Path
import shlex
import stat
import subprocess
import tempfile
import unittest

import install


class InstallTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / ".gemini" / "config"
        self.root.mkdir(parents=True)
        self.cfg = self.root / "hooks.json"
        self.dest = self.root / "hooks" / (install.NAME + ".py")
        self.backup = self.root / (install.NAME + ".before.json")
        self.original = b'{"herdr":{"PreInvocation":[{"command":"example"}]}}'
        self.cfg.write_bytes(self.original)

    def configure(self, action="enable"):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            install.configure(self.root, action)
        return out.getvalue()

    def test_preserve_other_hooks_and_disable(self):
        self.configure()
        self.configure()
        self.assertEqual(self.original, self.backup.read_bytes())
        self.assertEqual(self.dest.read_bytes(), install.SOURCE.read_bytes())
        self.assertIn("registered: True source matches: True", self.configure("status"))
        for p in (self.dest, self.cfg, self.backup):
            self.assertEqual(stat.S_IMODE(p.stat().st_mode), 0o600)
        value = json.loads(self.cfg.read_bytes())
        self.assertEqual(len(value[install.NAME]["PreInvocation"]), 1)
        value["later"] = {}
        self.cfg.write_text(json.dumps(value))
        self.configure("disable")
        self.configure("disable")
        self.assertEqual(json.loads(self.cfg.read_bytes()), dict(json.loads(self.original), later={}))
        self.configure()
        self.assertEqual(self.original, self.backup.read_bytes())

    def test_installed_command_isolates_desktop_and_cli(self):
        self.configure()
        group = json.loads(self.cfg.read_bytes())[install.NAME]
        command = shlex.split(group["PreInvocation"][0]["command"])
        # Same ID on two independent surfaces must not share content or dedup state.
        cid = "00000000-0000-4000-8000-000000000001"
        for client, mine, other in (("antigravity", "DESK-Q", "CLI-Y"),
                                    ("antigravity-cli", "CLI-Y", "DESK-Q")):
            folder = self.root.parent / client / "brain" / cid / ".system_generated" / "logs"
            folder.mkdir(parents=True)
            log = folder / "transcript.jsonl"
            data = dict(hookEventName="PreInvocation", conversationId=cid,
                        rootConversationId=cid, transcriptPath=str(log),
                        invocationNum=0, initialNumSteps=3)
            rows = [dict(step_index=i, type="USER_INPUT", source="USER_EXPLICIT",
                         status="DONE", content=s)
                    for i, s in enumerate([mine + " 做海报", "修订，取消印刷"])]
            rows.append(dict(step_index=2, type="CHECKPOINT", source="SYSTEM", status="DONE"))
            log.write_text("".join(json.dumps(row) + "\n" for row in rows))

            def invoke():
                result = subprocess.run(command, input=json.dumps(data).encode(),
                                        capture_output=True, check=True, timeout=5)
                self.assertEqual(result.stderr, b"")
                return json.loads(result.stdout)

            message = invoke()["injectSteps"][0]["systemMessage"]["systemMessage"]
            self.assertIn(mine, message)
            self.assertNotIn(other, message)
            self.assertIn("取消印刷", message)
            self.assertEqual(invoke(), {})

    def test_refuses_conflicts(self):
        conflict = json.dumps({install.NAME: {}})
        self.cfg.write_text(conflict)
        with self.assertRaises(SystemExit):
            self.configure()
        self.assertEqual(self.cfg.read_text(), conflict)
        self.cfg.write_bytes(self.original)
        self.dest.parent.mkdir()
        self.dest.write_bytes(b"another file")
        with self.assertRaises(SystemExit):
            self.configure()
        self.assertEqual(self.dest.read_bytes(), b"another file")
        self.assertEqual(self.cfg.read_bytes(), self.original)

    def test_refuses_symlink(self):
        self.dest.parent.mkdir()
        self.dest.symlink_to(self.cfg)
        with self.assertRaises(SystemExit):
            self.configure()
        self.assertEqual(self.cfg.read_bytes(), self.original)
