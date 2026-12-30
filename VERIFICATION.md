# Verifying agy-smart-compact v0.2.1

[English guide](README.md) · [中文使用说明](README.zh-CN.md)

A good final answer alone cannot show whether a hook ran. Inspect the event order, then check the answer against a list of requirements written before the test.

## Offline checks

Run from the checkout or the extracted release directory on macOS.

```sh
/usr/bin/python3 -B -m unittest -q
```

The tests use synthetic transcripts and temporary profiles. They require no model account. Run individual groups to isolate problems.

| Test group | What it checks |
| --- | --- |
| `test_install` | One or both clients, migration of an existing recovery hook, configuration conflicts, rollback on write failure, and preservation of unrelated hooks and later edits |
| `test_desktop` | Threshold boundaries, save failures, changed notes, activity during the idle delay, timeouts, duplicate requests, rearming in long tasks and one-time recovery |
| `test_cli` | Token and percentage thresholds, stale status updates, draft input, menu recognition, failed saves and checkpoint correlation |
| `test_recovery`, `test_delayed`, `test_intent` | Original instructions, revisions and cancellations, old plans, delayed checkpoints, filtering and isolation |

## v0.2.1 release checks

The macOS suite passed all 94 tests. The following additional checks used disposable user profiles. They exercise compatibility and command handling without starting a new Neon conversation.

| Check | Result |
| --- | --- |
| Upgrade an existing installation | Twelve paths passed. Both the published v0.2 package and the pre-rename main checkout passed six scenarios covering CLI only, desktop only, both together, both orders of a staged upgrade and reactivation after disabling both clients. Repeating enable made zero changes. Unrelated settings and shell edits survived removal. |
| Installed commands | The zsh entry point passed through the same version as the local agy 1.6.6 binary. A real pseudo-terminal with a simulated CLI and a desktop worker with a simulated host each completed a save, command dispatch, checkpoint and one recovery. |
| Replay previously recorded Neon test events | One CLI and two desktop checkpoints matching the v0.2 protocol restored all three saved fields once each. An earlier experimental prompt that v0.2 rejected was also rejected by the new reader. |

These checks compare stored fields and exercise the adapters. They cannot tell whether Neon captured every requirement. The live checks below were recorded **before** the v0.2.1 refactor.

## Live desktop checks

The adapter was exercised with Antigravity App 2.43.1 and Gemini 4 Neon XHigh on macOS in one isolated test conversation. The checks used synthetic requirements. The threshold test added generated inventory rows as context. Its purpose was to test the trigger, not to simulate hundreds of independent development decisions.

| Scenario | Observed sequence | Outcome |
| --- | --- | --- |
| Unanswered request, test threshold lowered to 24,200 | Handoff at step 57, native command 58, checkpoint 59, recovery 61, answer 63 | Neon resumed without a user message. It retained a new color, a cancellation, a partially reinstated label and an outstanding manual check. |
| Completed turn, default threshold 409,600 | No trigger at 176,977 or 328,079 input tokens. At 417,656 the hook requested a handoff. Handoff 97, native command 98, checkpoint 99, next normal input 100, recovery 101, answer 103. | First post-checkpoint model input was 25,678 tokens. The answer retained the identifier, amber primary rack, cancelled secondary rack, label restored only on the primary rack, and pending inventory recount. |
| Simulated handoff write failure, lowered threshold | The test wrapper raised a write error for the new note. The previous note stayed in place. | No new compact command or checkpoint. Neon answered the current request. |

In both successful cases there was one native command and one checkpoint. Recovery preceded the first subsequent model response. The desktop handler checked the saved note against the conversation and the worker checked again before dispatch. The regular history recovery hook also ran. These observations do not isolate the effect of the note on answer quality.

## Live interactive CLI checks

On macOS with agy CLI 1.6.5 and Gemini 4 Neon Medium, an isolated pseudo-terminal ran the normal interactive interface. The tests used synthetic input, including dense numbers and plain text.

| Scenario | Observation |
| --- | --- |
| Input count reached the threshold first | Handoff requested after 416,156 input tokens including cache reads. One native command. First subsequent model input was 19,792 tokens. |
| CLI estimate reached the threshold first | No trigger at 79.47%. Trigger at 83.24%. The status line briefly retained the old reading after compaction. A regression check verifies it must drop below 80% before the percentage can fire again. |
| Unsubmitted draft during work, lowered threshold | The adapter did not submit the draft or compact. The original task completed. |

A read-only file was rechecked after resumption. Inspect receipts before repeating operations that change external state.

## Check your installation

Run `/usr/bin/python3 -I -B install.py status` from the checkout. Registration and a current desktop heartbeat establish that the components are present. For a live check, use a disposable chat with no sensitive data. A manual `/compact` skips the automatic threshold test.

1. Record a goal, a cancellation, a partial reinstatement and one item awaiting confirmation. Work in the same chat until the threshold is crossed.
2. Check the local transcript for the model's `[AGY-SMART-COMPACT HANDOFF]` record, a `/compact` input and a completed `CHECKPOINT`. An ordinary model reply summarizing the chat is insufficient.
3. For interrupted work, watch for automatic continuation. For a completed turn, send a normal follow-up without restating the details.
4. Find `[AGY-SMART-COMPACT RESTORE]` in a system message, and compare the next answer to your list. A separate `[AGY-TASK-RESTORE v1 …]` marker identifies the shared history hook.

The live checks used isolated installations of the adapters. Packaging, combined installation and removal were tested offline. Client updates can change log formats, menus, and local command handling. These are functional checks, not a controlled measurement of long-task success rates. The repository contains no live transcripts.
