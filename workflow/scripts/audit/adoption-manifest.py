#!/usr/bin/env python3
"""接入文件清单 workflow/adoption-manifest.json 的核对和展开。只读，本仓专用，不带进接入项目。

  python3 workflow/scripts/audit/adoption-manifest.py --check
      核对本仓每个进 Git 的文件都在清单里归了类，清单里写的路径都存在。新增文件没归类就失败，
      免得接入时漏带或多带。
  python3 workflow/scripts/audit/adoption-manifest.py --list core,dashboard[,gate]
      列出这次接入要带的文件（逐个列出，不给整目录）、要合并的文件、接入后要生成的内容、
      .gitignore 要追加的行和 .claude/settings.json 要合并的钩子。接入的 Agent 照这个清单取文件。
  python3 workflow/scripts/audit/adoption-manifest.py --list core,dashboard --copy-to <目标项目>
      把清单里「原样带进」和「换位置带进」的文件拷进目标。只拷 Git 管着的文件（已入库的和没被忽略的新文件），
      不带 .DS_Store、缓存这类被忽略的本机文件；目标已有内容不同的同名文件时一个都不拷，列出冲突后退出码 1。
      合并、生成、.gitignore 和钩子仍由 Agent 按 --list 的说明做。
  加 --except wiki/[,其他路径]：针对项目适配时，映射到别处的部分不按原位置列出和拷贝，
      由 Agent 放到映射后的位置。
"""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[3]
MANIFEST = "workflow/adoption-manifest.json"


def load(root: Path) -> dict:
    return json.loads((root / MANIFEST).read_text(encoding="utf-8"))


def tracked(root: Path) -> list:
    # 已跟踪的和还没加进 Git、也没被忽略的新文件都算：新文件在提交前就要归类。
    # -z 让中文等文件名原样输出，不被转成八进制转义。
    out = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
                         cwd=root, capture_output=True, check=True).stdout.decode("utf-8")
    return sorted({name for name in out.split("\0") if name and (root / name).exists()})


def covers(entry: str, path: str) -> bool:
    return path == entry or (entry.endswith("/") and path.startswith(entry))


def classified_entries(data: dict) -> list:
    entries = list(data.get("source_only", []))
    for part in data["parts"].values():
        entries += part.get("copy", [])
        entries += list(part.get("copy_as", {}))
        entries += list(part.get("merge", {}))
        entries += list(part.get("generate", {}))
    return entries


def check(root: Path) -> int:
    data = load(root)
    entries = classified_entries(data)
    files = tracked(root)
    problems = []
    for path in files:
        if not any(covers(e, path) for e in entries):
            problems.append("%s 没有在 %s 里归类（带进项目、合并、生成，还是只属于本仓）" % (path, MANIFEST))
    for entry in entries:
        if entry.endswith("/"):
            if not any(f.startswith(entry) for f in files):
                problems.append("%s 写了 %s，但本仓没有这个目录下的文件" % (MANIFEST, entry))
        elif entry not in files:
            problems.append("%s 写了 %s，但本仓没有这个文件" % (MANIFEST, entry))
    for item in problems:
        print("FAIL: " + item)
    if not problems:
        print("OK: 本仓 %d 个文件都在接入清单里归了类" % len(files))
    return 1 if problems else 0


def collect(data: dict, parts: list, files: list) -> tuple:
    skip = data.get("source_only", [])
    copy, copy_as = set(), {}
    for name in parts:
        part = data["parts"][name]
        for entry in part.get("copy", []):
            copy.update(f for f in files if covers(entry, f) and not any(covers(s, f) for s in skip))
        copy_as.update({src: dst for src, dst in part.get("copy_as", {}).items() if src in files})
    return sorted(copy), copy_as


def copy_to(root: Path, data: dict, parts: list, target: Path) -> int:
    target = target.resolve()
    if target == root or root in target.parents:
        print("目标不能是来源仓库本身或它里面的目录：%s" % target)
        return 2
    if not target.is_dir():
        print("目标目录不存在：%s" % target)
        return 2
    copy, copy_as = collect(data, parts, [f for f in tracked(root) if (root / f).is_file()])
    pairs = [(f, f) for f in copy] + list(copy_as.items())
    conflicts, same, todo = [], [], []
    for src, dst in pairs:
        dest = target / dst
        if dest.exists():
            if dest.is_file() and dest.read_bytes() == (root / src).read_bytes():
                same.append(dst)
            else:
                conflicts.append(dst)
        else:
            todo.append((src, dst))
    if conflicts:
        for dst in conflicts:
            print("CONFLICT: %s 已存在且内容不同" % dst)
        print("有 %d 个冲突，什么都没拷。按接入指南逐个决定保留、合并还是换位置后再拷。" % len(conflicts))
        return 1
    for src, dst in todo:
        (target / dst).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(root / src, target / dst)
    print("已拷 %d 个文件，%d 个已存在且相同未动。合并、生成、.gitignore 和钩子按 --list 的说明另做。" % (len(todo), len(same)))
    return 0


def listing(root: Path, parts: list, target=None, excepts=()) -> int:
    data = load(root)
    # 适配时映射走的路径按「不带」处理，和 source_only 一起排除。
    data["source_only"] = list(data.get("source_only", [])) + [
        e.rstrip("/") + "/" if (root / e).is_dir() else e for e in excepts]
    unknown = [p for p in parts if p not in data["parts"]]
    if unknown:
        print("没有这个部分：%s。可选：%s" % ("、".join(unknown), "、".join(data["parts"])))
        return 2
    if target is not None:
        return copy_to(root, data, parts, target)
    files = tracked(root)
    skip = data.get("source_only", [])
    copy, copy_as, merge, generate, ignore, hooks = [], {}, {}, {}, [], {}
    for name in parts:
        part = data["parts"][name]
        for entry in part.get("copy", []):
            copy += [f for f in files if covers(entry, f) and not any(covers(s, f) for s in skip)]
        copy_as.update(part.get("copy_as", {}))
        merge.update(part.get("merge", {}))
        generate.update(part.get("generate", {}))
        ignore += part.get("gitignore", [])
        hooks.update(part.get("claude_hooks", {}))
    print("# 接入清单：%s" % "、".join(parts))
    print("\n## 原样带进项目（%d 个文件，目标已有同名文件时按冲突处理）" % len(sorted(set(copy))))
    for f in sorted(set(copy)):
        print(f)
    if copy_as:
        print("\n## 换位置带进项目")
        for src, dst in copy_as.items():
            print("%s -> %s" % (src, dst))
    if merge:
        print("\n## 和目标已有内容合并，不覆盖")
        for path, how in merge.items():
            print("%s：%s" % (path, how))
    if generate:
        print("\n## 带完以后生成")
        for path, how in generate.items():
            print("%s：%s" % (path, how))
    if ignore:
        print("\n## .gitignore 追加（目标已有的行不重复加）")
        for line in ignore:
            print(line)
    if hooks:
        print("\n## .claude/settings.json 合并这些钩子")
        print(json.dumps({"hooks": hooks}, ensure_ascii=False, indent=2))
    for name in parts:
        print("\n%s：%s" % (name, data["parts"][name].get("说明", "")))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=ROOT)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true")
    group.add_argument("--list", metavar="部分")
    parser.add_argument("--copy-to", type=Path, metavar="目标项目")
    parser.add_argument("--except", dest="excepts", default="", metavar="路径",
                        help="逗号分隔；适配时映射到别处、不按原位置带的文件或目录")
    args = parser.parse_args()
    if (args.copy_to or args.excepts) and not args.list:
        parser.error("--copy-to、--except 要和 --list 一起用")
    root = args.root.resolve()
    if args.check:
        return check(root)
    excepts = [e.strip() for e in args.excepts.split(",") if e.strip()]
    return listing(root, [p.strip() for p in args.list.split(",") if p.strip()], args.copy_to, excepts)


if __name__ == "__main__":
    sys.exit(main())
