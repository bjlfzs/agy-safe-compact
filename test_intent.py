"""Regression cases using synthetic, local transcripts only."""
from concurrent.futures import ThreadPoolExecutor
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import recovery as hook
from test_recovery import checkpoint, event, plan, user


def progress(start, count=90, pattern="第 {} 批进度如何？"):
    return [user(i, pattern.format(i)) for i in range(start, start + count)]


class IntentTests(unittest.TestCase):
    def recover(self, *events):
        log = io.BytesIO(b"".join(hook.encode(r).encode() + b"\n" for r in events))
        result = hook.build(log, events[-1]["step_index"] + 1)
        self.assertLessEqual(len(hook.encode(result).encode()) + 1, 20 * 1024)
        msg = result["injectSteps"][0]["systemMessage"]["systemMessage"]
        self.assertNotIn("NEVER_", msg)
        rows = [json.loads(line) for line in msg.splitlines() if line.startswith("{")]
        users = {r["user_step"]: r["text"] for r in rows if "user_step" in r}
        self.assertLessEqual(len(users), 48)
        self.assertEqual(list(users), [r["user_step"] for r in rows if "user_step" in r])
        self.assertEqual(list(users), sorted(users))
        return msg, users

    def test_47_nudges_do_not_displace_cancel(self):
        for nudge in ("继续", "Please continue!", "keep going"):
            with self.subTest(nudge=nudge):
                msg, users = self.recover(user(0, "制作 A 和 B"), user(1, "撤销 B，只做 A"),
                                          *progress(2, 47, nudge))
                self.assertEqual(users, {0: "制作 A 和 B", 1: "撤销 B，只做 A", 48: nudge})
                self.assertIn("合并 46 条单纯续做提示，无需回查", msg)
                self.assertNotIn("已省略", msg)

    def test_folded_and_missing_counts_are_separate(self):
        msg, users = self.recover(user(0, "目标"), *progress(1, 47, "继续"), *progress(48, 90))
        self.assertIn("合并 47 条", msg)
        self.assertIn("省略 43 条", msg)
        self.assertEqual(list(users), [0, *range(91, 138)])

    def test_long_distinct_progress_and_ordinary_window(self):
        msg, users = self.recover(user(0, "制作 A 和 B"), user(1, "撤销 B，只做 A"), *progress(2))
        self.assertEqual(list(users), [0, 1, *range(46, 92)])
        self.assertIn("省略 44 条", msg)
        _, users = self.recover(*progress(0, 100))
        self.assertEqual(list(users), [0, *range(53, 100)])

    def test_common_edits_in_both_languages(self):
        edits = ["继续，但先别做 B", "停掉 B", "把 B 改到 C", "把 B 换为 C", "最多做三个",
                 "只读文件", "Continue, but do not run B", "Don't send B.", "replace X with Y",
                 "Change the title to B", "Limit this to A", "Resume B", "Re-enable B"]
        _, users = self.recover(user(0, "A and B"), *(user(i, t) for i, t in enumerate(edits, 1)),
                                *progress(14))
        self.assertEqual([users[i] for i in range(1, 14)], edits)

    def test_explicit_reversal_survives_mixed_updates_in_order(self):
        msg, users = self.recover(
            user(0, "制作 A 和 B"), user(1, "取消 B"), user(2, "禁止发布"),
            *progress(3, 50, "只汇报第 {} 项进度"), user(53, "重新允许制作 B"),
            user(54, "Do not publish B"), user(55, "Reinstate B for internal review"),
            *progress(56, 50, "新增案例 {}"), *progress(106))
        self.assertEqual(list(users)[:6], [0, 1, 2, 53, 54, 55])
        self.assertEqual(list(users)[6:], [*range(87, 106), *range(173, 196)])
        self.assertIn("最后一次明确要求", msg)
        self.assertIn("已被替换的限制失效", msg)

    def test_prior_plan_requires_review_even_after_many_turns(self):
        msg, users = self.recover(user(0, "A and B"), plan(1, ("in_progress", "Build B")),
                                  user(2, "Cancel B"), *progress(3))
        self.assertIn("Cancel B", users[2])
        self.assertIn("早于用户第 2 步", msg)
        self.assertLess(msg.index("计划待复核"), msg.index("Build B"))
        self.assertIn("不得按原计划执行", msg)
        msg, _ = self.recover(user(0, "A and B"), user(1, "Cancel B"),
                              plan(2, ("pending", "Build A")), user(3, "继续"))
        self.assertNotIn("早于用户", msg)
        self.assertIn("不代表验收", msg)

    def test_long_middle_edits_survive_both_truncations(self):
        filler = '<"🙂\\中\t>\n' * 7000
        edits = ["撤销 B，只做 A", "Do not ship B.", "重新启用 B 的测试"]
        msg, users = self.recover(
            user(0, "原目标" + filler + "末尾"),
            plan(1, *(("pending", "检查" + filler[:1500]) for _ in range(24))),
            *(user(i, filler + edit + filler) for i, edit in enumerate(edits, 2)),
            *progress(5, 90, "进度 {} " + filler[:1800]))
        for i, edit in enumerate(edits, 2):
            self.assertIn(edit, users[i])
            self.assertIn("截断", users[i])
        self.assertIn("省略 6 项", msg)
        self.assertIn("原目标", users[0])
        self.assertIn("末尾", users[0])

    def test_overflow_favors_newest_and_warns_about_missing_revisions(self):
        msg, users = self.recover(user(0, "目标"), *progress(1, 100, "暂停事项 {}"),
                                  user(101, "重新启用最后一项"), *progress(102))
        self.assertEqual(list(users), [0, *range(78, 102), *range(169, 192)])
        self.assertIn("省略 144 条", msg)
        self.assertIn("可能隐藏修订", msg)
        self.assertIn("无法确认时暂停", msg)

    def test_filter_before_matching_or_extracting_long_excerpts(self):
        msg, users = self.recover(
            user(0, "公开任务"), user(1, "撤销 NEVER_ID" + " " * 32000 + "密码：NEVER_VALUE"),
            user(2, "继续，但不得发布"), user(3, "Cancel NEVER_PAYLOAD api_key=NEVER_TOKEN"),
            event(4, "USER_INPUT", "MODEL", "禁止 NEVER_FAKE"),
            event(5, "GENERIC", "TOOL", "Resume NEVER_TOOL"), user(6, "/cancel NEVER_CONTROL"),
            plan(7, ("pending", "恢复 NEVER_PLAN token=NEVER_KEY")))
        self.assertEqual(list(users), [0, 1, 2, 3])
        self.assertEqual(msg.count("疑似含凭证"), 3)
        self.assertIn("不得发布", users[2])

    def test_concurrent_invocations_claim_once(self):
        here = Path(__file__).resolve().parent
        with tempfile.TemporaryDirectory(dir=here) as tmp:
            folder = Path(tmp) / "chat-1" / ".system_generated" / "logs"
            folder.mkdir(parents=True)
            path = folder / hook.NAMES[0]
            rows = [user(0, "A and B"), user(1, "Cancel B"), *progress(2), checkpoint(92)]
            path.write_text("".join(hook.encode(r) + "\n" for r in rows), encoding="utf-8")
            data = hook.encode(dict(conversationId="chat-1", rootConversationId="chat-1",
                                    hookEventName="PreInvocation", transcriptPath=str(path))).encode()

            def invoke(_):
                out = subprocess.run([sys.executable, "-B", str(here / "recovery.py")],
                                     input=data, capture_output=True, check=True, timeout=5)
                self.assertEqual(out.stderr, b"")
                self.assertLessEqual(len(out.stdout), 20 * 1024)
                return json.loads(out.stdout)

            with ThreadPoolExecutor(max_workers=6) as pool:
                results = list(pool.map(invoke, range(6)))
            self.assertEqual(results.count({}), 5)
            self.assertIn("Cancel B", hook.encode(results))
            self.assertRegex((folder / hook.PENDING).read_text(), r"^92 [0-9]+\n$")


if __name__ == "__main__":
    unittest.main()
