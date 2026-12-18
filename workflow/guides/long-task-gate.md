---
title: 长任务门禁在开发侧的用法
module: workflow
type: guide
updated: 2026-12-18
sources:
  - https://github.com/iNorthward/KnowTrail/blob/main/agent-gate/README.md
  - https://github.com/iNorthward/KnowTrail/blob/main/agent-gate/project.json
  - https://github.com/iNorthward/KnowTrail/blob/main/workflow/agent-gate.lock.json
  - workflow/scripts/audit/agent-gate-vendor.py
  - AGENTS.md
  - https://github.com/iNorthward/KnowTrail/blob/main/agent-gate/agent_gate.py
---

<!-- wiki:metadata:start -->
# 长任务门禁在开发侧的用法

| 字段 | 内容 |
|---|---|
| module | workflow |
| type | guide |
| updated | 2026-12-18 |
| sources | https://github.com/iNorthward/KnowTrail/blob/main/agent-gate/README.md · https://github.com/iNorthward/KnowTrail/blob/main/agent-gate/project.json · https://github.com/iNorthward/KnowTrail/blob/main/workflow/agent-gate.lock.json · workflow/scripts/audit/agent-gate-vendor.py · AGENTS.md · https://github.com/iNorthward/KnowTrail/blob/main/agent-gate/agent_gate.py |
<!-- wiki:metadata:end -->

## 前提

`agent-gate/` 解决一件事：交代给 Agent 的长任务要跑完，并且拿证据交差。它来自 TestDock，在那边管「验收源项目」；带进 KnowTrail 之后，同一套命令管开发侧的长任务。命令和已知限制以 `agent-gate/README.md` 为准，本文只写开发侧的差别。

门禁是按需启用的：接入项目默认不装，用户要才装。启用时要同时安装停止钩子，并按客户端提示审阅配置。仅复制目录无法自动检查清单。KnowTrail 本仓已带有钩子配置，供接入时参考和回归验证。

三档收尾和门禁是两回事。收尾表决定一次改动要过哪些检查；门禁只管「用户交代的清单做没做完」。门禁不决定档位，轻量和单点任务不用它。

| | 跨会话记录 `wiki/.agent/<slug>.md` | 长任务门禁 `agent-gate/` |
|---|---|---|
| 回答的问题 | 下一个会话从哪接着做 | 这次交代的事做完没有、证据在哪 |
| 谁来读 | 下一个会话的 Agent | 停止钩子、用户 |
| 没做完时 | 靠 Agent 自觉续写 | 停止钩子把剩余事项发回同一会话 |

## 步骤

1. 用户说「按门禁跑完……」或交代一件分很多项、要跑很久的任务时，`python3 agent-gate/agent_gate.py start --goal "……"`。开发仓库没有登记源项目，不带 `--since-last` 和 `--range`。
2. 把用户交代的范围拆成清单项，逐个 `add`。范围不清楚先问业务事实，不自己缩小。
3. 每做完一项立即 `done`，证据用 `file:<路径>`。文件必须在任务开始之后生成、登记后不再改，并且位于 `agent-gate/project.json` 的 `evidence.file_roots` 之下：
   - 完整收尾的审计草稿在 `.local/knowtrail/audit/`，填完再登记；
   - 其它证据（构建或测试输出、核对记录）存到 `.local/knowtrail/evidence/`。
4. 某一项要等很久时先 `running` 标记，留在工具调用里等，不要结束会话。
5. 确实要用户处理的才 `block`，四种理由见 `AGENTS.md`。
6. 全部处理完 `finish`，把总结原样交给用户。清单是完整档改动时，`finish` 之前仍要按内核收尾表跑完整收尾并输出《变更审计》。

状态在 `.local/knowtrail/agent-gate/`，验收记录在 `.local/knowtrail/agent-gate-ledger.jsonl`，都不进 Git。开发仓库的门禁记录是个人的工作痕迹，不需要团队共享；测试基座里的验收记录才进 Git。

## 示例

用户：「按门禁把订单模块的三个接口改完，每个都要有编译和单测结果。」

Agent 开一个门禁任务，登记三项。每个接口改完后把编译和测试输出存到 `.local/knowtrail/evidence/order-<接口>.txt`，用 `done --result pass --evidence file:...` 登记。第二个接口的测试失败时登记 `--result fail --note`，修好后对同一项再 `done` 一次。三项都处理完，跑完整收尾，填好审计草稿，再 `finish`。

## 验证

- `python3 agent-gate/agent_gate.py doctor`：钩子和状态目录两项应为 passed。开发仓库没有源项目，`sources` 一项会显示 incomplete，整体状态因此不是 ready，这是预期结果，不要为了让它变绿去登记一个不存在的源项目。
- 在每个实际使用的客户端分别做一次 `selftest`。让 Agent 只执行 `selftest` 就结束，随后核对 `status` 里的「钩子拦截」是否至少为 1 次。未经自检的客户端应标为未验证。Codex 对每个新项目的钩子都要先在应用或交互式命令行里批准一次（提示 Hooks need review）；没批过时，无人值守的 `codex exec` 会直接跳过钩子、不报错，自检显示「钩子拦截 0 次」。
- `install` 给 Claude Code 和 Codex 写入 `SessionStart` 与 `Stop`。Cursor 配置只有 `stop`，所以会话开始时由 Agent 依照 `AGENTS.md` 主动执行 `remind`。这里描述的是仓库配置，各工具的实际行为以自检为准。
- `python3 workflow/scripts/audit/agent-gate-vendor.py`：副本与锁文件一致。`lint-agent-docs.sh` 也会跑这一项。
- `python3 -m unittest discover -s agent-gate/tests`。

## 常见问题

### 能在本仓改 agent_gate.py 吗？

不能。它是 TestDock 的副本，改了之后 `agent-gate-vendor.py` 会失败。要改就改 TestDock，在那边跑完回归并提交，再执行 `python3 workflow/scripts/audit/agent-gate-vendor.py --update <TestDock 目录>`。`agent-gate/project.json` 是本项目自己的配置，不在锁定范围内。

### 开发侧能用 `run:` 证据吗？

默认不能，`run_history_globs` 是空的。测试基座就在本机时，可以把它的运行历史库加进 `run_history_globs`（例如 `../TestDock/data/*/run_history.db`），之后清单项就能用测试基座的运行编号作证据。这一步要用户同意后改 `project.json`。

### 证据文件能证明什么？

只能证明文件是本次任务开始后生成、登记后没再改，证明不了内容是真的。门禁和 Agent 在同一个系统用户下运行，防不住存心伪造，只保证改动留痕。交付时仍要按审计清单逐项说明依据。

### 门禁和测试基座的验收是什么关系？

开发仓库里的门禁管开发任务。测试基座里的门禁把开发仓库登记为源项目，管「这些提交验收了没有」。两边各有各的状态和记录，对接方式见 [与测试基座对接](test-base-link.md)。
