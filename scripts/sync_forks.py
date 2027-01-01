#!/usr/bin/env python3
"""同步 fork 到上游 —— 默认只报告，绝不自动改。

安全规则（写死，不可通过参数放宽）：
- 只同步 data/report.json 里 safe_to_sync 的仓库：纯落后上游、
  没有自有提交、未归档、上游未归档。
- --apply 还必须给 --allowlist 文件（每行一个 full_name），
  实际同步 = safe_to_sync ∩ allowlist，经 jojo 点头的那批。
- 用官方 merge-upstream 接口；冲突（409）直接跳过并报告，不强推、不 hard reset。
- Token 从环境变量 GITHUB_TOKEN / GH_TOKEN 读，需要对 fork 的写权限。
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
API = "https://api.github.com"


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true", help="真同步（默认只报告）")
    ap.add_argument("--allowlist", help="jojo 批准的仓库清单文件，每行一个 full_name")
    args = ap.parse_args()

    report = json.loads((ROOT / "data" / "report.json").read_text(encoding="utf-8"))
    repos = {r["full_name"]: r for r in
             json.loads((ROOT / "data" / "repos.json").read_text(encoding="utf-8"))["repos"]}
    safe = report.get("safe_to_sync", [])
    print(f"安全可同步 {len(safe)} 个：")
    for name in safe:
        s = repos[name].get("sync") or {}
        print(f"  {name}  落后 {s.get('behind_by')} 提交，上游 {repos[name].get('upstream')}")

    if not args.apply:
        print("\n只报告模式，未改任何仓库。真同步需 --apply --allowlist <批准清单>。")
        return
    if not args.allowlist:
        sys.exit("--apply 必须带 --allowlist（jojo 批准清单），拒绝全量同步")
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not token:
        sys.exit("未设 GITHUB_TOKEN（需要对 fork 的写权限）")
    approved = {line.strip() for line in Path(args.allowlist).read_text().splitlines()
                if line.strip() and not line.startswith("#")}
    todo = [n for n in safe if n in approved]
    skipped = approved - set(safe)
    if skipped:
        print(f"[warn] 批准清单里 {len(skipped)} 个不在安全集，已跳过：{sorted(skipped)}")

    ok, failed = [], []
    for name in todo:
        branch = repos[name].get("default_branch") or "main"
        req = urllib.request.Request(
            f"{API}/repos/{name}/merge-upstream",
            data=json.dumps({"branch": branch}).encode(),
            headers={"Accept": "application/vnd.github+json",
                     "Authorization": f"Bearer {token}",
                     "User-Agent": "repo-index-sync",
                     "X-GitHub-Api-Version": "2022-11-28"},
            method="POST")
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                body = json.load(r)
            ok.append(name)
            print(f"  OK {name}: {body.get('merge_type')} {body.get('message', '')}")
        except urllib.error.HTTPError as e:
            failed.append((name, e.code))
            print(f"  FAIL {name}: HTTP {e.code}（冲突或权限问题，已跳过，不强推）")
    print(f"\n同步完成 {len(ok)} 个，失败跳过 {len(failed)} 个。重新跑 inventory+build 刷新状态。")


if __name__ == "__main__":
    main()
