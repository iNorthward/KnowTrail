<div align="center">

<img src="workflow/dashboard/assets/workflow-mark.svg" width="84" height="84" alt="知序">

# 知序 · KnowTrail

**让 Cursor、Claude Code 和 Codex 在同一个 Java 项目中遵循同一套开发规则。**

按改动范围选择检查，在 Markdown Wiki 中记录项目约定和排查经验。

[![MIT License](https://img.shields.io/badge/license-MIT-167365.svg)](LICENSE)
![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-3776ab.svg)
[![Markdown Wiki](https://img.shields.io/badge/wiki-Markdown-b95532.svg)](wiki/README.md)

[English](README.en.md) · [快速体验](#快速体验) · [接入项目](#接入项目) · [贡献指南](CONTRIBUTING.md)

</div>

<p align="center">
  <img src="workflow/dashboard/assets/overview.png" width="900" alt="KnowTrail 工作流看板，提供修改已有查询和新增 HTTP 接口两个场景入口">
</p>

## 同一个订单模块，两种改法

| 这次要做什么 | Agent 会重点检查什么 |
| --- | --- |
| **给已有订单查询加一个筛选条件** | 先看同类 Mapper，核对数据归属、过滤条件和索引覆盖，再按项目配置编译受影响模块。 |
| **新增一个查询订单的 HTTP 接口** | 除了查询本身，还要核对鉴权、输入输出和异常处理，完成接口文档、验证记录和变更审计。 |

前者通常是单点修改，后者需要完整流程。只调整配置或数据时可以走轻量流程。Agent 根据实际改动判断范围，团队维护自己的业务规则、技术选型和验证方式。

## 快速体验

### 试一次规则匹配

准备好 Git 和 Python 3.9+ 即可试用。下面两个路径只是示例，无需准备业务仓库、安装 Python 第三方包或构建 Java。

```bash
git clone https://github.com/iNorthward/KnowTrail.git
cd KnowTrail
python3 workflow/scripts/rules/agent_rules.py which --names \
  src/main/java/demo/OrderService.java \
  src/main/resources/OrderMapper.xml
```

你会看到三条规则。去掉 `--names` 可以查看规则正文。

| 规则 | 为什么命中 |
| --- | --- |
| `agent-workflow.mdc` | 每次任务都加载工作流内核 |
| `java-coding-standards.mdc` | 示例路径包含 Java 源文件 |
| `java-index.mdc` | 示例路径包含 Mapper XML 文件 |

这一步只展示路径匹配。实际开发还要看改动的含义，例如表关联发生变化时，即使尚未修改 Wiki 文件，也需要核对知识库。

### 打开工作流看板

在 KnowTrail 根目录启动本机服务，打开终端打印的地址。

```bash
python3 workflow/dashboard/serve.py
```

分别选择 **修改已有查询** 和 **新增 HTTP 接口**，对比两个场景的规则、步骤和交付要求。点击流程中的阶段可以查看对应的规则与脚本。按 Ctrl+C 停止服务。

只想阅读时，下载仓库后用浏览器打开 `workflow/dashboard/index.html`。GitHub 文件页展示源码。看板展示的是流程示例和规则快照，实际检查结果以任务执行记录为准。详见[看板说明](workflow/dashboard/README.md)。

## 接入项目

KnowTrail 由规则、脚本、文档和模板组成，接进项目后项目自己就能跑，不依赖本仓库。接入和升级的规程写在[接入执行指南](workflow/guides/project-adoption.md)。拷哪些文件、升级时每个文件怎么处理、最后算不算通过，都由 `workflow/scripts/audit/adoption-manifest.py` 判断，不靠 Agent 自己挑、自己说了算。

### 推荐：装 kt 技能，一句命令

```bash
git clone https://github.com/iNorthward/KnowTrail.git
sh KnowTrail/skills/install.sh
```

装好后，在目标项目里打开 Claude Code、Codex、Cursor 或 Grok：

| 想做什么 | 发什么 |
| --- | --- |
| 第一次接入 | `/kt 接入`，可以跟补充，比如 `/kt 接入 知识库用 docs/知识库` |
| 升到 KnowTrail 新版 | `/kt 升级` |
| 只看接入状态 | `/kt 体检` |

Codex 里把 `/kt` 写成 `$kt`。它先只读评估，把要你定的事一次问齐，你回「开工」才动手，交付时贴出验收脚本的原始结果。技能只能手动触发。详见[技能说明](skills/README.md)。

### 不装技能：照下面的话发

先让 Agent 能同时访问 KnowTrail 和目标项目。下面的 `<KnowTrail>` 换成本仓库的路径。第一步只读评估：

> 读取 <KnowTrail>/workflow/guides/project-adoption.md。先只读检查当前项目的规则、知识库、构建命令和工具钩子，在 KnowTrail 目录跑 `python3 workflow/scripts/audit/adoption-manifest.py --list core,dashboard` 看要带哪些文件。列出可复用内容、拟修改路径、冲突和要我定的事，一次问齐，先不要写文件。

确定范围后，选一种发给 Agent：

| 方式 | 适用情况 | 发给 Agent 的话 |
| --- | --- | --- |
| 完整接入 | 新项目或愿意采用统一目录的团队 | 按接入执行指南完整接入当前项目。拷文件只用 `adoption-manifest.py --list <部分> --copy-to <目标>`，不整目录复制；原有文件只加不改，回退只用 git。做完跑 `adoption-manifest.py --list <部分> --verify <目标>`，把输出原样贴给我，没通过不能说接入完成。 |
| 针对项目适配 | 已有团队规范、知识库或构建流程 | 按接入执行指南适配当前项目，保留已有目录和构建方式，核心能力一项不少。映射到别处的部分拷文件时加 `--except`，再放到映射后的位置；其余同完整接入，最后以 `--verify` 的输出为准。 |
| 升级 | 以前接入过 | 按接入执行指南升级当前项目。接入记录没写来源版本时用 `adoption-manifest.py --guess-base <目标>` 推断；用 `--list <部分> --upgrade <目标> --base <旧版>` 列出每个文件的处理方式，有冲突先列给我定，`--apply` 只落地没争议的。做完跑 `--verify <目标> --base <旧版>`，把输出原样贴给我。 |

`<部分>` 一般是 `core,dashboard`，装长任务门禁时加 `gate`。接入后分别确认工作流能否运行、项目资料是否补齐、业务行为是否验证。未确认的表关系或权限范围应明确标记。项目的 ORM、数据库和编码规范由团队决定。

- **环境**　完整检查需要 Bash、Python 3.9+、Git 和 ripgrep。编译和测试沿用目标项目的 JDK 与构建命令。Windows 薄入口依赖 Git Bash，尚未完成实机验证。
- **按需启用**　版本 SQL 检查和 Wiki 定期复核默认关闭。接入项目默认不安装长任务门禁。启用后需在每个实际使用的客户端验证停止钩子。
- **详细步骤**　[接入执行指南](workflow/guides/project-adoption.md) · [项目资料补充](workflow/project-setup.md) · [规则边界](workflow/guides/rule-boundaries.md)

## 三个工具如何共用规则

只在 `.cursor/rules/` 维护规则原稿。团队规则放在 `custom/`，本机规则放在不进 Git 的 `local/`。两者都只能追加约定。

| 工具 | 加载方式 |
| --- | --- |
| Cursor | 按 `.mdc` 的 `alwaysApply` 和 `globs` 加载。 |
| Claude Code | 从 `CLAUDE.md` 导入 `AGENTS.md`，按路径读取生成的 `.claude/rules/`。 |
| Codex | 读取 `AGENTS.md`，用 `agent_rules.py which` 查询当前任务命中的原稿。 |

规则变动后，运行 `python3 workflow/scripts/rules/agent_rules.py sync` 更新 Claude Code 规则和 AGENTS.md 的规则表。看板需要单独重新生成。

本仓为 Claude Code 和 Codex 配置了会话开始提醒。Cursor 目前只配置了 `stop`，会话开始时由 Agent 按 `AGENTS.md` 执行 `remind`。钩子配置与客户端实际执行情况需分开验证。详见[长任务门禁](workflow/guides/long-task-gate.md)。

## 验证与知识积累

- **自动检查**覆盖参数说明、Wiki 元数据与索引、受影响模块编译等。HTTP 路径和索引 DDL 的变动会单独提示。检查项及阻断条件见[脚本检查说明](workflow/guides/gate-review.md)。
- **项目 Wiki** 按业务模块、主题和缺陷症状组织。确认过的决策和排查方法保留在项目里，下一次开发可以从[知识索引](wiki/index.md)找到依据。
- **可选的 TestDock 联动**　[当项目有独立的 TestDock 测试工作台时](workflow/guides/test-base-link.md)，可用 `test_base` 配置项目自己的影响分析命令。完整收尾会提示必测用例和覆盖缺口。实际接口验收仍在 [TestDock](https://github.com/iNorthward/TestDock) 中执行。

<details>
<summary>查看项目目录</summary>

```text
AGENTS.md · CLAUDE.md      工具入口与本仓验证说明
.cursor/rules/            规则原稿及团队、本机扩展
.claude/rules/            生成的 Claude Code 规则
.claude/ .codex/ .cursor/ 工具钩子配置
workflow/
  config.json             规则包、构建与附加检查
  task-start.md           任务判断与最小阅读集
  guides/ · templates/    操作指南、审计与交付模板
  scripts/                规则查询、验证与收尾
  dashboard/ · tests/     工作流看板与回归测试
wiki/                     项目知识、数据字典与模板
agent-gate/               来自 TestDock 的长任务门禁
.local/knowtrail/         本机证据、审计草稿和任务状态，不进 Git
```

</details>

## 文档与贡献

[工作流指南](workflow/guides/README.md) · [Wiki 使用说明](wiki/README.md) · [检查与构建](workflow/scripts/README.md) · [更新记录](CHANGELOG.md)

欢迎通过 [Issues](https://github.com/iNorthward/KnowTrail/issues) 提交脱敏的最小复现，或按[贡献指南](CONTRIBUTING.md)提交改进。KnowTrail 本仓不配置 GitHub Actions，已有 CI 可用 `bash workflow/scripts/ci-lint.sh --base="$BASE_SHA"` 指定经确认的基线提交。

## 许可证

KnowTrail 采用 [MIT 许可证](LICENSE)。TestDock 门禁副本的来源和许可见[第三方声明](THIRD_PARTY_NOTICES.md)。
