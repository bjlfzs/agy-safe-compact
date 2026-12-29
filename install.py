"""Install a self-contained copy under agy's user config. No CLI calls."""
import argparse
import json
import os
from pathlib import Path
import shlex
import sys
import tempfile

NAME = "agy-task-recovery"
SOURCE = Path(__file__).with_name("recovery.py")


def atomic_write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, path)


def configure(root, action):
    cfg = root / "hooks.json"
    dest = root / "hooks" / (NAME + ".py")
    backup = root / (NAME + ".before.json")
    for p in (root.parent, root, dest.parent, dest, cfg, backup):
        if p.is_symlink():
            raise SystemExit(f"Refusing symlink: {p}")
    raw = cfg.read_bytes() if cfg.exists() else b"{}"
    hooks = json.loads(raw)
    if not isinstance(hooks, dict):
        raise SystemExit("Expected an agy hook group object")
    py = "/usr/bin/python3" if sys.platform == "darwin" else sys.executable
    cmd = shlex.join([py, "-I", "-B", "-S", str(dest)])
    entry = {"PreInvocation": [{"type": "command", "command": cmd, "timeout": 5}]}
    if NAME in hooks and hooks[NAME] != entry:
        raise SystemExit("Another configuration already owns " + NAME)
    if action == "status":
        print("registered:", NAME in hooks, "source matches:",
              dest.is_file() and dest.read_bytes() == SOURCE.read_bytes())
        return
    if action == "disable":
        if NAME not in hooks:
            print("Already disabled")
            return
        del hooks[NAME]
    else:
        source = SOURCE.read_bytes()
        compile(source, str(dest), "exec")
        dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if dest.exists() and dest.read_bytes() != source:
            if NAME not in hooks:
                raise SystemExit(f"Unregistered script already exists: {dest}")
            atomic_write(dest.with_suffix(".py.previous"), dest.read_bytes())
        if not dest.exists() or dest.read_bytes() != source:
            atomic_write(dest, source)
        if NAME in hooks:
            print("Active:", dest)
            return
        hooks[NAME] = entry
    if cfg.exists() and cfg.read_bytes() != raw:
        raise SystemExit("hooks.json changed during installation. Retry.")
    if not backup.exists():
        atomic_write(backup, raw)
    atomic_write(cfg, (json.dumps(hooks, ensure_ascii=False, indent=2) + "\n").encode())
    print(action, NAME, cfg)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["enable", "disable", "status"])
    args = parser.parse_args()
    configure(Path.home() / ".gemini" / "config", args.action)
