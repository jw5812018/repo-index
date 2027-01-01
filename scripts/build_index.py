#!/usr/bin/env python3
"""把 data/repos.json + data/cards.json + data/overrides.json 生成索引。

产出：
- README.md        按分类的中文卡片表格（私有仓库里直接看这个就够）
- docs/index.html  静态搜索页（仓库公开时可开 GitHub Pages）
- data/report.json 统计：分类分布、同步状态分布、安全可同步清单、重复嫌疑组

cards.json 由 Muse 分批写中文卡片，键为 full_name：
  {"title_zh": "...", "summary_zh": "...", "use_case": "...",
   "category": "...", "tags": [...], "why_saved": "...", "confidence": "high|low"}
overrides.json 是 jojo 的手动修正（分类/备注/保留与否），优先级最高，永不被覆盖。
没有卡片的仓库用规则粗分类并标「待补卡」。
"""
import argparse
import html
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

CATEGORY_RULES = [
    ("AI 视频 / 影像", r"video|image|diffusion|comfyui|stable-diffusion|tts|voice|audio|music|film|animation|视频|图像|配音"),
    ("AI Agent / 技能", r"agent|skill|mcp|claude|codex|cursor|prompt|llm-app|chatbot|智能体|提示词"),
    ("AI 模型 / 推理", r"llm|transformer|inference|ollama|vllm|embedding|rag|fine-?tun|模型|推理"),
    ("下载 / 媒体工具", r"download|yt-dlp|youtube|bilibili|douyin|tiktok|media|subtitle|下载|字幕"),
    ("网络 / 代理", r"proxy|vpn|v2ray|clash|sing-box|shadowsocks|tor|nitter|代理"),
    ("自动化 / 爬虫", r"crawl|scrap|spider|automation|workflow|bot\b|爬虫|自动化"),
    ("开发工具", r"cli|devtool|editor|terminal|git\b|docker|framework|sdk|library"),
    ("学习 / 教程 / 资源清单", r"awesome|tutorial|course|learn|guide|resources|教程|清单"),
]


TOPIC_CATEGORIES = {
    "penetration-testing": "安全 / 渗透测试",
    "productivity-tools": "效率工具",
    "video-image": "AI 视频 / 影像",
    "ai-agents": "AI Agent",
    "agent-skills": "Agent 技能",
    "dev-tools": "开发工具",
    "ai-models": "AI 模型 / 推理",
    "learning-resources": "学习 / 资源清单",
    "documents-data": "文档 / 数据",
    "infrastructure": "基础设施",
    "osint": "OSINT / 情报收集",
    "voice-audio": "语音 / 音频",
    "quant-trading": "量化交易",
    "config": "配置",
    "github-config": "配置",
}


def guess_category(r):
    for topic in r.get("topics") or []:
        if topic in TOPIC_CATEGORIES:
            return TOPIC_CATEGORIES[topic]
    text = " ".join([r["full_name"], r.get("description") or "",
                     " ".join(r.get("topics") or [])]).lower()
    for name, pattern in CATEGORY_RULES:
        if re.search(pattern, text):
            return name
    return "其他 / 待分类"


def sync_label(r):
    if r["kind"] != "fork":
        return "—"
    s = r.get("sync")
    if not s:
        return "未检测"
    st = s.get("status")
    if st == "identical":
        return "已同步"
    if st == "behind":
        return f"落后 {s.get('behind_by')} 提交"
    if st == "ahead":
        return f"领先 {s.get('ahead_by')}（有自有提交）"
    if st == "diverged":
        return f"分歧（领先 {s.get('ahead_by')} / 落后 {s.get('behind_by')}）"
    return f"检测失败({s.get('error', '?')})"


def safe_to_sync(r):
    s = r.get("sync") or {}
    return (r["kind"] == "fork" and not r["archived"]
            and not r.get("upstream_archived")
            and s.get("status") == "behind" and (s.get("ahead_by") or 0) == 0)


def esc(text):
    return (text or "").replace("|", "\\|").replace("\n", " ").strip()


def build(data_dir, out_dir):
    data = json.loads((data_dir / "repos.json").read_text(encoding="utf-8"))
    cards = {}
    overrides = {}
    if (data_dir / "cards.json").exists():
        cards = json.loads((data_dir / "cards.json").read_text(encoding="utf-8"))
    if (data_dir / "overrides.json").exists():
        overrides = json.loads((data_dir / "overrides.json").read_text(encoding="utf-8"))

    # 合并重复（jojo 2027-01-01 定）：star 的上游若已有对应 fork，
    # 不再单独列，只在 fork 条目上标「已 star 上游」。
    fork_by_upstream = {}
    for r in data["repos"]:
        if r["kind"] == "fork":
            for key in (r.get("upstream"), r.get("source")):
                if key:
                    fork_by_upstream.setdefault(key, r)
    repos, merged = [], 0
    for r in data["repos"]:
        if r["kind"] == "starred" and r["full_name"] in fork_by_upstream:
            fork_by_upstream[r["full_name"]]["_starred_upstream"] = True
            merged += 1
            continue
        repos.append(r)

    for r in repos:
        card = cards.get(r["full_name"], {})
        ov = overrides.get(r["full_name"], {})
        r["_title"] = ov.get("title_zh") or card.get("title_zh") or r["name"]
        r["_summary"] = ov.get("summary_zh") or card.get("summary_zh") or r.get("description") or "（无简介）"
        r["_category"] = ov.get("category") or card.get("category") or guess_category(r)
        r["_tags"] = ov.get("tags") or card.get("tags") or r.get("topics") or []
        r["_why"] = ov.get("why_saved") or card.get("why_saved") or ""
        r["_carded"] = bool(card)
        r["_sync_label"] = sync_label(r) + (" ·已star上游" if r.get("_starred_upstream") else "")

    by_cat = defaultdict(list)
    for r in repos:
        by_cat[r["_category"]].append(r)

    counts = {
        "total": len(repos),
        "fork": sum(r["kind"] == "fork" for r in repos),
        "own": sum(r["kind"] == "own" for r in repos),
        "starred_only": sum(r["kind"] == "starred" for r in repos),
        "merged_starred_duplicates": merged,
    }
    carded = sum(r["_carded"] for r in repos)
    safe = [r["full_name"] for r in repos if safe_to_sync(r)]
    sync_dist = Counter((r.get("sync") or {}).get("status") or "unchecked"
                        for r in repos if r["kind"] == "fork")

    lines = [
        "# 我的仓库索引",
        "",
        f"用户 `{data['user']}` · 共 {counts['total']} 个（fork {counts['fork']} / "
        f"自有 {counts['own']} / 仅 star {counts['starred_only']}）· "
        f"中文卡片 {carded}/{counts['total']} · 更新于 {data['generated_at'][:10]}",
        "",
        "找仓库：在本页 Ctrl+F 搜中文关键词，或打开 `docs/index.html` 搜索页。",
        "同步状态只检测不自动改；安全可同步（纯落后、无自有提交）的清单在 `data/report.json`。",
        "",
    ]
    for cat in sorted(by_cat, key=lambda c: -len(by_cat[c])):
        lines += [f"## {cat}（{len(by_cat[cat])}）", "",
                  "| 中文标题 | 仓库 | 干嘛用的 | 上游状态 | 最后更新 |",
                  "| --- | --- | --- | --- | --- |"]
        for r in sorted(by_cat[cat], key=lambda x: x["_title"]):
            mark = "" if r["_carded"] else " ·待补卡"
            lines.append(
                f"| {esc(r['_title'])}{mark} | [{r['full_name']}]({r['html_url']}) "
                f"| {esc(r['_summary'])} | {r['_sync_label']} | {(r.get('pushed_at') or '')[:10]} |")
        lines.append("")
    (out_dir / "README.md").write_text("\n".join(lines), encoding="utf-8")

    cards_html = []
    for r in sorted(repos, key=lambda x: (x["_category"], x["_title"])):
        search_text = " ".join([r["_title"], r["full_name"], r["_summary"],
                                r["_category"], " ".join(r["_tags"]), r["_why"]]).lower()
        cards_html.append(
            f'<article class="card" data-cat="{html.escape(r["_category"])}" '
            f'data-search="{html.escape(search_text)}">'
            f'<h3>{html.escape(r["_title"])}</h3>'
            f'<p class="repo"><a href="{html.escape(r["html_url"])}">{html.escape(r["full_name"])}</a>'
            f' · {html.escape(r["_category"])} · {html.escape(r["_sync_label"])}</p>'
            f'<p>{html.escape(r["_summary"])}</p>'
            + (f'<p class="why">为什么留：{html.escape(r["_why"])}</p>' if r["_why"] else "")
            + "</article>")
    cats = sorted(by_cat, key=lambda c: -len(by_cat[c]))
    options = "".join(f'<option>{html.escape(c)}</option>' for c in cats)
    page = f"""<!doctype html><html lang="zh"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>我的仓库索引</title><style>
body{{font-family:system-ui,sans-serif;max-width:900px;margin:2rem auto;padding:0 1rem}}
input,select{{font-size:1rem;padding:.5rem;margin:.2rem 0}}
.card{{border:1px solid #ddd;border-radius:8px;padding:.8rem 1rem;margin:.6rem 0}}
.repo,.why{{color:#666;font-size:.9rem}} h3{{margin:.2rem 0}}
</style></head><body>
<h1>我的仓库索引</h1>
<p>共 {counts['total']} 个 · fork {counts['fork']} · 中文卡片 {carded} · 更新于 {data['generated_at'][:10]}</p>
<input id="q" type="search" placeholder="搜中文关键词，如：视频转字幕" size="32">
<select id="cat"><option value="">全部分类</option>{options}</select>
<div id="list">{''.join(cards_html)}</div>
<script>
const q=document.getElementById('q'),cat=document.getElementById('cat');
function f(){{const s=q.value.trim().toLowerCase(),c=cat.value;
document.querySelectorAll('.card').forEach(el=>{{
el.style.display=(!c||el.dataset.cat===c)&&(!s||el.dataset.search.includes(s))?'':'none'}})}}
q.addEventListener('input',f);cat.addEventListener('change',f);
</script></body></html>"""
    (out_dir / "docs").mkdir(parents=True, exist_ok=True)
    (out_dir / "docs" / "index.html").write_text(page, encoding="utf-8")

    report = {
        "generated_at": data["generated_at"],
        "counts": counts,
        "carded": carded,
        "categories": dict(Counter(r["_category"] for r in repos)),
        "fork_sync_status": dict(sync_dist),
        "safe_to_sync": safe,
        "needs_card": [r["full_name"] for r in repos if not r["_carded"]],
    }
    (data_dir / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return report


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--data-dir", default=str(ROOT / "data"))
    ap.add_argument("--out-dir", default=str(ROOT))
    args = ap.parse_args()
    report = build(Path(args.data_dir), Path(args.out_dir))
    print(json.dumps({k: report[k] for k in ("counts", "carded", "fork_sync_status")},
                     ensure_ascii=False))
    print("safe_to_sync:", len(report["safe_to_sync"]), "needs_card:", len(report["needs_card"]))


if __name__ == "__main__":
    main()
