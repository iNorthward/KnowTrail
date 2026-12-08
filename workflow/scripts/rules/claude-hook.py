#!/usr/bin/env python3
"""Claude Code 钩子：只做自动同步和提醒。硬检查仍在 finish-audit，三个工具的标准保持一致。

post-edit      用 Write/Edit 改了 .cursor/rules 下的 .mdc 后，自动重新生成规则入口。
session-start  新会话开始时工作区已有未提交改动，把清单交给 Claude，由它先告诉用户。
任何情况下都以 0 退出，不拦截操作。
"""
import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import agent_rules  # noqa: E402


def post_edit(root, payload):
    raw = (payload.get("tool_input") or {}).get("file_path") or ""
    try:
        edited = Path(raw).resolve().relative_to(Path(root).resolve()).as_posix()
    except ValueError:
        return None
    if not (edited.startswith(agent_rules.SOURCE + "/") and edited.endswith(".mdc")):
        return None
    report = io.StringIO()
    try:
        with contextlib.redirect_stdout(report):
            agent_rules.sync(Path(root), False)
    except (ValueError, OSError) as error:
        return "规则原稿 %s 改动后同步失败：%s。修正后执行 %s" % (edited, error, agent_rules.SYNC_HINT)
    return "规则原稿 %s 已改动，规则入口已自动重新生成。%s" % (edited, report.getvalue().strip())


def session_start(root, payload):
    if payload.get("source", "startup") != "startup":
        return None
    status = subprocess.run(["git", "-C", str(root), "status", "--porcelain"], capture_output=True, text=True)
    lines = [line for line in status.stdout.splitlines() if line.strip()]
    if status.returncode != 0 or not lines:
        return None
    more = "\n……另有 %d 个" % (len(lines) - 30) if len(lines) > 30 else ""
    return ("新会话开始时工作区已有 %d 个未提交的文件，不是本会话的改动。开工前先把清单告诉用户，"
            "提交时不把它们算进本会话：\n%s%s" % (len(lines), "\n".join(lines[:30]), more))


def main(argv):
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        payload = {}
    if not isinstance(payload, dict):
        payload = {}
    event = argv[1] if len(argv) > 1 else ""
    if event == "post-edit":
        message = post_edit(agent_rules.ROOT, payload)
        if message:
            print(json.dumps({"hookSpecificOutput": {"hookEventName": "PostToolUse", "additionalContext": message}},
                             ensure_ascii=False))
    elif event == "session-start":
        message = session_start(agent_rules.ROOT, payload)
        if message:
            print(message)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv))
    except Exception:  # 钩子出错不能影响正常操作
        sys.exit(0)
