# 体检（只读）

不改任何文件，不编译，不写数据。要编译或跑测试，先问我。

## 1. 认清结构

先看目标是标准结构还是适配过的：看 AGENTS.md 和接入记录里的路径映射。用实际路径跑检查，不要默认一定是 `workflow/`。脚本要在目标项目根目录下运行。

## 2. 跑只读检查

脚本在就跑，不在就记「缺」：

- **入口和规则一致**：`bash workflow/scripts/audit/lint-agent-docs.sh`。它包含三项：`agent_rules.py sync --check`、CLAUDE.md 有没有导入 AGENTS.md、AGENTS.md 有没有超过 Codex 的读取上限。
- **Wiki**：`workflow/scripts/wiki/` 下的 `lint-wiki-format`、`lint-wiki-index`、`lint-wiki-symptoms`。
- **看板是否过期**：`python3 workflow/dashboard/build-workflow-page.py --check`。
- **装了门禁的**：`python3 agent-gate/agent_gate.py doctor`。
- **版本**：目标记录的来源版本，比来源仓库最新提交落后几个；有没有可以升级的内容。

带 `--write` 这类会写文件的参数，一律不加。拿不准一个命令会不会写文件，先读脚本再决定。

## 3. 再看脚本查不出来的事

- 入口文件里有没有让用户自己手动跑命令的说法。
- 规则表里列出的规则文件是不是都在。
- 接入记录里「待取证」「待验证」的项还剩多少。

## 4. 报告

第一句给总体结论：健康、有问题要修，或无法判断。然后一行一项，写「检查｜命令｜结果｜说明」。有问题的给出修法，但不自己动手修；要修，就告诉我用 `/kt 升级`，或者等我说开工。
