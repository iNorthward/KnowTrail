#!/usr/bin/env python3
"""核对入口文档和工具钩子说到的东西真的存在。由 lint-agent-docs.sh 调用，只读。

1. `.claude/settings.json`、`.codex/hooks.json`、`.cursor/hooks.json` 里每条钩子命令调用的
   `.py`、`.sh` 脚本都在项目里。钩子指向不存在的脚本，工具每次触发都会报错，Stop 钩子还可能卡住会话。
2. AGENTS.md、CLAUDE.md 里用反引号写的项目路径（以 .claude/ .codex/ .cursor/ workflow/
   agent-gate/ wiki/ 开头，不含 <占位> 和通配符）以及相对链接都存在。custom/、local/ 规则目录
   和 wiki/.agent/ 这类按需才建的位置除外。入口说有、项目里没有，
   Agent 会照着去找一个不存在的东西。
3. 没装长任务门禁（没有 agent-gate/ 目录）时，不留门禁锁文件，入口文档也不提 agent-gate。

项目根下找不到的路径，再到 Git 仓库根下找：工作流可能接在单仓多项目的子目录里，
而 `.claude/` 等工具目录在仓库根。

用法：python3 workflow/scripts/audit/lint-agent-entry.py [--root <项目根>]
全部通过退出码 0，有问题退出码 1。
"""
import argparse
import json
from pathlib import Path
import re
import shlex
import subprocess
import sys

HOOK_FILES = [".claude/settings.json", ".codex/hooks.json", ".cursor/hooks.json"]
ENTRY_FILES = ["AGENTS.md", "CLAUDE.md"]
PATH_PREFIXES = (".claude/", ".codex/", ".cursor/", "workflow/", "agent-gate/", "wiki/")
# 按需才建的位置：留给追加规则、本机文件或跨会话记录，入口提到它们时目录可以还不存在。
ON_DEMAND = (".cursor/rules/custom/", ".cursor/rules/local/", ".claude/rules/local/", ".claude/settings.local.json",
             ".claude/worktrees/", "wiki/.agent/")
GATE_DIR = "agent-gate"
GATE_LOCK = "workflow/agent-gate.lock.json"
BACKTICK = re.compile(r"`([^`\s]+)`")
LINK = re.compile(r"\]\(([^)\s#]+)(?:#[^)]*)?\)")


def git_top(root: Path) -> Path:
    p = subprocess.run(["git", "rev-parse", "--show-toplevel"], cwd=root, text=True, capture_output=True)
    return Path(p.stdout.strip()).resolve() if p.returncode == 0 and p.stdout.strip() else root


def bases(root: Path) -> list:
    top = git_top(root)
    return [root] if top == root else [root, top]


def exists(rel: str, where: list) -> bool:
    rel = rel.rstrip("/")
    return any((base / rel).exists() for base in where)


def commands(node):
    if isinstance(node, dict):
        for key, value in node.items():
            if key == "command" and isinstance(value, str):
                yield value
            else:
                yield from commands(value)
    elif isinstance(node, list):
        for item in node:
            yield from commands(item)


def script_paths(command: str):
    try:
        tokens = shlex.split(command)
    except ValueError:
        tokens = command.split()
    for token in tokens:
        if not token.endswith((".py", ".sh")):
            continue
        if "$CLAUDE_PROJECT_DIR/" in token:
            yield token.split("$CLAUDE_PROJECT_DIR/", 1)[1]
        elif ")/" in token:
            yield token.rsplit(")/", 1)[1]
        elif token.startswith(("/", "~", "$")):
            continue
        else:
            yield token


def check_hooks(where: list) -> list:
    problems = []
    for base in where:
        for name in HOOK_FILES:
            path = base / name
            if not path.is_file():
                continue
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except ValueError as exc:
                problems.append("%s 不是合法 JSON：%s" % (path, exc))
                continue
            for command in commands(data):
                for rel in script_paths(command):
                    if not (base / rel).is_file():
                        problems.append("%s 的钩子调用 %s，但 %s 下没有这个文件" % (path, rel, base))
    return problems


def check_entry(root: Path, where: list) -> list:
    problems = []
    for name in ENTRY_FILES:
        path = root / name
        if not path.is_file():
            continue
        for no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            for token in BACKTICK.findall(line):
                token = token.rstrip("，。；、,.;:：")
                if not token.startswith(PATH_PREFIXES) or any(c in token for c in "<>*{}$|"):
                    continue
                if (token.rstrip("/") + "/").startswith(tuple(p.rstrip("/") + "/" for p in ON_DEMAND)):
                    continue
                if not exists(token, where):
                    problems.append("%s:%d 提到 %s，但项目里没有" % (name, no, token))
            for target in LINK.findall(line):
                if target.startswith(("http://", "https://", "mailto:")):
                    continue
                if not (path.parent / target).exists():
                    problems.append("%s:%d 链接到 %s，但这个文件不存在" % (name, no, target))
    return problems


SECTION_REF = re.compile(r"「([^」]+)」(?:表|一节|节)")


def check_sections(root: Path) -> list:
    """入口说「见某某表/节」，就要真有这个标题；提到语义钩子，就要真有那张带语义钩子列的规则表。"""
    sources = [root / n for n in ENTRY_FILES] + sorted((root / ".cursor/rules").rglob("*.mdc"))
    texts = {p: p.read_text(encoding="utf-8") for p in sources if p.is_file()}
    headings = [l for text in texts.values() for l in text.splitlines() if l.startswith("#")]
    has_hook_table = any(l.startswith("|") and "语义钩子" in l for text in texts.values() for l in text.splitlines())
    problems = []
    for name in ENTRY_FILES:
        path = root / name
        if path not in texts:
            continue
        for no, line in enumerate(texts[path].splitlines(), 1):
            for ref in SECTION_REF.findall(line):
                if not any(ref in h for h in headings):
                    problems.append("%s:%d 提到「%s」，但入口和规则里没有这个标题" % (name, no, ref))
            if "语义钩子" in line and not line.startswith("|") and not has_hook_table:
                problems.append("%s:%d 提到语义钩子，但入口和规则里没有带「语义钩子」列的规则表（新版放在「规则分层」一节）"
                                % (name, no))
    return problems


def check_gate(root: Path) -> list:
    if (root / GATE_DIR).is_dir():
        return []
    problems = []
    if (root / GATE_LOCK).exists():
        problems.append("没有 %s/，却留着门禁锁文件 %s" % (GATE_DIR, GATE_LOCK))
    for name in ENTRY_FILES:
        path = root / name
        if not path.is_file():
            continue
        for no, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if "agent-gate" in line or "agent_gate" in line or "长任务门禁" in line:
                problems.append("%s:%d 提到长任务门禁，但本项目没装（没有 %s/）" % (name, no, GATE_DIR))
    return problems


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[3])
    root = parser.parse_args().root.resolve()
    where = bases(root)
    problems = check_hooks(where) + check_entry(root, where) + check_sections(root) + check_gate(root)
    for item in problems:
        print("FAIL: " + item)
    if not problems:
        print("OK: 钩子调用的脚本、入口提到的路径和章节都存在")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
