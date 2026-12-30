# agy-safe-compact

[简体中文](README.zh-CN.md) · [Quick start](#quick-start) · [Verification](VERIFICATION.md) · [Download v0.2.1](https://github.com/bjlfzs/agy-safe-compact/releases/tag/v0.2.1) · [MIT](LICENSE)

**Low-loss context compaction for Antigravity (`agy`) on macOS.** Keeps mid-chat requirement changes, constraints, and open work from slipping away when long Gemini Neon conversations compact—on both Antigravity Desktop and the interactive `agy` CLI.

> **Turn 1:** Migrate the CLI and web app to the new API, then delete the old client.<br>
> **Later:** Pause the web migration and keep the old client.<br>
> **50 turns later:** Resume web compatibility tests only. Wait for approval before publishing.

After `/compact`, will Neon only run the tests—or restart the web migration and delete the old client? Plain summaries easily drop a mid-chat reversal. `agy-safe-compact` reduces that amnesia risk by taking a structured handoff before compaction and pairing it with curated original prompts afterward.

## How it works

1. **Handoff at ~80%** — Near the limit (`409,600` tokens on `gemini-4-neon*`, ~80% of 512K; CLI also watches its status line), Neon captures active state in three fields:

   | Field | Example carried across `/compact` |
   | --- | --- |
   | `Goal` | Migrate the CLI to the new API and pass compatibility tests. |
   | `Constraints` | Keep the old client. Web migration stays paused. Publish only with approval. |
   | `Progress` | CLI migrated; web compatibility tests still pending. |

2. **Save before compacting** — All three fields are validated, saved to `.agy-smart-compact.json` (`0600`), and read back. Native `/compact` runs only once idle; **if saving fails, compaction is skipped.**
3. **Dual restore after `CHECKPOINT`** — After compaction finishes, `agy-safe-compact` restores the handoff plus curated original prompts (first substantive request, recent inputs, key revisions/cancellations, latest task plan). Interrupted turns can auto-resume; finished turns wait for your next message.

<details>
<summary>Under the hood & local files</summary>

- [agy_smart_compact.py](agy_smart_compact.py) handles the handoff schema, `gemini-4-neon*` threshold checks (model input + cache reads vs. `409,600` tokens; CLI can also trigger at 80% on a fresh status-line reading), transcript validation, and handoff recovery. On Desktop, the worker waits ~1 second after an idle event and rechecks the saved note before sending `/compact`.
- [recovery.py](recovery.py) selects original user excerpts from the transcript. Desktop and CLI use separate storage roots, so identical conversation IDs never share note files.
- To preserve seamless upgrades for existing installations, internal module names, sidecar IDs, and log markers keep their original `agy-smart-compact` / `agy-desktop-handoff` identifiers.

| Local path | Purpose |
| --- | --- |
| `~/.gemini/config/hooks.json`, `~/.gemini/config/hooks/` | Hook registrations and scripts (first backup at `~/.gemini/config/agy-task-recovery.before.json`). |
| `~/.gemini/config/sidecars/agy-desktop-handoff/`, `~/.gemini/config/config.json` | Managed Desktop worker and enablement (internal sidecar ID stays stable across updates). |
| `~/.zshrc` | Managed CLI wrapper block; the original `agy` binary stays untouched. |
| `~/.gemini/antigravity/brain/<id>/.system_generated/logs/` | Desktop transcript and `.agy-smart-compact.json`. |
| `~/.gemini/antigravity-cli/brain/<id>/.system_generated/logs/` | CLI transcript and `.agy-smart-compact.json`. |

</details>

## Quick start

**Requirements:** macOS, `/usr/bin/python3` 3.9+ (standard library only; no Antimetro needed), and Antigravity with Gemini Neon.

```sh
git clone https://github.com/bjlfzs/agy-safe-compact.git
cd agy-safe-compact
/usr/bin/python3 -I -B install.py enable --target desktop
/usr/bin/python3 -I -B install.py status
```

Downloaded the ZIP instead? Unzip it and run the last two commands inside that folder. Replace `desktop` with `cli` or `both`:

| Target | How to use | What `status` should show |
| --- | --- | --- |
| `desktop` | Antigravity → **Automations → `agy-smart-compact · Neon 任务交接`** | Desktop registration, source match, managed sidecar, enabled, and heartbeat all `True`. |
| `cli` | Open a new zsh terminal and run `agy` as usual. | CLI registration, source match, and zsh `True`; prerequisites `ready`. |
| `both` | Use either client. | Both rows above plus `Recovery registered: True`. |

Give Desktop a few seconds for `heartbeat` to turn `True` (if it stays `False`, confirm the automation is enabled and restart Antigravity; the app manages the worker).

**CLI prerequisites:** interactive zsh, `~/.local/bin/agy`, ≥76 columns, and an enabled [command status line](https://antigravity.google/docs/cli/statusline/) (`whence -w agy` → `agy: function`). Bypass proactive handoff once with `command agy` (shared history recovery stays on).

<details>
<summary>CLI status line setup & PTY launcher notes</summary>

Keep your existing command status line if you already have one. Otherwise merge this `statusLine` block into `~/.gemini/antigravity-cli/settings.json` without removing other keys:

```json
{
  "statusLine": {
    "enabled": true,
    "type": "command",
    "command": "/usr/bin/python3 -I -B -S -c 'import json,sys; print(\"Ctx %.1f%%\" % ((json.load(sys.stdin).get(\"context_window\") or {}).get(\"used_percentage\") or 0))'"
  }
}
```

The CLI wrapper runs `agy` inside a dedicated PTY and only types into its own child process. New keystrokes, unsent drafts, pending approvals, or an unrecognized command menu cancel auto-submission. Custom keybindings, Vim mode, shared servers, custom compaction overrides, or special flags may fall back directly to native `agy`.

</details>

## Update, disable & verify

Disable everything (add `--target cli` or `--target desktop` for one client, then restart; shared history recovery stays active while either target is enabled):

```sh
/usr/bin/python3 -I -B install.py disable
/usr/bin/python3 -I -B install.py status
```

<details>
<summary>Updating an existing install</summary>

1. Finish active work first.
2. Run `git pull --ff-only` in your checkout (or make a fresh clone), then re-run `enable` for the target(s) you use.
3. Restart Antigravity and open a new terminal.

The installer updates unchanged managed shell entries in place, preserves unrelated settings, and stops on conflicting registrations. Existing scripts and notes remain on disk; compatible historical notes are validated against their original transcript before use.

</details>

**Verify:**

1. Offline suite (no account needed): `/usr/bin/python3 -B -m unittest -q`
2. In a long, non-sensitive Neon chat, watch for `[AGY-SMART-COMPACT HANDOFF]` (manual `/compact` skips auto-trigger).
3. Check transcript order: handoff → `/compact` → completed `CHECKPOINT` → `[AGY-SMART-COMPACT RESTORE]` (plus `[AGY-TASK-RESTORE v1 …]` for history excerpts), and confirm Neon follows your latest change.

**v0.2.1:** 94 offline tests passed; 3 recorded Neon checkpoints replayed cleanly (each returning all 3 saved fields once). Replays test faithful note restoration, not summary completeness—see [VERIFICATION.md](VERIFICATION.md).

## Caveats & privacy

- **Scope & cost:** Active across all projects for your user. Even with one target enabled, the shared history hook can restore excerpts on **both clients** in eligible top-level chats. Each proactive handoff adds a visible model call; native `/compact` may use extra quota. Avoid running a second auto-compactor.
- **Limits:** Not 100% lossless—model handoffs can still miss details. Checks run at model-call boundaries, so huge outputs can cross the limit and trigger Antigravity's native compaction first. Client updates, new input, or pending approvals can interrupt auto-submission. Handoff prompts are currently in Chinese. Verify external actions before repeating them.
- **Privacy:** Notes are stored per conversation (`0600`), but restored text goes to the model and stays in chat history. Sensitive-text filters can miss secrets—keep logs and backups private, and leave this disabled where past inputs must never be resent.

---

Independent implementation drawing on Antimetro's [idle checks](https://github.com/izomondo/antimetro/blob/v1.5.5/src/ui.html#L2963-L3034) and [native command dispatch](https://github.com/izomondo/antimetro/blob/v1.5.5/src/main.rs#L1964-L2013). Antigravity docs: [Hooks](https://antigravity.google/docs/hooks/) · [Sidecars](https://antigravity.google/docs/sidecars/) · [Compaction](https://antigravity.google/docs/commands/compact/).
