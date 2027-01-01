#!/usr/bin/env python3
"""在 Muse 环境里通过 GitHub 连接器（MCP search_repositories）盘点。

REST 版 inventory.py 需要 token；连接器不暴露 token，所以本地首跑用这个。
局限：search 接口不给 parent 上游和 pushed_at，同步状态留待 Actions 里
用 token 跑 inventory.py --details --compare 补齐；starred 清单也拉不到。
"""
import json
import subprocess
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
USER = "jw5812018"


def search(page, per_page=100):
    args = json.dumps({"query": f"user:{USER} fork:true", "perPage": per_page, "page": page})
    out = subprocess.run(
        ["/opt/hatch/bin/github", "call-read-tool", "--name", "search_repositories",
         "--arguments-json", args],
        capture_output=True, text=True, timeout=120)
    if out.returncode != 0:
        raise SystemExit(f"search page {page} failed: {out.stderr[:500]}")
    payload = json.loads(out.stdout)
    text = payload["result"]["content"][0]["text"]
    return json.loads(text)


def main():
    items, page, total = [], 1, None
    while total is None or len(items) < total:
        data = search(page)
        total = data["total_count"]
        items.extend(data["items"])
        print(f"page {page}: +{len(data['items'])} (total {total})")
        if not data["items"]:
            break
        page += 1

    repos = []
    for r in items:
        repos.append({
            "full_name": r["full_name"], "name": r["name"], "owner": USER,
            "html_url": r["html_url"], "description": r.get("description") or "",
            "language": r.get("language"), "topics": r.get("topics") or [],
            "stars": r.get("stargazers_count", 0), "forks_count": r.get("forks_count", 0),
            "fork": bool(r.get("fork")), "archived": bool(r.get("archived")),
            "private": bool(r.get("private")), "default_branch": r.get("default_branch"),
            "license": None, "created_at": r.get("created_at"),
            "pushed_at": r.get("updated_at"),
            "kind": "fork" if r.get("fork") else "own",
            "upstream": None, "source": None, "sync": None,
        })
    out = {
        "user": USER,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "source": "mcp-search (no upstream/sync/starred yet)",
        "counts": {"total": len(repos),
                   "fork": sum(r["kind"] == "fork" for r in repos),
                   "own": sum(r["kind"] == "own" for r in repos),
                   "starred_only": 0},
        "repos": sorted(repos, key=lambda r: r["full_name"].lower()),
    }
    path = ROOT / "data" / "repos.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    print(out["counts"], "->", path)


if __name__ == "__main__":
    main()
