"""Create at most one GitHub Issue for newly skipped upstream domain patterns."""
import argparse
import hashlib
import html
import json
import os
import re
import subprocess
import sys
from pathlib import Path

if __package__:
    from .generate_rules import FEEDS, SOURCES
else:
    from generate_rules import FEEDS, SOURCES

MARKER = re.compile(r"^<!-- clash-regex-v1:([a-f0-9]{64}) -->\r?$", re.MULTILINE)
BODY_LIMIT = 60000


def previously_reported(repo):
    # Use the paginated Issues API, not the eventually indexed search API.
    response = subprocess.run(
        ["gh", "api", "--paginate", "--slurp",
         f"repos/{repo}/issues?state=all&per_page=100&creator=github-actions%5Bbot%5D"],
        check=True, capture_output=True, text=True, timeout=60)
    return {digest for page in json.loads(response.stdout) for issue in page
            if "pull_request" not in issue and issue["user"]["login"] == "github-actions[bot]"
            for digest in MARKER.findall(issue["body"] or "")}


def notify(report, repo, run_id):
    feeds = {**SOURCES, **FEEDS}
    locations = {}
    for source, rows in report.items():
        for line, pattern in rows:
            # Moving a line or copying a pattern to another feed is not a change.
            locations.setdefault(pattern, {}).setdefault(source, line)
    if not locations:
        print("No unreviewed upstream regexes.")
        return

    seen = previously_reported(repo)
    owner = repo.split("/")[0]
    body = (f"@{owner} 本次同步发现以下未审核的域名正则。生成器已跳过这些规则，"
            "对应的主机可能由后续规则接管。\n\n"
            f"[查看运行记录](https://github.com/{repo}/actions/runs/{run_id}) · "
            f"[查看审核清单](https://github.com/{repo}/blob/main/scripts/routes.py)\n\n"
            "确认后可在 EXPAND 中列出精确主机，或在 SKIP 中登记可忽略的正则。"
            "保留本 Issue 的隐藏标记即可去重，关闭后仍有效。\n")
    count = 0
    for pattern, sources in locations.items():
        digest = hashlib.sha256(pattern.encode("utf-8")).hexdigest()
        if digest in seen:
            continue
        links = []
        for source, line in sources.items():
            url = feeds[source].replace("raw.githubusercontent.com/MetaCubeX/meta-rules-dat/",
                                        "github.com/MetaCubeX/meta-rules-dat/blob/")
            links.append(f"[{source} 第 {line} 行]({url}#L{line})")
        # Upstream text must never become Markdown, a mention or a dedup marker.
        sample = pattern if len(pattern) <= 2000 else pattern[:2000] + "…（已截断）"
        code = html.escape(sample, quote=False).replace("@", "&#64;")
        entry = (f"\n### {' · '.join(links)}\n\n<pre><code>{code}</code></pre>\n"
                 f"<!-- clash-regex-v1:{digest} -->\n")
        if len((body + entry).encode("utf-8")) > BODY_LIMIT:
            print("::warning::Issue size limit reached. Remaining patterns will be checked next run.")
            break
        body += entry
        count += 1
    if not count:
        print("All skipped regexes have already been reported.")
        return
    payload = {"title": f"上游新增 {count} 条待审核的域名正则", "body": body}
    result = subprocess.run(
        ["gh", "api", f"repos/{repo}/issues", "--method", "POST", "--input", "-", "--jq", ".number"],
        input=json.dumps(payload, ensure_ascii=False), check=True, capture_output=True,
        text=True, timeout=30)
    print(f"Reported {count} new regexes in https://github.com/{repo}/issues/{int(result.stdout)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    args = parser.parse_args()
    report = json.loads(args.report.read_text(encoding="utf-8"))
    notify(report, os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_RUN_ID"])


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        # Never create blindly on lookup failure or retry an uncertain POST.
        print(f"::warning::Regex issue notification failed ({type(error).__name__}). "
              "Check Issues permissions. Remaining patterns will be checked next run.")
        sys.exit(1)
