# agy Intent Keeper

[简体中文](README.zh-CN.md) · [Verification](VERIFICATION.md) · [MIT](LICENSE)

A lightweight, unofficial hook for Google Antigravity. After context compaction, it brings back the original task, important corrections, cancellations and the latest plan from the same main conversation. It runs locally with the Python standard library and makes no extra model calls.

## Why keep older turns?

| Turn | User message |
| --- | --- |
| 1 | Prepare exhibit cards A and B. |
| 2 | Cancel B. Only prepare A. |
| 3–49 | Continue. |

Keeping only the first request and the last 47 messages loses the cancellation. Intent Keeper collapses simple follow-ups and gives likely changes a separate budget. The model gets the first request and the correction in order. If the last recorded plan predates the correction, the hook labels it as historical and asks for verification.

## Try it on macOS

Tested with agy CLI 1.6.4 and system Python 3.9.6. Run the offline tests in a writable checkout before enabling anything.

```sh
git clone https://github.com/bjlfzs/agy-intent-keeper.git
cd agy-intent-keeper
/usr/bin/python3 -B -m unittest -q
```

**Scope and privacy** — Enabling this hook affects all local projects for the current user. Restored text goes into conversation history as a system message and is sent to the model with normal requests. It costs input tokens. The filter for common credential patterns is best effort. If a project cannot tolerate earlier input being sent again, leave the hook disabled.

```sh
/usr/bin/python3 -I -B install.py enable
/usr/bin/python3 -I -B install.py status
```

The installer adds the `agy-task-recovery` group to `~/.gemini/config/hooks.json` and copies [recovery.py](recovery.py) into the adjacent `hooks/` directory. It preserves other groups and saves the full original configuration as `agy-task-recovery.before.json` on first installation. Keep that backup private. Rerun `enable` after an update. The status check compares files and registration only.

To disable the hook, run the following command. It removes the group and leaves the script, backups and past messages in place.

```sh
/usr/bin/python3 -I -B install.py disable
```

## How recovery works

1. At [PreInvocation](https://antigravity.google/docs/hooks/), the script checks the current main conversation's log tail for a recent completed system checkpoint. It skips subagents. It only scans the full transcript for recovery.
2. Within **48 user messages**, the hook prioritizes the initial task and up to 24 likely changes, including up to eight especially high-priority turns such as cancellations and reinstatements. Recent messages fill the remaining space. English and Chinese patterns guide selection. They do not decide which actions are authorized.
3. It adds up to **18 items** from the latest `update_steps` call, prioritizing unfinished work. The model must check the reported state against later user changes and actual results. Without a plan, it is asked to reconstruct what remains.
4. The JSON response is capped at **20 KiB**. Checkpoint markers and a short lock prevent repeated injection. A per-conversation file named `.agy-task-restore-v1` stores a step number and timestamp only. The hook keeps no separate copy of your messages.

## Limits

- Antigravity performs [compaction](https://antigravity.google/docs/commands/compact/). Bare `/compact` pauses until the next prompt. With automatic compaction the first action can occur before recovery. The hook can catch up at the next model call, or on the next user turn after a direct answer.
- Rules can miss implicit edits. Dense changes can exceed the budget. Long messages may be excerpted and log lines over 4 MiB skipped. Reverted branches are not reconstructed. The instructions injected by this release are in Chinese.
- Treat restored history as untrusted context. Check permissions and receipts before side effects. Do not use this hook as an enforcement mechanism.
- Desktop coverage is limited to replay tests. Linux is unverified. Native Windows lacks the Unix `fcntl` module used here.

[Verification notes](VERIFICATION.md) distinguish message recovery from task accuracy. For other approaches, see [Context Anchor](https://github.com/Aice-Chen/agy-context-anchor) and [ACV Rehydrate](https://github.com/elvisc06/antigravity-context-viewer/pull/587).
