"""Opt-in zsh entry point for ordinary interactive agy. No terminal content is logged."""

import os
import sys
from pathlib import Path

import fcntl
import json
import pty
import re
import select
import shlex
import signal
import termios
import time
import tty
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import handoff as h  # noqa: E402
from handoff import chat, keeper  # noqa: E402

AGY = str(Path.home() / ".local/bin/agy")
SETTINGS = Path.home() / ".gemini/antigravity-cli/settings.json"
KEYS = SETTINGS.with_name("keybindings.json")
COMMAND = b"/compact"


def status():
    raw = sys.stdin.buffer.read()
    try:
        info = json.loads(raw)
        d = h.run_dir()
        clear = (
            not info.get("tool_confirmation_pending")
            and not info.get("pending_input_count")
            and not info.get("task_count")
            and not info.get("vim")
            and not any(a.get("status") != "completed" for a in info.get("subagents") or [])
        )
        ok = clear and info.get("agent_state") == "idle"
        pct = (info.get("context_window") or {}).get("used_percentage")
        keeper.atomic(
            d / "status",
            dict(
                id=info.get("conversation_id"),
                time=time.time(),
                ok=ok,
                clear=clear,
                pct=pct or 0,
            ),
        )
        if (
            type(pct) in (int, float)
            and 0 <= pct < 80
            and info.get("conversation_id")
            and keeper.get(d / "wait-for-drop").get("id") == info["conversation_id"]
        ):
            keeper.atomic(d / "wait-for-drop", {})
    except Exception:
        pass
    sys.stdout.buffer.write(raw)


def config(args):
    # Respect project overrides, the existing status program, user keybindings and non-TTY runs.
    if (
        not os.isatty(0)
        or not os.isatty(1)
        or h.active_run()
        or os.environ.get("AGY_HANDOFF_OFF")
        or os.environ.get("AGY_CLI_AUTO_COMPACT_OVERRIDE")
        or os.environ.get("TERM") in ("dumb", None)
        or KEYS.exists()
        or not os.path.isfile(AGY)
    ):
        return None
    flags = {"-c", "--continue", "--no-server"}
    values = {
        "--model",
        "--effort",
        "--mode",
        "--add-dir",
        "--project",
        "--conversation",
        "--resume",
        "-r",
        "--agent",
        "--prompt-interactive",
        "-i",
    }
    it = iter(args)
    for arg in it:
        if arg in flags:
            continue
        if arg.split("=", 1)[0] not in values:
            return None
        if "=" not in arg and next(it, None) is None:
            return None
    user = json.loads(SETTINGS.read_text())
    if user.get("vimMode") or user.get("sharedServer") in ("attach", "auto-start"):
        return None
    line = user.get("statusLine", {}).copy()
    cmd = line.get("command")
    if not cmd or not line.get("enabled", True) or line.get("type") != "command":
        return None
    passthrough = shlex.join(
        [
            "/usr/bin/python3",
            "-I",
            "-B",
            "-S",
            str(HERE / "interactive.py"),
            "--intent-keeper-status",
        ]
    )
    line["command"] = passthrough + " | ( " + cmd + "\n)"
    return dict(statusLine=line)


def copy_window(fd):
    size = fcntl.ioctl(0, termios.TIOCGWINSZ, b"\0" * 8)
    fcntl.ioctl(fd, termios.TIOCSWINSZ, size)


def write(fd, b):
    while b:
        n = os.write(fd, b)
        b = b[n:]


def menu(buf):
    # A response from the native slash-command picker is required before Enter.
    b = re.sub(rb"\x1b\[[0-?]*[ -/]*[@-~]", b"", buf)
    return (
        b"Compact the conversation now" in b
        and b"Select" in b
        and b"Complete" in b
        and b"/compact" in b
        and b"\x1b[?25h" in buf
        and not re.search(
            rb"approval required|allow once|trust this|requires approval|confirm (this|action)",
            b,
            re.I,
        )
    )


class Guard:
    def __init__(self, d):
        self.d = d
        self.turn = None
        self.ready = None
        self.stamp = 0
        self.typed = True
        self.last_enter = 0
        self.last_key = 0

    def key(self, data):
        if self.turn is not None:
            try:
                keeper.atomic(self.d / "armed", {})
            except OSError:
                pass
        self.typed = True
        self.turn = self.ready = None
        self.last_key = time.time_ns()
        if data.endswith(b"\r") and b"\x1b[200~" not in data:
            self.last_enter = self.last_key

    def update(self):
        e = keeper.get(self.d / "event")
        ts = e.get("time", 0)
        if ts <= self.stamp:
            return
        self.stamp = ts
        if e.get("kind") in ("begin", "resume"):
            self.ready = None
            self.turn = e["id"]
            self.typed = (
                self.last_key > ts or self.last_enter != self.last_key or self.last_enter == 0
            )
            if (
                not self.typed
                and os.get_terminal_size(0).columns >= 76
                and os.tcgetpgrp(0) == os.getpgrp()
            ):
                keeper.atomic(self.d / "armed", dict(id=self.turn, step=e["step"]))
            else:
                keeper.atomic(self.d / "armed", {})
        elif (
            e.get("kind") == "saved"
            and self.turn == e.get("id")
            and not self.typed
            and self.last_key < ts
        ):
            self.ready = e

    def eligible(self, fd, pid):
        e = self.ready
        if self.typed or not e:
            return False
        age = time.time() - e["time"] / 1e9
        if age > 12:
            self.ready = None
            return False
        if age < 0.55:
            return False
        state = keeper.get(self.d / "status")
        if (
            state.get("id") != e["id"]
            or state.get("ok") is not True
            or state.get("time", 0) < e["time"] / 1e9
            or time.time() - state["time"] > 10
        ):
            return False
        if (
            os.tcgetpgrp(0) != os.getpgrp()
            or os.tcgetpgrp(fd) != pid
            or os.get_terminal_size(fd).columns < 76
            or termios.tcgetattr(fd)[3] & termios.ICANON
        ):
            return False
        if select.select([0], [], [], 0)[0]:
            return False
        p = chat.log_path(e["id"])
        note, after = chat.validated(p, e["step"])
        return bool(note and not after)


def type_compact(g, fd, pid):
    # Never send keystrokes to an existing external terminal. Only the child PTY
    # is writable; user input always wins. Never answer a confirmation dialog.
    e = g.ready
    keeper.atomic(g.d / "armed", {})
    g.turn = None
    write(fd, COMMAND)
    buf = b""
    start = time.monotonic()
    while time.monotonic() - start < 0.9:
        watch = select.select([0, fd], [], [], 0.04)[0]
        if fd in watch:
            chunk = os.read(fd, 65536)
            if not chunk:
                return
            write(1, chunk)
            buf = (buf + chunk)[-24000:]
        if 0 in watch:
            if menu(buf):
                write(fd, b"\x7f" * len(COMMAND))
            return
        if not watch and menu(buf) and time.monotonic() - start > 0.13:
            if g.eligible(fd, pid):
                keeper.atomic(g.d / "sent", dict(id=e["id"], step=e["step"], time=time.time()))
                if not select.select([0], [], [], 0)[0]:
                    write(fd, b"\r")
                    return
                keeper.atomic(g.d / "sent", {})
            write(fd, b"\x7f" * len(COMMAND))
            return
    # Do not press Enter when the interface is unrecognized.


def drive(fd, pid, d):
    g = Guard(d)
    state = termios.tcgetattr(0)
    try:
        tty.setraw(0, termios.TCSANOW)
        signal.signal(signal.SIGWINCH, lambda *_: copy_window(fd))
        copy_window(fd)
        last = 0
        while True:
            ready = select.select([0, fd], [], [], 0.1)[0]
            if 0 in ready:
                data = os.read(0, 65536)
                if not data:
                    return
                g.key(data)
                write(fd, data)
            if fd in ready:
                data = os.read(fd, 65536)
                if not data:
                    return
                write(1, data)
            if time.monotonic() - last < 0.08:
                continue
            last = time.monotonic()
            try:
                g.update()
                if g.ready and g.eligible(fd, pid):
                    try:
                        type_compact(g, fd, pid)
                    finally:
                        g.ready = None
            except (
                ValueError,
                TypeError,
                OSError,
                KeyError,
                IndexError,
                AttributeError,
            ):
                g.ready = None
    finally:
        termios.tcsetattr(0, termios.TCSANOW, state)


def direct(args):
    os.execv(AGY, [AGY] + args)


def run(args, settings):
    with tempfile.TemporaryDirectory(prefix=h.PREFIX, dir="/private/tmp") as folder:
        pid, fd = pty.fork()
        if pid == 0:
            try:
                os.environ[h.RUN] = folder
                os.execv(AGY, [AGY, "--settings", keeper.dump(settings)] + args)
            finally:
                os._exit(127)

        def stop(signum, frame):
            raise SystemExit(128 + signum)

        signal.signal(signal.SIGTERM, stop)
        signal.signal(signal.SIGHUP, stop)
        try:
            drive(fd, pid, Path(folder))
        except OSError as ex:
            if ex.errno not in (5, 9, 25):
                raise
        finally:
            os.close(fd)
            _, code = os.waitpid(pid, 0)
        return os.waitstatus_to_exitcode(code)


if __name__ == "__main__":
    if sys.argv[1:] in (["--intent-keeper-status"], ["--b-statusline-private"]) and h.active_run():
        status()
    else:
        args = sys.argv[1:]
        try:
            cfg = config(args)
        except Exception:
            cfg = None
        if cfg is None:
            direct(args)
        sys.exit(run(args, cfg))
