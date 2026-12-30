import contextlib
import hashlib
import io
import json
from pathlib import Path
import shlex
import stat
import subprocess
import tempfile
import unittest
from unittest.mock import patch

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

    def configure(self, action="enable", target="both"):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            install.configure(self.root, action, target)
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
        self.assertEqual(
            json.loads(self.cfg.read_bytes()), dict(json.loads(self.original), later={})
        )
        self.configure()
        self.assertEqual(self.original, self.backup.read_bytes())

    def test_installed_command_isolates_desktop_and_cli(self):
        self.configure()
        group = json.loads(self.cfg.read_bytes())[install.NAME]
        command = shlex.split(group["PreInvocation"][0]["command"])
        # Same ID on two independent surfaces must not share content or dedup state.
        cid = "00000000-0000-4000-8000-000000000001"
        for client, mine, other in (
            ("antigravity", "DESK-Q", "CLI-Y"),
            ("antigravity-cli", "CLI-Y", "DESK-Q"),
        ):
            folder = self.root.parent / client / "brain" / cid / ".system_generated" / "logs"
            folder.mkdir(parents=True)
            log = folder / "transcript.jsonl"
            data = dict(
                hookEventName="PreInvocation",
                conversationId=cid,
                rootConversationId=cid,
                transcriptPath=str(log),
                invocationNum=0,
                initialNumSteps=3,
            )
            rows = [
                dict(
                    step_index=i,
                    type="USER_INPUT",
                    source="USER_EXPLICIT",
                    status="DONE",
                    content=s,
                )
                for i, s in enumerate([mine + " 做海报", "修订，取消印刷"])
            ]
            rows.append(dict(step_index=2, type="CHECKPOINT", source="SYSTEM", status="DONE"))
            log.write_text("".join(json.dumps(row) + "\n" for row in rows))

            def invoke():
                result = subprocess.run(
                    command,
                    input=json.dumps(data).encode(),
                    capture_output=True,
                    check=True,
                    timeout=5,
                )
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

    def test_desktop_only_and_existing_sidecars(self):
        rc = self.root.parent.parent / ".zshrc"
        rc.write_bytes(b"untouched\n")
        config = self.root / "config.json"
        other = {"sidecars": {"other": {"enabled": True}}, "userSettings": {"sample": 7}}
        config.write_bytes(install.encode(other))
        self.configure(target="desktop")
        data = json.loads(config.read_bytes())
        self.assertTrue(data["sidecars"][install.DESKTOP]["enabled"])
        self.assertEqual(data["sidecars"]["other"], {"enabled": True})
        self.assertEqual(data["userSettings"], {"sample": 7})
        self.assertEqual(rc.read_bytes(), b"untouched\n")
        self.assertNotIn(install.CLI, json.loads(self.cfg.read_bytes()))
        self.assertIn("Desktop registered: True", self.configure("status", "desktop"))
        self.assertIn("heartbeat: False", self.configure("status", "desktop"))
        self.assertIn("0 files changed", self.configure(target="desktop"))

    def test_cli_only_does_not_touch_desktop_config(self):
        home = self.root.parent.parent
        rc = home / ".zshrc"
        rc.write_bytes(b"# preexisting")
        rc.chmod(0o640)
        self.configure(target="cli")
        self.configure(target="cli")
        self.assertFalse((self.root / "config.json").exists())
        self.assertEqual(rc.read_bytes().count(install.BLOCK), 1)
        self.assertEqual(stat.S_IMODE(rc.stat().st_mode), 0o640)
        rc.write_bytes(rc.read_bytes() + b"\n# added later\n")
        self.configure("disable", "cli")
        self.assertEqual(rc.read_bytes(), b"# preexisting\n# added later\n")

    def test_selective_disable_and_reenable(self):
        self.configure(target="desktop")
        self.configure(target="cli")
        config = self.root / "config.json"
        data = json.loads(config.read_bytes())
        data["sidecars"][install.DESKTOP]["projectId"] = "fixture"
        config.write_bytes(install.encode(data))
        self.configure("disable", "desktop")
        self.assertFalse(json.loads(config.read_bytes())["sidecars"][install.DESKTOP]["enabled"])
        self.assertEqual(
            set(json.loads(self.cfg.read_bytes())), {"herdr", install.NAME, install.CLI}
        )
        self.configure(target="desktop")
        self.assertEqual(json.loads(config.read_bytes()), data)
        self.configure("disable", "cli")
        self.assertEqual(
            set(json.loads(self.cfg.read_bytes())), {"herdr", install.NAME, install.DESKTOP}
        )
        self.configure("disable")
        self.assertEqual(json.loads(self.cfg.read_bytes()), json.loads(self.original))

    def test_shared_hook_is_adopted_once(self):
        self.dest.parent.mkdir()
        self.dest.write_bytes(install.SOURCE.read_bytes())
        prior = json.loads(self.original)
        prior[install.NAME] = install.entry(self.dest, ("PreInvocation",))
        self.cfg.write_bytes(install.encode(prior))
        self.configure()
        self.assertEqual(json.loads(self.cfg.read_bytes())[install.NAME], prior[install.NAME])

    def legacy_cli(self):
        old = self.root / "hooks" / "agy-interactive-b"
        data = json.loads(self.cfg.read_bytes())
        data["agy-interactive-b"] = install.entry(old / "handoff.py")
        data[install.NAME] = install.entry(self.dest, ("PreInvocation",))
        self.cfg.write_bytes(install.encode(data))
        rc = self.root.parent.parent / ".zshrc"
        rc.write_bytes(b"# before" + install.BLOCKS["agy-interactive-b"] + b"# after")
        return rc

    def test_upgrade_both_preserves_other_settings(self):
        rc = self.legacy_cli()
        manifest = self.root / "sidecars" / install.DESKTOP / "sidecar.json"
        manifest.parent.mkdir(parents=True)
        old = install.sidecar(self.root / "hooks" / install.DESKTOP)
        old["display_name"] = "Neon 任务交接"
        manifest.write_bytes(install.encode(old))
        self.assertIn("Previous CLI detected", self.configure("status"))
        self.configure()
        hooks = json.loads(self.cfg.read_bytes())
        self.assertEqual(set(hooks), {"herdr", install.NAME, install.CLI, install.DESKTOP})
        self.assertEqual(rc.read_bytes(), b"# before" + install.BLOCK + b"# after")
        self.assertIn("agy-smart-compact", json.loads(manifest.read_bytes())["display_name"])
        self.assertEqual(
            list(self.root.rglob(install.CORE.name)), [self.dest.parent / install.CORE.name]
        )
        self.assertIn("0 files changed", self.configure())
        self.configure("disable")
        self.assertEqual(rc.read_bytes(), b"# before# after")
        self.assertEqual(json.loads(self.cfg.read_bytes()), json.loads(self.original))

    def test_partial_upgrade_keeps_old_cli_until_selected(self):
        rc = self.legacy_cli()
        before = rc.read_bytes()
        self.configure(target="desktop")
        self.configure("disable", "desktop")
        self.assertEqual(rc.read_bytes(), before)
        self.assertEqual(
            set(json.loads(self.cfg.read_bytes())), {"herdr", install.NAME, "agy-interactive-b"}
        )
        self.configure("disable", "cli")
        self.assertEqual(json.loads(self.cfg.read_bytes()), json.loads(self.original))

    def test_upgrade_refuses_a_modified_legacy_block(self):
        rc = self.legacy_cli()
        rc.write_bytes(rc.read_bytes().replace(b"source ", b"  source "))
        before = (self.cfg.read_bytes(), rc.read_bytes())
        with self.assertRaises(SystemExit):
            self.configure()
        self.assertEqual((self.cfg.read_bytes(), rc.read_bytes()), before)

    def test_mixed_cli_registrations_converge_to_one(self):
        rc = self.legacy_cli()
        prior = "agy-intent-keeper-cli"
        data = json.loads(self.cfg.read_bytes())
        data[prior] = install.entry(self.root / "hooks" / prior / "handoff.py")
        self.cfg.write_bytes(install.encode(data))
        rc.write_bytes(rc.read_bytes() + install.BLOCKS[prior])
        self.configure(target="cli")
        self.assertEqual(
            set(json.loads(self.cfg.read_bytes())), {"herdr", install.NAME, install.CLI}
        )
        self.assertEqual(rc.read_bytes(), b"# before" + install.BLOCK + b"# after")
        self.assertIn("0 files changed", self.configure(target="cli"))

    def test_previous_cli_registration_with_user_edits_is_protected(self):
        data = json.loads(self.original)
        data["agy-intent-keeper-cli"] = {"Stop": [{"command": "user command"}]}
        self.cfg.write_bytes(install.encode(data))
        with self.assertRaises(SystemExit):
            self.configure(target="cli")
        self.assertEqual(json.loads(self.cfg.read_bytes()), data)

    def test_unrelated_shared_file_is_never_overwritten(self):
        core = self.dest.parent / install.CORE.name
        core.parent.mkdir()
        core.write_bytes(b"unrelated")
        with self.assertRaises(SystemExit):
            self.configure()
        self.assertEqual(core.read_bytes(), b"unrelated")
        self.assertEqual(self.cfg.read_bytes(), self.original)

    def test_disabled_upgrade_requires_manifest_and_exact_script(self):
        folder = self.root / "hooks" / install.DESKTOP
        folder.mkdir(parents=True)
        script = folder / "base.py"
        original = b"# fixture representing a published script"
        script.write_bytes(original)
        for name in ("desktop.py", "worker.py"):
            (folder / name).write_bytes(original)
        digest = hashlib.sha256(b"\0".join([original] * 3)).hexdigest()
        with patch.dict(install.PRIOR_DESKTOP, {"Neon 任务交接": digest}):
            with self.assertRaises(SystemExit):
                self.configure(target="desktop")
            manifest = self.root / "sidecars" / install.DESKTOP / "sidecar.json"
            manifest.parent.mkdir(parents=True)
            spec = dict(install.sidecar(folder), display_name="Neon 任务交接")
            manifest.write_bytes(install.encode(spec))
            script.write_bytes(original + b" edited")
            with self.assertRaises(SystemExit):
                self.configure(target="desktop")
            self.assertEqual(script.read_bytes(), original + b" edited")
            self.assertEqual(self.cfg.read_bytes(), self.original)
            script.write_bytes(original)
            self.configure(target="desktop")
            self.assertEqual(script.read_bytes(), (install.HERE / "desktop/base.py").read_bytes())

    def test_foreign_sidecar_is_not_overwritten(self):
        p = self.root / "sidecars" / install.DESKTOP / "sidecar.json"
        p.parent.mkdir(parents=True)
        p.write_bytes(b'{"command":"something-else"}')
        with self.assertRaises(SystemExit):
            self.configure()
        self.assertEqual(p.read_bytes(), b'{"command":"something-else"}')
        self.assertEqual(self.cfg.read_bytes(), self.original)
        self.assertFalse(self.dest.exists())

    def test_rejects_edited_zsh_block(self):
        rc = self.root.parent.parent / ".zshrc"
        self.configure()
        rc.write_bytes(rc.read_bytes().replace(b"source ", b"  source "))
        before = self.cfg.read_bytes()
        with self.assertRaises(SystemExit):
            self.configure("disable")
        self.assertEqual(self.cfg.read_bytes(), before)

    def test_late_write_failure_restores_earlier_files(self):
        original = install.write

        def fail_at_last(p, data, mode):
            if p == self.cfg:
                raise OSError("simulated configuration write failure")
            original(p, data, mode)

        with patch.object(install, "write", side_effect=fail_at_last):
            with self.assertRaises(OSError):
                self.configure()
        self.assertEqual(self.cfg.read_bytes(), self.original)
        for p in [
            self.root / "config.json",
            self.dest,
            self.dest.parent / install.CORE.name,
            self.root.parent.parent / ".zshrc",
            self.root / "sidecars" / install.DESKTOP / "sidecar.json",
        ]:
            self.assertFalse(p.exists())

    def test_status_on_empty_home_is_read_only(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name) / ".gemini/config"
            with contextlib.redirect_stdout(io.StringIO()):
                install.configure(root, "status")
            self.assertFalse(root.exists())

    def test_components_execute_without_live_conversation(self):
        self.configure()
        data = json.loads(self.cfg.read_bytes())
        for key in (install.CLI, install.DESKTOP):
            self.assertEqual(set(data[key]), set(install.EVENTS))
            argv = shlex.split(data[key]["Stop"][0]["command"])
            result = subprocess.check_output(
                argv,
                input=b"{}",
                stderr=subprocess.PIPE,
                env={"HOME": str(self.root.parent.parent)},
                timeout=5,
            )
            self.assertEqual(json.loads(result), {})
        spec = json.loads((self.root / "sidecars" / install.DESKTOP / "sidecar.json").read_bytes())
        subprocess.run(
            [spec["command"], *spec["args"]],
            env={"HOME": str(self.root.parent.parent)},
            timeout=5,
            capture_output=True,
            check=True,
        )
