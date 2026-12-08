#!/usr/bin/env python3
"""收尾提醒：调用测试基座的影响分析，列出本次改动对应的必测案例和测试缺口。

测试基座是另一个仓库里的测试平台（例如 TestDock）。两边只靠一条命令和一份 JSON 对接，互不导入代码：
workflow/config.json 的 test_base.dir 指向测试基座，test_base.affected 是影响分析命令的 argv，
在测试基座目录执行。参数里的占位符与 agent-gate 的 sources.<名>.affected 相同，同一条命令两边可以共用：
  {source} 本仓库根目录    {from} 区间起点    {to} 区间终点（HEAD）    {root} 测试基座目录
命令向标准输出打印 JSON：must_run（[{"id": 案例编号, ...}]，必填），uncovered、broad（[{"path", "reason"}]）。

只读本仓，不阻断收尾：没配置、找不到测试基座、分析失败或发现缺口都只提示，退出码恒为 0。
环境变量 KNOWTRAIL_TEST_BASE 可以覆盖 test_base.dir。报告写到 .local/knowtrail/audit/test-base-affected.json。

用法：
  python3 workflow/scripts/audit/test-base-affected.py                  # 未提交改动
  python3 workflow/scripts/audit/test-base-affected.py --scope=branch   # 分支相对主干的提交
  python3 workflow/scripts/audit/test-base-affected.py --base=<sha>
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
from workflow_support import ROOT, baseline, config  # noqa: E402

REPORT = ".local/knowtrail/audit/test-base-affected.json"
KEYS = ("source", "from", "to", "root")


def finish(status, *lines):
    for line in lines:
        print(line)
    print("TEST_BASE_AFFECTED=" + status)
    return 0


def analyse(root, base_dir, argv, begin, timeout=180):
    """执行影响分析命令并校验输出；出错时抛 ValueError，由调用方降级为提示。"""
    values = {"source": str(root), "from": begin, "to": "HEAD", "root": str(base_dir)}
    command = []
    for part in argv:
        for key in KEYS:
            part = part.replace("{" + key + "}", values[key])
        command.append(part)
    if command[0] in ("python3", "python"):
        command[0] = sys.executable
    try:
        done = subprocess.run(command, cwd=str(base_dir), capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as error:
        raise ValueError("影响分析没有跑完：%s" % error) from None
    if done.returncode != 0:
        tail = " / ".join((done.stderr or done.stdout).strip().splitlines()[-5:])
        raise ValueError("影响分析退出码 %d：%s" % (done.returncode, tail))
    try:
        report = json.loads(done.stdout)
        must_run = report["must_run"]
        if not isinstance(must_run, list) or not all(isinstance(case, dict) and case.get("id") for case in must_run):
            raise TypeError("must_run 应为带 id 的对象列表")
        for key in ("uncovered", "broad"):
            if not isinstance(report.get(key, []), list):
                raise TypeError(key + " 应为列表")
    except (ValueError, KeyError, TypeError) as error:
        raise ValueError("影响分析输出无法解析：%s" % error) from None
    return report


def render(report, base_dir, begin, uses_worktree):
    must_run, uncovered, broad = report["must_run"], report.get("uncovered", []), report.get("broad", [])
    lines = ["测试基座：%s；区间 %s..HEAD%s" % (
        base_dir, begin[:10], " + 未提交改动" if uses_worktree else "（命令没有声明分析未提交改动，只看已提交的区间）")]
    modes = [str(case.get("mode") or "") for case in must_run]
    by_mode = "、".join("%s %d" % (mode, modes.count(mode)) for mode in sorted(set(modes)) if mode)
    lines.append("必测案例 %d 个%s" % (len(must_run), "（%s）" % by_mode if by_mode else ""))
    for case in must_run[:20]:
        why = case.get("why") or [""]
        why = why[0] if isinstance(why, list) else str(why)
        text = "  %s %s" % (case["id"], case.get("desc", ""))
        lines.append(text.rstrip() + (" ← " + why if why else ""))
    if len(must_run) > 20:
        lines.append("  …… 其余 %d 个见报告" % (len(must_run) - 20))
    for title, items, limit in (("没有案例在管的改动 %d 处（建议在测试基座补案例）：", uncovered, 15),
                                ("大范围改动 %d 处（影响面缩不到具体接口，建议整组回归）：", broad, 10)):
        if not items:
            continue
        lines.append(title % len(items))
        for item in items[:limit]:
            lines.append("  %s：%s" % (item.get("path", "?"), item.get("reason", "")) if isinstance(item, dict) else "  %s" % item)
        if len(items) > limit:
            lines.append("  …… 其余 %d 处见报告" % (len(items) - limit))
    return lines


def main(argv=None):
    parser = argparse.ArgumentParser(description="收尾提醒：本次改动对应的测试基座必测案例（不阻断）")
    parser.add_argument("--scope", default="uncommitted", choices=["branch", "uncommitted"])
    parser.add_argument("--base", default="")
    args = parser.parse_args(argv)

    try:
        spec = config(ROOT)["test_base"]
    except ValueError as error:
        return finish("warn", "  → WARN（%s）" % error)
    if not spec:
        return finish("skip", "  → SKIP（workflow/config.json 没有配置 test_base）")
    base_dir = Path(os.path.expanduser(os.environ.get("KNOWTRAIL_TEST_BASE") or spec["dir"]))
    base_dir = (base_dir if base_dir.is_absolute() else ROOT / base_dir).resolve()
    if not base_dir.is_dir():
        return finish("skip", "  → SKIP（没找到测试基座 %s；用 KNOWTRAIL_TEST_BASE 指向它后可得到必测案例）" % base_dir)
    try:
        begin = baseline(ROOT, args.base, args.scope) or "HEAD"
        report = analyse(ROOT, base_dir, spec["affected"], begin)
    except ValueError as error:
        return finish("warn", "  → WARN（%s）" % error)

    target = ROOT / REPORT
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    lines = render(report, base_dir, begin, "--worktree" in spec["affected"])
    lines.append("报告：" + REPORT)
    lines.append("本步只提醒、不阻断；必测案例要在已部署本次改动的服务上通过测试基座执行，本仓的编译和单测不能代替。")
    return finish("warn" if report.get("uncovered") else "ok", *lines)


if __name__ == "__main__":
    sys.exit(main())
