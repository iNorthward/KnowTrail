"""三个工具的规则入口、agent-gate 副本锁定、测试基座提醒和审计草稿。只在临时副本里操作。"""

import json, os, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RULES = "workflow/scripts/rules/agent_rules.py"
VENDOR = "workflow/scripts/audit/agent-gate-vendor.py"
AFFECTED = "workflow/scripts/audit/test-base-affected.py"


class ToolsAndLinksTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "project"
        for name in ["wiki", "workflow", ".cursor/rules", ".claude/rules", "agent-gate"]:
            shutil.copytree(ROOT / name, self.root / name, ignore=shutil.ignore_patterns("__pycache__", "local"))
        for name in ["AGENTS.md", "CLAUDE.md", "README.md", ".gitignore"]:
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
