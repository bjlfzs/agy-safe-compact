# agy-smart-compact

[简体中文](README.zh-CN.md) · [Quick start](#quick-start) · [Test results](VERIFICATION.md) · [Download v0.2.1](https://github.com/bjlfzs/agy-smart-compact/releases/tag/v0.2.1) · [MIT](LICENSE)

**Structured context management for Gemini Neon on macOS.** Keep the latest requirements in view when long conversations compact in Antigravity desktop or the interactive `agy` CLI.

> **First request** · Migrate the CLI and web app to the new API. Remove the old client.<br>
> **Later** · Pause the web migration and keep the old client.<br>
> **Fifty turns later** · Resume web compatibility tests only. Wait for approval before publishing.

After compaction, will Neon restart the migration or just run the tests? A summary can miss the distinction. At about **80% context usage**, agy-smart-compact asks Neon for a structured handoff. After compaction, the hook restores it alongside selected original instructions to reduce the risk of losing changes and cancellations.

| Handoff field | What Neon should carry forward |
| --- | --- |
| `Goal` | Migrate the CLI to the new API and pass compatibility tests. |
| `Constraints` | Keep the old client. Web migration remains paused. Publish only with approval. |
| `Progress` | CLI migrated. Web compatibility tests still pending. |

The hook checks all three fields, saves the note and reads it back. Only then can the adapter request native `/compact` when the client is idle. **If saving fails, the adapter skips compaction.** Recovery waits for a completed `CHECKPOINT`. Interrupted work can resume automatically. A completed turn waits for your next message.

## Quick start

Requires macOS, `/usr/bin/python3` 3.9 or later and a working Antigravity installation with Neon. Only the Python standard library is required. No separate Antimetro installation is needed.

```sh
git clone https://github.com/bjlfzs/agy-smart-compact.git
cd agy-smart-compact
/usr/bin/python3 -I -B install.py enable --target desktop
/usr/bin/python3 -I -B install.py status
```

If you downloaded the ZIP, extract it and run the last two commands from its directory. Replace `desktop` with your preferred target.

| Target | How to use it | What to check in `status` |
| --- | --- | --- |
| `desktop` | Open Antigravity and look for **Automations → agy-smart-compact · Neon 任务交接**. | Desktop registration, source match, managed sidecar, enabled and heartbeat all show `True`. |
| `cli` | Open a new zsh terminal and type `agy` as usual. | CLI registration, source match and zsh show `True`. Prerequisites show `ready`. |
| `both` | Use either client. | Check both rows and `Recovery registered: True`. |

On desktop, give the worker a few seconds to start. If the heartbeat stays false, check the automation is enabled and restart the app. The app manages the worker.

**Scope and cost** · The selected adapters run across the current user's projects. Both share a history hook that can restore excerpts in eligible top-level chats on **both clients**, even if you choose just one for proactive compaction. Each proactive handoff adds a visible model call. Native compaction can use additional quota. Avoid running a second automatic compactor.

### CLI prerequisites

Use interactive zsh, `~/.local/bin/agy`, at least 76 terminal columns and an enabled [command status line](https://antigravity.google/docs/cli/statusline/). In a new terminal, `whence -w agy` should print `agy: function`.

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

## Update or disable

Finish active work first. From an existing checkout, run `git pull --ff-only` if it tracks this repository, or use a fresh clone. Repeat `enable` for the clients you use, then restart the app and open a new terminal. The installer migrates unchanged managed shell entries in place. It preserves unrelated settings and stops on conflicting registrations. Old scripts and notes remain on disk. Compatible historical notes are checked against their original transcript.

To disable all components, run the following commands, then restart the clients. Add `--target cli` or `--target desktop` to disable one adapter. The history hook stays active while either adapter is registered.

```sh
/usr/bin/python3 -I -B install.py disable
/usr/bin/python3 -I -B install.py status
```

## Verify recovery

1. Run `/usr/bin/python3 -B -m unittest -q` from the repository root. The offline suite needs no model account.
2. In a long, non-sensitive Neon conversation, watch for `[AGY-SMART-COMPACT HANDOFF]`. A manual `/compact` bypasses the automatic trigger.
3. Check the same transcript for the handoff, `/compact`, a completed `CHECKPOINT` and `[AGY-SMART-COMPACT RESTORE]` in order. Verify that Neon follows the latest change. The separate `[AGY-TASK-RESTORE v1 …]` marker identifies the history hook.

**v0.2.1 verification** · 94 offline tests passed. Three previously recorded Neon checkpoints replayed successfully, each returning all three saved fields once. The replay measures faithful recovery of stored data. It cannot tell whether the original summary missed a requirement. See [test methods and earlier live checks](VERIFICATION.md).

## How it works

[agy_smart_compact.py](agy_smart_compact.py) implements the shared format, threshold check, transcript validation and recovery. The default threshold is **409,600 tokens**, 80% of a 512,000-token reference budget, counting model input plus cache reads. The CLI can also trigger on a fresh status-line reading of 80%. The desktop worker waits about a second after an idle event and rechecks the note before submitting the command.

[recovery.py](recovery.py) separately selects the first substantive request, recent inputs, important revisions and the latest task plan. The two clients have separate storage roots, even for identical conversation IDs.

| Local path | Purpose |
| --- | --- |
| `~/.gemini/config/hooks.json` and `~/.gemini/config/hooks/` | Hook registrations and scripts. First backup at `~/.gemini/config/agy-task-recovery.before.json`. |
| `~/.gemini/config/sidecars/agy-desktop-handoff/` and `~/.gemini/config/config.json` | Managed worker and enablement. The internal sidecar ID stays stable across updates. |
| `~/.zshrc` | Managed CLI block. The original binary stays in place. |
| `~/.gemini/antigravity/brain/<id>/.system_generated/logs/` | Desktop transcript and `.agy-smart-compact.json` |
| `~/.gemini/antigravity-cli/brain/<id>/.system_generated/logs/` | CLI transcript and `.agy-smart-compact.json` |

**Limits and privacy** · Model-generated handoffs can omit details. Checks happen at model-call boundaries. Large results may cross the threshold, and Antigravity can compact independently before recovery runs. Client updates, new input and pending approvals can interrupt the flow. Handoff prompts are currently in Chinese. Check external actions before repeating them.

Notes are stored per conversation with file mode `0600`. Restored text goes to the model and stays in the chat. Sensitive-text filters can miss secrets. Keep logs and backups private and leave the hook disabled where earlier inputs must never be resent.

This independent implementation draws on Antimetro's [idle checks](https://github.com/izomondo/antimetro/blob/v1.5.5/src/ui.html#L2963-L3034) and [native command dispatch](https://github.com/izomondo/antimetro/blob/v1.5.5/src/main.rs#L1964-L2013). See the Antigravity documentation for [hooks](https://antigravity.google/docs/hooks/), [sidecars](https://antigravity.google/docs/sidecars/) and [compaction](https://antigravity.google/docs/commands/compact/).
