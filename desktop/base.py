"""State and scheduling for the agy-smart-compact desktop sidecar."""

import os
import sys
import time
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))
import agy_smart_compact as core  # noqa: E402

chat = core.Handoff("desktop")
RUNTIME = Path(__file__).resolve().parent / "runtime"
STATE = ".agy-smart-compact-state"


def runtime():
    d = RUNTIME
    d.mkdir(mode=0o700, exist_ok=True)
    if d.is_symlink() or d.stat().st_uid != os.getuid() or d.stat().st_mode & 0o077:
        raise ValueError
    return d


def live():
    stamp = core.get(RUNTIME / "heartbeat")
    return 0 <= time.time() - stamp.get("time", 0) < 18 and not (RUNTIME / "disabled").exists()


def state(p):
    return core.get(
        core.session_file(p.parent, STATE, ".agy-intent-keeper-state", ".agy-desktop-b-state")
    )


def mark(p, cid, step, phase, **kw):
    obj = dict(id=cid, step=step, phase=phase, time=time.time(), **kw)
    core.atomic(p.parent / STATE, obj)
    if state(p) != obj:
        raise OSError("state not durable")
    return obj


def recent(obj, cid, idx, phase, ttl):
    return (
        obj.get("id") == cid
        and obj.get("step") == idx
        and obj.get("phase") == phase
        and 0 <= time.time() - obj.get("time", 0) < ttl
    )
