"""CLI handoff and coordination with the interactive terminal."""

import json
import os
import sys
import time
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))
import agy_smart_compact as core  # noqa: E402

chat = core.Handoff("cli")
RUN = "AGY_SMART_COMPACT_RUN"
PREFIX = "agy-smart-compact-"
# Old terminals may finish a pending restore. Only a new terminal starts a handoff.
RUN_DIRS = {
    RUN: PREFIX,
    "AGY_INTENT_KEEPER_RUN": "agy-intent-keeper-",
    "AGY_INTERACTIVE_HANDOFF_B": "agy-b-",
}


def active_run():
    return next((key for key in RUN_DIRS if os.environ.get(key)), None)


def run_dir():
    key = active_run()
    d = Path(os.environ[key])
    if (
        not d.is_absolute()
        or d.parent != Path("/private/tmp")
        or not d.name.startswith(RUN_DIRS[key])
        or d.is_symlink()
        or not d.is_dir()
        or d.stat().st_uid != os.getuid()
        or d.stat().st_mode & 0o077
    ):
        raise ValueError
    return d


def due(tail, d, cid):
    if not os.environ.get(RUN):
        return False
    n = chat.usage(tail)
    if n >= core.THRESHOLD:
        return True
    indicator = core.get(d / "status")
    return (
        n > 0
        and indicator.get("id") == cid
        and indicator.get("pct", 0) >= 80
        and 0 <= time.time() - indicator.get("time", 0) < 5
        and core.get(d / "wait-for-drop").get("id") != cid
    )


def permitted(rows):
    for r in reversed(rows):
        if r["type"] in ("CHECKPOINT", "USER_INPUT"):
            break
        if chat.prompt_type(r):
            return False
    u = next(
        (
            core.text(r)
            for r in reversed(rows)
            if r["type"] == "USER_INPUT" and core.text(r) != "/compact"
        ),
        "",
    )
    return bool(u and not u.startswith("/") and not core.BLOCK.search(u))


def fire(d, cid, kind, step):
    core.atomic(d / "event", dict(id=cid, kind=kind, step=step, time=time.time_ns()))


def armed(d, cid):
    state = core.get(d / "status")
    return (
        core.get(d / "armed").get("id") == cid
        and state.get("id") == cid
        and state.get("clear") is True
        and time.time() - state.get("time", 0) < 30
    )


def hook(req):
    d = run_dir()
    context = chat.context(req)
    if not context:
        return {}
    cid, p, rows = context
    evt = req["hookEventName"]
    last = rows[-1]
    idx = last["step_index"]
    if evt == "PreInvocation":
        if req.get("invocationNum") == 0:
            recent = next((r for r in reversed(rows) if r["type"] != "SYSTEM_MESSAGE"), None)
            if recent and core.text(recent) and not core.text(recent).startswith("/"):
                fire(d, cid, "begin", recent["step_index"])
        pending = core.get(d / "pending")
        if pending.get("id") == cid and pending.get("ready") is True:
            note, after = chat.validated(p, pending["step"])
            core.atomic(d / "pending", {})
            if (
                note
                and core.compact_pair(after[:2])
                and not any(r["type"] == "CHECKPOINT" for r in after[2:])
                and not any(core.RESET.match(core.text(r)) or core.restored(r) for r in after[2:])
            ):
                if note["mode"] == "work" and not any(r["type"] == "USER_INPUT" for r in after[2:]):
                    fire(d, cid, "resume", idx)
                return core.inject(core.restore(note))
            return {}
        if due(rows, d, cid) and armed(d, cid) and permitted(core.read(p, True)):
            return core.inject(core.WORK)
    elif evt == "PostInvocation" and core.final(last):
        mode = chat.prompt_type(rows[-2]) if len(rows) > 1 else ""
        if mode:
            note = chat.record(rows)
            if note:
                try:
                    if core.save(p, note) and armed(d, cid):
                        return {}
                except (OSError, ValueError):
                    pass
            if mode == "work":
                return core.resume()
        elif due(rows, d, cid) and armed(d, cid) and permitted(core.read(p, True)):
            return dict(core.inject(core.IDLE), terminationBehavior="force_continue")
    elif evt == "Stop" and req.get("fullyIdle") is True and not req.get("error"):
        if req.get("terminationReason") == "NO_TOOL_CALL":
            note = chat.record(rows)
            if note and note == core.get(chat.note_path(p)):
                if not armed(d, cid):
                    return (
                        dict(decision="continue", reason=core.RESUME)
                        if note["mode"] == "work"
                        else {}
                    )
                fire(d, cid, "saved", idx)
        elif core.checkpoint(last) and not req.get("continuationActive"):
            # The CLI can report the old percentage through the first post-compaction tool.
            core.atomic(d / "wait-for-drop", dict(id=cid))
            intent = core.get(d / "sent")
            if (
                intent.get("id") != cid
                or intent.get("step") != idx - 2
                or time.time() - intent.get("time", 0) > 600
            ):
                return {}
            core.atomic(d / "sent", {})
            note, after = chat.validated(p, idx - 2)
            if note and core.compact_pair(after):
                core.atomic(d / "pending", dict(id=cid, step=idx - 2, ready=True))
                if note["mode"] == "work":
                    return dict(decision="continue", reason=core.RESUME)
    return {}


if __name__ == "__main__":
    try:
        print(core.dump(hook(json.load(sys.stdin.buffer))) if active_run() else "{}")
    except Exception:
        print("{}")
