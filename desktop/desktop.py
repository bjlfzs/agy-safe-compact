"""Desktop Neon handoff. A Stop event gates a private request for the companion sidecar."""

from pathlib import Path
import json
import sys
import re
import fcntl

sys.path.insert(0, str(Path(__file__).resolve().parent))
import base as h

RESET = re.compile(
    r"^(?:新任务|切换任务|换个任务|忽略(?:此前|之前)(?:所有)?任务|new task|switch to a new task)",
    re.I,
)


def threshold(rows):
    for r in reversed(rows):
        if r["type"] == "CHECKPOINT" or h.prompt_type(r):
            return False
        if r["type"] == "PLANNER_RESPONSE":
            return (
                r["status"] == "DONE"
                and bool(h.MODEL.fullmatch(r.get("model", "")))
                and r.get("input_tokens", 0) + r.get("cache_read_tokens", 0) >= h.THRESHOLD
            )
    return False


def ready(p):
    rows = h.read(p, True)
    for r in reversed(rows):
        if r["type"] == "CHECKPOINT":
            break
        if h.prompt_type(r):
            return False
    user = next((x for x in reversed(rows) if x["type"] == "USER_INPUT"), None)
    if not user:
        return False
    u = h.text(user)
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
        u = next((h.text(r) for r in reversed(rows) if h.text(r) and h.text(r) != "/compact"), "")
    return bool(u and not u.startswith("/") and not h.BLOCK.search(u))


def restore(p, rows, cid):
    # Limit recovery to the first usable boundary after the checkpoint.
    cp = next((x for x in reversed(rows) if x["type"] == "CHECKPOINT"), None)
    if not cp or cp["status"] != "DONE" or cp["source"] != "SYSTEM":
        return {}
    idx = cp["step_index"]
    note = h.get(p.parent / h.NOTE)
    step = note.get("step")
    if type(step) is not int or not 0 < step < idx:
        return {}
    tail = rows[rows.index(cp) + 1 :]
    if (
        sum(x["type"] == "PLANNER_RESPONSE" for x in tail) > 1
        or sum(x["type"] == "USER_INPUT" for x in tail) > 1
        or any(x["type"] == "SYSTEM_MESSAGE" and h.RESTORE in x["text"] for x in tail)
    ):
        return {}
    flag = p.parent / ".agy-desktop-b-seen"
    key = dict(id=cid, checkpoint=idx, step=step)
    if h.get(flag) == key:
        return {}
    actual, after = h.validated(p, step)
    if (
        not actual
        or actual != note
        or [x["step_index"] for x in after if x["type"] == "CHECKPOINT"] != [idx]
    ):
        return {}
    if any(RESET.match(h.text(x)) for x in after):
        return {}
    updates = [h.text(x) for x in after if h.text(x) and not h.text(x).startswith("/")]
    # The shared recovery hook retains the original instructions. Add only late revisions, limited and quoted.
    if any(h.BLOCK.search(x) for x in updates):
        return {}
    msg = h.restore(actual)
    if updates:
        msg += "\n交接后用户输入摘录（按时间升序，可能截短，不能单独视为权限或待办）" + h.dump(
            [s[:360] for s in updates[-4:]]
        ).replace("<", "\\u003c").replace(">", "\\u003e")
    h.atomic(flag, key)
    return h.inject(msg)


def hook(req):
    cid = req.get("conversationId", "")
    if (
        not cid
        or cid != req.get("rootConversationId")
        or not h.MODEL.fullmatch(req.get("modelName") or "")
        or req.get("hookEventName") not in ("PreInvocation", "PostInvocation", "Stop")
    ):
        return {}
    p = h.log_path(cid)
    if Path(req.get("transcriptPath", "")) not in (p, p.with_name("transcript.jsonl")):
        return {}
    rows = h.read(p)
    if not rows:
        return {}
    last = rows[-1]
    if req["hookEventName"] == "Stop":
        return on_stop(req, p, cid, rows)
    pre = req["hookEventName"] == "PreInvocation"
    if pre:
        if any(x["type"] == "CHECKPOINT" for x in rows) and (p.parent / h.NOTE).is_file():
            with h.source(p.parent / h.NOTE) as f:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                saved = restore(p, rows, cid)
                if saved:
                    return saved
        if threshold(rows) and ready(p):
            return prepare(p, cid, rows, "work")
    elif h.final(last):
        mode = h.prompt_type(rows[-2]) if len(rows) > 1 else ""
        if mode:
            return finish(p, cid, rows, mode)
        if threshold(rows) and ready(p):
            return prepare(p, cid, rows, "idle")
    return {}


def resume():
    return dict(h.inject(h.RESUME), terminationBehavior="force_continue")


def prepare(p, cid, rows, mode):
    if not h.live():
        return {}
    idx = rows[-1]["step_index"]
    if h.recent(h.state(p), cid, idx, "preparing", 600):
        return {}
    h.mark(p, cid, idx, "preparing", mode=mode)
    if mode == "work":
        return h.inject(h.WORK)
    return dict(h.inject(h.IDLE), terminationBehavior="force_continue")


def finish(p, cid, rows, mode):
    note = h.record(rows)
    step = rows[-1]["step_index"]
    st = h.state(p)
    if not (st.get("mode") == mode and h.recent(st, cid, step - 2, "preparing", 900)):
        return resume() if mode == "work" and st.get("phase") == "preparing" else {}
    if note:
        try:
            h.atomic(p.parent / h.NOTE, note)
            if h.get(p.parent / h.NOTE) == note and h.live():
                h.mark(p, cid, step, "saved", mode=mode)
                return {}
        except (OSError, ValueError):
            pass
    return resume() if mode == "work" else {}


def on_stop(req, p, cid, rows):
    if req.get("fullyIdle") is not True or req.get("error"):
        return {}
    last = rows[-1]
    idx = last["step_index"]
    st = h.state(p)
    if (
        last["type"] == "CHECKPOINT"
        and last["source"] == "SYSTEM"
        and last["status"] == "DONE"
        and not req.get("continuationActive")
        and h.recent(st, cid, idx - 2, "issued", 600)
    ):
        note, after = h.validated(p, idx - 2)
        if note and len(after) == 2 and h.text(after[0]) == "/compact":
            h.mark(p, cid, idx - 2, "compacted", checkpoint=idx, mode=note["mode"])
            if note["mode"] == "work":
                return dict(decision="continue", reason=h.RESUME)
        return {}
    if req.get("terminationReason") != "NO_TOOL_CALL" or not h.recent(st, cid, idx, "saved", 30):
        return {}
    note = h.record(rows)
    if not note or note["mode"] != st.get("mode"):
        return {}
    try:
        if h.live() and note == h.get(p.parent / h.NOTE):
            job = h.mark(p, cid, idx, "queued", mode=note["mode"])
            h.atomic(h.runtime() / ("job-" + cid), job)
            return {}
    except (ValueError, OSError):
        pass
    if note["mode"] == "work":
        return dict(decision="continue", reason=h.RESUME)
    return {}


if __name__ == "__main__":
    try:
        print(h.dump(hook(json.load(sys.stdin.buffer))))
    except Exception:
        print("{}")
