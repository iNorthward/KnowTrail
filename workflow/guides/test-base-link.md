---
title: 与测试基座（TestDock）对接
module: workflow
type: guide
updated: 2026-12-18
sources:
  - workflow/scripts/audit/test-base-affected.py
  - workflow/scripts/lib/workflow_support.py
  - workflow/scripts/finish-audit.sh
  - workflow/config.json
  - https://github.com/iNorthward/KnowTrail/blob/main/agent-gate/README.md
---

<!-- wiki:metadata:start -->
# 与测试基座（TestDock）对接

| 字段 | 内容 |
|---|---|
| module | workflow |
| type | guide |
| updated | 2026-12-18 |
| sources | workflow/scripts/audit/test-base-affected.py · workflow/scripts/lib/workflow_support.py · workflow/scripts/finish-audit.sh · workflow/config.json · https://github.com/iNorthward/KnowTrail/blob/main/agent-gate/README.md |
<!-- wiki:metadata:end -->

## 前提

KnowTrail 和 TestDock 是两个独立的开源项目，各自可以单独使用。同时使用时分工如下：

| | KnowTrail | TestDock |
|---|---|---|
| 放在哪 | 业务仓库里 | 另一个仓库（测试基座） |
| 管什么 | 开发：判档、规则、收尾检查、Wiki | 测试：接口案例、运行记录、验收源项目的提交 |
| 业务内容 | 项目规范、业务 Wiki | 项目 Pack：认证、契约、案例 |
| 对另一方的称呼 | 测试基座 | 源项目 |

两边不互相导入代码，也不共享状态。唯一的接口是一条**影响分析命令**：输入业务仓库的一段提交，输出这段改动必须跑哪些案例。命令由测试基座里的项目 Pack 提供，因为只有它知道案例和接口的对应关系。

命令向标准输出打印一个 JSON 对象：

| 字段 | 内容 |
|---|---|
| `must_run` | 必填。`[{"id": 案例编号, ...}]`，可带 `mode`、`desc`、`why` |
| `uncovered` | `[{"path", "reason"}]`：影响运行时、但没有案例在管的改动 |
| `broad` | `[{"path", "reason"}]`：影响面缩不到具体接口的改动，建议整组回归 |

这份约定由 TestDock 的 `agent-gate/README.md`（`sources.<名>.affected`）定义，KnowTrail 只是照用，不另定一套。

## 步骤

1. 测试基座一侧：项目 Pack 提供影响分析命令，并在测试基座的 `agent-gate/project.json` 里把业务仓库登记为源项目。这一步按 TestDock 的接入手册做，不在本仓。
2. 业务仓库一侧：在 `workflow/config.json` 加 `test_base`。`dir` 是测试基座目录，相对本仓库或绝对路径；`affected` 是命令的 argv，在测试基座目录执行。

   ```json
   {
     "test_base": {
       "dir": "../TestDock",
       "affected": ["python3", "-m", "packs.<pack>.current.affected",
                    "--source", "{source}", "--range", "{from}..{to}", "--worktree", "--json"]
     }
   }
   ```

   占位符和 agent-gate 的相同：`{source}` 业务仓库根目录，`{from}`、`{to}` 提交区间，`{root}` 测试基座目录。所以这条命令和测试基座 `project.json` 里登记的那条基本一致，区别只在是否分析未提交改动（上例的 `--worktree` 由 Pack 的命令决定支不支持）。
3. 每个人本机的测试基座位置不同时，用环境变量 `KNOWTRAIL_TEST_BASE` 覆盖 `dir`，不改配置文件。
4. 之后完整收尾多出一步 `test-base-affected`，汇总里多一行 `TEST_BASE_AFFECTED`，报告写到 `.local/knowtrail/audit/test-base-affected.json`。

一次改动从开发到验收的顺序：

1. 业务仓库里按 KnowTrail 开发，完整收尾列出必测案例和测试缺口。
2. 缺口（`uncovered`）交给用户决定是否在测试基座补案例；这是测试基座仓库里的另一件任务。
3. 提交并部署到测试环境。
4. 在测试基座里「验收源项目」：它的门禁从上次验收的提交算到已部署的提交，用同一条影响分析命令算必测案例，逐个拿运行记录作证据。

## 示例

`TEST_BASE_AFFECTED` 的取值：

| 值 | 含义 | 交付里怎么写 |
|---|---|---|
| `skip` | 没配置 `test_base`，或本机找不到测试基座目录 | 写明未执行及原因 |
| `ok` | 分析成功，没有无案例在管的改动 | 列出必测案例数，写明这些案例跑没跑 |
| `warn` | 分析失败，或存在 `uncovered` | 写明原因；有缺口时列出并提示用户 |

三种值都不阻断收尾。

## 验证

- 没配置 `test_base` 时，收尾输出 `TEST_BASE_AFFECTED=skip`，其余检查不受影响。
- 配置后改一个接口文件再跑完整收尾，必测案例列表里应出现管这个接口的案例。
- 把 `KNOWTRAIL_TEST_BASE` 指向不存在的目录，应得到 skip 而不是失败。
- 影响分析命令退出非零或输出不是约定的 JSON 时，应得到 warn 和原因，收尾退出码不变。

## 常见问题

### 为什么只提醒，不阻断？

必测案例要在已经部署了本次改动的服务上跑，开发收尾的时候代码通常还没部署。在这一步强制「案例通过」，只会逼出拿旧运行记录充数的做法。真正的强制点在测试基座的门禁里：那里核对运行记录和提交的先后。

### 本仓的单测通过了，还要跑这些案例吗？

要。单测验证的是代码单元，接口案例验证的是部署后的服务行为，两者不能互相代替。交付里分开写。

### 测试基座的门禁会不会改业务仓库？

默认不会。它把业务仓库当只读的源项目，开始时记下 HEAD、分支和未提交改动，之后有变化就拦。只有用户在发起任务的那条消息里明确授权「可改源码」，它才会在授权的路径范围内改文件，而且不暂存、不提交。这时改动仍然落在业务仓库里，提交之前要回到业务仓库按 KnowTrail 的档位收尾。

### 没有 TestDock 能用别的测试平台吗？

能。KnowTrail 只认上面那份 JSON 约定，任何能按提交区间算出必测案例的命令都可以配进 `test_base.affected`。

### 两个项目都开源，版本怎么对齐？

对接面只有影响分析的 JSON 约定和 `agent-gate/` 这个目录。JSON 约定的字段只增不减时两边不需要同步升级。`agent-gate/` 以 TestDock 为上游，KnowTrail 带的是锁定了提交和文件摘要的副本，见 [长任务门禁在开发侧的用法](long-task-gate.md)。
