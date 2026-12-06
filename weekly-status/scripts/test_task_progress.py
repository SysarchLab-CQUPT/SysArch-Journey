import unittest
from datetime import timedelta

import task_progress as progress
from generate_report import BOT_LOGIN, parse_github_time


SUNDAY = parse_github_time("2026-12-06T11:00:00Z")
LAUNCH = "2026-12-01T00:00:00Z"


def user(login, kind="User"):
    return {"login": login, "type": kind}


class IssueAPI:
    def __init__(self):
        self.issue = {"number": 1, "state": "open", "title": "[TASK] Test", "created_at": LAUNCH,
                      "assignees": [user("Alice"), user("Bob")], "user": user("publisher")}
        self.events = []
        self.comments = []
        self.now = SUNDAY
        self.launch = LAUNCH

    def request(self, path):
        if path == "/actions/workflows/task-progress.yml":
            return {"created_at": self.launch}
        assert path == "/issues/1", path
        return self.issue

    def pages(self, path, **params):
        if path == "/issues":
            assert params == {"state": "open"}
            return [self.issue]
        return {"/issues/1/comments": self.comments, "/issues/1/events": self.events}[path]

    def post(self, login, body, at, kind="User"):
        comment = {"id": len(self.comments) + 1, "user": user(login, kind),
                   "body": body, "created_at": at.isoformat()}
        self.comments.append(comment)
        return comment

    def comment(self, number, body):
        assert number == 1
        self.post(BOT_LOGIN, body, self.now, "Bot")

    def tick(self, when):
        self.now = when
        before = len(self.comments)
        progress.remind(self, when)
        return [c["body"] for c in self.comments[before:]]

    def acknowledge(self, comment):
        before = len(self.comments)
        progress.acknowledge(self, {"issue": self.issue, "comment": comment})
        return [c["body"] for c in self.comments[before:]]


class RecommendedDateTest(unittest.TestCase):
    def test_business_days_use_confirmation_local_date_and_round_up(self):
        for confirmed, days, expected in [
            ("2026-12-03T16:01:00Z", 1.5, "2026-12-08"),  # Beijing Friday
            ("2026-12-05T01:00:00Z", 0.1, "2026-12-07"),  # Saturday
            ("2026-12-06T11:00:00Z", 5, "2026-12-11"),    # Sunday
            ("2026-12-31T04:00:00Z", 2, "2027-01-04"),
        ]:
            with self.subTest(confirmed=confirmed, days=days):
                issue = {"body": f"### 预估天数\r\n\r\n{days}\r\n\r\n### 补充信息\r\nMore"}
                self.assertEqual(progress.recommended_date(issue, confirmed), expected)

    def test_missing_or_invalid_legacy_estimate_does_not_block_confirmation(self):
        for value in ("", "_No response_", "0", "-1", "NaN", "Infinity", "1e300"):
            with self.subTest(value=value):
                self.assertEqual(progress.recommended_date({"body": "### 预估天数\n" + value}, LAUNCH), "")


class ProgressTest(unittest.TestCase):
    def setUp(self):
        self.api = IssueAPI()

    def test_time_boundary_repeat_retry_and_rollout(self):
        self.assertEqual(self.api.tick(SUNDAY - timedelta(seconds=1)), [])
        first, = self.api.tick(SUNDAY)
        self.assertIn("@alice、@bob", first)
        self.assertIn("/progress ", first)
        self.assertEqual(self.api.tick(SUNDAY), [])
        self.assertEqual(self.api.tick(SUNDAY + timedelta(minutes=29)), [])
        self.assertEqual(self.api.tick(SUNDAY + timedelta(minutes=30)), [first])

    def test_1858_comment_gets_one_receipt_then_only_other_assignee_is_reminded(self):
        self.api.now = SUNDAY - timedelta(minutes=2)
        report = self.api.post("Alice", "/progress 已完成实验教程", self.api.now)
        receipt, = self.api.acknowledge(report)
        self.assertIn("received week=2026-12-06 executors=alice", receipt)
        self.assertEqual(self.api.acknowledge(report), [])
        reminder, = self.api.tick(SUNDAY)
        self.assertIn("reminder week=2026-12-06 executors=bob", reminder)
        self.assertEqual(self.api.acknowledge(report), [])

    def test_comment_event_only_acknowledges_the_current_version_of_that_comment(self):
        self.api.post("Alice", "/progress 要由另一次事件或补查登记", SUNDAY)
        report = self.api.post("Bob", "/progressive 尚在实验", SUNDAY)
        self.assertEqual(self.api.acknowledge(report), [])
        report.update(body="/PROGRESS\n已完成", updated_at=(SUNDAY + timedelta(days=1)).isoformat())
        receipt, = self.api.acknowledge(report)
        self.assertIn("received week=2026-12-06 executors=bob", receipt)
        recovered, = self.api.tick(SUNDAY + timedelta(days=1))
        self.assertIn("executors=alice", recovered)
        self.assertEqual(self.api.acknowledge(self.api.comments[0]), [])
        old = self.api.post("Alice", "/progress 上一轮", SUNDAY - progress.WEEK)
        old["updated_at"] = SUNDAY.isoformat()
        self.assertEqual(self.api.acknowledge(old), [])

    def test_early_receipt_still_silences_previous_round_after_comment_edit(self):
        self.api.now = SUNDAY + progress.WEEK - timedelta(hours=3)
        report = self.api.post("Bob", "/progress 提前提交", self.api.now)
        receipt, = self.api.acknowledge(report)
        self.assertIn("received week=2026-12-13 executors=bob", receipt)
        report["body"] = "见已登记的进度"
        reminder, = self.api.tick(self.api.now)
        self.assertIn("reminder week=2026-12-06 executors=alice", reminder)

    def test_comment_event_respects_assignment_cutoff_and_review(self):
        self.api.events = [{"event": "assigned", "assignee": user("Alice"),
                            "created_at": (SUNDAY + timedelta(seconds=1)).isoformat()}]
        for login in ("Alice", "outsider"):
            report = self.api.post(login, "/progress 进展", SUNDAY + timedelta(days=1))
            self.assertEqual(self.api.acknowledge(report), [])
        self.api.post(BOT_LOGIN, "<!-- task-review:pending executor=bob -->", SUNDAY, "Bot")
        report = self.api.post("Bob", "/progress 完成", SUNDAY)
        self.assertEqual(self.api.acknowledge(report), [])

    def test_early_multiline_report_stops_only_its_author(self):
        self.api.post("aLiCe", " \r\n/PROGRESS\r\n完成了仿真", SUNDAY - timedelta(hours=4))
        receipt, reminder = self.api.tick(SUNDAY)
        self.assertIn("received week=2026-12-06 executors=alice", receipt)
        self.assertNotIn("@alice", reminder)
        self.assertIn("@bob", reminder)
        self.api.post("BOB", "/progress 还有一个问题", SUNDAY + timedelta(minutes=10))
        receipt, = self.api.tick(SUNDAY + timedelta(minutes=30))
        self.assertIn("received week=2026-12-06 executors=bob", receipt)
        self.assertEqual(self.api.tick(SUNDAY + timedelta(days=2)), [])
        first, = self.api.tick(SUNDAY + progress.WEEK)
        self.assertIn("@alice、@bob", first)

    def test_format_identity_and_week_are_checked(self):
        for body in ("/progress", "/progress   ", "/progress ...", "/progressive 写完",
                     "> /progress 引用", "```\n/progress 示例\n```", "/progress <!-- 示例 -->",
                     "回复：/progress 进展"):
            self.api.post("alice", body, SUNDAY)
        self.api.post("other", "/progress 已完成", SUNDAY)
        self.api.post("bob", "/progress 已完成", SUNDAY, "Bot")
        self.api.post("other", "<!-- task-progress:received week=2026-12-06 executors=alice,bob -->\n", SUNDAY)
        self.api.post("other", "<!-- task-review:pending executor=alice -->", SUNDAY)
        old = self.api.post("alice", "/progress 上周的评论", SUNDAY - progress.WEEK)
        old["updated_at"] = SUNDAY.isoformat()
        reminder, = self.api.tick(SUNDAY)
        self.assertIn("@alice、@bob", reminder)

    def test_comment_fixed_late_and_then_edited_does_not_restart_mail(self):
        typo = self.api.post("bob", "/progess 正在实验", SUNDAY)
        self.api.tick(SUNDAY)
        typo.update(body="/progress 正在实验", updated_at=(SUNDAY + timedelta(days=1)).isoformat())
        receipt, reminder = self.api.tick(SUNDAY + timedelta(days=1))
        self.assertIn("executors=bob", receipt)
        self.assertNotIn("@bob", reminder)
        typo["body"] = "已另行说明"
        reminder, = self.api.tick(SUNDAY + timedelta(days=2))
        self.assertNotIn("@bob", reminder)

    def test_second_missed_sunday_keeps_reminding_only_current_executors(self):
        self.api.tick(SUNDAY)
        for day in (7, 8, 14):
            reminder, = self.api.tick(SUNDAY + timedelta(days=day))
            self.assertIn("@alice、@bob", reminder)
            self.assertNotIn("@publisher", reminder)
            self.assertEqual(self.api.issue["assignees"], [user("Alice"), user("Bob")])

    def test_rollover_and_delayed_run_do_not_send_back_to_back_mentions(self):
        next_sunday = SUNDAY + progress.WEEK
        self.api.tick(next_sunday - timedelta(minutes=2))
        self.assertEqual(self.api.tick(next_sunday), [])
        reminder, = self.api.tick(next_sunday + timedelta(minutes=28))
        self.assertIn("week=2026-12-13", reminder)

    def test_early_report_next_sunday_silences_old_round(self):
        self.api.tick(SUNDAY)
        morning = SUNDAY + progress.WEEK - timedelta(hours=6)
        self.api.post("bob", "/progress 实验已跑通", morning)
        reminder, = self.api.tick(morning)
        self.assertNotIn("@bob", reminder)
        receipt, reminder = self.api.tick(SUNDAY + progress.WEEK)
        self.assertIn("received week=2026-12-13 executors=bob", receipt)
        self.assertNotIn("@bob", reminder)

    def test_late_or_changed_assignment_and_prior_authorship(self):
        self.api.events = [{"event": "assigned", "assignee": user("alice"),
                            "created_at": (SUNDAY + timedelta(minutes=1)).isoformat()},
                           {"event": "assigned", "assignee": user("bob"),
                            "created_at": (SUNDAY - timedelta(minutes=1)).isoformat()}]
        self.api.post("bob", "/progress 认领之前", SUNDAY - timedelta(hours=1))
        reminder, = self.api.tick(SUNDAY + timedelta(hours=3))
        self.assertIn("@bob", reminder)
        self.assertNotIn("@alice", reminder)
        self.api.issue["assignees"] = [user("alice")]
        self.assertEqual(self.api.tick(SUNDAY + timedelta(days=1)), [])

    def test_review_closed_unassigned_non_tasks_and_prs(self):
        for change in ({"state": "closed"}, {"assignees": []}, {"title": "Other"}, {"pull_request": {}}):
            with self.subTest(change=change):
                api = IssueAPI()
                api.issue.update(change)
                self.assertEqual(api.tick(SUNDAY), [])
        for state in ("pending", "resolved"):
            api = IssueAPI()
            api.post(BOT_LOGIN, f"<!-- task-review:{state} executor=alice -->", SUNDAY, "Bot")
            self.assertEqual(api.tick(SUNDAY), [])


if __name__ == "__main__":
    unittest.main()
