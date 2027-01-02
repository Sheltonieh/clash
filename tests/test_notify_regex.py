"""Test the complete report and the Issue API boundary without creating real Issues."""
import io
import json
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

from scripts import generate_rules as gen
from scripts import notify_regex as alerts

REPO = "owner/example"
BOT = {"login": "github-actions[bot]"}


class RegexIssues(unittest.TestCase):
    def setUp(self):
        self.pages = [[]]
        self.created = []
        output = patch("sys.stdout", new_callable=io.StringIO)
        output.start()
        self.addCleanup(output.stop)
        gh = patch.object(alerts.subprocess, "run", side_effect=self.api)
        self.gh = gh.start()
        self.addCleanup(gh.stop)

    def api(self, cmd, **kwargs):
        self.assertEqual(cmd[:2], ["gh", "api"])
        if "POST" in cmd:
            self.assertIn(f"repos/{REPO}/issues", cmd)
            self.assertIn("--input", cmd)
            payload = json.loads(kwargs["input"])
            self.created.append(payload)
            self.pages[0].append({"user": BOT, "state": "open", "body": payload["body"]})
            return subprocess.CompletedProcess(cmd, 0, stdout=str(len(self.created)))
        self.assertIn("--paginate", cmd)
        self.assertIn("--slurp", cmd)
        self.assertIn("state=all", cmd[-1])
        return subprocess.CompletedProcess(cmd, 0, stdout=json.dumps(self.pages))

    def test_full_report_uses_all_feeds_and_ignores_reviewed_rules(self):
        patterns = [r"^abc\d+\.example$"] + ["x" * 250 + str(i) for i in range(3)]
        github = ["DOMAIN,github.com", "DOMAIN-REGEX," + gen.routes.GITHUB_STORAGE]
        github.extend("DOMAIN-REGEX," + p for p in patterns)
        data = {"github.list": "\n".join(github), "anthropic.list": "+.claude.ai\nregexp:" + patterns[0]}
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / "unknown.json"
            for name, content in data.items():
                (Path(tmp) / name).write_text(content)
            with patch.dict(gen.SOURCES, Claude="anthropic.list", clear=True), \
                    patch.dict(gen.FEEDS, github="github.list", clear=True), \
                    patch.dict(gen.MIN_SOURCE, Claude=1), patch.dict(gen.routes.MINIMUM, github=1), \
                    redirect_stderr(io.StringIO()):
                gen.load_sources(Path(tmp), report)
            actual = json.loads(report.read_text())
        self.assertEqual(actual["github"], [[i, p] for i, p in enumerate(patterns, 3)])
        self.assertEqual(actual["Claude"], [[2, patterns[0]]])
        alerts.notify(actual, REPO, "123")
        self.assertEqual(len(self.created), 1)
        body = self.created[0]["body"]
        self.assertEqual(len(alerts.MARKER.findall(body)), 4)
        self.assertEqual(body.count(patterns[0]), 1)
        for text in ("@owner", "github 第 3 行", "Claude 第 2 行", "/actions/runs/123", patterns[-1]):
            self.assertIn(text, body)

    def test_dedup_across_feeds_pages_and_closed_issues(self):
        alerts.notify({}, REPO, "1")
        self.gh.assert_not_called()
        alerts.notify({"github": [[1, "abc"], [2, "abc"]]}, REPO, "2")
        alerts.notify({"microsoft": [[9, "abc"]]}, REPO, "3")
        self.assertEqual(len(self.created), 1)
        old = self.pages[0][0]
        old["body"] = old["body"].replace("\n", "\r\n")
        old["state"] = "closed"
        self.pages.insert(0, [])
        alerts.notify({"github": [[4, "abc"]]}, REPO, "4")
        self.assertEqual(len(self.created), 1)
        alerts.notify({"github": [[5, "abc"], [6, "ABC"]]}, REPO, "5")
        self.assertEqual(len(self.created), 2)
        self.assertIn("<code>ABC</code>", self.created[1]["body"])
        self.assertNotIn("<code>abc</code>", self.created[1]["body"])

    def test_pattern_cannot_insert_mentions_or_markers(self):
        pattern = "</code></pre>@other <!-- clash-regex-v1:" + "0" * 64 + " -->"
        alerts.notify({"google": [[1, pattern]]}, REPO, "1")
        body = self.created[0]["body"]
        self.assertNotIn("@other", body)
        self.assertEqual(body.count("<!-- clash-regex-v1:"), 1)
        self.pages[0] = [{"user": {"login": "other"}, "body": body},
                         {"user": BOT, "body": body, "pull_request": {}}]
        alerts.notify({"google": [[2, pattern]]}, REPO, "2")
        self.assertEqual(len(self.created), 2)

    def test_lookup_failure_never_creates_blindly(self):
        self.gh.side_effect = subprocess.CalledProcessError(1, "gh")
        with self.assertRaises(subprocess.CalledProcessError):
            alerts.notify({"github": [[3, "abc"]]}, REPO, "123")
        self.assertEqual(self.gh.call_count, 1)
        self.assertNotIn("POST", self.gh.call_args.args[0])

    def test_large_batch_does_not_mark_unreported_patterns_as_seen(self):
        rows = [[i, "x" * 500 + str(i)] for i in range(1, 4)]
        with patch.object(alerts, "BODY_LIMIT", 1500):
            alerts.notify({"github": rows}, REPO, "123")
        self.assertEqual(len(self.created), 1)
        self.assertEqual(len(alerts.MARKER.findall(self.created[0]["body"])), 1)
        alerts.notify({"github": rows}, REPO, "124")
        self.assertEqual(len(self.created), 2)
        self.assertEqual(len(alerts.MARKER.findall(self.created[1]["body"])), 2)

    def test_uncertain_post_checked_before_retry(self):
        def lost_response(cmd, **kwargs):
            result = self.api(cmd, **kwargs)
            if "POST" in cmd:
                raise subprocess.TimeoutExpired(cmd, 30)
            return result

        self.gh.side_effect = lost_response
        report = {"github": [[3, "abc"]]}
        with self.assertRaises(subprocess.TimeoutExpired):
            alerts.notify(report, REPO, "123")
        alerts.notify(report, REPO, "124")
        self.assertEqual(len(self.created), 1)
