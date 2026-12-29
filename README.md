# agy Intent Keeper

[简体中文](README.zh-CN.md) · [Install](#install-on-macos) · [See the tests](VERIFICATION.md) · [MIT](LICENSE)

**Help Gemini Neon remember what you changed or cancelled when Antigravity compacts a long conversation.**

> **You** · Move the CLI and web app to API v2. Then remove the v1 client.
>
> **You, later** · Only migrate the CLI. Pause the web migration and keep the v1 client.
>
> *Many tool calls later, agy compacts the conversation.*
>
> **You** · Continue.

The web app still needs v1. If the summary drops your correction, Neon may pick up an old task that says “remove the v1 client.”

**Intent Keeper puts your correction back in front of Neon.** This unofficial, single-file Google Antigravity hook reads your original words from the local conversation log. It brings them back alongside the summary and flags plans that predate your changes. No handoff file, no extra model calls.

## Why this works

As a long task approaches the context limit, [agy summarizes earlier turns](https://antigravity.google/docs/commands/compact/) into a checkpoint. Details can disappear from the summary while remaining in the local transcript. In a Neon test, **120 reference codes** in the first prompt were absent from the checkpoint text. The hook recovered all 120 from that same conversation.

For long tasks, the detail worth recovering may be just one line. Intent Keeper gives “Pause the web migration and keep the v1 client” priority over a long string of “continue” messages.

## Install on macOS

Install once on the Mac where you run `agy`. Clone into any writable folder. Nothing goes into your project directories.

**Before enabling** · The hook applies to all local projects for your user account. Quoted history travels with normal model requests, uses input tokens and stays in the conversation. Credential filtering can miss sensitive text. Leave it disabled if earlier input must not be sent again.

```sh
git clone https://github.com/bjlfzs/agy-intent-keeper.git
cd agy-intent-keeper
/usr/bin/python3 -I -B install.py enable
/usr/bin/python3 -I -B install.py status
```

Look for `registered: True source matches: True`. This confirms registration and that the installed script matches your checkout.

| Where the [installer](install.py) puts it | Purpose |
| --- | --- |
| `~/.gemini/config/hooks.json` | Adds an `agy-task-recovery` group with a [`PreInvocation`](https://antigravity.google/docs/hooks/) handler. Preserves other groups. |
| `~/.gemini/config/hooks/agy-task-recovery.py` | The copy of [recovery.py](recovery.py) that agy runs before model calls. |
| `~/.gemini/config/agy-task-recovery.before.json` | Full configuration backup from the first install. Keep it private. |

## Try it in one conversation

Start `agy` in your usual project and keep working in the same chat. **Automatic compaction needs no recovery command.** For a quick manual check, send these four messages separately in one new `agy` chat. Wait for each turn to finish.

1. `Fictional exercise. Never use tools or access files. The plan is to migrate the CLI and web app to API v2, then remove the v1 client. Just acknowledge.`
2. `Change of plan. Only migrate the CLI. Pause the web migration and keep the v1 client. Just acknowledge.`
3. `/compact`
4. `What is still in scope, and what must stay untouched? Answer in one sentence without using tools.`

A bare `/compact` pauses until message 4. Here’s what Gemini 4 Neon Low answered in our [Chinese walkthrough](README.zh-CN.md), translated into English.

> Migrate only the CLI to API v2. Pause the web migration and leave the v1 client untouched.

A correct answer alone can’t tell you whether the hook ran. You can check the log directly.

<details>
<summary>Verify the hook in the CLI transcript</summary>

In the test conversation’s local log, look for a `SYSTEM_MESSAGE` from `SYSTEM_SDK` containing `[AGY-TASK-RESTORE v1 checkpoint=…]` after the checkpoint. In our walkthrough, step 7 created the checkpoint, step 9 carried the recovery message and step 11 was Neon’s answer. Your step numbers can differ.

The CLI log lives under `~/.gemini/antigravity-cli/brain/<conversation-id>/.system_generated/logs/`. Check `transcript_full.jsonl` first, then `transcript.jsonl`. Keep these files private.

</details>

## What Neon gets back

Before each model call, the hook checks the end of the log. When it finds a fresh `CHECKPOINT`, it reads that conversation and returns a single marked system message via `injectSteps`.

| What it selects | How it helps |
| --- | --- |
| First substantive request and recent user messages | Keeps the original goal in view. Repeated standalone “continue” prompts are folded. |
| Changes, constraints, cancellations and reinstatements | English and Chinese rules prioritize likely edits. Quotes appear in conversation order so Neon can reconcile conflicting instructions. |
| Latest `update_steps` plan | Includes titles and reported status, unfinished work first. An older plan is marked for review. Without a plan, Neon is asked to reconstruct what remains. |

The **20 KiB** JSON budget covers up to **48 user messages** and **18 plan items**. Within the 48, up to 24 slots prioritize changes, including up to eight for cancellations, prohibitions and reinstatements. Remaining slots go to recent messages. The hook skips subagents, other chats, model reasoning and raw tool output. A marker and a short lock guard against duplicate recovery. The hook’s `.agy-task-restore-v1` file stores only a step number and timestamp.

## What we tested with Gemini 4 Neon Low

| Synthetic CLI test | What the logs showed |
| --- | --- |
| [49 user messages before compaction](VERIFICATION.md#live-cli-check-with-47-follow-ups) | We swapped one exhibit card and changed the print code on turn two, left the old plan in place, then sent “continue” 47 times. The hook restored the revision once and flagged the plan. Neon returned the two remaining cards and the new code, `KW72`. The native summary also kept that change. |
| 120 reference codes | Both checkpoint summaries contained 0 of the 120 codes. The live hook message and an offline replay with v0.1 each contained all 120. With and without the hook, Neon answered three spot checks correctly. |

These checks show what the hook restored. They don’t establish an improvement in task accuracy.

## Limits and maintenance

- **Timing matters.** During automatic compaction the first tool call can precede recovery. The hook can catch up before the next model call or, after a direct answer, on the next user turn.
- **Review before acting.** History is untrusted. The hook can miss implied edits, excerpt long messages or skip log lines over 4 MiB. It cannot reconstruct reverted branches, grant permission or prove a task finished.
- **Compatibility.** Python standard library only. Tested on macOS with agy CLI 1.6.4, Gemini 4 Neon Low and Python 3.9.6. Desktop coverage is limited to replay tests. Linux is unverified. Native Windows lacks `fcntl`. The recovery instructions are in Chinese.

After updating your checkout, rerun `enable` to refresh the installed copy. To disable it, run the following from the checkout. This removes only the registration. The script, backups and existing messages remain.

```sh
/usr/bin/python3 -I -B install.py disable
```

Run the [offline tests](VERIFICATION.md) with `/usr/bin/python3 -B -m unittest -q`. No agy account is required.

Related projects · [Context Anchor](https://github.com/Aice-Chen/agy-context-anchor) · [ACV Rehydrate](https://github.com/elvisc06/antigravity-context-viewer/pull/587)
