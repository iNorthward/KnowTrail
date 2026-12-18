<div align="center">

<img src="workflow/dashboard/assets/workflow-mark.svg" width="84" height="84" alt="KnowTrail">

# KnowTrail · 知序

**Give Cursor, Claude Code and Codex one set of development rules for your Java project.**

Match checks to each change and keep project decisions and troubleshooting notes in a Markdown wiki.

[![MIT License](https://img.shields.io/badge/license-MIT-167365.svg)](LICENSE)
![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-3776ab.svg)
[![Markdown Wiki](https://img.shields.io/badge/wiki-Markdown-b95532.svg)](wiki/README.md)

[简体中文](README.md) · [Try it](#try-it) · [Adoption](#adoption) · [Contributing](CONTRIBUTING.md#for-english-speaking-contributors)

</div>

<p align="center">
  <img src="workflow/dashboard/assets/overview.png" width="900" alt="The KnowTrail workflow board offers two examples, editing a query and adding an HTTP endpoint.">
</p>

## Two changes to the same order service

| Request | What the agent checks |
| --- | --- |
| Add a filter to an existing order query | Review a similar Mapper, check data ownership, filtering and index coverage, then compile the affected module using the project's build settings. |
| Add an HTTP endpoint for order lookups | Also review authorization, inputs, responses and error handling. Document the API, verify the change and review the evidence before delivery. |

The first task usually calls for a focused change. The second triggers the full workflow. Configuration or data changes can follow a lighter path. The agent chooses the scope from the actual task. Your team sets the business rules, technology and acceptance criteria.

## Try it

### See which rules apply

All you need for this example is Git and Python 3.9+. The paths are illustrative. You can run it without a Java project, JDK or third-party Python packages.

```bash
git clone https://github.com/iNorthward/KnowTrail.git
cd KnowTrail
python3 workflow/scripts/rules/agent_rules.py which --names \
  src/main/java/demo/OrderService.java \
  src/main/resources/OrderMapper.xml
```

Expect three matches. Omit `--names` to read the rules.

| Rule | Trigger |
| --- | --- |
| `agent-workflow.mdc` | Always loaded |
| `java-coding-standards.mdc` | A Java source file |
| `java-index.mdc` | A Mapper XML file |

The command checks file paths. The agent also considers what the change does. For example, a new table relationship calls for a wiki review even before a wiki page has been edited.

### Explore the workflow board

From the KnowTrail root, run the following command and open the local address printed in the terminal.

```bash
python3 workflow/dashboard/serve.py
```

Select **修改已有查询** (edit a query) and **新增 HTTP 接口** (add an endpoint). Compare the checks and follow the links to the workflow stages and their sources. Press Ctrl+C to stop the server.

For offline reading, open `workflow/dashboard/index.html` in your browser after downloading the repository. The GitHub file viewer shows the source. The board explains rules and examples. It does not run checks or certify a particular change. The board and most detailed guides are currently in Chinese.

## Adoption

KnowTrail consists of rules, scripts, documents and templates. Once adopted, the project runs on its own copy. The [adoption guide](workflow/guides/project-adoption.md) (in Chinese) describes the procedure. `workflow/scripts/audit/adoption-manifest.py` decides which files to copy, how each file is handled during an upgrade, and whether the result passes. Your agent does not get to pick files or declare success on its own.

### Recommended: install the kt skill

```bash
git clone https://github.com/iNorthward/KnowTrail.git
sh KnowTrail/skills/install.sh
```

Then open Claude Code, Codex, Cursor or Grok in the target project:

| Goal | Command |
| --- | --- |
| First adoption | `/kt 接入`, optionally followed by notes |
| Upgrade to a newer KnowTrail | `/kt 升级` |
| Check adoption status (read-only) | `/kt 体检` |

In Codex, write `$kt` instead of `/kt`. The skill reviews first, asks all open questions at once and waits for you to reply 「开工」 (go) before changing anything. Its report includes the raw output of the verification script. The skill only runs when you invoke it. See [skills/README.md](skills/README.md) (in Chinese).

### Without the skill

Make the KnowTrail directory and your target repository accessible to the same agent. Replace `<KnowTrail>` with the path of this repository. Start with a read-only review:

> Read <KnowTrail>/workflow/guides/project-adoption.md. Review this project's rules, documentation, build commands and tool hooks. In the KnowTrail directory, run `python3 workflow/scripts/audit/adoption-manifest.py --list core,dashboard` to see which files will be copied. List what can be reused, proposed file changes, conflicts and every decision you need from me. Do not write any files yet.

Then send one of these:

| Approach | What to ask your agent to do |
| --- | --- |
| Standard layout | Follow the adoption guide. Copy files only with `adoption-manifest.py --list <parts> --copy-to <target>`, never by copying whole directories. Only add lines to existing files, and undo only with git. When done, run `adoption-manifest.py --list <parts> --verify <target>` and paste its output unchanged. Do not report success unless it passes. |
| Adapt to the project | Follow the adoption guide, keep the project's directories and build system, and keep every core capability. Copy mapped parts with `--except` and place them at their mapped paths. Otherwise as above; `--verify` decides. |
| Upgrade | Follow the adoption guide. If the adoption record lacks the source version, infer it with `adoption-manifest.py --guess-base <target>`. Run `--list <parts> --upgrade <target> --base <old>` to classify each file, list conflicts for me first, and use `--apply` only for undisputed files. When done, run `--verify <target> --base <old>` and paste its output unchanged. |

`<parts>` is usually `core,dashboard`; add `gate` for the long-task gate. Review workflow setup, missing project knowledge and business verification separately. Document open questions about data relationships or permissions. The workflow leaves the ORM, database and coding conventions to the project.

- **Requirements.** The full checks use Bash, Python 3.9+, Git and ripgrep. Java builds use your project's JDK and build commands. The Windows wrappers depend on Git Bash and have not been verified on Windows.
- **Optional features.** Versioned SQL checks and periodic wiki reminders are off by default. The long-task gate is opt-in for adopting projects. Test the stop hook in each client you use.
- **Guides in Chinese.** [Adoption](workflow/guides/project-adoption.md) · [Project setup](workflow/project-setup.md) · [Rule boundaries](workflow/guides/rule-boundaries.md)

## One source for three tools

Maintain the source rules in `.cursor/rules/`. Put shared additions in `custom/` and machine-specific additions in the ignored `local/` directory. Neither layer can turn off required checks.

| Tool | How rules load |
| --- | --- |
| Cursor | Loads `.mdc` files according to `alwaysApply` and `globs`. |
| Claude Code | Imports `AGENTS.md` from `CLAUDE.md` and loads generated rules from `.claude/rules/` by path. |
| Codex | Reads `AGENTS.md` and queries the source rules with `agent_rules.py which`. |

After editing the source rules, run `python3 workflow/scripts/rules/agent_rules.py sync` to refresh the generated Claude Code files and the AGENTS.md rule table. Rebuild the board separately.

This repository configures session-start reminders for Claude Code and Codex. The Cursor configuration currently defines only a `stop` hook, so the agent follows AGENTS.md to run `remind` at session start. Check actual hook behavior in each client. See the [long-task guide](workflow/guides/long-task-gate.md).

## Checks and project knowledge

- **Checks** cover parameter documentation, wiki metadata and indexes, and compilation of affected modules. Changes to HTTP paths or index DDL are advisory. See the [check reference](workflow/guides/gate-review.md).
- **The wiki** organizes knowledge by module, topic and bug symptom. Use the [wiki index](wiki/index.md) to find prior decisions and troubleshooting notes.
- **Optional TestDock integration.** A project with its own [TestDock](https://github.com/iNorthward/TestDock) workbench can configure an impact-analysis command under `test_base`. The full workflow reports required cases and gaps. Run the actual API checks in TestDock. See the [integration notes](workflow/guides/test-base-link.md).

## Documentation and contributions

[Workflow guide](workflow/guides/README.md) · [Wiki](wiki/README.md) · [Build and checks](workflow/scripts/README.md) · [Board](workflow/dashboard/README.md) · [Changelog](CHANGELOG.md)

Report problems with a minimal, redacted example in [Issues](https://github.com/iNorthward/KnowTrail/issues). Read the [contribution guide](CONTRIBUTING.md#for-english-speaking-contributors) before opening a pull request. This repository does not configure GitHub Actions. Existing CI systems can run `bash workflow/scripts/ci-lint.sh --base="$BASE_SHA"` with an explicit baseline commit.

## License

KnowTrail uses the [MIT License](LICENSE). See [third-party notices](THIRD_PARTY_NOTICES.md) for the vendored TestDock components.
