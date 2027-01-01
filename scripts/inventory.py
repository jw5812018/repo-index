#!/usr/bin/env python3
"""盘点某个 GitHub 用户的仓库（只读）。

- 拉取 owner 仓库 + starred 仓库，标记 fork / star / 自有。
- --details: 对每个 fork 拉详情，拿到 parent（直接上游）和 source（源头）。
- --compare: 对每个 fork 与上游默认分支做 compare，得到 ahead/behind/diverged。
- Token 只从环境变量 GITHUB_TOKEN / GH_TOKEN 读，永不打印。无 token 时走
  未认证额度（60 次/小时/IP），只够小规模试跑。
- 本脚本不写 GitHub，只写本地 data/repos.json。
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

API = "https://api.github.com"
ROOT = Path(__file__).resolve().parent.parent


def token():
    return os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN") or ""


def get(path, retries=3):
    url = path if path.startswith("http") else API + path
    headers = {"Accept": "application/vnd.github+json",
               "User-Agent": "repo-index-inventory",
               "X-GitHub-Api-Version": "2022-11-28"}
    if token():
        headers["Authorization"] = f"Bearer {token()}"
    for attempt in range(retries):
        req = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                remaining = r.headers.get("X-RateLimit-Remaining")
                if remaining is not None and int(remaining) < 50:
                    print(f"[warn] API 剩余额度 {remaining}", file=sys.stderr)
                return json.load(r), r.headers.get("Link", "")
        except urllib.error.HTTPError as e:
            if e.code in (403, 429) and attempt < retries - 1:
                wait = int(e.headers.get("Retry-After") or 60)
                print(f"[warn] 被限流，{wait}s 后重试 {url}", file=sys.stderr)
                time.sleep(min(wait, 120))
                continue
            raise
    raise RuntimeError(url)


def paginate(path):
    items, page = [], 1
    sep = "&" if "?" in path else "?"
    while True:
        batch, _ = get(f"{path}{sep}per_page=100&page={page}")
        if not batch:
            break
        items.extend(batch)
        if len(batch) < 100:
            break
        page += 1
    return items


def slim(r, kind):
    return {
        "full_name": r["full_name"],
        "name": r["name"],
        "owner": r["owner"]["login"],
        "html_url": r["html_url"],
        "description": r.get("description") or "",
        "language": r.get("language"),
        "topics": r.get("topics") or [],
        "stars": r.get("stargazers_count", 0),
        "forks_count": r.get("forks_count", 0),
        "fork": bool(r.get("fork")),
        "archived": bool(r.get("archived")),
        "private": bool(r.get("private")),
        "default_branch": r.get("default_branch"),
        "license": (r.get("license") or {}).get("spdx_id"),
        "created_at": r.get("created_at"),
        "pushed_at": r.get("pushed_at"),
        "kind": kind,  # fork / own / starred
        "upstream": None,
        "source": None,
        "sync": None,
    }


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--user", default="jw5812018")
    ap.add_argument("--details", action="store_true", help="拉 fork 的上游信息")
    ap.add_argument("--compare", action="store_true", help="算每个 fork 落后/领先上游多少")
    ap.add_argument("--no-starred", action="store_true")
    ap.add_argument("--limit", type=int, default=0, help="只处理前 N 个 fork（试跑）")
    ap.add_argument("--out", default=str(ROOT / "data" / "repos.json"))
    args = ap.parse_args()

    if not token():
        print("[warn] 未设 GITHUB_TOKEN，走未认证额度 60 次/小时，大概率不够", file=sys.stderr)

    owned = paginate(f"/users/{args.user}/repos?type=owner&sort=created&direction=asc")
    repos = {}
    for r in owned:
        kind = "fork" if r["fork"] else "own"
        repos[r["full_name"]] = slim(r, kind)
    if not args.no_starred:
        for r in paginate(f"/users/{args.user}/starred"):
            if r["full_name"] not in repos:
                repos[r["full_name"]] = slim(r, "starred")
            else:
                repos[r["full_name"]]["starred"] = True

    forks = [r for r in repos.values() if r["kind"] == "fork"]
    if args.limit:
        forks = forks[: args.limit]

    if args.details or args.compare:
        for i, r in enumerate(forks, 1):
            try:
                detail, _ = get(f"/repos/{r['full_name']}")
            except urllib.error.HTTPError as e:
                r["sync"] = {"status": "check_failed", "error": str(e.code)}
                continue
            parent = detail.get("parent") or {}
            source = detail.get("source") or {}
            r["upstream"] = parent.get("full_name")
            r["source"] = source.get("full_name")
            r["upstream_default_branch"] = parent.get("default_branch")
            r["upstream_archived"] = bool(parent.get("archived"))
            if args.compare and r["upstream"]:
                base = r["upstream_default_branch"] or "main"
                head = f"{r['owner']}:{r['default_branch']}"
                try:
                    cmp_, _ = get(f"/repos/{r['upstream']}/compare/{base}...{head}")
                    # compare 以 upstream 为 base：ahead_by = fork 独有提交，
                    # behind_by = fork 落后上游的提交。
                    r["sync"] = {
                        "status": cmp_.get("status"),  # identical/ahead/behind/diverged
                        "ahead_by": cmp_.get("ahead_by"),
                        "behind_by": cmp_.get("behind_by"),
                    }
                except urllib.error.HTTPError as e:
                    r["sync"] = {"status": "check_failed", "error": str(e.code)}
            if i % 50 == 0:
                print(f"[info] 已处理 {i}/{len(forks)} 个 fork", file=sys.stderr)

    out = {
        "user": args.user,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "counts": {
            "total": len(repos),
            "fork": sum(r["kind"] == "fork" for r in repos.values()),
            "own": sum(r["kind"] == "own" for r in repos.values()),
            "starred_only": sum(r["kind"] == "starred" for r in repos.values()),
        },
        "repos": sorted(repos.values(), key=lambda r: r["full_name"].lower()),
    }
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(out["counts"], ensure_ascii=False), "->", args.out)


if __name__ == "__main__":
    main()
