# Agent 入口

正文在 `.cursor/rules/*.mdc`。档位和收尾命令只认 `.cursor/rules/agent-workflow.mdc`。用户只描述需求；Agent 自判档位，不让用户选档、执行脚本或确认流程。Git 提交只在用户明确要求时做。

## 本仓库验证

本仓库没有业务应用根 POM。不要在仓库根执行 `mvn`、`./mvnw`、`mvn compile` 或 `mvn test`。要验证 Java 构建能力时，使用隔离的临时 Maven 工程，不要伪造本仓库能编译。

```bash
python3 -m unittest discover -s workflow/tests -v
python3 -m unittest discover -s agent-gate/tests
bash workflow/scripts/finish-audit.sh
python3 workflow/dashboard/build-workflow-page.py --check
```

两组测试都会起临时 Git 仓库，串行跑，不要并行。

改了 `wiki/**` 或 `workflow/guides/*.md` 的 YAML 头之后，先执行 `python3 workflow/scripts/wiki/wiki_metadata.py --write`，再跑上面的收尾。`<!-- wiki:metadata:start -->` 与 `<!-- wiki:metadata:end -->` 之间的预览区由该命令生成。手改预览区，或只改 YAML 不重写预览，`lint-wiki-format.sh` 失败。

`workflow/dashboard/index.html` 由 `python3 workflow/dashboard/build-workflow-page.py` 生成。不要手改这个文件。`--check` 发现页面和当前规则不一致；`finish-audit.sh` 和 `ci-lint.sh` 不跑这项检查。改了规则、脚本、看板模板或 `workflow/dashboard/assets/` 中的图标和插图后要重新生成。

`.claude/rules/` 和下面「加载」里的规则表由 `python3 workflow/scripts/rules/agent_rules.py sync` 从 `.cursor/rules/` 的 `.mdc` 生成，不要手改。`lint-agent-docs.sh` 用 `sync --check` 核对，不一致即失败。`agent-gate/` 里除 `project.json` 之外的文件是从 TestDock 原样带来的副本，本仓不改；`python3 workflow/scripts/audit/agent-gate-vendor.py` 核对它和锁文件 `workflow/agent-gate.lock.json` 一致，更新用同一脚本的 `--update <TestDock 目录>`，并同步核对 `THIRD_PARTY_NOTICES.md` 中的取用版本、目录提交和上游许可。

环境：Bash、Python 3.9+、Git、ripgrep。只用 Python 标准库，不安装第三方包。本仓库不配置 GitHub Actions。CI 要跑时用内核收尾里的 `ci-lint.sh`，不要另写一套检查。

## 规则分层

1. L1 内核：`.cursor/rules/agent-workflow.mdc`（`alwaysApply`）。
2. L2 为下表。`workflow/config.json` 的 `packs` 只能是 `java`、`wiki`、`index`、`version-sql` 的子集，并且和本表一致。启用或停用时同时改本表、对应 MDC 和 `packs`，不能只改一处。
3. L3 `.cursor/rules/custom/`、L4 `.cursor/rules/local/` 只追加，不能关掉已启用包的硬检查。

| 规则 | 语义钩子 / 路径 | 权威文件 |
|---|---|---|
| java | 修改 Java 源码或构建；读取已确认的项目规范 | `.cursor/rules/java-coding-standards.mdc` |
| wiki | 表结构/关联变化；完整任务需要知识沉淀；修改 `wiki/**` | `.cursor/rules/java-wiki.mdc` |
| index | Mapper、原生 SQL、建表，或 Job/批量扫描 | `.cursor/rules/java-index.mdc` |
| 结构交付 | SQL/结构变化时核对项目交付约定，不自动启用示例格式 | `.cursor/rules/java-version-delivery.mdc` |

`version-sql` 默认关闭。配置里写上 `version-sql` 时必须同时有 `wiki`，否则加载配置直接失败。读取结构交付规则不等于启用检查器。

本仓库没有受保护表名单、鉴权注解或配置常量。没有资料时不要编过滤字段、热表或 JOIN。`wiki/system` 只放跨业务系统知识，不放工作流操作手册；步骤放 `workflow/`。

## 加载

规则正文只在 `.cursor/rules/` 的 `.mdc` 维护。新增、修改或删除规则只改这里，然后执行 `python3 workflow/scripts/rules/agent_rules.py sync`。三个工具拿到规则的方式不同，内容相同：

- Cursor 按各 `.mdc` 的 `alwaysApply` / `globs` 注入。
- Claude Code 读 `CLAUDE.md`（只有一行 `@AGENTS.md`）和生成的 `.claude/rules/`：「始终」的规则会话开始就加载，按路径的规则在读写到匹配文件时加载。
- Codex 读本文件，但不会按路径注入规则：开任务先执行 `python3 workflow/scripts/rules/agent_rules.py which`（后面可跟将要改的路径），它现读原稿，打印「始终」的规则和路径命中的规则正文；再读 `workflow/task-start.md` 的判档和加载节。

只看 diff 做审查、或会话中途规则有更新时，三家都用 `which` 重读。

<!-- agent-rules:start -->
| 规则 | 说明 | 何时适用 |
|---|---|---|
| [agent-workflow.mdc](.cursor/rules/agent-workflow.mdc) | 【L1 内核】三档、收尾命令、硬门禁；不含业务表名。启用的包见 AGENTS.md | 始终 |
| [java-coding-standards.mdc](.cursor/rules/java-coding-standards.mdc) | Java 项目规范入口；具体编码标准由使用者填写，工作流仅要求取证和验证 | 路径：`**/*.java`、`**/pom.xml`、`**/build.gradle*` |
| [java-index.mdc](.cursor/rules/java-index.mdc) | 查询与索引核查流程；数据库类型和索引选型由使用者定义 | 路径：`**/*Mapper.xml`、`**/*.sql`、`**/job/**` |
| [java-version-delivery.mdc](.cursor/rules/java-version-delivery.mdc) | 数据结构交付核查；迁移工具、目录和版本策略由使用者填写 | 路径：`**/*.sql`、`**/entity/**` |
| [java-wiki.mdc](.cursor/rules/java-wiki.mdc) | 【pack: wiki】Markdown 知识库维护、五类模板、索引和证据 | 路径：`wiki/**`、`workflow/guides/*.md` |
<!-- agent-rules:end -->

`.cursor/rules/custom/` 的规则进 Git，会出现在上表；`.cursor/rules/local/` 是本机规则，不进 Git，不出现在上表，`which` 会一并列出。本文件不能超过 Codex 默认读取上限 32 KiB。

路径没命中、但「规则分层」表里语义钩子命中的规则照样读、照样适用。中途范围扩大就补读新命中的规则。脚本输出的 TAGS 只是线索，没有标签不能跳过实际行为对应的规则。

工具钩子只做提醒和同步，不代替收尾检查：`.claude/settings.json` 在改了 `.mdc` 后自动重新生成规则入口，并在新会话开始时列出工作区已有的未提交改动。

路径索引在 `workflow/README.md`。`skills/kt/` 是给使用者装的接入技能，不带进接入项目；改接入规矩先改接入指南和 `adoption-manifest.py`，技能只补带路和把关。只有用户明确要求把 KnowTrail 接进某个项目时，才读 `workflow/guides/project-adoption.md`；两种接法都带 `workflow/project-setup.md`。普通开发不走接入。不要把本仓库「没有业务 POM」写进目标项目的入口。

## 长任务门禁（agent-gate）

用户说「按门禁跑完……」，或交代一件要跑很久、分很多项的任务时，用 `agent-gate/` 管理：登记清单，逐项拿证据，没做完时停止钩子会把剩余事项发回本会话。命令见 `agent-gate/README.md`，开发侧怎么用见 `workflow/guides/long-task-gate.md`。纯问答、轻量和单点任务不用，也不因为有门禁就把任务升档。

1. `python3 agent-gate/agent_gate.py start --goal "……"`，再按用户交代的全部范围 `add` 清单项，不得自行缩小范围。
2. 每完成一项立即 `done` 登记证据：`file:<路径>`，文件要在本次任务开始后生成，并放在 `agent-gate/project.json` 的 `evidence.file_roots` 下（收尾的审计草稿在 `.local/knowtrail/audit/`，其它证据放 `.local/knowtrail/evidence/`）。失败也登记 `--result fail` 并写 `--note`。
3. 只有四种情况可以 `block` 交给用户：需要业务口径、同一项连续三轮修不好、环境不可用且无法自行恢复、需要用户批准的操作。被钩子拦下时按消息继续做，不问用户「要不要继续」。
4. 全部处理完运行 `finish`，把输出的总结原样交给用户。
5. 不手改 `.local/knowtrail/agent-gate/` 和 `agent-gate/project.json`。`abort`、`finish --force` 必须带 `--user-quote` 原样写用户原话，用户没说过就先问。

本仓库给 Claude Code 和 Codex 配置了会话开始时执行 `remind` 的钩子。`.cursor/hooks.json` 当前只配置 `stop`，因此在 Cursor 中由 Agent 在会话开始时执行一次 `python3 agent-gate/agent_gate.py remind`。输出里带 ⚠️ 的提醒原样转告用户。工具是否实际执行钩子，以该客户端的自检结果为准。

## 测试基座（TestDock）

KnowTrail 管开发侧，接口案例和验收在另一个仓库的测试基座里做，两边只靠影响分析命令对接，写法见 `workflow/guides/test-base-link.md`。`workflow/config.json` 配了 `test_base` 时，完整收尾会列出本次改动对应的必测案例和测试缺口，只提醒不阻断；本仓的编译和单测不能代替这些案例。本仓库是工作流本体，没有配置测试基座。

## 收尾与维护

收尾命令只认内核「收尾」表。改了规则、脚本或模板之后，跑「本仓库验证」里的命令，并重新生成看板。回归测试在 `workflow/tests/`，不默认复制到接入项目。新增、删除或挪动本仓文件后，在 `workflow/adoption-manifest.json` 里归类（带进项目、合并、生成，还是只属于本仓），回归测试用 `adoption-manifest.py --check` 核对。产品说明只写当前能力和用法，不写内部进度或未落实的承诺。

开发进度、接入记录、验证日志和回滚备份放项目根 `.local/knowtrail/`，由 `/.local/` 忽略，不进 Git。必要规范写在正式文件里，不能只放在这个目录。
