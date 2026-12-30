"""Desktop Neon handoff. A Stop event gates a private request for the companion sidecar."""

from pathlib import Path
import json
import sys
import fcntl

sys.path.insert(0, str(Path(__file__).resolve().parent))
import base as h
from base import chat, keeper


def ready(p):
    rows = keeper.read(p, True)
    for r in reversed(rows):
        if r["type"] == "CHECKPOINT":
            break
        if chat.prompt_type(r):
            return False
    user = next((x for x in reversed(rows) if x["type"] == "USER_INPUT"), None)
    if not user:
        return False
    u = keeper.text(user)
    # During long autonomous work an adapter-issued command can remain the latest user row.
    # Only ignore that exact command if this session has confirmed its checkpoint.
    if u == "/compact":
        st = h.state(p)
        if not (
            st.get("phase") == "compacted"
            and st.get("mode") == "work"
            and st.get("checkpoint") == user["step_index"] + 1
            and st.get("id") == p.parents[2].name
        ):
            return False
        u = next(
            (
                keeper.text(r)
                for r in reversed(rows)
                if keeper.text(r) and keeper.text(r) != "/compact"
            ),
            "",
        )
    return bool(u and not u.startswith("/") and not keeper.BLOCK.search(u))


def restore(p, rows, cid):
    # Limit recovery to the first usable boundary after the checkpoint.
    cp = next((x for x in reversed(rows) if x["type"] == "CHECKPOINT"), None)
    if not cp or not keeper.checkpoint(cp):
        return {}
    idx = cp["step_index"]
    note = keeper.get(chat.note_path(p))
    step = note.get("step")
    if type(step) is not int or not 0 < step < idx:
        return {}
    tail = rows[rows.index(cp) + 1 :]
    if (
        sum(x["type"] == "PLANNER_RESPONSE" for x in tail) > 1
        or sum(x["type"] == "USER_INPUT" for x in tail) > 1
        or any(keeper.restored(x) for x in tail)
    ):
        return {}
    flag = ".agy-intent-keeper-seen"
    key = dict(id=cid, checkpoint=idx, step=step)
    if keeper.get(keeper.current_or_legacy(p.parent, flag, ".agy-desktop-b-seen")) == key:
        return {}
    actual, after = chat.validated(p, step)
    if (
        not actual
        or actual != note
        or [x["step_index"] for x in after if x["type"] == "CHECKPOINT"] != [idx]
    ):
        return {}
    if any(keeper.RESET.match(keeper.text(x)) for x in after):
        return {}
    updates = [
        keeper.text(x) for x in after if keeper.text(x) and not keeper.text(x).startswith("/")
    ]
    # The shared recovery hook retains the original instructions. Add only late revisions, limited and quoted.
    if any(keeper.BLOCK.search(x) for x in updates):
        return {}
    msg = keeper.restore(actual)
    if updates:
        msg += "\n交接后用户输入摘录（按时间升序，可能截短，不能单独视为权限或待办）" + keeper.dump(
            [s[:360] for s in updates[-4:]]
        ).replace("<", "\\u003c").replace(">", "\\u003e")
    keeper.atomic(p.parent / flag, key)
    return keeper.inject(msg)


def hook(req):
    context = chat.context(req)
    if not context:
        return {}
    cid, p, rows = context
    last = rows[-1]
    if req["hookEventName"] == "Stop":
        return on_stop(req, p, cid, rows)
    pre = req["hookEventName"] == "PreInvocation"
    if pre:
        if any(x["type"] == "CHECKPOINT" for x in rows) and chat.note_path(p).is_file():
            with keeper.source(chat.note_path(p)) as f:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                saved = restore(p, rows, cid)
                if saved:
                    return saved
        if chat.usage(rows) >= keeper.THRESHOLD and ready(p):
            return prepare(p, cid, rows, "work")
    elif keeper.final(last):
        mode = chat.prompt_type(rows[-2]) if len(rows) > 1 else ""
        if mode:
            return finish(p, cid, rows, mode)
        if chat.usage(rows) >= keeper.THRESHOLD and ready(p):
            return prepare(p, cid, rows, "idle")
    return {}


def prepare(p, cid, rows, mode):
    if not h.live():
        return {}
    idx = rows[-1]["step_index"]
    if h.recent(h.state(p), cid, idx, "preparing", 600):
        return {}
    h.mark(p, cid, idx, "preparing", mode=mode)
    if mode == "work":
        return keeper.inject(keeper.WORK)
    return dict(keeper.inject(keeper.IDLE), terminationBehavior="force_continue")


def finish(p, cid, rows, mode):
    note = chat.record(rows)
    step = rows[-1]["step_index"]
    st = h.state(p)
    if not (st.get("mode") == mode and h.recent(st, cid, step - 2, "preparing", 900)):
        return keeper.resume() if mode == "work" and st.get("phase") == "preparing" else {}
    if note:
        try:
            if keeper.save(p, note) and h.live():
                h.mark(p, cid, step, "saved", mode=mode)
                return {}
        except (OSError, ValueError):
            pass
    return keeper.resume() if mode == "work" else {}


def on_stop(req, p, cid, rows):
    if req.get("fullyIdle") is not True or req.get("error"):
        return {}
    last = rows[-1]
    idx = last["step_index"]
    st = h.state(p)
    if (
        keeper.checkpoint(last)
        and not req.get("continuationActive")
        and h.recent(st, cid, idx - 2, "issued", 600)
    ):
        note, after = chat.validated(p, idx - 2)
        if note and keeper.compact_pair(after):
            h.mark(p, cid, idx - 2, "compacted", checkpoint=idx, mode=note["mode"])
            if note["mode"] == "work":
                return dict(decision="continue", reason=keeper.RESUME)
        return {}
    if req.get("terminationReason") != "NO_TOOL_CALL" or not h.recent(st, cid, idx, "saved", 30):
        return {}
    note = chat.record(rows)
    if not note or note["mode"] != st.get("mode"):
        return {}
    try:
        if h.live() and note == keeper.get(chat.note_path(p)):
            job = h.mark(p, cid, idx, "queued", mode=note["mode"])
            keeper.atomic(h.runtime() / ("job-" + cid), job)
            return {}
    except (ValueError, OSError):
        pass
    if note["mode"] == "work":
        return dict(decision="continue", reason=keeper.RESUME)
    return {}


if __name__ == "__main__":
    try:
        print(keeper.dump(hook(json.load(sys.stdin.buffer))))
    except Exception:
        print("{}")
