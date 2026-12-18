# 接入技能 kt

`kt` 把 KnowTrail 接进 Java 项目、以后升级、随时体检，用一句命令代替粘长段说明。它只能手动触发，模型不会自己调用。

## 安装

```bash
git clone https://github.com/iNorthward/KnowTrail.git
sh KnowTrail/skills/install.sh
```

脚本把 `skills/kt` 链接到 `~/.claude/skills`（Claude Code、Grok）、`~/.agents/skills`（Codex）、`~/.cursor/skills`（Cursor），并把这份克隆的路径写进 `~/.kt/来源.md`。更新 KnowTrail 后不用重装；克隆换了位置，在新位置再执行一次。目前只在 macOS 上实测过。

## 用法

在目标项目里打开上面任一工具：

| 命令 | 做什么 | 会不会改东西 |
|---|---|---|
| `/kt 接入` | 第一次接入：完整接入或针对项目适配 | 先只读评估、把要你定的事一次问齐；你回「开工」才改 |
| `/kt 升级` | 升到当前克隆的 KnowTrail 版本 | 先只读列差异；你回「开工」才改 |
| `/kt 体检` | 检查接入状态 | 不改 |

Codex 里把 `/kt` 写成 `$kt`。命令后面可以跟补充说明，比如 `/kt 接入 知识库用 docs/知识库`。

## 它比直接发话多做了什么

- 拷文件、推断旧版、列升级差异、最后验收，都交给 `workflow/scripts/audit/adoption-manifest.py`，不让 Agent 自己挑文件、自己判断通过。
- 原有文件只加不改，回退只用 git 撤本次新增和合并。
- 交付时把 `--verify` 的输出原样贴出来；没通过就写「部分」并逐条列出。
- 装了长任务门禁的，每个工具都要跑一次自检，没自检的列进「还缺什么」。

接入的完整规程在 [接入执行指南](../workflow/guides/project-adoption.md)，技能只负责带路和把关，两者冲突时按指南做。

## 文件

- `kt/SKILL.md`：用法和底线，每次都读。
- `kt/stages/adopt.md`、`upgrade.md`、`checkup.md`：三个阶段各一张卡，只读当前阶段的。
- `kt/agents/openai.yaml`：让 Codex 只在 `$kt` 时加载。
