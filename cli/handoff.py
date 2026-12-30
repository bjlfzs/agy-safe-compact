"""CLI handoff and coordination with the interactive terminal."""

import json
import os
import sys
import time
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))
import agy_intent_keeper as keeper  # noqa: E402

chat = keeper.Handoff("cli")
RUN = "AGY_INTENT_KEEPER_RUN"
LEGACY_RUN = "AGY_INTERACTIVE_HANDOFF_B"
PREFIX = "agy-intent-keeper-"


def active_run():
    return os.environ.get(RUN) or os.environ.get(LEGACY_RUN)


def run_dir():
    d = Path(active_run())
    if (
        not d.is_absolute()
        or d.parent != Path("/private/tmp")
        or not d.name.startswith(PREFIX if os.environ.get(RUN) else "agy-b-")
        or d.is_symlink()
        or not d.is_dir()
        or d.stat().st_uid != os.getuid()
        or d.stat().st_mode & 0o077
    ):
        raise ValueError
    return d


def due(tail, d, cid):
    # An already running v0.2 terminal can finish an older handoff but cannot read new notes.
    if not os.environ.get(RUN):
        return False
    n = chat.usage(tail)
    if n >= keeper.THRESHOLD:
        return True
    indicator = keeper.get(d / "status")
    return (
        n > 0
        and indicator.get("id") == cid
        and indicator.get("pct", 0) >= 80
        and 0 <= time.time() - indicator.get("time", 0) < 5
        and keeper.get(d / "wait-for-drop").get("id") != cid
    )


def permitted(rows):
    for r in reversed(rows):
        if r["type"] in ("CHECKPOINT", "USER_INPUT"):
            break
        if chat.prompt_type(r):
            return False
    u = next(
        (
            keeper.text(r)
            for r in reversed(rows)
            if r["type"] == "USER_INPUT" and keeper.text(r) != "/compact"
        ),
        "",
    )
    return bool(u and not u.startswith("/") and not keeper.BLOCK.search(u))


def fire(d, cid, kind, step):
    keeper.atomic(d / "event", dict(id=cid, kind=kind, step=step, time=time.time_ns()))


def armed(d, cid):
    state = keeper.get(d / "status")
    return (
        keeper.get(d / "armed").get("id") == cid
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
            if recent and keeper.text(recent) and not keeper.text(recent).startswith("/"):
                fire(d, cid, "begin", recent["step_index"])
        pending = keeper.get(d / "pending")
        if pending.get("id") == cid and pending.get("ready") is True:
            note, after = chat.validated(p, pending["step"])
            keeper.atomic(d / "pending", {})
            if (
                note
                and keeper.compact_pair(after[:2])
                and not any(r["type"] == "CHECKPOINT" for r in after[2:])
                and not any(
                    keeper.RESET.match(keeper.text(r)) or keeper.restored(r) for r in after[2:]
                )
            ):
                if note["mode"] == "work" and not any(r["type"] == "USER_INPUT" for r in after[2:]):
                    fire(d, cid, "resume", idx)
                return keeper.inject(keeper.restore(note))
            return {}
        if due(rows, d, cid) and armed(d, cid) and permitted(keeper.read(p, True)):
            return keeper.inject(keeper.WORK)
    elif evt == "PostInvocation" and keeper.final(last):
        mode = chat.prompt_type(rows[-2]) if len(rows) > 1 else ""
        if mode:
            note = chat.record(rows)
            if note:
                try:
                    if keeper.save(p, note) and armed(d, cid):
                        return {}
                except (OSError, ValueError):
                    pass
            if mode == "work":
                return keeper.resume()
        elif due(rows, d, cid) and armed(d, cid) and permitted(keeper.read(p, True)):
            return dict(keeper.inject(keeper.IDLE), terminationBehavior="force_continue")
    elif evt == "Stop" and req.get("fullyIdle") is True and not req.get("error"):
        if req.get("terminationReason") == "NO_TOOL_CALL":
            note = chat.record(rows)
            if note and note == keeper.get(chat.note_path(p)):
                if not armed(d, cid):
                    return (
                        dict(decision="continue", reason=keeper.RESUME)
                        if note["mode"] == "work"
                        else {}
                    )
                fire(d, cid, "saved", idx)
        elif keeper.checkpoint(last) and not req.get("continuationActive"):
            # The CLI can report the old percentage through the first post-compaction tool.
            keeper.atomic(d / "wait-for-drop", dict(id=cid))
            intent = keeper.get(d / "sent")
            if (
                intent.get("id") != cid
                or intent.get("step") != idx - 2
                or time.time() - intent.get("time", 0) > 600
            ):
                return {}
            keeper.atomic(d / "sent", {})
            note, after = chat.validated(p, idx - 2)
            if note and keeper.compact_pair(after):
                keeper.atomic(d / "pending", dict(id=cid, step=idx - 2, ready=True))
                if note["mode"] == "work":
                    return dict(decision="continue", reason=keeper.RESUME)
    return {}


if __name__ == "__main__":
    try:
        print(keeper.dump(hook(json.load(sys.stdin.buffer))) if active_run() else "{}")
    except Exception:
        print("{}")
