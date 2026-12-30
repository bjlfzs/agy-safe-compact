"""Managed desktop sidecar. Only the native compact command can be dispatched.
Protocol reference: izomondo/antimetro v1.5.5 (Apache-2.0), src/main.rs and src/ui.html.
This implementation is independent and has no UI, web server or remote endpoints.
"""

import http.client
import os
import sys
import time
import json
import re
import fcntl
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import base as h
from base import chat, keeper


class Native:
    def __init__(self):
        # Use only the host's own managed sidecar context, never a port from a job.
        self.port = None
        addr = os.environ.get("ANTIGRAVITY_LS_ADDRESS", "")
        m = re.fullmatch(r"(?:http://)?(?:127\.0\.0\.1|localhost):(\d{1,5})/?", addr)
        if not m or not 0 < int(m[1]) < 65536:
            raise ValueError
        self.port = int(m[1])
        self.auth = os.environ["ANTIGRAVITY_CSRF_TOKEN"]
        if not self.auth or not self.auth.isprintable():
            raise ValueError

    def _post(self, method, payload):
        if method not in ("GetSlashCommands", "SendUserCascadeMessage"):
            raise ValueError
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            c.request(
                "POST",
                "/exa.language_server_pb.LanguageServerService/" + method,
                body=keeper.dump(payload).encode(),
                headers={
                    "Content-Type": "application/json",
                    "x-codeium-csrf-token": self.auth,
                    "Connection": "close",
                },
            )
            r = c.getresponse()
            if r.status != 200:
                raise RuntimeError("no confirmation")
            if method == "GetSlashCommands":
                return json.loads(r.read(4 * 1024 * 1024))
        finally:
            c.close()

    def info(self, cid):
        result = self._post("GetSlashCommands", dict(cascadeId=cid))
        for c in result.get("commands", []):
            info = c.get("info") or c
            if info.get("name") == "compact":
                return info
        raise RuntimeError("native compact unavailable")

    def compact(self, cid, info):
        if not keeper.ID.fullmatch(cid) or info.get("name") != "compact":
            raise ValueError
        item = dict(item=dict(slashCommand=dict(info=info)))
        self._post("SendUserCascadeMessage", dict(cascadeId=cid, items=[item]))


def dispatch(path, client):
    job = keeper.get(path)
    if not job or time.time() - job.get("time", 0) < 1.0:
        return
    cid = job.get("id", "")
    if not keeper.ID.fullmatch(cid) or path.name != "job-" + cid:
        return
    p = chat.log_path(cid)
    idx = job.get("step")
    if h.state(p) != job or not h.recent(job, cid, idx, "queued", 18):
        if keeper.get(path) == job:
            path.unlink(missing_ok=True)
        return
    # The worker holds an exclusive process lock. Consume before dispatch; never retry a timeout.
    path.unlink(missing_ok=True)
    try:
        if not h.live():
            return
        info = client.info(cid)
        note, after = chat.validated(p, idx)
        if not note or after or note["mode"] != job.get("mode") or h.state(p) != job:
            return
        if not h.recent(job, cid, idx, "queued", 18) or not h.live():
            return
        tail = keeper.read(p)
        if chat.record(tail) != note or not keeper.MODEL.fullmatch(tail[-1].get("model", "")):
            return
        h.mark(p, cid, idx, "issued", mode=note["mode"])
        if note != keeper.get(chat.note_path(p)) or chat.record(keeper.read(p)) != note:
            return
        client.compact(cid, info)
    except Exception as exc:
        if h.state(p) == job:
            h.mark(p, cid, idx, "skipped", error=type(exc).__name__)
        raise


def loop(limit=None, check=None):
    os.umask(0o077)
    data = os.environ.get("ANTIGRAVITY_EXECUTABLE_DATA_DIR", "")
    if (
        not data
        or Path(data) != Path.home() / ".gemini/antigravity/sidecar_data/agy-desktop-handoff/data"
    ):
        return "not-desktop"
    client = Native()
    d = h.runtime()
    with open(d / "lock", "a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        last = -5
        while limit is None or time.time() < limit:
            if (d / "disabled").exists():
                break
            if time.monotonic() - last > 4:
                keeper.atomic(d / "heartbeat", dict(time=time.time()))
                last = time.monotonic()
            for path in d.glob("job-*"):
                if check and not check(path):
                    continue
                try:
                    dispatch(path, client)
                except Exception as ex:
                    print("compact skipped", type(ex).__name__, flush=True)
            time.sleep(0.45)
    return "stopped"


if __name__ == "__main__":
    try:
        loop()
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        print("unavailable", type(exc).__name__, flush=True)
        sys.exit(1)
