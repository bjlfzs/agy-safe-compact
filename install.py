"""Install the current Intent Keeper components into the user's Antigravity profile."""

import argparse
import json
import os
from pathlib import Path
import shlex
import stat
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
SOURCE = HERE / "recovery.py"
NAME = "agy-task-recovery"
CLI = "agy-interactive-b"
DESKTOP = "agy-desktop-handoff"
FILES = {
    CLI: ("cli", ("handoff.py", "interactive.py", "enable.zsh")),
    DESKTOP: ("desktop", ("base.py", "desktop.py", "worker.py")),
}
PYTHON = "/usr/bin/python3" if sys.platform == "darwin" else sys.executable
EVENTS = ("PreInvocation", "PostInvocation", "Stop")
BLOCK = b"""
# >>> agy-interactive-b >>>
if [[ -o interactive && -r "$HOME/.gemini/config/hooks/agy-interactive-b/enable.zsh" ]]; then
  source "$HOME/.gemini/config/hooks/agy-interactive-b/enable.zsh"
fi
# <<< agy-interactive-b <<<
"""


def encode(obj):
    return (json.dumps(obj, indent=2, ensure_ascii=False) + "\n").encode()


def decode(raw, path):
    try:
        obj = json.loads(raw if raw is not None else b"{}")
    except (ValueError, UnicodeError) as exc:
        raise SystemExit(f"Invalid JSON in {path}") from exc
    if not isinstance(obj, dict):
        raise SystemExit(f"Expected an object in {path}")
    return obj


def read(path):
    if path.is_symlink():
        raise SystemExit(f"Refusing symlink: {path}")
    if not path.exists():
        return None
    if not path.is_file() or path.stat().st_nlink != 1:
        raise SystemExit(f"Expected a regular file: {path}")
    return path.read_bytes()


def write(path, data, mode):
    if data is None:
        path.unlink()
        return
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        try:
            tmp.write(data)
            tmp.flush()
            os.fchmod(tmp.fileno(), mode)
            os.fsync(tmp.fileno())
            os.replace(tmp.name, path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)


def apply(changes):
    """Check for concurrent edits and undo only our own writes on error."""
    done = []
    try:
        for path, original, data in changes:
            if read(path) != original:
                raise SystemExit(f"{path} changed during installation. Retry.")
            mode = stat.S_IMODE(path.stat().st_mode) if original is not None else 0o600
            write(path, data, mode if path.name == ".zshrc" else 0o600)
            done.append((path, original, data, mode))
    except BaseException:
        for path, original, data, mode in reversed(done):
            if read(path) == data:
                write(path, original, mode)
        raise


def entry(script, events=EVENTS):
    cmd = shlex.join([PYTHON, "-I", "-B", "-S", str(script)])
    return {key: [{"type": "command", "command": cmd, "timeout": 5}] for key in events}


def sidecar(dest):
    return {
        "command": PYTHON,
        "args": ["-I", "-B", "-S", str(dest / "worker.py")],
        "restart_policy": "on-failure",
        "display_name": "Neon 任务交接",
        "description": "仅本机桌面 Neon 主会话的压缩交接。保留现有 CLI 和桌面 Hook。",
    }


def cli_check(home):
    if not os.access(home / ".local/bin/agy", os.X_OK):
        return "missing ~/.local/bin/agy"
    settings = home / ".gemini/antigravity-cli/settings.json"
    try:
        conf = json.loads(settings.read_bytes())
        line = conf.get("statusLine") or {}
        if (
            conf.get("vimMode")
            or conf.get("sharedServer") in ("attach", "auto-start")
            or settings.with_name("keybindings.json").exists()
        ):
            return "custom keys, Vim or shared server"
        if line.get("type") == "command" and line.get("command") and line.get("enabled", True):
            return "ready"
    except (OSError, ValueError, AttributeError):
        pass
    return "needs a command status line (see README)"


def heartbeat(path):
    try:
        data = json.loads(read(path) or b"{}")
        return 0 <= time.time() - data["time"] < 18
    except (ValueError, TypeError, KeyError, OSError):
        return False


def configure(root, action, target="both"):
    home = root.parent.parent
    cfg, app = root / "hooks.json", root / "config.json"
    folder = root / "hooks"
    dest, cli, desk = folder / (NAME + ".py"), folder / CLI, folder / DESKTOP
    rc = home / ".zshrc"
    launcher = root / "sidecars" / DESKTOP / "sidecar.json"
    runtime = desk / "runtime"
    want_cli = target in ("cli", "both")
    want_desktop = target in ("desktop", "both")
    paths = [root.parent, root, folder]
    if want_cli:
        paths += [cli]
    if want_desktop:
        paths += [desk, runtime, launcher.parent, launcher.parent.parent]
    for path in paths:
        if path.is_symlink() or (path.exists() and not path.is_dir()):
            raise SystemExit(f"Not a regular directory: {path}")
    raw = read(cfg)
    hooks = decode(raw, cfg)
    entries = {
        NAME: entry(dest, ("PreInvocation",)),
        CLI: entry(cli / "handoff.py"),
        DESKTOP: entry(desk / "desktop.py"),
    }
    original_app = read(app) if want_desktop else None
    config = decode(original_app, app)
    sidecars = config.get("sidecars", {})
    if not isinstance(sidecars, dict) or not isinstance(sidecars.get(DESKTOP, {}), dict):
        raise SystemExit("Unexpected desktop sidecar configuration")
    spec = sidecar(desk)
    old_spec = read(launcher) if want_desktop else None
    raw_rc = read(rc) if want_cli else None
    shell = raw_rc or b""

    def matches(key):
        subdir, names = FILES[key]
        return all(
            read(folder / key / name) == (HERE / subdir / name).read_bytes() for name in names
        )

    if action == "status":
        print(
            "Recovery registered:",
            hooks.get(NAME) == entries[NAME],
            "source matches:",
            read(dest) == SOURCE.read_bytes(),
        )
        if want_desktop:
            print(
                "Desktop registered:",
                hooks.get(DESKTOP) == entries[DESKTOP],
                "source matches:",
                matches(DESKTOP),
                "managed sidecar:",
                decode(old_spec, launcher) == spec,
                "enabled:",
                sidecars.get(DESKTOP, {}).get("enabled") is True,
                "heartbeat:",
                heartbeat(runtime / "heartbeat") and not (runtime / "disabled").exists(),
            )
        if want_cli:
            print(
                "CLI registered:",
                hooks.get(CLI) == entries[CLI],
                "source matches:",
                matches(CLI),
                "zsh:",
                BLOCK in shell,
                "prerequisites:",
                cli_check(home),
            )
        return

    enable = action == "enable"
    changes = []

    def plan(path, before, after):
        if before != after:
            changes.append((path, before, after))

    selected = ([DESKTOP] if want_desktop else []) + ([CLI] if want_cli else [])
    for key in [NAME, *selected]:
        if key in hooks and hooks[key] != entries[key]:
            raise SystemExit(f"Different hook already uses {key}")

    if want_cli and (b"# >>> agy-interactive-b" in shell or b"# <<< agy-interactive-b" in shell):
        if (
            shell.count(BLOCK) != 1
            or shell.count(b"# >>> agy-interactive-b") != 1
            or shell.count(b"# <<< agy-interactive-b") != 1
        ):
            raise SystemExit("The managed zsh block was modified. Check ~/.zshrc.")

    if want_desktop:
        if old_spec is not None and decode(old_spec, launcher) != spec:
            raise SystemExit("Different desktop sidecar already installed")
        if old_spec is None and DESKTOP in sidecars and DESKTOP not in hooks:
            raise SystemExit("Another sidecar entry already uses this name")
        if runtime.exists() and runtime.stat().st_mode & 0o077:
            raise SystemExit("The desktop runtime directory must be private")

    backup = root / (NAME + ".before.json")
    if read(backup) is None and enable:
        plan(backup, None, raw if raw is not None else b"{}")

    if enable:
        scripts = [(NAME, SOURCE, dest)]
        for key in selected:
            subdir, names = FILES[key]
            scripts.extend((key, HERE / subdir / name, folder / key / name) for name in names)
        for key, src, out in scripts:
            data, previous = src.read_bytes(), read(out)
            if src.suffix == ".py":
                compile(data, str(out), "exec")
            if previous is not None and previous != data and key not in hooks:
                raise SystemExit(f"Unregistered file already exists: {out}")
            plan(out, previous, data)
        for key in [NAME, *selected]:
            hooks[key] = entries[key]
    else:
        for key in selected:
            hooks.pop(key, None)
        if DESKTOP not in hooks and CLI not in hooks:
            hooks.pop(NAME, None)

    if want_desktop and (enable or old_spec is not None):
        if enable and old_spec is None:
            plan(launcher, None, encode(spec))
        if enable and (runtime / "disabled").exists():
            raise SystemExit("An earlier installation is locked. Check its runtime/disabled flag.")
        if sidecars.get(DESKTOP, {}).get("enabled") is not enable:
            config.setdefault("sidecars", {}).setdefault(DESKTOP, {})["enabled"] = enable
            plan(app, original_app, encode(config))
    if want_cli:
        if enable and BLOCK not in shell:
            plan(rc, raw_rc, shell + BLOCK)
        if not enable and BLOCK in shell:
            plan(rc, raw_rc, shell.replace(BLOCK, b""))
    if hooks != decode(raw, cfg):
        plan(cfg, raw, encode(hooks))
    apply(changes)
    print(action, target, f"({len(changes)} files changed)")
    if enable and want_cli:
        print("CLI prerequisites:", cli_check(home))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("enable", "disable", "status"))
    parser.add_argument("--target", choices=("desktop", "cli", "both"))
    args = parser.parse_args()
    if args.action == "enable" and not args.target:
        parser.error("choose --target desktop, --target cli or --target both")
    if args.action == "enable" and sys.platform != "darwin":
        parser.error("The enhanced adapters currently require macOS")
    os.umask(0o077)
    configure(Path.home() / ".gemini/config", args.action, args.target or "both")
