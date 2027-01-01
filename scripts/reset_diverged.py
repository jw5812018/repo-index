#!/usr/bin/env python3
"""强推重置分歧 fork 的默认分支到上游最新提交。

只处理 data/diverged_allowlist.txt（jojo 批准清单）里、且盘点状态仍为
diverged 的 fork。做法：取上游默认分支的最新 SHA，用 force 更新 fork
默认分支的 ref。仓库本身、简介、topics、名字都不动；fork 旧历史被替换。
Token 从环境变量 GITHUB_TOKEN / GH_TOKEN 读（Contents 读写）。
"""
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
API = "https://api.github.com"


def call(method, path, body=None):
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not token:
        sys.exit("未设 GITHUB_TOKEN")
    req = urllib.request.Request(
        API + path,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Accept": "application/vnd.github+json",
                 "Authorization": f"Bearer {token}",
                 "User-Agent": "repo-index-reset",
                 "X-GitHub-Api-Version": "2022-11-28"},
        method=method)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def main():
    allow = {line.strip() for line in
             (ROOT / "data" / "diverged_allowlist.txt").read_text().splitlines()
             if line.strip() and not line.startswith("#")}
    repos = {r["full_name"]: r for r in
             json.loads((ROOT / "data" / "repos.json").read_text(encoding="utf-8"))["repos"]}
    todo = [repos[n] for n in sorted(allow)
            if n in repos and (repos[n].get("sync") or {}).get("status") == "diverged"]
    skipped = allow - {r["full_name"] for r in todo}
    if skipped:
        print(f"[warn] 清单里 {len(skipped)} 个已不是分歧状态，跳过：{sorted(skipped)}")
    print(f"待重置 {len(todo)} 个分歧 fork")

    ok, failed = [], []
    for r in todo:
        upstream, up_branch = r["upstream"], r.get("upstream_default_branch") or "main"
        fork, branch = r["full_name"], r["default_branch"]
        try:
            ref = call("GET", f"/repos/{upstream}/git/ref/heads/{up_branch}")
            sha = ref["object"]["sha"]
            call("PATCH", f"/repos/{fork}/git/refs/heads/{branch}",
                 {"sha": sha, "force": True})
            ok.append(fork)
            print(f"  OK {fork} {branch} -> {upstream}@{sha[:7]}")
        except urllib.error.HTTPError as e:
            failed.append((fork, e.code))
            print(f"  FAIL {fork}: HTTP {e.code} {e.read()[:200]!r}")
    print(f"\n重置完成 {len(ok)} 个，失败跳过 {len(failed)} 个。")


if __name__ == "__main__":
    main()
