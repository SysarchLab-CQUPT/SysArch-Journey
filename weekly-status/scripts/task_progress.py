"""Recommend a delivery date on confirmation and collect weekly Issue progress."""

import json
import math
import os
import re
import sys
from datetime import datetime, time, timedelta
from pathlib import Path

from generate_report import (
    BEIJING, REVIEW_MARKER, GitHubClient, estimated_task_days, marker, parse_github_time,
)

WEEK = timedelta(weeks=1)
INTERVAL = timedelta(minutes=30)
ROUND_MARKER = re.compile(
    r"^<!-- task-progress:(reminder|received) week=(\d{4}-\d{2}-\d{2}) executors=([a-z0-9_,-]+) -->\n"
)
EXAMPLE = "/progress 已完成初稿，正在验证实验。"


def recommended_date(issue, confirmed_at):
    days = estimated_task_days(issue)
    if days is None:
        return ""
    # Start on the first weekday strictly after the local confirmation date.
    first = parse_github_time(confirmed_at).date() + timedelta(days=1)
    if first.weekday() >= 5:
        first += timedelta(days=7 - first.weekday())
    offset = math.ceil(days) - 1
    weekends = (first.weekday() + offset) // 5
    try:
        return (first + timedelta(days=offset + 2 * weekends)).isoformat()
    except OverflowError:
        return ""


def sunday_checkpoint(now):
    local = now.astimezone(BEIJING)
    sunday = local.date() - timedelta(days=(local.weekday() + 1) % 7)
    return datetime.combine(sunday, time(19), BEIJING)


def has_report(comments, login, start, end):
    for comment in comments:
        user = comment["user"]
        if user["type"] == "Bot" or user["login"].lower() != login:
            continue
        body = (comment.get("body") or "").strip()
        match = re.match(r"^/progress\s+(.+)$", body, re.I | re.S)
        if not match:
            continue
        content = re.sub(r"<!--.*?(?:-->|$)", "", match[1], flags=re.S)
        if not any(ch.isalnum() for ch in content):
            continue
        posted = parse_github_time(comment["created_at"])
        # A fresh report may be corrected in-place. Editing a comment from an older
        # round must never satisfy the new round.
        updated = parse_github_time(comment.get("updated_at") or comment["created_at"])
        if start <= posted <= updated < end:
            return True
    return False


def active_task(issue):
    return (issue["state"] == "open" and "pull_request" not in issue
            and re.match(r"^\[TASK\]\s+\S", issue["title"]) and issue["assignees"])


class ProgressAPI(GitHubClient):
    def __init__(self):
        super().__init__(os.environ["GITHUB_TOKEN"])
        self.path = "/repos/" + os.environ["GITHUB_REPOSITORY"]

    def pages(self, path, **params):
        return self.get_paginated(self.path + path, params)

    def request(self, path, method="GET", payload=None):
        return self._request("https://api.github.com" + self.path + path, method, payload)[0]

    def comment(self, number, body):
        self.request(f"/issues/{number}/comments", "POST", {"body": body})


def record(api, number, kind, week, logins, message):
    people = ",".join(logins)
    api.comment(number, f"<!-- task-progress:{kind} week={week} executors={people} -->\n{message}")
    print(f"#{number} {kind} week={week} executors={people}")


def check_issue(api, number, due, *, remind_at=None, comment_id=None):
    path = f"/issues/{number}"
    issue = api.request(path)
    if not active_task(issue):
        return
    comments = api.pages(path + "/comments")
    if any(marker(c, REVIEW_MARKER) for c in comments):
        return

    # Read the current version of the triggering comment, including any later edits.
    reports = comments
    if comment_id is not None:
        reports = [c for c in comments if c["id"] == comment_id]

    # The latest assignment event also covers manual assignments and reassignments.
    assigned = {}
    for event in api.pages(path + "/events"):
        if event["event"] == "assigned" and event.get("assignee"):
            login = event["assignee"]["login"].lower()
            assigned[login] = max(assigned.get(login, ""), event["created_at"])

    start = due.replace(hour=0)
    week = start.date().isoformat()
    next_week = (start + WEEK).date().isoformat()
    received = set()
    last_reminders = {}
    for comment in comments:
        progress = marker(comment, ROUND_MARKER)
        if not progress:
            continue
        for login in progress[3].split(","):
            if progress[1] == "received":
                received.add((progress[2], login))
            else:
                sent = parse_github_time(comment["created_at"])
                last_reminders[login] = max(last_reminders.get(login, sent), sent)

    submitted, missing = [], []
    for user in issue["assignees"]:
        login = user["login"].lower()
        since = parse_github_time(assigned.get(login, issue["created_at"]))
        if user["type"] == "Bot" or since > due or (week, login) in received:
            continue
        if has_report(reports, login, max(start, since), start + WEEK):
            submitted.append(login)
            continue
        if remind_at is None:
            continue
        # On Sunday morning, an early report for tonight also silences last week's reminders.
        if remind_at >= start + WEEK:
            if (next_week, login) in received or has_report(comments, login, start + WEEK, due + WEEK):
                continue
        if login not in last_reminders or remind_at - last_reminders[login] >= INTERVAL:
            missing.append(login)

    if submitted:
        names = "、".join(f"`{name}`" for name in submitted)
        record(api, number, "received", week, submitted, f"{names} 的 {week} 周进度已登记，本轮提醒已停止。")
    if missing:
        mentions = "、".join(f"@{name}" for name in missing)
        record(api, number, "reminder", week, missing,
               f"{mentions}，请在本 Issue 下新发一条 {week} 的进度评论，例如 `{EXAMPLE}` "
               "开头命令后请留一个空格或换行，再写目前的进展或阻碍。")


def acknowledge(api, event):
    comment = event["comment"]
    due = sunday_checkpoint(parse_github_time(comment["created_at"]))
    check_issue(api, event["issue"]["number"], due, comment_id=comment["id"])


def remind(api, now):
    due = sunday_checkpoint(now)
    if now < due:
        due -= WEEK
    # Enable existing assignments at the first Sunday checkpoint after rollout.
    workflow = api.request("/actions/workflows/task-progress.yml")
    if due < parse_github_time(workflow["created_at"]):
        return
    errors = []
    for issue in api.pages("/issues", state="open"):
        if active_task(issue):
            try:
                check_issue(api, issue["number"], due, remind_at=now)
            except RuntimeError as error:
                errors.append(f"#{issue['number']}: {error}")
    if errors:
        raise RuntimeError("\n".join(errors))


if __name__ == "__main__":
    if sys.argv[1:] == ["recommended-date"]:
        event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
        print("date=" + recommended_date(event["issue"], event["comment"]["created_at"]))
    elif sys.argv[1:] == ["acknowledge"]:
        event = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
        acknowledge(ProgressAPI(), event)
    elif sys.argv[1:] == ["remind"]:
        remind(ProgressAPI(), datetime.now(BEIJING))
    else:
        sys.exit("usage: task_progress.py recommended-date | acknowledge | remind")
