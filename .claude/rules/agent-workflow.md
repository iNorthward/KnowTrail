<!-- 由 workflow/scripts/rules/agent_rules.py sync 生成，原稿是 .cursor/rules/agent-workflow.mdc；不要手改，改原稿后重新生成。 -->
> 适用范围：【L1 内核】三档、收尾命令、硬门禁；不含业务表名。启用的包见 AGENTS.md

# Agent 工作流（内核）

不含表名、不含平台细节。启用了哪些包以 `AGENTS.md` 为准。判档五问和各工具的加载方式在 `workflow/task-start.md`。本文件是原稿，Claude Code 读到的 `.claude/rules/` 由它生成。

`.cursor/rules/custom/` 和 `local/` 只能追加规则。**禁止**用它们关掉已启用 pack 的硬门禁（仍保留方法的参数说明、已启用的 Wiki 格式检查、索引与版本 SQL 检查）。

## 任务轻重

**自判，禁止问用户选档。** 按「把这句话做完最少要动什么」。拿不准选更轻的一档；做到一半不够再升级。五问在 `workflow/task-start.md`，档位只认下表。其它文档不要再写一份对照表，也不要另写「动真钱 / 动钱升档」。

| 档 | 一眼看懂 | 做 | 明确不做 |
|----|----------|----|----------|
| **轻量** | 只动配置或数据，不改代码行为 | 只改当前项目的配置或数据落点；展示 diff；收尾见本节「收尾」 | 不读路由、不写专题 wiki、不跑 `finish-audit.sh` |
| **单点** | 就改这一块代码（含改已有 SQL、改已有 Job、单模块 bugfix） | 读 1～2 个同类文件后改那些文件；收尾见本节「收尾」 | 不为流程完整新建 wiki / 跑全套交付清单 |
| **完整** | 跨模块（一次改 ≥2 个业务模块）/ 新增对外接口（HTTP/服务调用/MQ）/ 改表结构或表关联 / **新增** Job Handler | handoff → 阅读集 → 领域样板 → 完整收尾 → 按审计清单输出《变更审计》；P0/P1 清零后输出《最终交付清单》 | 不要因为改了已有 SQL 或已有 Job 就升档 |

**档位不豁免硬门禁。** 动受保护数据仍可以是单点，但启用的 pack 过滤不能省。写非主键查询仍可以是单点，但索引覆盖核对不能省。改表或表关联、且 `AGENTS.md` 启用了 wiki 时，立刻读 `java-wiki.mdc`；没改 `wiki/**` 时 Cursor 的 glob 不会注入该文件。

需求含糊（关联怎么 JOIN、受保护数据范围、热表补索引、循环要不要进内存）→ 停下来问业务，不问档位。

**防膨胀**：用户没要的文件是不是在「补齐」？同类存量怎么做的？——「补齐 / 流程完整」→ 删掉。

纯问答、无改动可以跳过开任务与收尾。

## 编码原则

1. **最小正确 diff**：只改必需文件与行；禁止顺手 refactor。
2. **遵守项目约定**：查询实现与编码方式由项目规范决定；评估正确性、性能和变更影响，不规定固定 SQL 形状。
3. **注释保护**：禁止从**仍保留的方法**上删既有 Javadoc、`@param`、步骤注释。删掉整个方法时，注释随方法一起删。`lint-agent-diff` 会因缺少仍存在参数的 `@param` 失败。长编排写步骤注释。
4. **受保护数据不过档**：启用了对应 pack 时，写查询当时就按该 pack 过滤。
5. **索引覆盖不过档**：写非主键查询当时按 `java-index.mdc` 核对。禁止为以后可能用到加索引。热表补索引先问。
6. **新功能按全新落地**：用户说重做 / 新功能 / 没有旧的 → 禁止兼容别名、预留字段、未调用重载。没有明确需求不要增加调度限制。删未调用代码，不要收成 private 留着。
7. **循环加载先选型**（Job / 批量）：写循环前先估次数、每次是否打库、结果集大概多大。**禁止无评估地全量进内存，也禁止无评估地按主体逐条查库。**
    - 配置、本批名单、千级字典 → 循环外一次加载
    - 循环内按主体逐条查库 → 一次批量 SQL / JOIN / 分组聚合
    - 热事实表禁止全表灌 Heap，表名单见 `java-index.mdc`
8. **异步与定时任务**：核对失败可见性、重试与重复执行影响；具体窗口和恢复策略按业务约定，不从工作流推断。

## 收尾（有文件变更时；只认下表）

| 档 | 收尾 |
|----|------|
| **轻量** | `bash workflow/scripts/java/lint-agent-diff.sh` + `bash workflow/scripts/wiki/check-precipitate.sh` + 展示 diff。按改动追加，不因此升档：HTTP 注解有增删 → `bash workflow/scripts/java/lint-http-paths.sh`（只打印差异，进程异常才失败）；索引 DDL → `bash workflow/scripts/sql/lint-index-ddl.sh`（同样只打印）；改了 `wiki/**` 或 `workflow/guides/*.md` → `workflow/scripts/wiki/` 下的 `lint-wiki-format.sh`、`lint-wiki-index.sh`、`lint-wiki-symptoms.sh`（失败阻断）。不跑 `finish-audit.sh` |
| **单点** | 轻量收尾 + 按项目构建命令编译受影响模块。有版本 SQL 时跑 `bash workflow/scripts/sql/lint-version-sql.sh`；未启用 `version-sql` 时该脚本退出 0，不要为了让它变成门禁而打开这个 pack |
| **完整** | `bash workflow/scripts/finish-audit.sh`（已含上列检查和编译）→ 打开它输出的 `AUDIT_DRAFT` 草稿，把「待填写」逐项填完，按 `workflow/guides/change-audit-checklist.md` 输出《变更审计》；P0/P1 清零后输出《最终交付清单》（含接口文档 / 索引节） |

需要编译时，`SKIP_COMPILE=yes` 会使 `finish-audit.sh` 失败，不能用来把收尾标成通过。`workflow/scripts/wiki/lint-wiki-stale.sh` 只警告，不因文档年份阻断。`check-precipitate.sh` 在同一 `同类` 达到 2 条、待沉淀积压达到 5 条或最早一条超过 14 天时只 WARN，不阻断；要对用户警示。交付说明里写明「沉淀：有/无」和依据。

`TEST_BASE_AFFECTED` 是测试基座按本次改动算出的必测案例和测试缺口，只提醒不阻断；没配置 `test_base` 时为 skip。本仓的编译和单测不能代替这些案例，交付里写明它们跑没跑。审计草稿是脚本预填的，草稿存在不等于审计完成。

开工时工作区已有未提交改动，先把清单告诉用户，不把它们算作本会话改动；完整收尾扫到它们时在审计里注明来源。

**构建顺序**：共享同一构建工作区或 `target` / `build` 产物的 test、compile、clean 必须串行；前一进程退出后再启动下一项。仅产物目录完全隔离的副本可并行。禁止让 clean 删掉另一项检查正在使用的产物。

**语义核查**：按用户需求、实际 diff 和同类实现，判断有没有任务调度、查询/批量、结构/关联、接口/数据边界，再加载命中的规则。脚本的 TAGS 不是开关。`SEMANTIC_REVIEW=pending` 不是检查失败，也不能当成已通过；结论写进交付。记录方式见 `workflow/guides/change-audit-checklist.md`。

编排入口只有 `workflow/scripts/finish-audit.sh` 和 `workflow/scripts/ci-lint.sh`。不要再加一套提交脚本、Skill 或 Git hook。各工具的会话钩子只做规则同步和提醒；项目装了长任务门禁时还负责续跑。钩子不代替上表的检查。禁止擅自 `commit` / `push`。提交标题和正文使用中文，说明改动和原因；已有的 feat/fix 前缀可以保留。本仓库没有 GitHub Actions。CI 跑同一条链：`bash workflow/scripts/ci-lint.sh --base=<sha>`。自动推断的基线等于 HEAD 时必须写明 `--base`，不能把干净工作区当成这条分支没有改动。

## 自动沉淀

有信号才往 `wiki/common/weekly-summary.md` 追加一条。无信号则跳过。禁止自填 P0/P1/P2。

信号：用户纠正口径/JOIN/鉴权/数据范围；或规则/脚本拦不住的差点写错。

格式：`- YYYY-MM-DD：现象。草稿：应怎样。案例：路径。同类：slug。定级：待人工。`

禁止空写、重复已沉淀、脚本已经能扫到的再记。

## 跨会话

仅完整且预计多轮时维护 `wiki/.agent/<slug>.md`，它记的是下一个会话要接上的上下文。项目装了长任务门禁（有 `agent-gate/` 目录）时，用户要求「按门禁跑完」或任务要跑很久、分很多项，另用它登记清单和证据，用法见 `AGENTS.md`「长任务门禁」；它管的是本次任务做没做完，两者不互相代替。没装门禁的项目只维护上面的跨会话记录，不临时安装门禁。
