# 仓库索引 · 使用说明

整理 jw5812018 的 fork / star 仓库：中文标题、一句话功能、分类、上游同步状态。
只整理索引，不改任何 fork 本身（不改名、不改简介、不自动同步）。

## 文件

- `scripts/inventory.py` 只读盘点：拉仓库清单、fork 上游、落后/领先状态 → `data/repos.json`
- `scripts/build_index.py` 生成 `README.md`（分类表格）+ `docs/index.html`（搜索页）+ `data/report.json`
- `scripts/sync_forks.py` 同步 fork：默认只报告；`--apply` 必须带 jojo 批准清单，
  且只同步「纯落后、无自有提交」的安全子集，冲突跳过不强推
- `data/cards.json` 中文卡片（Muse 分批写）：中文标题 / 一句话 / 分类 / 标签 / 为什么留
- `data/overrides.json` jojo 手动修正，优先级最高，永不被覆盖
- `.github/workflows/update.yml` 每周自动盘点+生成（推到 GitHub 后生效）

## 日常维护

1. 新收藏先 star；真要改代码或怕上游删库再 fork。
2. 每周 Actions 自动更新清单和同步状态；新仓库标「待补卡」，
   Muse 下次会话分批补中文卡片（只补新增和简介变了的）。
3. 同步：看 `data/report.json` 的 `safe_to_sync`，jojo 批准哪批，
   就把哪批写进批准清单再跑 `sync_forks.py --apply --allowlist 清单.txt`。

## 待定（2027-01-01）

- [ ] jojo 连接 GitHub（Muse 连接器），完成首次完整盘点（公开仓库 495 个）
- [ ] 索引仓库建在 GitHub 上：名字、公开还是私有
      （公开可开 Pages 搜索页；私有只能看 README 表格，笔记更私密）
- [ ] 中文卡片分批补齐（按分类一批一批来，先高频类）
- [ ] 同类重复 fork 清单出来后，jojo 定哪些取消 fork 只留 star
