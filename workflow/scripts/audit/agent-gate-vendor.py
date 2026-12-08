#!/usr/bin/env python3
"""agent-gate 是从 TestDock 原样带进来的副本，这里核对它没有被改动，并负责从上游更新。

上游在 TestDock 仓库的 agent-gate/ 目录。本仓只维护 agent-gate/project.json（本项目的配置），
agent_gate.py、README.md 和 tests/ 不在本仓修改：要改就改上游，再用 --update 带过来。
锁文件 workflow/agent-gate.lock.json 记着上游提交和每个文件的 SHA-256。

用法：
  python3 workflow/scripts/audit/agent-gate-vendor.py                      # 核对，不一致时退出码 1
  python3 workflow/scripts/audit/agent-gate-vendor.py --update <TestDock>  # 从本机的 TestDock 检出更新并重写锁文件
"""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
KIT = "agent-gate"
LOCK = "workflow/agent-gate.lock.json"
UPSTREAM = "https://github.com/iNorthward/TestDock"
# 本项目自己的文件，不属于上游副本。
LOCAL = {"project.json", "ledger.jsonl"}


def kit_files(folder: Path) -> dict:
    found = {}
    for path in sorted(folder.rglob("*")):
        name = path.relative_to(folder).as_posix()
        if path.is_file() and name not in LOCAL and "__pycache__" not in path.parts and path.name != ".DS_Store":
            found[name] = hashlib.sha256(path.read_bytes()).hexdigest()
    return found


def check(root: Path) -> int:
    kit, lock = root / KIT, root / LOCK
    if not kit.is_dir():
        print("SKIP: 本项目没有 %s/" % KIT)
        return 0
    if not lock.is_file():
        print("FAIL: 有 %s/ 但缺少 %s，无法确认它和上游一致" % (KIT, LOCK))
        return 1
    want, have = json.loads(lock.read_text(encoding="utf-8"))["files"], kit_files(kit)
    problems = ["被改动 " + name for name in want if name in have and have[name] != want[name]]
    problems += ["缺少 " + name for name in want if name not in have]
    problems += ["多出 " + name for name in have if name not in want]
    if problems:
        print("FAIL: %s/ 与锁文件不一致（%s）。不要在本仓改它：改上游后运行本脚本 --update <TestDock 目录>"
              % (KIT, "；".join(problems)))
        return 1
    print("OK: %s/ 与锁文件一致（上游提交 %s）" % (KIT, json.loads(lock.read_text(encoding="utf-8"))["commit"][:12]))
    return 0


def update(root: Path, upstream: Path) -> int:
    source = upstream / KIT
    if not (source / "agent_gate.py").is_file():
        raise ValueError("%s 里没有 %s/agent_gate.py" % (upstream, KIT))

    def git(*args):
        return subprocess.run(["git", "-C", str(upstream), *args], capture_output=True, text=True)

    dirty = git("status", "--porcelain", "--", KIT)
    commit = git("log", "-1", "--format=%H", "--", KIT)
    if dirty.returncode or commit.returncode or not commit.stdout.strip():
        raise ValueError("%s 不是可读的 Git 仓库，记不下上游提交" % upstream)
    pending = [line for line in dirty.stdout.splitlines() if line[3:].split("/")[-1] not in LOCAL]
    if pending:
        raise ValueError("上游 %s/ 有未提交的改动，先在上游提交：\n%s" % (KIT, "\n".join(pending)))
    files = kit_files(source)
    target = root / KIT
    for name in kit_files(target) if target.is_dir() else {}:
        if name not in files:
            (target / name).unlink()
    for name in files:
        (target / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source / name, target / name)
    lock = {"upstream": UPSTREAM, "path": KIT, "commit": commit.stdout.strip(), "files": files}
    (root / LOCK).write_text(json.dumps(lock, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("已更新 %s/ 到上游提交 %s，共 %d 个文件；project.json 未动。接着运行 python3 -m unittest discover -s agent-gate/tests"
          % (KIT, lock["commit"][:12], len(files)))
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--update", metavar="TESTDOCK_DIR", help="从本机的 TestDock 检出更新副本并重写锁文件")
    args = parser.parse_args(argv)
    return update(ROOT, Path(args.update).expanduser().resolve()) if args.update else check(ROOT)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, OSError) as error:
        print("ERROR: " + str(error), file=sys.stderr)
        sys.exit(2)
