# UE Knowledge Base

[![PyPI version](https://img.shields.io/pypi/v/ue-knowledge-base.svg)](https://pypi.org/project/ue-knowledge-base/)
[![CI](https://github.com/dong273/ue-knowledge-base/actions/workflows/ci.yml/badge.svg)](https://github.com/dong273/ue-knowledge-base/actions)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

[English](README.md) · **简体中文**

> 为 UE 开发者和 AI Agent 提供本地、离线的知识检索。

- **离线与隐私**：模型下载、索引构建后，本地 CPU 即可检索。
- **版本与证据**：查询结果关联来源及验证元数据，便于检查 UE API 适用范围。
- **Agent 集成**：CLI、JSON 与常驻 MCP 服务，共用同一知识库。

## 一分钟上手

**从 GitHub `main` 获取最新成果（推荐 — 130 篇文档、零模型低内存 lexical 模式、中文 2-gram BM25、`ue_kb_engine_api`）：**

```bash
# 直接安装或强制更新到最新 main 提交
pip install --upgrade --force-reinstall "git+https://github.com/dong273/ue-knowledge-base.git"

# 或克隆后原地拉取更新
git clone --depth 1 https://github.com/dong273/ue-knowledge-base.git && cd ue-knowledge-base && pip install -e .
git pull --ff-only origin main && ue-kb build --force   # 零模型模式加 --lexical-only
```

> 说明：`pip install ue-knowledge-base` 安装的是 PyPI 上的 `v0.7.0`（90 篇早期版本）；在下次 PyPI 发版前，拉取最新成果请使用上方 GitHub `main` 方式。

**标准混合检索模式（BGE + BM25 + ChromaDB）：**

```bash
ue-kb download-model            # 下载模型（约 100MB，仅一次；官方源失败自动切 hf-mirror）
ue-kb build                     # 构建索引（约 1 分钟，之后完全离线）
ue-kb query "GAS ability cooldown"   # 语义检索
ue-kb query "Niagara particle collision" --json   # JSON 输出，给 Agent 用
ue-kb query "GAS cooldown" --profile vector       # 回退到 0.4 纯向量行为
ue-kb query "GAS ability cooldown" --envelope --engine-version 5.8 \
  --json                                          # 覆盖状态 + 逐条引擎版本验证结论
UE_KB_MODEL=~/.cache/huggingface/hub/models--BAAI--bge-small-en-v1.5/snapshots/<rev> \
  ue-kb query "GAS cooldown"   # 指定本地模型目录，不访问 Hub
```

**低内存零模型模式（BM25 + 中文 2-gram，免下载模型，私有内存约 54 MB）：**

```bash
ue-kb build --lexical-only      # 仅生成 bm25.json + chunks.json（不依赖 torch/chromadb）
ue-kb query "GAS ability cooldown" --profile lexical --json
ue-kb serve --profile lexical --engine-db <engine_api.sqlite>   # 可选本地 UE 头文件 FTS5 索引
```

**Agent 配置与自检：**

```bash
ue-kb skill verify --json       # 三态自检：安装 / MCP 握手 / 真实查询
ue-kb skill config --client codex --write   # 把 MCP 服务合并进 .codex/config.toml
ue-kb skill install --target claude-code    # 把 SKILL.md 装入 .claude/skills/
```

## 查询实例与证据

下面摘自仓库保存的[检索验证记录](validation/artifacts/coverage-wave07.json)，并非本次运行的新结果。

| 查询 | 已记录的首条来源 | 覆盖状态 |
| --- | --- | --- |
| `Automation 测试怎样验证断言` | `ue-testing-debugging/SKILL.md` | `supported` |
| `运行时创建组件为什么要 RegisterComponent 和 AddInstanceComponent` | `ue-actor-component-architecture/SKILL.md` | `supported` |
| `白盒关卡首次游玩引导可发现性如何自动验证` | 无 | `none` |

使用 `ue-kb query "Automation 测试怎样验证断言" --envelope --json` 检查你的本地结果。覆盖状态表示语料的支持范围，不能代替项目实测或人工验收。

## 架构

```mermaid
flowchart LR
    P[Public UE corpus] --> PB[Chunk and embed]
    J[Private project corpus] --> JB[Chunk and embed]
    PB --> PI[(Public index)]
    JB --> JI[(Project index)]
    Q[CLI / MCP query] --> PH[BGE + BM25 + RRF]
    Q --> JH[BGE + BM25 + RRF]
    PI --> PH
    JI --> JH
    PH --> PG[Public coverage and hits]
    JH --> JG[Project coverage and hits]
    PG --> F[Federated response: separate groups]
    JG --> F
```

公共语料与私有项目语料分别构建、分别存储；项目索引是可选的。联邦查询保留每个索引的覆盖信息与结果分组，不跨索引比较分数。详见[实现](src/ue_knowledge/federation.py)与 [CLI 参考](#cli-参考)。

**PyPI 发布版：[v0.7.0](https://pypi.org/project/ue-knowledge-base/0.7.0/)（90 篇） · GitHub `main` 最新版：130 篇 / 33 主题、零模型低内存 lexical 模式、中文 2-gram BM25、可选 SQLite FTS5 `ue_kb_engine_api`。** 已记录的审计与发布门禁见[发布说明](docs/releasing.md)。

## 为什么你需要它

| 痛点 | 常见现状 | 这个项目 |
|---|---|---|
| **中文 UE 资料碎片化** | 答案散落在论坛、博客、视频和英文官方文档里，一个"GAS 冷却"要拼十几个来源 | 33 个主题、130 篇**结构化原创文档**，一次检索直达答案 |
| **LLM 会幻觉 UE API** | 通用模型分不清 UE 5.7 和 5.8 的 API 差异，给你"看起来对"的代码 | 文档来自真实项目实践；每个章节和代码 artifact 都有分类，高风险 UE 5.7/5.8 API/运行结论关联源码、编译或 Automation 证据 |
| **云 RAG 花钱 + 泄代码** | 每次查询都把你的代码片段发给云端 API，还要按 token 计费 | **完全本地运行，零 API 成本**——游戏代码一行都不会离开你的机器 |
| **翻译丢保真度** | 翻译/转述文档会模糊 UE 术语、偏离真实引擎行为 | **原创英文语料**（引擎本身的语言，无翻译损耗）+ 混合主题支持中文查询 |

覆盖：Gameplay Ability System、角色移动、动画、AI 导航、网络/复制、UMG/Slate、
Niagara、Mass Entity、State Trees、PCG 程序化生成、材质/渲染、模块构建系统、
编辑器工具、编辑器 Python 自动化、UE 5.8 迁移（基于 Epic 5.8 发布说明验证）
……（完整 33 主题随包分发，见 `ue_knowledge/knowledge/`）

## 特点

- 130 篇原创文档、33 个主题（128 英文、2 中英混合；33 个主题均经 `glossary.json`
  与 `zh_dict.json` 支持中文查询），使用 Markdown-aware 分块，每块最多 384 个
  embedding tokens；精确块数由发布验证脚本动态生成和校验
- 中英 UE 术语扩展 + 口语中文短语词典（`zh_dict.json`，139 词条、266 个概念词，
  均由语料词表校验）+ 中文别名 grounding + 向量/BM25 RRF 融合。held-out 门禁
  （**66 条**、每主题 2 条）在当前语料上中文 Recall@3 **100%**、英文 **100%**、
  passage Recall@3 **81.8%**；独立 **31 条自然口语中文查询**（非术语表措辞）
  达到 **90.3% Recall@3**（对比纯向量基线 25.8%）；覆盖与拒答回归 **114/114 通过
  （unsupported 误报率 0%）**。同一评测同时报告 tune 组，防止别名式查询虚高数字
  （见 `scripts/evaluate_retrieval.py` 与 `scripts/evaluate_coverage.py`）
- 低内存零模型模式（`--profile lexical` + `ue-kb build --lexical-only`）：
  基于 `bm25.json` / `chunks.json` 的 ASCII + 中文 2-gram BM25 检索，不加载
  `torch` 或 `chromadb`（私有内存约 54 MB，对比加载向量模型约 2 GB）
- 可选只读 SQLite FTS5 引擎头文件检索（`ue_kb_engine_api` + `--engine-db`）、
  未命中查询日志（`--miss-log`）以及针对项目私有问题的 `project_fallback`
  自动级联查询
- 无 API key、无 token 计费，`pip install` 后即可使用
- embedding 与检索全部在本地完成，代码不会离开你的机器
- 所有命令支持 `--json` 输出，可接入 Hermes / Claude Code / OpenCode 等 Agent
- 面向国内网络：GitHub 镜像克隆 + 清华 PyPI + hf-mirror 自动回退，无需代理
- 模型约 100MB，笔记本 CPU 即可运行，无 GPU 要求；索引构建约 1 分钟；发布
  机器冷查询约 7 秒，进程内热查询低于 0.1 秒

## 国内安装（零代理）

```bash
# 1. 获取代码（GitHub 镜像，任选其一）
git clone --depth 1 https://gh-proxy.com/https://github.com/dong273/ue-knowledge-base.git
#   git clone --depth 1 https://ghfast.top/https://github.com/dong273/ue-knowledge-base.git

# 2. 安装依赖（清华镜像）
pip install -e . -i https://pypi.tuna.tsinghua.edu.cn/simple

# 3. 构建索引（任选其一）
#   方案 A — 低内存零模型模式（跳过模型下载，私有内存约 54 MB）
ue-kb build --lexical-only
ue-kb query "GAS ability cooldown" --profile lexical

#   方案 B — 标准混合检索模式（官方源失败自动切 hf-mirror）
ue-kb download-model
ue-kb build
ue-kb query "GAS ability cooldown"

# 后续拉取 main 最新更新：
git pull --ff-only origin main && ue-kb build --force   # 零模型模式加 --lexical-only
```

## CLI 参考

| 命令 | 说明 | 示例 |
| --- | --- | --- |
| `ue-kb build` | 为指定公共或项目语料切块并建立 ChromaDB 索引 | `ue-kb build --scope public --force` |
| `ue-kb build --lexical-only` | 仅构建 `bm25.json` + `chunks.json`（免下载模型，不加载 ChromaDB/PyTorch） | `ue-kb build --lexical-only --force` |
| `ue-kb build --append` | 快照同步新增、编辑和删除；禁止把项目内容追加到公共快照 | `ue-kb build --scope project --append` |
| `ue-kb query "..."` | 默认混合检索，返回带来源和标题的 top-k 结果 | `ue-kb query "角色移动 速度衰减" --top-k 5` |
| `ue-kb query --profile lexical` | 零模型 BM25 + 中文 2-gram 检索（低内存模式） | `ue-kb query "PreLoadScreen" --profile lexical` |
| `ue-kb query --profile vector` | 回退到 0.4 风格纯向量排序 | `ue-kb query "GAS" --profile vector` |
| `ue-kb query --demote-frontmatter` | 内容块排在主题摘要块（frontmatter）之前；融合分数不变 | `ue-kb query "GAS" --demote-frontmatter` |
| `ue-kb query --envelope` | 增加 `coverage` 与证据元数据；`none` 会拒答而不是返回误导性命中 | `ue-kb query "项目 H1" --envelope --json` |
| `ue-kb audit-corpus` | 审计 schema-v2 claim、代码 artifact、证据和验证元数据 | `ue-kb audit-corpus --scope public --json` |
| `ue-kb federated-query` | 分组查询公共与项目索引，不混比分数 | `ue-kb federated-query "问题" --index public=<PUBLIC_INDEX> --index project=<PROJECT_INDEX> --json` |
| `ue-kb info` | 查看 manifest、generation、过期状态和模型匹配 | `ue-kb info --json` |
| `ue-kb doctor` | 只读诊断包、索引和 MCP 运行时身份 | `ue-kb doctor --json --mcp-smoke` |
| `ue-kb download-model` | 一次性下载 embedding 模型 | `ue-kb download-model` |
| `ue-kb serve` | MCP stdio 服务：进程内常驻应答（支持 `--profile lexical --engine-db <sqlite> --miss-log <jsonl>`） | `ue-kb serve --profile lexical` |
| `ue-kb serve` 工具 | MCP 工具：`ue_kb_query`、`ue_kb_federated_query`、`ue_kb_info`、`ue_kb_topics`、`ue_kb_glossary`，可选 `ue_kb_engine_api`（启用 `--engine-db`）＋ `resources/list` / `resources/read` | 通过任意 MCP 客户端调用 |
| `--json` | 机器可读输出（Agent 集成） | `ue-kb query "..." --json` |
| `--db <dir>` | 自定义索引目录（默认：用户数据目录，见 FAQ） | `ue-kb build --db C:/uekb/.chroma_db` |
| `--source <dir>` | 自定义语料目录（默认：包内公共语料） | `ue-kb build --source my-docs/` |
| `--source-registry <path>` | 将项目文档映射到批准的 source ID；仅项目 scope 使用 | `ue-kb build --scope project --source-registry Source-Registry.tsv` |
| `--model <name>` | 自定义 embedding 模型 | `ue-kb query "..." --model BAAI/bge-large-zh-v1.5` |
| `--force` | 已存在索引时强制重建 | `ue-kb build --force` |
| `--online` | 允许模型缺失时联网下载（默认离线） | `ue-kb build --online` |

## Python API

```python
from ue_knowledge.query import query

for hit in query("GAS 冷却", top_k=5):
    print(hit["source"], hit["heading"], hit["score"])   # 来源、章节、相似度
```

## Agent 集成

`ue-kb` 专为 AI Agent 设计：完全离线、每次查询零成本、所有命令支持 `--json`。
接入方式见 [docs/agent-integration.md](docs/agent-integration.md)，包含：

- **Hermes Agent** skill 封装（把检索变成 agent 工具）
- **Claude Code** 斜杠命令
- **OpenCode** 命令
- **MCP server**（`ue-kb serve`）——模型每次会话只加载一次，查询循环
  不再重复加载模型；发布机器首次查询约 6.6 秒，热查询低于 0.1 秒
- 任意管线的**纯 Python 片段**

发布清单与门禁见 [docs/releasing.md](docs/releasing.md)；v0.7.0 已通过
90 篇文档严格审计和 UE 5.7 证据清单，并已发布到 PyPI。2026-10 语料刷新
（99 篇 + UE 5.8 迁移 6 篇 + 项目提炼的自动化与 UE 5.7.4 实战参考页面 25 篇，共 130 篇，待评审）在 main 上通过同样的门禁，将随下一个版本发布。

## 扩展语料

内置语料随包分发，但你可以在不修改包的情况下扩充：

1. 在任意本地目录下新增或编辑 Markdown 文档（token-aware 分块器不会把代码围栏内的标题当成章节）；
2. `ue-kb build --append --source my-docs/` 通过新的原子 generation 同步新增、编辑和删除；
3. 也可以直接索引任意本地 `.md` 目录：`ue-kb build --source my-docs/`。

> 源码贡献者注意：随包发布的语料位于
> `src/ue_knowledge/knowledge/`，由 `scripts/publish_from_hermes.py` 重新生成
> （见 `docs/sync-guide.md`）——请勿手工编辑。

如需索引 **UE 引擎 C++ 头文件注释** 或 **Epic 官方文档**，参见
`scripts/index_engine_source.py` 与 `scripts/crawl_epic_docs.py`（需要本地引擎
路径；提取的索引数据仅本地生成、不随仓库分发，尊重 Epic 版权）。
爬虫支持断点续爬（HTML 缓存）与失败重试，输出本地 markdown 语料后走
`ue-kb build --source` 标准管线。

## 路线图

- **v0.5.0（已发布）** — 发布可用性：语料随 wheel 分发、原子索引 generation
  + 构建锁、Windows CI、`raw_score`/`rank` 语义、MCP `ue-kb serve`、
  隐私门禁、发布清单
- **v0.6.2** — 运行时 doctor 诊断、MCP 身份校验，以及检索质量：口语中文短语词典（`zh_dict.json`，
  历史自然中文 Recall@3 25.8% → 90.3%）、MCP 工具集（`ue_kb_info` /
  `ue_kb_topics` / `ue_kb_glossary` ＋ `resources/list` ＋ 查询缓存）、
  可续爬的 Epic 官方文档爬虫（输出 markdown 语料，不再直接写 ChromaDB）
- **v0.6.3（上一版本）** — MCP `resources/read`（advertised 主题资源真正可读）、
  chunk 打上 `type=frontmatter/content` 标记并提供可选 `--demote-frontmatter`、
  `requires-python` 上限收紧到 `<3.13`（chroma-hnswlib 无 3.13+ Windows wheel）、
  MCP server 入口强制 UTF-8、Python API 模型加载缓存
- **v0.7.0（已发布）** — schema-v2 claim/provenance 审计（90/90 文档完成审阅）、
  schema-v3 索引元数据、UE 5.7.4/CL 51494982 编译与 Automation 证据、coverage
  envelope、物理隔离的公共/项目联邦查询和 MCP `ue_kb_federated_query`；已通过
  隐私、检索、包完整性和 CI 门禁并发布到 PyPI
- **2026-10 语料刷新（已合入 main，未发版）** — 新增 9 篇编辑器自动化与验证
  证据参考（Editor 与 PIE 运行时状态、静默失败诊断、PIE 视觉捕获通道、日志
  尾段证据口径、编辑器失焦节流、蓝图程序化建图陷阱、运行时碰撞刷新、同帧
  输入短按、时序敏感证据）；语料达 99 篇（后增至 119 篇），CI 语料契约同步对齐（较新行为
  章节在 claim ledger 中如实保留待验证状态）
- **2026-12 刷新（`main` 最新成果）** — 新增 11 篇 UE 5.7.4 实战参考文档
  （`119 → 130` 篇、33 主题：`PreLoadScreen`、`GameUserSettings`/UI 外壳、前端
  输入模式与 `WM_INPUT` 自动化边界、MetaSound 单时钟自适应配乐、静态网格法线/切线
  审计、共面 Z-fighting 预防与扫描、`MovieSceneCapture`/CVar 调试子系统、光照色温
  与鬼影审计、机关接口与碰撞审计、程序化视锥与相机遮挡、Rider/UBT 与打包 NonUFS
  阶段）；新增零模型 `--profile lexical` / `--lexical-only` 低内存模式（私有内存约
  54 MB）、BM25 v2 中文 2-gram、中文 `glossary.json` grounding 修复、可选只读
  SQLite FTS5 `ue_kb_engine_api`、`--miss-log` 与 `project_fallback` 自动级联；
  `zh_dict.json` 扩展至 139 词条（266 个已校验概念），覆盖与拒答回归 114/114（0% 误报）
- **后续候选** — Agent 写回协议（已验证材料经 publish 管线路由回语料；
  见 `docs/agent-integration.md` Codex 章节）、更多双语主题、UE 5.7 新特性覆盖

## FAQ

- **支持哪些 Python 版本？** — 3.10 至 3.12。pin 住的 `chromadb` 0.x 依赖
  `chroma-hnswlib`，它没有 3.13+ 的 Windows wheel（3.13+ 安装会尝试源码编译
  并失败）；在迁移 chromadb 1.x 之前 `requires-python` 相应收紧。
- **索引默认存在哪里？** — 向量库默认放在用户数据目录（Windows:
  `%LOCALAPPDATA%\ue-knowledge-base\chroma_db`；macOS:
  `~/Library/Application Support/ue-knowledge-base/chroma_db`；Linux:
  `$XDG_DATA_HOME/ue-knowledge-base/chroma_db`），`pip install` 后绝不会
  尝试写入 `site-packages`。可用 `ue-kb build --db <dir>` 或环境变量
  `UE_KB_CHROMA_DIR` 覆盖。
- **Windows 下报 `Cannot open header file`？** — hnswlib 无法在含非 ASCII 字符
  的路径（中文用户名/文件夹）下打开索引文件。CLI 会提前拒绝并给出提示：请使用
  纯英文索引目录，如 `ue-kb build --db C:/uekb/.chroma_db`。语料目录本身无限制。
- **国内下载模型慢？** — `ue-kb download-model` 官方源失败时自动经
  `hf-mirror.com` 镜像重试，无需代理或手动 `HF_ENDPOINT`。
- **构建成功但查询说索引不存在？** — 索引目录被移动/删除，或它是 0.5 之前的
  旧 schema。运行 `ue-kb build --force` 重建；构建失败不会切走旧 generation
  （`chromadb>=0.5,<1.0` 已自动
  规避 1.x Rust 后端无法重载自身 HNSW 索引的问题）。
- **stderr 有 telemetry 报错？** — chromadb 0.6.x 的 telemetry 已在代码层
  显式关闭（`anonymized_telemetry=False`），与安装的 posthog 版本无关，
  不会再输出噪音。
- **0.6.3 之前建的索引所有命中都显示 `content`？** — `type=frontmatter/content`
  标记随 0.6.3 索引引入。旧索引可继续使用（命中默认按 `content` 处理）；
  需要标记时运行 `ue-kb build --force` 重建。

## License

MIT。知识文档均为原创撰写，不包含引擎源码或 Epic 文档的逐字内容。
