# 参与 KnowTrail

欢迎提交文档修正、可复现的问题和小范围改进。若你只是想在自己的项目中使用 KnowTrail，请先读 [README 的接入说明](README.md#接入项目)。使用 AI 编程工具修改本仓库时，请同时遵循 [AGENTS.md](AGENTS.md)。

## 提交问题

在 [Issues](https://github.com/iNorthward/KnowTrail/issues) 中写明系统、Python 和 Git 版本，使用的客户端及版本、能复现问题的最小改动、预期与实际结果。遇到规则匹配问题时，提供一两个经过脱敏的相对路径和命中的规则名即可。

请用合成样例代替业务代码，移除日志或截图里的账号、内部地址、客户数据和凭据。看板会嵌入部分源码和配置，分享从业务项目生成的看板前也请先检查内容。

## 选择修改位置

| 要改的内容 | 从这里开始 |
| --- | --- |
| 规则和加载范围 | 编辑 `.cursor/rules/*.mdc` 原稿，增量规则放在 `custom/`。同步生成 Claude Code 规则和 AGENTS.md 的规则表。 |
| Wiki、操作指南 | 保持 YAML 为元数据来源。修改头部后重新生成标题与信息区，参见 [Wiki 文档规范](workflow/guides/wiki-doc-template.md)。 |
| 看板、品牌图形 | 编辑 [页面模板](workflow/dashboard/page.template.html)、[生成器](workflow/dashboard/build-workflow-page.py) 或 [SVG 资源](workflow/dashboard/assets/)。不要手改生成的 `index.html`。 |
| 检查脚本 | 在 [workflow/scripts](workflow/scripts/README.md) 中找到对应模块，在 `workflow/tests/` 添加最小回归样例。 |
| 长任务门禁 | 通用实现来自 TestDock。先在上游完成调整，再按下方步骤同步。本仓自行维护 `agent-gate/project.json`。 |

## 本地开发

使用 Bash、Python 3.9+、Git 和 ripgrep。Python 脚本只需要标准库。工作流测试含临时 Maven 工程，对应测试需要 JDK 和 Maven。KnowTrail 根目录没有业务 POM，请勿直接在根目录跑 Maven。

根据改动选择生成命令，执行顺序如下。

```bash
# 规则原稿有变化
python3 workflow/scripts/rules/agent_rules.py sync

# Wiki 或指南的 YAML 头有变化
python3 workflow/scripts/wiki/wiki_metadata.py --write

# 看板模板、图形或收录的规则与脚本有变化
python3 workflow/dashboard/build-workflow-page.py
```

检查生成结果并核对 Git 差异。若改动影响首页截图，请使用内置演示重新截取，保持截图和实际界面一致。

### 提交前检查

在仓库根目录依次运行，两组测试都会创建临时 Git 仓库，请串行执行。

```bash
python3 -m unittest discover -s workflow/tests -v
python3 -m unittest discover -s agent-gate/tests
bash workflow/scripts/finish-audit.sh
python3 workflow/dashboard/build-workflow-page.py --check
git diff --check
```

`finish-audit.sh` 默认检查未提交改动。看板的 `--check` 要单独执行。脚本生成的审计草稿仍需对照实际改动核对。请明确区分检查通过、失败和未执行，尤其要注明是否在实际客户端验证过钩子。

本仓库不配置 GitHub Actions。已有 CI 可以调用 `bash workflow/scripts/ci-lint.sh --base="$BASE_SHA"`，其中 `BASE_SHA` 是经确认的基线提交，调用前应确保该提交在本地可用。

### 同步 TestDock 副本

只在更新门禁时执行。将 `TESTDOCK_DIR` 设为已核对的 TestDock 检出目录，确认其门禁文件没有未提交改动。

```bash
python3 workflow/scripts/audit/agent-gate-vendor.py --update "$TESTDOCK_DIR"
python3 workflow/scripts/audit/agent-gate-vendor.py
```

核对 [锁文件](workflow/agent-gate.lock.json) 中各文件的摘要和目录最后变更提交。将实际取用的上游提交及对应版权与许可同步到 [第三方声明](THIRD_PARTY_NOTICES.md)。上游仓库的最新提交和门禁目录最后变更提交可能不同。确认本项目的门禁配置未被覆盖，再运行提交前检查。

## 提交 Pull Request

- 向 `main` 提交聚焦单一问题的变更。提交标题和正文使用中文，说明改了什么及原因。
- 描述使用场景、兼容性影响和验证范围。页面有变化时附桌面与窄屏截图。
- 用户可见的变化记入 [更新记录](CHANGELOG.md) 的「未发布」部分。不要提交 `.local/`、本机规则、私有配置或运行记录。

## 版本与回退

发布时选定经过验证的提交，把「未发布」中的对应条目移到实际版本和日期下，再由维护者按发布计划创建标签。接入项目升级前先保留项目自己的规则、Wiki、构建配置和钩子。按上次接入版本比较差异，保留本项目定制。回退时恢复上次核对过的整组文件，再执行对应检查。

## For English-speaking contributors

Please open an [issue](https://github.com/iNorthward/KnowTrail/issues) with a minimal, redacted example and your tool versions. Send focused pull requests to `main`. Include the commands you ran, checks you skipped and screenshots for visual changes. Run the two test suites above sequentially. Generated files should be rebuilt from their sources. See the [English overview](README.en.md) and [third-party notices](THIRD_PARTY_NOTICES.md).
