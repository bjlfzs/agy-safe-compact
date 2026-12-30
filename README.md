# agy Intent Keeper

[简体中文](README.zh-CN.md) · [Quick start](#quick-start) · [Verify recovery](#verify-recovery) · [Test results](VERIFICATION.md) · [Download v0.2](https://github.com/bjlfzs/agy-intent-keeper/releases/latest) · [MIT](LICENSE)

**Help Gemini Neon pick up a long task after compaction with your latest changes intact.** For the Antigravity desktop app and interactive `agy` on macOS.

> **First request** · Move the CLI and web app to API v2, then delete the v1 client.<br>
> **Later** · Migrate only the CLI. Pause the web migration and keep v1.<br>
> **Dozens of turns later** · Resume web compatibility tests only. Wait for my approval before publishing.

A summary that loses the second turn could send Neon back to deleting v1. A summary that keeps only the last request could confuse resuming tests with resuming the migration. Intent Keeper gives Neon a short account of the current requirements alongside selected original instructions.

**How v0.2 works** · At the threshold, Neon writes a handoff. The hook validates it, saves it and reads it back. Once the conversation is idle, the adapter requests native `/compact`. Recovery waits for a real `CHECKPOINT`. A failed save blocks the adapter's compaction request.

## Quick start

Use macOS with `/usr/bin/python3` 3.9 or later and a working Antigravity installation with Neon. Only the Python standard library is required. You can use Intent Keeper without installing Antimetro.

**Scope and cost** · Installation is global for the current user across projects. A proactive handoff adds a visible model call. Native compaction also consumes quota. Both adapters share a history recovery hook that can reintroduce excerpts in eligible top-level conversations on **both** surfaces, even if you select just one for proactive compaction. Leave it disabled where earlier inputs must never be sent again.

```sh
git clone https://github.com/bjlfzs/agy-intent-keeper.git
cd agy-intent-keeper
/usr/bin/python3 -I -B install.py enable --target desktop
/usr/bin/python3 -I -B install.py status
```

The example enables proactive compaction in the desktop app. Choose the target you use. Adding another target keeps the existing one active.

| `--target` | Proactive handoff | After installation |
| --- | --- | --- |
| `desktop` | Antigravity App | Open the app, wait a few seconds and check status again. Work in a regular Neon chat. |
| `cli` | Interactive agy | Check the CLI prerequisites below. Open a new zsh terminal and run `agy` as usual. |
| `both` | Both surfaces | Check both the desktop heartbeat and the CLI status line. |

To update an existing checkout, let active tasks finish, run `git pull --ff-only`, repeat your chosen `enable` command and restart the relevant clients. An existing matching history hook is reused. Turn off other automatic compaction tools to avoid competing triggers.

### Desktop

Look for `Recovery registered: True`. On the Desktop line, `registered`, `source matches`, `managed sidecar`, `enabled` and `heartbeat` should all be `True`. If the heartbeat stays false, check **Automations → Neon 任务交接**, then fully quit and reopen the app. Antigravity starts the worker and supplies its local connection. There is no need to run `worker.py` yourself.

### CLI

Use `~/.local/bin/agy`, interactive zsh, a terminal at least 76 columns wide and an enabled [command status line](https://antigravity.google/docs/cli/statusline/). Check for `registered: True`, `source matches: True`, `zsh: True` and `prerequisites: ready` on the CLI line. In a new terminal, `whence -w agy` should print `agy: function`.

<details>
<summary>Set up a command status line if you don't have one</summary>

Keep your existing command if you have one. Otherwise merge the following `statusLine` field into `~/.gemini/antigravity-cli/settings.json`, keeping all other settings. This example prints the context percentage.

```json
{
  "statusLine": {
    "enabled": true,
    "type": "command",
    "command": "/usr/bin/python3 -I -B -S -c 'import json,sys; print(\"Ctx %.1f%%\" % ((json.load(sys.stdin).get(\"context_window\") or {}).get(\"used_percentage\") or 0))'"
  }
}
```

</details>

The launcher forwards input through a dedicated pseudo-terminal. It only types into its own child process. New keystrokes, drafts, pending approvals or an unrecognized command menu can cancel automatic submission. Custom bindings, Vim, shared servers, a custom compaction override or special flags can bypass the launcher. Use `command agy` to bypass proactive handoff for one session. Shared history recovery remains active.

## What survives a handoff

| Record | Example |
| --- | --- |
| Goal and acceptance criteria | Move the CLI to v2 and pass compatibility tests |
| Current constraints and cancellations | Keep v1. Web migration stays paused. Resume only the tests. |
| Verified progress, open work and approval gates | CLI migrated. Web tests pending. Wait for approval to publish. |
| Supporting history from the same conversation | First substantive request, recent messages, prioritized changes and the most recent task plan |

The trigger checks input tokens plus cache reads on the last completed model call. **409,600 tokens** is 80% of a 512,000-token reference budget. The CLI can also trigger on a fresh status-line reading of 80%. The display estimate, actual model input and native limit can differ. Checks occur at model-call boundaries, so large tool results can overshoot.

On desktop, the sidecar waits about one second after an idle event, rechecks the conversation, step and saved handoff, then submits the structured native command to the app's local service. **An unanswered request resumes automatically when possible. An answered turn waits for your next normal message.** Antigravity can still compact independently.

## Verify recovery

1. Run `/usr/bin/python3 -B -m unittest -q` from the repository root. Offline tests use temporary directories and no model quota.
2. Work in one long Neon conversation and look for a visible `[AGY-HANDOFF B]` note after crossing the threshold. A manual `/compact` exercises history recovery but skips the automatic trigger.
3. Check the same chat's `transcript_full.jsonl` for the handoff, `/compact`, a genuine `CHECKPOINT`, then `[AGY-HANDOFF-RESTORE B]`. Check that the next action follows your latest constraints. The shared history message carries the protocol marker `[AGY-TASK-RESTORE v1 …]`.

| Local path | Purpose |
| --- | --- |
| `~/.gemini/config/hooks.json` and `~/.gemini/config/hooks/` | Registration and installed scripts. The first hook configuration backup is `~/.gemini/config/agy-task-recovery.before.json`. |
| `~/.gemini/config/sidecars/agy-desktop-handoff/` and `~/.gemini/config/config.json` | Desktop worker manifest and enablement |
| `~/.zshrc` | Marked CLI startup block. The original agy executable stays in place. |
| `~/.gemini/antigravity/brain/<conversation-id>/.system_generated/logs/` | Desktop transcript and `.agy-desktop-b.json` |
| `~/.gemini/antigravity-cli/brain/<conversation-id>/.system_generated/logs/` | CLI transcript and `.agy-handoff-b.json` |

**One live desktop check** · Neon XHigh crossed the threshold at 417,656 tokens. Its first model input after compaction was 25,678 tokens. The reply kept a color change, a cancellation, a partial reinstatement and a pending manual check. A separate simulated write failure produced no compaction request. These [test results](VERIFICATION.md) verify ordering in individual cases. They do not measure a reduction in forgetting rates.

## Limits and removal

Neon can omit details from its handoff. Each conversation keeps the latest note with file mode `0600`. Quoted history and handoffs enter model requests and remain in the chat. Sensitive-text filtering can miss secrets. Keep logs, notes and configuration backups private.

Desktop compaction uses a version-sensitive local interface. Client updates, incomplete logs, intervening input, cancellation or a timeout can skip compaction or require manual continuation. With independent native compaction, the first model call may precede recovery. History confers no authority. Verify prior external actions before repeating them. Handoff prompts are currently in Chinese.

Run the following from the checkout to disable everything. Append `--target cli` or `--target desktop` to the disable command for one adapter. Shared recovery remains registered while the other adapter is active. Reopen the client or terminal. Installed scripts, backups and conversation files remain.

```sh
/usr/bin/python3 -I -B install.py disable
/usr/bin/python3 -I -B install.py status
```

This independent implementation draws on Antimetro's [idle checks](https://github.com/izomondo/antimetro/blob/v1.5.5/src/ui.html#L2963-L3034) and [native command dispatch](https://github.com/izomondo/antimetro/blob/v1.5.5/src/main.rs#L1964-L2013). See the Antigravity documentation for [hooks](https://antigravity.google/docs/hooks/), [sidecars](https://antigravity.google/docs/sidecars/) and [compaction](https://antigravity.google/docs/commands/compact/).
