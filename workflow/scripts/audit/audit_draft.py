#!/usr/bin/env python3
"""生成变更审计草稿：脚本能确定的先填好，判断留给 Agent。

写到 .local/knowtrail/audit/（不进 Git），结构对齐 workflow/templates/change-audit.md。
自动填：范围、文件清单、命中规则、按改动类型展开的核查项、各项检查结果、测试引用提示。
标「待填写」的由 Agent 按实际 diff 核对后填；草稿存在不代表审计完成。
"""
from __future__ import annotations

import argparse
import datetime
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "rules"))
import agent_rules  # noqa: E402
from workflow_support import ROOT, audit, git  # noqa: E402

TODO = "待填写"
# 改动类型 → 必须回答的核查项：（实际行为 / 影响，适用规则，要写什么）
TAG_ROWS = [
    ("mapper", "Mapper / SQL 的非主键访问", "java-index.mdc",
     "写出谓词和对应索引，结论四选一：已覆盖 / 需要变更 / 接受扫描 / 待确认"),
    ("java", "行为、事务边界与重复执行", "java-coding-standards.mdc", "涉及时写依据；不涉及写明不适用"),
    ("http", "接口权限与数据范围", "java-coding-standards.mdc", "写出权限方式和数据范围依据；调用方兼容性"),
    ("entity", "实体与表结构", "java-version-delivery.mdc、java-wiki.mdc", "结构脚本、实体与数据库字典是否一致"),
    ("sql", "结构或数据脚本", "java-version-delivery.mdc、java-index.mdc", "表、字段、索引变化及 Wiki 字典同步情况"),
    ("job", "任务的失败可见性与重复执行", "agent-workflow.mdc（循环加载、异步与定时任务）、java-index.mdc",
     "失败出口、重复执行影响、扫描规模"),
    ("feign", "跨服务调用契约", "java-coding-standards.mdc", "路径、鉴权与失败处理"),
    ("mq", "消息消费的重复与失败重试", "java-coding-standards.mdc", "去重依据与失败出口"),
    ("wiki", "文档与当前代码逐项一致", "java-wiki.mdc", "对照过哪些代码；sources 是否可定位"),
    ("workflow", "门禁没有被削弱，生成物已重新生成", "workflow/guides/gate-review.md",
     "失败传播、触发条件有无变化；规则入口与看板是否重新生成"),
]
MODIFIER = r"(?:public|protected|private|static|final|synchronized|abstract)"
METHOD = re.compile(r"^\s*((?:" + MODIFIER + r"\s+)+)(?:<[^>]+>\s+)?([\w.<>\[\],? ]+?)\s+(\w+)\s*\(")
NOT_A_TYPE = {"return", "new", "throw", "else", "record", "class", "interface", "enum"}


def java_methods(text: str) -> list[dict]:
    """粗略找出带修饰符的方法声明及其行范围；构造器、无修饰符方法不计，只用于提示。"""
    lines = text.split("\n")
    found = []
    for index, line in enumerate(lines):
        match = METHOD.match(line)
        if not match or match.group(2).split()[-1] in NOT_A_TYPE:
            continue
        rest = "\n".join(lines[index:index + 12])
        opening, ending = rest.find("{"), rest.find(";")
        if opening < 0 or (0 <= ending < opening):
            continue
        # 声明上方连续的注释和注解归这个方法，否则改下一个方法的 Javadoc 会算到上一个方法头上。
        first = index
        while first > 0 and (not lines[first - 1].strip() or lines[first - 1].strip().startswith(("/*", "*", "@", "//"))):
            first -= 1
        found.append({"name": match.group(3), "start": first + 1, "declared": index + 1,
                      "private": "private" in match.group(1)})
    for position, method in enumerate(found):
        method["end"] = found[position + 1]["start"] - 1 if position + 1 < len(found) else len(lines)
        method["body"] = "\n".join(lines[method["declared"] - 1:method["end"]])
    return found


def changed_lines(root: Path, path: str, base: str):
    """新版本里被改动的行号；整文件都是新的时返回 None。"""
    args = ["diff", "-U0", base, "HEAD", "--", path] if base else ["diff", "-U0", "HEAD", "--", path]
    patch = git(root, *args, missing=True)
    if not patch.strip():
        return None
    lines = set()
    for start, count in re.findall(r"^@@ -\S+ \+(\d+)(?:,(\d+))? @@", patch, re.M):
        lines.update(range(int(start), int(start) + int(count or 1)))
    return lines


def entry_methods(methods: list[dict], changed: dict) -> set[str]:
    """沿文件内的调用关系往上找，直到非私有方法：改私有方法时，测试只可能通过这些入口覆盖到。"""
    callers = {method["name"]: set() for method in methods}
    for method in methods:
        for other in methods:
            if other["name"] != method["name"] and re.search(r"\b" + re.escape(other["name"]) + r"\s*\(", method["body"]):
                callers[other["name"]].add(method["name"])
    private = {method["name"] for method in methods if method["private"]}
    seen, queue, entries = set(), [changed["name"]], set()
    while queue:
        name = queue.pop()
        if name in seen:
            continue
        seen.add(name)
        if name not in private:
            entries.add(name)
        else:
            queue.extend(callers.get(name, ()))
    return entries


def test_words(root: Path) -> set[str]:
    listed = git(root, "ls-files", "-co", "--exclude-standard", "-z", "--", "*.java", missing=True).split("\0")
    words = set()
    for name in listed:
        if "/src/test/" in "/" + name and (root / name).is_file():
            words.update(re.findall(r"\w+", (root / name).read_text(encoding="utf-8", errors="replace")))
    return words


def untested(root: Path, files: list[str], base: str) -> list[str]:
    """改动的方法及其对外入口在测试源码里都没出现过名字时给出提示；按名字匹配，会有误报和漏报。"""
    words, notes = None, []
    for path in files:
        if "/src/main/java/" not in "/" + path or not path.endswith(".java") or not (root / path).is_file():
            continue
        methods = java_methods((root / path).read_text(encoding="utf-8", errors="replace"))
        lines = changed_lines(root, path, base)
        touched = [m for m in methods if lines is None or any(m["start"] <= line <= m["end"] for line in lines)]
        for method in touched:
            entries = entry_methods(methods, method)
            if words is None:
                words = test_words(root)
            if entries and not entries & words:
                via = "" if entries == {method["name"]} else "，对外入口 " + "、".join(sorted(entries))
                notes.append("%s：改动落在 %s%s，测试源码里没有出现这些方法名" % (Path(path).name, method["name"], via))
            elif not entries:
                notes.append("%s：改动落在私有方法 %s，文件内找不到调用它的非私有方法" % (Path(path).name, method["name"]))
    return notes


def draft(root: Path, scope: dict, status: dict, branch: str, now: str) -> str:
    files, tags = scope["files"], set(scope["TAGS"].split(","))
    base = scope["BASE"]
    where = "基线 %s 到 HEAD" % base if base else "工作区未提交的改动"
    out = ["# 变更审计", "", "- 目标与实际范围：" + TODO,
           "- 审计范围：%s；分支 %s；草稿生成于 %s" % (where, branch, now),
           "- 改动文件（%d 个）：" % len(files)]
    out += ["  - " + path for path in files]
    out += ["- 开工前工作区已有的未提交改动：" + TODO + "（没有写无；有则列出，它们不算本次改动）",
            "- 命中规则及阅读证据："]
    rules = agent_rules.load_rules(root)
    for rule in rules:
        hits = rule.hits(files)
        if rule.kind == "always":
            out.append("  - %s（始终适用）：%s" % (rule.source, TODO))
        elif hits:
            more = " 等 %d 个文件" % len(hits) if len(hits) > 1 else ""
            out.append("  - %s ← %s%s：%s" % (rule.source, hits[0], more, TODO))
    out += ["  - 路径没命中但行为命中的规则（见 AGENTS.md「加载」）：" + TODO, "",
            "## 行为与规则核查", "",
            "| 实际行为 / 影响 | 适用规则 | 来源 / 阅读证据 | 核查结论及未验证项 |", "|---|---|---|---|"]
    for tag, behavior, rule, answer in TAG_ROWS:
        if tag in tags:
            out.append("| %s | %s | %s | %s：%s |" % (behavior, rule, TODO, TODO, answer))
    out += ["| %s：本次实际的行为变化逐条列出 | | | |" % TODO, "",
            "改动的方法在测试里没有引用（按名字粗略匹配，只作提示，不代替覆盖率）："]
    notes = untested(root, files, base)
    out += ["- " + note for note in notes] or ["- 没有发现；不代表覆盖充分"]
    out += ["", "## 检查证据", "", "| 检查 | 范围 / 命令 | 结果与证据 |", "|---|---|---|"]

    def shown(*keys):
        return "；".join("%s=%s" % (key, status.get(key, "未提供")) for key in keys)

    out += ["| 静态检查 | finish-audit：diff 门禁、Agent 指引、HTTP 与索引提示、版本 SQL | %s |"
            % shown("LINT_AGENT_DIFF", "LINT_AGENT_DOCS", "LINT_HTTP", "LINT_INDEX", "LINT_WORKFLOW_VERSION", "CHECK_BRANCH"),
            "| 编译 / 测试 | compile-audit（按项目构建命令） | %s。skip 或 blocked 时写明原因，不能写成通过 |" % shown("COMPILE"),
            "| Wiki | 格式、症状、索引 | %s |" % shown("LINT_WIKI_FORMAT", "LINT_WIKI_SYMPTOMS", "LINT_WIKI_INDEX"),
            "| 附加门禁 | workflow/config.json 的 checks | %s |" % shown("EXTRA_CHECKS"),
            "| 测试基座 | test-base-affected：必测案例与测试缺口（只提醒） | %s。必测案例是否已在测试基座跑过：%s |" % (shown("TEST_BASE_AFFECTED"), TODO),
            "| 业务审阅 | 数据、权限、重复执行、查询规模 | " + TODO + " |", "",
            "## 问题", "", "| 级别 | 问题 | 证据 | 处理 |", "|---|---|---|---|", "| %s：没有写无 | | | |" % TODO, "",
            "## 沉淀", "",
            TODO + "：有 / 无，并写依据。本轮有用户纠正业务口径、JOIN、鉴权或数据范围，或出现规则和脚本拦不住的险些写错时，"
            "按内核「自动沉淀」的格式追加到待沉淀记录；模块 Wiki 已写明的不重复追加。"
            + " %s。" % shown("PRECIPITATE_WARN", "PRECIPITATE_BACKLOG"), "",
            "## 结论", "", TODO + "：未通过 / 通过但有 P2 / 通过。P0、P1 清零后才能按 workflow/templates/delivery.md 交付。", ""]
    return "\n".join(out)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--base", default="")
    parser.add_argument("--scope", default="uncommitted", choices=["branch", "uncommitted"])
    parser.add_argument("status", nargs="*", help="finish-audit 传入的 KEY=VALUE 检查结果")
    args = parser.parse_args(argv)
    scope = audit(ROOT, args.base, args.scope)
    status = dict(item.split("=", 1) for item in args.status if "=" in item)
    now = datetime.datetime.now()
    branch = git(ROOT, "branch", "--show-current", missing=True).strip() or "unknown"
    target = ROOT / ".local/knowtrail/audit" / ("change-audit-" + now.strftime("%Y%m%d-%H%M%S") + ".md")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(draft(ROOT, scope, status, branch, now.strftime("%Y-%m-%d %H:%M:%S")), encoding="utf-8")
    print("AUDIT_DRAFT=" + target.relative_to(ROOT).as_posix())
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, OSError, subprocess.SubprocessError) as error:
        print("ERROR: " + str(error), file=sys.stderr)
        raise SystemExit(2)
