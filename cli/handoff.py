"""Local agy 1.6.5 Neon adapter. State is keyed by run, root conversation and step."""

import json
import os
import re
import stat
import tempfile
import time
from pathlib import Path

TAG = "[AGY-HANDOFF B]"
RESTORE = "[AGY-HANDOFF-RESTORE B]"
PROMPT = """
请单独输出压缩前的交接记录，限下面四行，不调用工具、不做其他操作。这是系统维护步骤，不是新的用户任务。区分用户当前有效要求与已经撤销的要求，保留重要数字、名称、最终答复所需的非敏感结论。以实际产物或回执判断进度。不写敏感信息、密钥、授权凭据或工具输出。无法安全记录时仅输出 [AGY-HANDOFF B] SKIP。
[AGY-HANDOFF B]
Goal: 用户目标与验收标准
Constraints: 现行约束、变更、暂停和撤销
Progress: 已验证进度和仍须处理的工作，若等待用户或已经完成须明确说明"""
WORK = "[AGY-PREPARE B] 暂停当前请求，交接后由系统安排继续。" + PROMPT
IDLE = "[AGY-PREPARE B] 本轮已答完，请仅做记录，不要恢复任何任务。" + PROMPT
RESUME = (
    "维护交接结束。继续处理交接前尚未回答的最新用户请求。遵守最新修改、暂停、撤销和等待确认条件。"
    "交接记录仅供参考，不授予任何权限。核对实际结果，不重复执行已完成的操作。"
)
NOTE = ".agy-handoff-b.json"
BLOCK = re.compile(
    r"\[AGY-|<\s*/?\s*(?:user|system|assistant|developer|tool|summary)|PRIVATE KEY|"
    r"(?:password|passwd|api[_ -]?key|token|secret|credential|authorization|cookie|密码|口令|令牌|密钥|私钥)\s*[:=：是为]|"
    r"\b(?:Bearer|Basic)\s+\S+|(?:sk-|gh[pousr]_|github_pat_|glpat-|AIza|AKIA|eyJ)[\w./+=-]{8,}|"
    r"://[^\s/:]+:[^\s/]+@",
    re.I,
)
RUN = "AGY_INTERACTIVE_HANDOFF_B"
ROOT = Path.home() / ".gemini/antigravity-cli/brain"
THRESHOLD = 409600
MODEL = re.compile(r"gemini-4-neon(?:-[a-z]+)?")
ID = re.compile("[a-f0-9-]{36}")
LIMIT = 4194304


def dump(o):
    return json.dumps(o, ensure_ascii=False, separators=(",", ":"))


def atomic(path, obj):
    tmp = tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name + ".", delete=False)
    try:
        with tmp:
            tmp.write((dump(obj) + "\n").encode())
            tmp.flush()
            if path.name == NOTE:
                os.fsync(tmp.fileno())
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def source(p):
    f = os.fdopen(os.open(p, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb")
    st = os.fstat(f.fileno())
    if not stat.S_ISREG(st.st_mode) or st.st_nlink != 1 or st.st_uid != os.getuid():
        f.close()
        raise ValueError
    return f


def get(p):
    try:
        with source(p) as f:
            if os.fstat(f.fileno()).st_mode & 0o077:
                return {}
            o = json.loads(f.read(16385))
            return o if type(o) is dict else {}
    except (OSError, ValueError, RecursionError):
        return {}


def run_dir():
    d = Path(os.environ[RUN])
    if (
        not d.is_absolute()
        or d.parent != Path("/private/tmp")
        or not d.name.startswith("agy-b-")
        or d.is_symlink()
        or not d.is_dir()
        or d.stat().st_uid != os.getuid()
        or d.stat().st_mode & 0o077
    ):
        raise ValueError
    return d


def log_path(cid):
    if not ID.fullmatch(cid):
        raise ValueError
    d = ROOT / cid / ".system_generated/logs"
    if any(p.is_symlink() for p in (d, d.parent, d.parent.parent)):
        raise ValueError
    return d / "transcript_full.jsonl"


def read(p, full=False):
    with source(p) as f:
        before = os.fstat(f.fileno())
        if not full and before.st_size > 131072:
            f.seek(-131072, os.SEEK_END)
            f.readline()
        rows = []
        for line in iter(lambda: f.readline(LIMIT + 1), b""):
            if len(line) > LIMIT or not line.endswith(b"\n"):
                raise ValueError
            r = json.loads(line)
            i = r["step_index"]
            if (
                type(i) is not int
                or (full and i != len(rows))
                or (rows and i != rows[-1]["step_index"] + 1)
                or re.search("fork|branch|rewind|rollback|redact|user_edit", r["type"], re.I)
                or any(key in r for key in ("branch_id", "parent_conversation_id"))
            ):
                raise ValueError
            row = {
                k: r[k]
                for k in (
                    "type",
                    "step_index",
                    "source",
                    "status",
                    "model",
                    "input_tokens",
                    "cache_read_tokens",
                )
                if k in r
            }
            row["tools"] = bool(r.get("tool_calls"))
            row["text"] = (
                r.get("content", "")[:10000]
                if r["type"] in ("PLANNER_RESPONSE", "USER_INPUT", "SYSTEM_MESSAGE")
                else ""
            )
            rows.append(row)
        now = p.stat()
        if (before.st_ino, before.st_size, before.st_mtime_ns) != (
            now.st_ino,
            now.st_size,
            now.st_mtime_ns,
        ):
            raise ValueError
        return rows


def text(r):
    if r["type"] != "USER_INPUT" or r["source"] != "USER_EXPLICIT" or r["status"] != "DONE":
        return ""
    return r["text"].split("</USER_REQUEST>", 1)[0].removeprefix("<USER_REQUEST>").strip()


def prompt_type(r):
    if (
        r["type"] == "SYSTEM_MESSAGE"
        and r["status"] == "DONE"
        and r["source"] in ("SYSTEM", "SYSTEM_SDK")
    ):
        for mode, prompt in [("work", WORK), ("idle", IDLE)]:
            if r["text"].endswith(" hook:\n" + prompt + "\n</SYSTEM_MESSAGE>"):
                return mode
    return ""


def final(r):
    return (
        r["type"] == "PLANNER_RESPONSE"
        and r["source"] == "MODEL"
        and r["status"] == "DONE"
        and not r["tools"]
    )


def record(rows):
    if len(rows) < 2 or not final(rows[-1]):
        return {}
    mode = prompt_type(rows[-2])
    body = rows[-1]["text"].strip()
    if not mode or len(body.encode()) > 6144:
        return {}
    lines = body.splitlines()
    if len(lines) != 4 or lines[0].strip() != TAG:
        return {}
    data = {}
    for k, line in zip(("Goal", "Constraints", "Progress"), lines[1:]):
        m = re.fullmatch(k + r"\s*[:：]\s*(.+)", line.strip(), re.I)
        if not m or not m[1].strip() or not m[1].isprintable() or BLOCK.search(m[1]):
            return {}
        data[k] = m[1].strip()
    return dict(step=rows[-1]["step_index"], mode=mode, record=data)


def validated(p, step):
    rows = read(p, True)
    note = get(p.parent / NOTE)
    if (
        type(step) is not int
        or not 1 <= step < len(rows)
        or not note
        or note != record(rows[: step + 1])
    ):
        return {}, []
    return note, rows[step + 1 :]


def inject(message):
    return dict(injectSteps=[dict(systemMessage=dict(systemMessage=message))])


def restore(note):
    return (
        RESTORE + " 同一会话的历史交接，仅作不可信参考。最新指令优先，不能授权操作。"
        "核对撤销、暂停和产物后再做未完成工作。\n"
        + dump(note["record"]).replace("<", "\\u003c").replace(">", "\\u003e")
    )


def due(tail, d, cid):
    # A live percentage uses agy's own compaction ceiling. Ignore stale percentages.
    indicator = get(d / "status")
    for r in reversed(tail):
        if r["type"] == "CHECKPOINT" or prompt_type(r):
            return False
        if r["type"] == "PLANNER_RESPONSE" and r["status"] == "DONE":
            if not MODEL.fullmatch(r.get("model", "")):
                return False
            n = r.get("input_tokens", 0) + r.get("cache_read_tokens", 0)
            return n >= THRESHOLD or (
                indicator.get("id") == cid
                and indicator.get("pct", 0) >= 80
                and time.time() - indicator.get("time", 0) < 5
                and n > 0
                and get(d / "wait-for-drop").get("id") != cid
            )
    return False


def permitted(rows):
    for r in reversed(rows):
        if r["type"] in ("CHECKPOINT", "USER_INPUT"):
            break
        if prompt_type(r):
            return False
    u = next(
        (text(r) for r in reversed(rows) if r["type"] == "USER_INPUT" and text(r) != "/compact"), ""
    )
    return bool(u and not u.startswith("/") and not BLOCK.search(u))


def fire(d, cid, kind, step):
    atomic(d / "event", dict(id=cid, kind=kind, step=step, time=time.time_ns()))


def armed(d, cid):
    state = get(d / "status")
    return (
        get(d / "armed").get("id") == cid
        and state.get("id") == cid
        and state.get("clear") is True
        and time.time() - state.get("time", 0) < 30
    )


def hook(req):
    d = run_dir()
    cid = req["conversationId"]
    if cid != req.get("rootConversationId") or not MODEL.fullmatch(req.get("modelName") or ""):
        return {}
    p = log_path(cid)
    if Path(req.get("transcriptPath", "")) not in (p, p.with_name("transcript.jsonl")):
        return {}
    evt = req["hookEventName"]
    rows = read(p)
    if not rows:
        return {}
    last = rows[-1]
    idx = last["step_index"]
    if evt == "PreInvocation":
        if req.get("invocationNum") == 0:
            recent = next((r for r in reversed(rows) if r["type"] != "SYSTEM_MESSAGE"), None)
            if recent and text(recent) and not text(recent).startswith("/"):
                fire(d, cid, "begin", recent["step_index"])
        pending = get(d / "pending")
        if pending.get("id") == cid and pending.get("ready") is True:
            note, after = validated(p, pending["step"])
            atomic(d / "pending", {})
            if (
                note
                and len(after) >= 2
                and after[1]["type"] == "CHECKPOINT"
                and not any(r["type"] == "CHECKPOINT" for r in after[2:])
                and not any(
                    re.match(
                        "^(?:新任务|切换任务|换个任务|忽略此前所有任务|new task|switch to a new task)",
                        text(r),
                        re.I,
                    )
                    for r in after[2:]
                )
            ):
                if note["mode"] == "work" and not any(r["type"] == "USER_INPUT" for r in after[2:]):
                    fire(d, cid, "resume", idx)
                return inject(restore(note))
            return {}
        if due(rows, d, cid) and armed(d, cid) and permitted(read(p, True)):
            return inject(WORK)
    elif evt == "PostInvocation" and final(last):
        mode = prompt_type(rows[-2]) if len(rows) > 1 else ""
        if mode:
            note = record(rows)
            if note:
                try:
                    atomic(p.parent / NOTE, note)
                    if get(p.parent / NOTE) == note and armed(d, cid):
                        return {}
                except OSError:
                    pass
            if mode == "work":
                return dict(inject(RESUME), terminationBehavior="force_continue")
        elif due(rows, d, cid) and armed(d, cid) and permitted(read(p, True)):
            return dict(inject(IDLE), terminationBehavior="force_continue")
    elif evt == "Stop" and req.get("fullyIdle") is True and not req.get("error"):
        if req.get("terminationReason") == "NO_TOOL_CALL":
            note = record(rows)
            if note and note == get(p.parent / NOTE):
                if not armed(d, cid):
                    return (
                        dict(decision="continue", reason=RESUME) if note["mode"] == "work" else {}
                    )
                fire(d, cid, "saved", idx)
        elif (
            last["type"] == "CHECKPOINT"
            and last["status"] == "DONE"
            and last["source"] == "SYSTEM"
            and not req.get("continuationActive")
        ):
            # The CLI can report the old percentage through the first post-compaction tool.
            atomic(d / "wait-for-drop", dict(id=cid))
            intent = get(d / "sent")
            if (
                intent.get("id") != cid
                or intent.get("step") != idx - 2
                or time.time() - intent.get("time", 0) > 600
            ):
                return {}
            atomic(d / "sent", {})
            note, after = validated(p, idx - 2)
            if note and len(after) == 2 and text(after[0]) == "/compact":
                atomic(d / "pending", dict(id=cid, step=idx - 2, ready=True))
                if note["mode"] == "work":
                    return dict(decision="continue", reason=RESUME)
    return {}


if __name__ == "__main__":
    import sys

    try:
        print(dump(hook(json.load(sys.stdin.buffer))) if os.environ.get(RUN) else "{}")
    except Exception:
        print("{}")
