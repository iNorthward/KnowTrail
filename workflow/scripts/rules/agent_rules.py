#!/usr/bin/env python3
"""规则单一来源：正文只在 .cursor/rules/*.mdc，其余入口由这里生成或现读。

sync   从 .mdc 生成 .claude/rules/*.md 和 AGENTS.md 的规则表；--check 只核对、不写文件。
which  现读 .mdc，按文件路径打印命中的规则正文；不给路径时取工作区未提交的改动。

三个工具的入口：Cursor 直接按 alwaysApply / globs 读 .mdc；Claude Code 读生成的 .claude/rules（globs 换成 paths）；
Codex 没有按路径加载，靠 AGENTS.md 的规则表和 which。
三层目录：.cursor/rules（内核与 packs）、custom/（团队追加，进 Git）、local/（本机私有，不进 Git）。
local 只生成到同样不进 Git 的 .claude/rules/local/，不写进 AGENTS.md。
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SOURCE = ".cursor/rules"
TARGET = ".claude/rules"
ENTRY = "AGENTS.md"
BLOCK_START = "<!-- agent-rules:start -->"
BLOCK_END = "<!-- agent-rules:end -->"
MARK_PREFIX = "<!-- 由 workflow/scripts/rules/agent_rules.py sync 生成"
MARK = MARK_PREFIX + "，原稿是 {source}；不要手改，改原稿后重新生成。 -->"
SYNC_HINT = "python3 workflow/scripts/rules/agent_rules.py sync"
# 规则目录的层：根目录是内核与 packs，custom 是团队追加，local 是本机私有。
LAYERS = ["", "custom", "local"]


def unquote(value: str) -> str:
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
        return value[1:-1]
    return value


def split_outside_braces(value: str) -> list[str]:
    """按逗号拆分，花括号里的逗号属于 glob 本身。"""
    parts, depth, current = [], 0, ""
    for char in value:
        if char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
        if char == "," and depth == 0:
            parts.append(current)
            current = ""
        else:
            current += char
    return parts + [current]


def expand_braces(pattern: str) -> list[str]:
    match = re.search(r"\{([^{}]*)\}", pattern)
    if not match:
        if "{" in pattern or "}" in pattern:
            raise ValueError("glob 花括号不成对: " + pattern)
        return [pattern]
    expanded: list[str] = []
    for option in match.group(1).split(","):
        expanded += expand_braces(pattern[: match.start()] + option + pattern[match.end():])
    return expanded


def glob_regex(pattern: str) -> re.Pattern:
    """从仓库根起算：* 不跨目录，** 跨任意层目录，? 单个字符；结尾的 / 等同 /**。"""
    pattern = pattern.strip()
    while pattern.startswith("./"):
        pattern = pattern[2:]
    pattern = pattern.lstrip("/")
    if pattern.endswith("/"):
        pattern += "**"
    if not pattern:
        raise ValueError("glob 为空")
    parts = pattern.split("/")
    out = ""
    for index, part in enumerate(parts):
        last = index == len(parts) - 1
        if part == "**":
            out += ".*" if last else "(?:[^/]+/)*"
            continue
        position = 0
        while position < len(part):
            char = part[position]
            if char == "*":
                out += "[^/]*"
                while position + 1 < len(part) and part[position + 1] == "*":
                    position += 1
            elif char == "?":
                out += "[^/]"
            elif char == "[":
                close = part.find("]", position + 1)
                if close < 0:
                    raise ValueError("glob 方括号不成对: " + pattern)
                chars = part[position + 1: close]
                out += "[" + ("^" + chars[1:] if chars.startswith("!") else chars).replace("\\", "\\\\") + "]"
                position = close
            else:
                out += re.escape(char)
            position += 1
        if not last:
            out += "/"
    return re.compile("^" + out + "$")


class Rule:
    """一份 .mdc：always 始终适用，scoped 按路径，described 按说明判断，manual 只能手动引用。"""

    def __init__(self, source: str, description: str, globs: list[str], always: bool, body: str):
        self.source = source
        self.name = Path(source).stem
        self.local = "/local/" in "/" + source
        self.description = description
        self.globs = globs
        self.always = always
        self.body = body
        self.patterns = [glob_regex(item) for glob in globs for item in expand_braces(glob)]
        self.kind = "always" if always else "scoped" if globs else "described" if description else "manual"

    def hits(self, paths: list[str]) -> list[str]:
        return [path for path in paths if any(pattern.match(path) for pattern in self.patterns)]


def parse_rule(text: str, source: str) -> Rule:
    """只认 Cursor 的三个字段；其余字段忽略。写法认不出来就报错，不猜。"""
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        raise ValueError(source + ": 缺少 frontmatter")
    end = next((index for index in range(1, len(lines)) if lines[index].strip() == "---"), None)
    if end is None:
        raise ValueError(source + ": frontmatter 没有结束标记")
    meta: dict[str, object] = {}
    key = None
    for raw in lines[1:end]:
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        item = re.match(r"^\s*-\s+(.*)$", raw)
        if item:
            if key is None or not isinstance(meta.get(key), list):
                raise ValueError(source + ": 列表项前面没有字段名: " + raw.strip())
            meta[key].append(unquote(item.group(1)))
            continue
        pair = re.match(r"^([A-Za-z][A-Za-z0-9_]*):\s*(.*)$", raw)
        if not pair:
            raise ValueError(source + ": 认不出的 frontmatter 行: " + raw.strip())
        key, value = pair.group(1), pair.group(2).strip()
        meta[key] = [] if value == "" else value
    description = meta.get("description", "")
    description = "" if isinstance(description, list) else unquote(str(description))
    globs = meta.get("globs", [])
    if isinstance(globs, str):
        inner = globs[1:-1] if globs.startswith("[") and globs.endswith("]") else globs
        globs = [unquote(part) for part in split_outside_braces(inner)]
    globs = [glob.strip() for glob in globs if glob.strip()]
    always = str(meta.get("alwaysApply", "false")).strip().lower()
    if isinstance(meta.get("alwaysApply"), list) or always not in ("true", "false"):
        raise ValueError(source + ": alwaysApply 只能是 true 或 false")
    try:
        return Rule(source, description, globs, always == "true", "\n".join(lines[end + 1:]).strip("\n"))
    except ValueError as error:
        raise ValueError(source + ": " + str(error)) from None


def load_rules(root: Path, local: bool = True) -> list[Rule]:
    rules = []
    for layer in LAYERS:
        if layer == "local" and not local:
            continue
        for path in sorted((root / SOURCE / layer).glob("*.mdc")):
            source = path.relative_to(root).as_posix()
            rules.append(parse_rule(path.read_text(encoding="utf-8"), source))
    return rules


def claude_text(rule: Rule) -> str:
    """scoped 写 paths，读写到匹配文件时加载；always 不写 frontmatter，会话开始就加载。"""
    head = ""
    if rule.kind == "scoped":
        quoted = "".join('  - "' + glob.replace("\\", "\\\\").replace('"', '\\"') + '"\n' for glob in rule.globs)
        head = "---\npaths:\n" + quoted + "---\n"
    text = head + MARK.format(source=rule.source) + "\n"
    if rule.description:
        text += "> 适用范围：" + rule.description + "\n"
    return text + "\n" + rule.body + "\n"


def claude_files(rules: list[Rule]) -> dict[str, str]:
    """按说明判断或手动引用的规则不生成：Claude 没有对应的加载方式，生成了会变成始终加载。"""
    files = {}
    for rule in rules:
        if rule.kind in ("always", "scoped"):
            files[TARGET + rule.source[len(SOURCE):-len(".mdc")] + ".md"] = claude_text(rule)
    return files


def cell(value: str) -> str:
    return value.replace("|", "\\|").replace("\n", " ")


def rules_table(rules: list[Rule]) -> str:
    """AGENTS.md 里的规则表，只列进 Git 的规则。"""
    rows = ["| 规则 | 说明 | 何时适用 |", "|---|---|---|"]
    when = {"always": "始终", "described": "按说明判断", "manual": "只在被点名时"}
    for rule in rules:
        if rule.local:
            continue
        applies = when.get(rule.kind) or "路径：" + "、".join("`" + cell(glob) + "`" for glob in rule.globs)
        rows.append("| [%s](%s) | %s | %s |" % (rule.source[len(SOURCE) + 1:], rule.source, cell(rule.description), applies))
    return "\n".join(rows)


def with_table(entry: str, table: str) -> str:
    if entry.count(BLOCK_START) != 1 or entry.count(BLOCK_END) != 1 or entry.index(BLOCK_START) > entry.index(BLOCK_END):
        raise ValueError(ENTRY + " 缺少成对的规则表标记 " + BLOCK_START + " / " + BLOCK_END)
    head, rest = entry.split(BLOCK_START)
    return head + BLOCK_START + "\n" + table + "\n" + BLOCK_END + rest.split(BLOCK_END)[1]


def sync(root: Path, check: bool) -> int:
    """1. 现读全部 .mdc。2. 算出应有的 .claude/rules 文件和 AGENTS.md 规则表。
    3. check 时只报告差异；否则写入，并删除失去原稿的生成文件。手写文件从不删除，只报错。"""
    rules = load_rules(root)
    expected = claude_files(rules)
    problems, changed = [], []
    target = root / TARGET
    existing = {path.relative_to(root).as_posix(): path for path in sorted(target.rglob("*.md"))} if target.is_dir() else {}
    for name, path in existing.items():
        if name in expected:
            continue
        if MARK_PREFIX in path.read_text(encoding="utf-8"):
            changed.append("删除 " + name)
            if not check:
                path.unlink()
        else:
            problems.append(name + " 不是生成文件；规则只在 " + SOURCE + " 维护，请把内容移到 .mdc 后删除它")
    for name, text in expected.items():
        path = root / name
        if not path.is_file() or path.read_text(encoding="utf-8") != text:
            changed.append("更新 " + name)
            if not check:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text, encoding="utf-8")
    entry = root / ENTRY
    current = entry.read_text(encoding="utf-8")
    wanted = with_table(current, rules_table(rules))
    if wanted != current:
        changed.append("更新 " + ENTRY + " 规则表")
        if not check:
            entry.write_text(wanted, encoding="utf-8")
    for problem in problems:
        print("FAIL: " + problem)
    if check and changed:
        print("FAIL: 规则入口与 .mdc 原稿不一致（" + "；".join(changed) + "）。运行 " + SYNC_HINT)
    elif changed:
        print("已同步：" + "；".join(changed))
    if not problems and not changed:
        print("OK: .claude/rules 与 AGENTS.md 规则表和 .mdc 原稿一致")
    return int(bool(problems) or (check and bool(changed)))


def changed_paths(root: Path, base: str) -> list[str]:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
    from workflow_support import baseline, paths

    return paths(root, baseline(root, base, "uncommitted") if base else "")


def which(root: Path, paths: list[str], names_only: bool) -> int:
    """现读原稿，所以会话中途规则改了也是最新的。"""
    rules = load_rules(root)
    chosen = []
    print("== 命中规则（现读 %s，核对 %d 个文件）==" % (SOURCE, len(paths)))
    for rule in rules:
        hits = rule.hits(paths)
        if rule.kind == "always":
            print("[始终] " + rule.source)
        elif hits:
            print("[路径] %s ← %s%s" % (rule.source, hits[0], " 等 %d 个文件" % len(hits) if len(hits) > 1 else ""))
        elif rule.kind in ("described", "manual"):
            print("[按说明判断] %s：%s" % (rule.source, rule.description or "无说明"))
            continue
        else:
            continue
        chosen.append(rule)
    covered = {path for rule in rules for path in rule.hits(paths)}
    missed = [path for path in paths if path not in covered]
    if missed:
        print("未命中任何路径规则：" + "、".join(missed))
    print("路径没命中、但实际行为命中的规则照样适用，见 " + ENTRY + "「加载」。")
    if not names_only:
        for rule in chosen:
            print("\n---- " + rule.source + " ----")
            if rule.description:
                print("适用范围：" + rule.description + "\n")
            print(rule.body)
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    syncing = commands.add_parser("sync", help="从 .mdc 生成 .claude/rules 和 AGENTS.md 规则表")
    syncing.add_argument("--check", action="store_true", help="只核对，不写文件；不一致时退出码为 1")
    asking = commands.add_parser("which", help="打印命中规则的最新正文")
    asking.add_argument("paths", nargs="*", help="仓库相对路径；不给时取工作区未提交的改动")
    asking.add_argument("--base", default="", help="改为核对该基线到 HEAD 的改动")
    asking.add_argument("--names", action="store_true", help="只列规则名，不打印正文")
    args = parser.parse_args(argv)
    if args.command == "sync":
        return sync(ROOT, args.check)
    if args.base and args.paths:
        raise ValueError("--base 不能和路径同时给")
    return which(ROOT, args.paths or changed_paths(ROOT, args.base), args.names)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, OSError) as error:
        print("ERROR: " + str(error), file=sys.stderr)
        raise SystemExit(2)
