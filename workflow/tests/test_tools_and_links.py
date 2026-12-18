"""三个工具的规则入口、agent-gate 副本锁定、测试基座提醒和审计草稿。只在临时副本里操作。"""

import json, os, re, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RULES = "workflow/scripts/rules/agent_rules.py"
VENDOR = "workflow/scripts/audit/agent-gate-vendor.py"
AFFECTED = "workflow/scripts/audit/test-base-affected.py"
ENTRY = "workflow/scripts/audit/lint-agent-entry.py"
MANIFEST = "workflow/scripts/audit/adoption-manifest.py"


class ToolsAndLinksTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "project"
        for name in ["wiki", "workflow", ".cursor/rules", ".claude/rules", "agent-gate"]:
            shutil.copytree(ROOT / name, self.root / name, ignore=shutil.ignore_patterns("__pycache__", "local"))
        for name in ["AGENTS.md", "CLAUDE.md", "README.md", ".gitignore"]:
            shutil.copy2(ROOT / name, self.root / name)
        for name in [".claude/settings.json", ".codex/hooks.json", ".cursor/hooks.json"]:
            (self.root / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / name, self.root / name)

    def run_(self, *args, env=None):
        return subprocess.run(args, cwd=self.root, text=True, capture_output=True, env={**os.environ, **(env or {})})

    def git(self, *args):
        p = self.run_("git", *args)
        self.assertEqual(p.returncode, 0, p.stderr)
        return p.stdout

    def commit_all(self):
        self.git("init", "-b", "main")
        self.git("config", "user.name", "Test")
        self.git("config", "user.email", "test@example.invalid")
        self.git("add", ".")
        self.git("commit", "-m", "测试基线")

    def set_config(self, **values):
        path = self.root / "workflow/config.json"
        path.write_text(json.dumps({**json.loads(path.read_text()), **values}, ensure_ascii=False))

    def touch_wiki(self):
        page = self.root / "wiki/README.md"
        page.write_text(page.read_text().rstrip("\n") + "\n\n补充一句说明。\n")
        self.assertEqual(self.run_("python3", "workflow/scripts/wiki/wiki_metadata.py", "--write").returncode, 0)

    # ---- 规则入口

    def test_generated_rule_entries_match_sources(self):
        out = self.run_("python3", RULES, "sync", "--check")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertEqual((self.root / "CLAUDE.md").read_text().split()[-1], "@AGENTS.md")

    def test_stale_or_handwritten_claude_rule_fails_docs_lint(self):
        rule = self.root / ".cursor/rules/java-index.mdc"
        rule.write_text(rule.read_text() + "\n新增一条约定。\n")
        out = self.run_("bash", "workflow/scripts/audit/lint-agent-docs.sh")
        self.assertEqual(out.returncode, 1, out.stdout + out.stderr)
        self.assertIn("不一致", out.stdout)
        self.assertEqual(self.run_("python3", RULES, "sync").returncode, 0)
        self.assertIn("新增一条约定", (self.root / ".claude/rules/java-index.md").read_text())
        (self.root / ".claude/rules/mine.md").write_text("手写规则\n")
        out = self.run_("python3", RULES, "sync", "--check")
        self.assertEqual(out.returncode, 1)
        self.assertIn("不是生成文件", out.stdout)
        self.assertTrue((self.root / ".claude/rules/mine.md").is_file())

    def test_custom_rule_is_synced_and_local_stays_out_of_entry(self):
        for layer in ("custom", "local"):
            folder = self.root / ".cursor/rules" / layer
            folder.mkdir(exist_ok=True)
            (folder / "extra.mdc").write_text(
                "---\ndescription: %s 约定\nglobs:\n  - app/**/*.java\nalwaysApply: false\n---\n\n%s 正文\n" % (layer, layer)
            )
        self.assertEqual(self.run_("python3", RULES, "sync").returncode, 0)
        entry = (self.root / "AGENTS.md").read_text()
        self.assertIn("custom/extra.mdc", entry)
        self.assertNotIn("local/extra.mdc", entry)
        claude = (self.root / ".claude/rules/custom/extra.md").read_text()
        self.assertIn('paths:\n  - "app/**/*.java"', claude)
        self.assertTrue((self.root / ".claude/rules/local/extra.md").is_file())
        (self.root / ".cursor/rules/custom/extra.mdc").unlink()
        self.assertEqual(self.run_("python3", RULES, "sync").returncode, 0)
        self.assertFalse((self.root / ".claude/rules/custom/extra.md").exists())

    def test_which_prints_kernel_and_path_rules_for_codex(self):
        out = self.run_("python3", RULES, "which", "app/src/main/java/Demo.java")
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("[始终] .cursor/rules/agent-workflow.mdc", out.stdout)
        self.assertIn("[路径] .cursor/rules/java-coding-standards.mdc", out.stdout)
        self.assertIn("# Agent 工作流（内核）", out.stdout)
        self.assertNotIn("[路径] .cursor/rules/java-wiki.mdc", out.stdout)
        names = self.run_("python3", RULES, "which", "--names", "wiki/index.md")
        self.assertIn("[路径] .cursor/rules/java-wiki.mdc", names.stdout)
        self.assertNotIn("# Wiki 维护", names.stdout)

    def test_claude_hook_resyncs_and_never_blocks(self):
        rule = self.root / ".cursor/rules/java-index.mdc"
        rule.write_text(rule.read_text() + "\n钩子同步。\n")
        hook = ["python3", "workflow/scripts/rules/claude-hook.py"]
        out = subprocess.run(hook + ["post-edit"], cwd=self.root, text=True, capture_output=True,
                             input=json.dumps({"tool_input": {"file_path": str(rule)}}))
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("钩子同步", (self.root / ".claude/rules/java-index.md").read_text())
        bad = subprocess.run(hook + ["post-edit"], cwd=self.root, text=True, capture_output=True, input="不是 JSON")
        self.assertEqual((bad.returncode, bad.stdout), (0, ""))
        self.commit_all()
        (self.root / "notes.txt").write_text("开工前就有\n")
        out = subprocess.run(hook + ["session-start"], cwd=self.root, text=True, capture_output=True,
                             input=json.dumps({"source": "startup"}))
        self.assertIn("notes.txt", out.stdout)

    # ---- agent-gate 副本

    def test_vendored_gate_matches_lock_and_edits_are_caught(self):
        self.assertEqual(self.run_("python3", VENDOR).returncode, 0)
        config = self.root / "agent-gate/project.json"
        config.write_text(config.read_text() + "\n")
        self.assertEqual(self.run_("python3", VENDOR).returncode, 0, "project.json 是本项目配置，不在锁定范围")
        script = self.root / "agent-gate/agent_gate.py"
        script.write_text(script.read_text() + "\n# 本地改动\n")
        out = self.run_("python3", VENDOR)
        self.assertEqual(out.returncode, 1)
        self.assertIn("被改动 agent_gate.py", out.stdout)
        self.assertEqual(self.run_("bash", "workflow/scripts/audit/lint-agent-docs.sh").returncode, 1)

    # ---- 钩子和入口说到的东西要真有

    def test_hook_calling_missing_script_fails_docs_lint(self):
        self.assertEqual(self.run_("python3", ENTRY).returncode, 0)
        settings = self.root / ".claude/settings.json"
        data = json.loads(settings.read_text())
        data["hooks"]["SessionStart"][1]["hooks"][0]["command"] = 'python3 "$CLAUDE_PROJECT_DIR/workflow/scripts/rules/不存在.py" session-start'
        settings.write_text(json.dumps(data, ensure_ascii=False))
        out = self.run_("python3", ENTRY)
        self.assertEqual(out.returncode, 1)
        self.assertIn("workflow/scripts/rules/不存在.py", out.stdout)
        self.assertEqual(self.run_("bash", "workflow/scripts/audit/lint-agent-docs.sh").returncode, 1)

    def test_entry_path_must_exist_except_on_demand_places(self):
        agents = self.root / "AGENTS.md"
        agents.write_text(agents.read_text() + "\n跨会话记录写在 `wiki/.agent/`，本机规则放 `.cursor/rules/local/`。\n")
        self.assertEqual(self.run_("python3", ENTRY).returncode, 0, "按需才建的位置可以还不存在")
        agents.write_text(agents.read_text() + "\n细节见 `workflow/guides/没有这篇.md`。\n")
        out = self.run_("python3", ENTRY)
        self.assertEqual(out.returncode, 1)
        self.assertIn("workflow/guides/没有这篇.md", out.stdout)

    def test_project_without_gate_must_not_keep_gate_traces(self):
        shutil.rmtree(self.root / "agent-gate")
        out = self.run_("python3", ENTRY)
        self.assertEqual(out.returncode, 1)
        self.assertIn("锁文件", out.stdout)
        self.assertIn("没装", out.stdout)
        self.assertIn("agent-gate/agent_gate.py", out.stdout, "停止钩子还指向门禁")
        (self.root / "workflow/agent-gate.lock.json").unlink()
        for name in [".claude/settings.json", ".codex/hooks.json", ".cursor/hooks.json"]:
            (self.root / name).unlink()
        (self.root / "AGENTS.md").write_text("# Agent 入口\n\n规则在 `.cursor/rules/`。停止钩子交给长任务门禁。\n")
        out = self.run_("python3", ENTRY)
        self.assertEqual(out.returncode, 1, "没装门禁还在说长任务门禁")
        (self.root / "AGENTS.md").write_text("# Agent 入口\n\n规则在 `.cursor/rules/`。\n")
        out = self.run_("python3", ENTRY)
        self.assertEqual(out.returncode, 0, out.stdout)

    # ---- 接入文件清单（本仓专用）

    def test_every_repo_file_is_classified_in_adoption_manifest(self):
        out = subprocess.run(["python3", MANIFEST, "--check"], cwd=ROOT, text=True, capture_output=True)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

    def test_adoption_list_has_no_gate_tests_or_source_only_files(self):
        out = subprocess.run(["python3", MANIFEST, "--list", "core,dashboard"], cwd=ROOT, text=True, capture_output=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        listed = [line for line in out.stdout.splitlines() if line and not line.startswith(("#", " ", "{", "}"))]
        for bad in ["agent-gate/", "workflow/agent-gate.lock.json", "workflow/tests/", "README.en.md", "CHANGELOG.md", "adoption-manifest"]:
            self.assertFalse([l for l in listed if l.startswith(bad) or bad in l.split(" ")[0]], bad)
        self.assertIn("workflow/scripts/rules/claude-hook.py", out.stdout)
        self.assertNotIn("agent_gate.py", out.stdout.split("## .claude/settings.json")[1])
        gate = subprocess.run(["python3", MANIFEST, "--list", "core,gate"], cwd=ROOT, text=True, capture_output=True)
        self.assertIn("agent-gate/agent_gate.py", gate.stdout)
        self.assertIn("workflow/agent-gate.lock.json", gate.stdout)

    def test_new_file_must_be_classified_in_adoption_manifest(self):
        copy = Path(self.temp.name) / "source"
        files = subprocess.run(["git", "ls-files"], cwd=ROOT, text=True, capture_output=True, check=True).stdout.split()
        for name in files + ["workflow/adoption-manifest.json", "workflow/scripts/audit/adoption-manifest.py"]:
            if (ROOT / name).exists():
                (copy / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(ROOT / name, copy / name)
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=copy, check=True)
        self.assertEqual(subprocess.run(["python3", MANIFEST, "--check"], cwd=copy, capture_output=True).returncode, 0)
        (copy / "workflow/scripts/新脚本.sh").write_text("echo hi\n")
        self.assertEqual(subprocess.run(["python3", MANIFEST, "--check"], cwd=copy, capture_output=True).returncode, 0,
                         "workflow/scripts/ 整目录归为核心，新脚本跟着带进项目")
        (copy / "新说明.md").write_text("# 新说明\n")
        out = subprocess.run(["python3", MANIFEST, "--check"], cwd=copy, text=True, capture_output=True)
        self.assertEqual(out.returncode, 1)
        self.assertIn("新说明.md", out.stdout)
        (copy / "新说明.md").unlink()
        self.assertEqual(subprocess.run(["python3", MANIFEST, "--check"], cwd=copy, capture_output=True).returncode, 0)
        task = copy / "workflow/task-start.md"
        task.write_text(task.read_text() + "\n命令见 AGENTS.md「本仓库验证」。\n")
        board = copy / "workflow/dashboard/README.md"
        board.write_text(board.read_text() + "\n见[贡献指南](../../CONTRIBUTING.md)。\n")
        out = subprocess.run(["python3", MANIFEST, "--check"], cwd=copy, text=True, capture_output=True)
        self.assertEqual(out.returncode, 1)
        self.assertIn("workflow/task-start.md 提到「本仓库验证」", out.stdout)
        self.assertIn("链接到只属于本仓的 CONTRIBUTING.md", out.stdout)

    def test_copy_to_copies_only_listed_files_and_stops_on_conflict(self):
        target = Path(self.temp.name) / "target"
        target.mkdir()
        (target / ".gitignore").write_text("target/\n")
        out = subprocess.run(["python3", MANIFEST, "--list", "core,dashboard", "--copy-to", str(target)],
                             cwd=ROOT, text=True, capture_output=True)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        copied = sorted(p.relative_to(target).as_posix() for p in target.rglob("*") if p.is_file())
        self.assertIn("workflow/scripts/audit/lint-agent-entry.py", copied)
        self.assertIn("workflow/LICENSE", copied)
        self.assertEqual((target / ".gitignore").read_text(), "target/\n", "要合并的文件不由它拷")
        for name in copied:
            self.assertFalse(name.endswith(".DS_Store") or "__pycache__" in name, name)
            self.assertFalse(name.startswith(("agent-gate/", "workflow/tests/", "AGENTS.md")), name)
            self.assertNotIn("adoption-manifest", name)
        again = subprocess.run(["python3", MANIFEST, "--list", "core,dashboard", "--copy-to", str(target)],
                               cwd=ROOT, text=True, capture_output=True)
        self.assertEqual(again.returncode, 0, "内容相同的文件跳过")
        (target / "workflow/config.json").write_text("{}\n")
        (target / "workflow/task-start.md").unlink()
        clash = subprocess.run(["python3", MANIFEST, "--list", "core", "--copy-to", str(target)],
                               cwd=ROOT, text=True, capture_output=True)
        self.assertEqual(clash.returncode, 1)
        self.assertIn("workflow/config.json", clash.stdout)
        self.assertFalse((target / "workflow/task-start.md").exists(), "有冲突时一个都不拷")
        mapped = Path(self.temp.name) / "mapped"
        mapped.mkdir()
        out = subprocess.run(["python3", MANIFEST, "--list", "core", "--except", "wiki/", "--copy-to", str(mapped)],
                             cwd=ROOT, text=True, capture_output=True)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertFalse((mapped / "wiki").exists(), "适配时映射走的目录不按原位置拷")
        self.assertTrue((mapped / "workflow/task-start.md").exists())
        inside = subprocess.run(["python3", MANIFEST, "--list", "core", "--copy-to", str(ROOT / "workflow")],
                                cwd=ROOT, text=True, capture_output=True)
        self.assertEqual(inside.returncode, 2)

    def test_guess_base_finds_the_commit_the_target_was_copied_from(self):
        target = Path(self.temp.name) / "adopted"
        target.mkdir()
        head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True,
                              capture_output=True, check=True).stdout.strip()
        files = subprocess.run(["git", "ls-tree", "-r", "--name-only", "HEAD"], cwd=ROOT, text=True,
                               capture_output=True, check=True).stdout.split("\n")
        for name in files:
            if name.startswith((".cursor/rules/", "workflow/", "wiki/templates/")):
                blob = subprocess.run(["git", "show", "HEAD:" + name], cwd=ROOT, capture_output=True, check=True).stdout
                (target / name).parent.mkdir(parents=True, exist_ok=True)
                (target / name).write_bytes(blob)
        out = subprocess.run(["python3", MANIFEST, "--guess-base", str(target)], cwd=ROOT, text=True, capture_output=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        first = out.stdout.splitlines()[1]
        self.assertIn(head, first, out.stdout)
        empty = Path(self.temp.name) / "empty"
        empty.mkdir()
        out = subprocess.run(["python3", MANIFEST, "--guess-base", str(empty)], cwd=ROOT, text=True, capture_output=True)
        self.assertIn("定不下来", out.stdout)

    def _export(self, commit, target, prefixes=(".cursor/rules/", "workflow/", "wiki/")):
        names = subprocess.run(["git", "ls-tree", "-r", "--name-only", commit], cwd=ROOT, text=True,
                               capture_output=True, check=True).stdout.splitlines()
        for name in names:
            if name.startswith(prefixes) and not name.startswith("workflow/tests/"):
                blob = subprocess.run(["git", "show", "%s:%s" % (commit, name)], cwd=ROOT, capture_output=True,
                                      check=True).stdout
                (target / name).parent.mkdir(parents=True, exist_ok=True)
                (target / name).write_bytes(blob)

    def _plan(self, target, base, *extra):
        out = subprocess.run(["python3", MANIFEST, "--list", "core,dashboard", "--upgrade", str(target), "--base", base]
                             + list(extra), cwd=ROOT, text=True, capture_output=True)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        groups, current = {}, None
        for line in out.stdout.splitlines():
            if line.startswith("## "):
                current = line[3:].split("（")[0]
                groups[current] = []
            elif line and current and not line.startswith(("#", "生成 ")):
                groups[current].append(line.split("（")[0])
        return groups, out.stdout

    def test_upgrade_plan_applies_only_safe_groups(self):
        root_commit = subprocess.run(["git", "rev-list", "--max-parents=0", "HEAD"], cwd=ROOT, text=True,
                                     capture_output=True, check=True).stdout.split()[0]
        target = Path(self.temp.name) / "old-adoption"
        self._export(root_commit, target)
        config = target / "workflow/config.json"
        config.write_text(config.read_text().replace('"project_name": "', '"project_name": "业务项目 '))
        groups, text = self._plan(target, root_commit)
        self.assertIn("workflow/config.json", groups["上游没改"] + groups["项目内容不动"], "项目配置不合并")
        self.assertTrue(groups["能直接更新"] and groups["新增"], text)
        untouched = {name: (target / name).read_bytes() for name in groups["有冲突"] + groups["项目内容不动"]
                     + groups["上游没改"] if (target / name).is_file()}
        self._plan(target, root_commit, "--apply")
        for name, before in untouched.items():
            self.assertEqual((target / name).read_bytes(), before, "%s 不该被动" % name)
        for name in groups["能直接更新"] + groups["新增"]:
            self.assertEqual((target / name).read_bytes(), (ROOT / name).read_bytes(), name)
        again, _ = self._plan(target, root_commit)
        self.assertEqual(again["能直接更新"] + again["新增"] + again["可自动合并"], [], "落地后不该还剩")
        self.assertIn("业务项目", config.read_text())
        self.assertIn('"SessionStart"', text, "目标没有 settings.json 时要打印要合并的钩子原文")
        self.assertIn("claude-hook.py", text)

    def test_upgrade_plan_on_current_copy_has_nothing_to_do(self):
        target = Path(self.temp.name) / "fresh"
        target.mkdir()
        copied = subprocess.run(["python3", MANIFEST, "--list", "core,dashboard", "--copy-to", str(target)],
                                cwd=ROOT, text=True, capture_output=True)
        self.assertEqual(copied.returncode, 0, copied.stdout + copied.stderr)
        groups, text = self._plan(target, "HEAD")
        for name in ("能直接更新", "可自动合并", "有冲突", "新增", "项目内容不动"):
            self.assertEqual(groups[name], [], text)

    def _adopt(self, target):
        """照清单做一份最小完整接入（不装门禁），给 --verify 当合格样本。"""
        target.mkdir()
        (target / "README.md").write_text("# 业务项目\n\n原有说明。\n")
        (target / ".gitignore").write_text("target/\n")
        run = lambda *cmd: subprocess.run(list(cmd), cwd=target, text=True, capture_output=True, check=True)
        run("git", "init", "-q", "-b", "main")
        run("git", "add", "-A")
        run("git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "基线")
        out = subprocess.run(["python3", MANIFEST, "--list", "core,dashboard", "--copy-to", str(target)],
                             cwd=ROOT, text=True, capture_output=True)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        data = json.loads((ROOT / "workflow/adoption-manifest.json").read_text())["parts"]["core"]
        shutil.copy2(ROOT / "LICENSE", target / "workflow/LICENSE")
        agents = (ROOT / "AGENTS.md").read_text()
        for title in ["## 本仓库验证", "## 长任务门禁（agent-gate）", "## 测试基座（TestDock）"]:
            start = agents.index(title)
            agents = agents[:start] + agents[agents.index("\n## ", start + 1) + 1:]
        agents = "\n".join(l for l in agents.splitlines() if "workflow/tests/" not in l and "长任务门禁" not in l
                           and "agent-gate" not in l) + "\n"
        (target / "AGENTS.md").write_text(agents)
        (target / "CLAUDE.md").write_text("@AGENTS.md\n")
        (target / ".claude").mkdir()
        (target / ".claude/settings.json").write_text(json.dumps({"hooks": data["claude_hooks"]}, ensure_ascii=False))
        with (target / ".gitignore").open("a") as fh:
            fh.write("".join(line + "\n" for line in data["gitignore"]))
        head = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, text=True, capture_output=True).stdout
        (target / ".local/knowtrail").mkdir(parents=True)
        (target / ".local/knowtrail/adoption.md").write_text(
            "来源：%s\n回退：git clean -fd -- workflow wiki .cursor .claude AGENTS.md CLAUDE.md；git checkout -- .gitignore\n" % head)
        run("python3", "workflow/scripts/rules/agent_rules.py", "sync")
        run("python3", "workflow/dashboard/build-workflow-page.py")

    def _verify(self, target):
        return subprocess.run(["python3", MANIFEST, "--list", "core,dashboard", "--verify", str(target)],
                              cwd=ROOT, text=True, capture_output=True)

    def test_verify_passes_clean_adoption_and_catches_each_problem(self):
        target = Path(self.temp.name) / "adopted-app"
        self._adopt(target)
        out = self._verify(target)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)

        readme = target / "README.md"
        readme.write_text("# 业务项目\n")
        out = self._verify(target)
        self.assertEqual(out.returncode, 1)
        self.assertIn("原有文件 README.md", out.stdout)
        readme.write_text("# 业务项目\n\n原有说明。\n")

        stray = target / "wiki/.templates/bugfix.md"
        stray.parent.mkdir(parents=True)
        stray.write_text("x\n")
        self.assertIn("清单外多出 wiki/.templates/bugfix.md", self._verify(target).stdout)
        shutil.rmtree(stray.parent)

        record = target / ".local/knowtrail/adoption.md"
        saved = record.read_text()
        record.write_text(saved + "rm -rf .cursor/rules\n")
        self.assertIn("回退命令用了 rm", self._verify(target).stdout)
        record.write_text("没写版本\n")
        self.assertIn("没有来源仓库的提交号", self._verify(target).stdout)
        record.write_text(saved)

        (target / ".claude/settings.json").write_text("{}")
        self.assertIn("规则同步钩子", self._verify(target).stdout)

    def test_verify_after_upgrade_allows_workflow_changes_but_not_lost_project_lines(self):
        target = Path(self.temp.name) / "upgraded-app"
        self._adopt(target)
        agents = target / "AGENTS.md"
        agents.write_text(agents.read_text() + "\n## 业务约定\n\n金额一律用 BigDecimal。\n")
        run = lambda *cmd: subprocess.run(list(cmd), cwd=target, text=True, capture_output=True, check=True)
        run("git", "add", "-A")
        run("git", "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-q", "-m", "已接入")
        task = target / "workflow/task-start.md"
        task.write_text(task.read_text().replace("|", "｜", 1))
        source_line = next(l for l in agents.read_text().splitlines() if l.startswith("正文在"))
        agents.write_text(agents.read_text().replace(source_line + "\n", ""))
        cmd = ["python3", MANIFEST, "--list", "core,dashboard", "--verify", str(target), "--base", "HEAD"]
        out = subprocess.run(cmd, cwd=ROOT, text=True, capture_output=True)
        self.assertNotIn("workflow/task-start.md", out.stdout, "升级时工作流文件本来就要改")
        self.assertNotIn("正文在", out.stdout, "删的是旧版工作流里的行")
        agents.write_text(agents.read_text().replace("金额一律用 BigDecimal。\n", ""))
        out = subprocess.run(cmd, cwd=ROOT, text=True, capture_output=True)
        self.assertEqual(out.returncode, 1)
        self.assertIn("「金额一律用 BigDecimal。」", out.stdout)
        record = target / ".local/knowtrail/adoption.md"
        record.write_text(record.read_text() + "删掉「金额一律用 BigDecimal。」：用户同意，移到团队规范\n")
        out = subprocess.run(cmd, cwd=ROOT, text=True, capture_output=True)
        self.assertNotIn("BigDecimal", out.stdout, "接入记录里说明过的就放行")

    def test_entry_must_keep_referenced_sections_and_semantic_hook_table(self):
        agents = self.root / "AGENTS.md"
        text = agents.read_text(encoding="utf-8")
        start = text.index("## 规则分层")
        end = text.index("\n## ", start + 1)
        agents.write_text(text[:start] + text[end + 1:], encoding="utf-8")
        out = self.run_("python3", ENTRY)
        self.assertEqual(out.returncode, 1, out.stdout)
        self.assertIn("提到「规则分层」，但入口和规则里没有这个标题", out.stdout)
        self.assertIn("没有带「语义钩子」列的规则表", out.stdout)

    def test_verify_flags_unreplaced_dashboard_placeholder(self):
        target = Path(self.temp.name) / "placeholder-app"
        self._adopt(target)
        page = target / "workflow/dashboard/index.html"
        page.write_text(page.read_text().replace("</body>", "<img src=\"__BRAND_HEADER_ICON__\"></body>", 1))
        out = subprocess.run(["python3", MANIFEST, "--list", "core,dashboard", "--verify", str(target)],
                             cwd=ROOT, text=True, capture_output=True)
        self.assertEqual(out.returncode, 1)
        self.assertIn("__BRAND_HEADER_ICON__", out.stdout)

    def test_kt_skill_only_runs_on_command_and_cards_use_real_tool_flags(self):
        skill = ROOT / "skills/kt"
        text = (skill / "SKILL.md").read_text(encoding="utf-8")
        self.assertIn("disable-model-invocation: true", text)
        self.assertIn("allow_implicit_invocation: false", (skill / "agents/openai.yaml").read_text())
        for card in re.findall(r"`(stages/[\w-]+\.md)`", text):
            self.assertTrue((skill / card).is_file(), card)
        usage = subprocess.run(["python3", MANIFEST, "--help"], cwd=ROOT, text=True, capture_output=True).stdout
        cards = "".join(p.read_text(encoding="utf-8") for p in skill.rglob("*.md"))
        cards += (ROOT / "README.md").read_text(encoding="utf-8") + (ROOT / "README.en.md").read_text(encoding="utf-8")
        for flag in set(re.findall(r"(?<![\w-])--(?:copy-to|except|guess-base|upgrade|apply|verify|base|list|check)\b", cards)):
            self.assertIn(flag, usage, "卡片或 README 写的 %s 脚本里没有" % flag)

    def test_skill_install_links_every_tool_and_records_source(self):
        home = Path(self.temp.name) / "home"
        home.mkdir()
        env = dict(os.environ, HOME=str(home))
        for _ in range(2):
            out = subprocess.run(["sh", "skills/install.sh"], cwd=ROOT, env=env, text=True, capture_output=True)
            self.assertEqual(out.returncode, 0, out.stderr)
        for tool in (".claude", ".agents", ".cursor"):
            link = home / tool / "skills/kt"
            self.assertTrue(link.is_symlink(), link)
            self.assertTrue((link / "SKILL.md").is_file())
        self.assertEqual((home / ".kt/来源.md").read_text().strip(), str(ROOT.resolve()))
        (home / ".claude/skills/kt").unlink()
        (home / ".claude/skills/kt").mkdir()
        out = subprocess.run(["sh", "skills/install.sh"], cwd=ROOT, env=env, text=True, capture_output=True)
        self.assertIn("跳过", out.stdout, "已有同名真实目录时不覆盖")

    def test_project_without_gate_skips_vendor_check(self):
        shutil.rmtree(self.root / "agent-gate")
        out = self.run_("python3", VENDOR)
        self.assertEqual(out.returncode, 0)
        self.assertIn("SKIP", out.stdout)

    def test_gate_state_and_ledger_stay_out_of_git(self):
        config = json.loads((ROOT / "agent-gate/project.json").read_text())
        self.commit_all()
        for path in (config["state_dir"] + "/current.json", config["ledger"], config["evidence"]["file_roots"][0] + "/x"):
            self.assertEqual(self.run_("git", "check-ignore", "-q", path).returncode, 0, path)
        self.assertFalse(config["ledger"].startswith(config["state_dir"] + "/"), "验收记录不能放在状态目录里")

    # ---- 测试基座

    def fake_base(self, body):
        base = Path(self.temp.name) / "base"
        base.mkdir()
        (base / "affected.py").write_text(body)
        self.set_config(test_base={"dir": "../base", "affected": [
            "python3", "affected.py", "--source", "{source}", "--range", "{from}..{to}", "--root", "{root}"]})
        return base

    def test_unconfigured_or_missing_test_base_is_skipped(self):
        self.commit_all()
        out = self.run_("python3", AFFECTED)
        self.assertEqual(out.returncode, 0)
        self.assertIn("TEST_BASE_AFFECTED=skip", out.stdout)
        self.set_config(test_base={"dir": "../nowhere", "affected": ["python3", "x.py"]})
        out = self.run_("python3", AFFECTED)
        self.assertEqual(out.returncode, 0)
        self.assertIn("TEST_BASE_AFFECTED=skip", out.stdout)

    def test_test_base_reports_cases_and_gaps_without_blocking(self):
        self.commit_all()
        base = self.fake_base(
            "import json, sys\n"
            "json.dump({'argv': sys.argv[1:], 'must_run': [{'id': 'PAY-R01', 'mode': 'safe', 'desc': '下单', 'why': ['改了 A']}],\n"
            "           'uncovered': [{'path': 'B.java', 'reason': '没有案例'}], 'broad': []}, sys.stdout)\n"
        )
        self.touch_wiki()
        out = self.run_("python3", AFFECTED)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("PAY-R01", out.stdout)
        self.assertIn("B.java：没有案例", out.stdout)
        self.assertIn("TEST_BASE_AFFECTED=warn", out.stdout)
        report = json.loads((self.root / ".local/knowtrail/audit/test-base-affected.json").read_text())
        self.assertEqual(report["argv"], ["--source", str(self.root.resolve()), "--range", "HEAD..HEAD", "--root", str(base.resolve())])
        finish = self.run_("bash", "workflow/scripts/finish-audit.sh")
        self.assertEqual(finish.returncode, 0, finish.stdout + finish.stderr)
        self.assertIn("TEST_BASE_AFFECTED=warn", finish.stdout)

    def test_broken_test_base_only_warns(self):
        self.commit_all()
        self.fake_base("import sys\nprint('坏了', file=sys.stderr)\nsys.exit(3)\n")
        out = self.run_("python3", AFFECTED)
        self.assertEqual(out.returncode, 0)
        self.assertIn("退出码 3", out.stdout)
        self.assertIn("TEST_BASE_AFFECTED=warn", out.stdout)
        (Path(self.temp.name) / "base/affected.py").write_text("print('{\"must_run\": [{}]}')\n")
        out = self.run_("python3", AFFECTED)
        self.assertIn("无法解析", out.stdout)
        other = Path(self.temp.name) / "elsewhere"
        out = self.run_("python3", AFFECTED, env={"KNOWTRAIL_TEST_BASE": str(other)})
        self.assertIn("TEST_BASE_AFFECTED=skip", out.stdout)

    def test_invalid_test_base_config_is_rejected(self):
        self.set_config(test_base={"dir": "../base"})
        out = self.run_("python3", "workflow/scripts/lib/workflow_support.py", "shell")
        self.assertEqual(out.returncode, 2)
        self.assertIn("test_base.affected", out.stderr)

    # ---- 审计草稿与沉淀积压

    def test_finish_writes_audit_draft_outside_git(self):
        self.commit_all()
        self.touch_wiki()
        out = self.run_("bash", "workflow/scripts/finish-audit.sh")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        line = [l for l in out.stdout.splitlines() if l.startswith("AUDIT_DRAFT=")][0]
        draft = self.root / line.split("=", 1)[1]
        self.assertTrue(draft.is_file(), line)
        text = draft.read_text()
        self.assertIn("wiki/README.md", text)
        self.assertIn(".cursor/rules/agent-workflow.mdc（始终适用）：待填写", text)
        self.assertIn(".cursor/rules/java-wiki.mdc ← wiki/README.md", text)
        self.assertIn("LINT_WIKI_FORMAT=ok", text)
        self.assertEqual(self.git("status", "--porcelain").strip(), "M wiki/README.md")

    def test_precipitate_backlog_only_warns(self):
        inbox = self.root / "wiki/common/weekly-summary.md"
        entries = "".join("- 2026-01-0%d：现象。草稿：应怎样。案例：路径。同类：s%d。定级：待人工。\n" % (i, i) for i in range(1, 6))
        inbox.write_text(inbox.read_text().replace("暂无。仅记录实际项目中尚未进入规则的纠正与险错；不携带工作流开发过程的历史待办。", entries))
        out = self.run_("bash", "workflow/scripts/wiki/check-precipitate.sh")
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("PRECIPITATE_BACKLOG=5条", out.stdout)
        self.assertIn("PRECIPITATE_WARN=no", out.stdout)


if __name__ == "__main__":
    unittest.main()
