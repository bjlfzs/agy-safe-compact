# Verification for v0.1

These checks separate what the hook retained from what the model answered. All examples use synthetic tasks. This repository contains no live transcripts.

## Offline regression

Run from this directory with Python on macOS.

```sh
/usr/bin/python3 -B -m unittest -v
/usr/bin/python3 -B -m unittest -v test_intent
```

36 tests passed on macOS with system Python 3.9.6, including 10 focused on intent retention. The tests use temporary directories and synthetic event streams. They require no model account.

| Input pattern | Check |
| --- | --- |
| A cancellation followed by 47 simple prompts | Keep the original request, cancellation and final prompt. Count the other 46 as folded. |
| A cancellation followed by 90 different progress questions | Keep the cancellation even though it has fallen outside the recent window. |
| Cancellation, reinstatement and many later edits | Preserve order and distinguish likely edits from ordinary progress messages. |
| A plan predating a user change | Flag the plan for review and retain the reported status as history. |
| Very long Unicode messages with a correction in the middle | Keep excerpts around the matched correction within the byte budget. |
| More corrections than available space | Prefer recent changes and disclose omissions. |
| Six simultaneous calls for the same checkpoint | Return one recovery message. |

## Live CLI check with 47 follow-ups

Environment: agy CLI 1.6.4, Gemini 4 Neon Low, macOS. The session used synthetic exhibit cards.

1. Ask the model to record a plan with green bamboo complete, egret and red maple pending. Use print code MK93.
2. Cancel egret, add cedar and change the code to KW72. Deliberately leave the old plan in place.
3. Send 47 separate “continue” messages. Have the model simply acknowledge each one.
4. Send a bare `/compact`. Then ask only for remaining cards and the final code, without repeating the changes.

At the checkpoint, a replay of the previous first-plus-47 selection omitted the revision. Replaying the same prefix with v0.1 kept the revision and flagged the old plan. The native summary also contained the correction.

On the actual next prompt the installed hook folded all 47 nudges. It injected the history once, before the model replied. The answer contained red maple, cedar and KW72. It did not include egret, the completed card or the old code.

This demonstrates recovery on that transcript. The old and new selectors were compared offline. The live answer alone cannot establish a gain in accuracy.

## Live automatic compaction

A second CLI session started with three exhibition cards, one already completed. A revision replaced a pending card and changed the print code. The agent read three generated 420-line files in sequence, updated the plan, and reported the remaining cards. This test lowered the compaction threshold to 39,000 for the test process only.

The system created a checkpoint at step 12. The model called `update_steps` at step 13 and received its result at 14. The hook inserted the task, revision and updated plan at 15. The response at 16 included the two expected cards and the revised code QS62, with no additional user prompt. The first tool call after compaction preceded the injection.

## Coverage limits

These are individual examples, not an estimate of long-task success rates. Desktop testing used replayed event data in isolated directory layouts. No desktop GUI run is claimed. The hook depends on the host's log structure and invocation timing, so recheck both after client upgrades.
