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
  python3 workflow/scripts/audit/adoption-manifest.py --guess-base <目标项目>
      升级时接入记录没写来源版本，用它推断：对本仓每个提交，数工作流文件（规则、workflow/、
      wiki 模板、agent-gate）里和目标逐字相同的有几个，按相同数排名列出。第一名和第二名
      相同数一样时说明定不下来，交给 Agent 按升级卡两方比较。项目自己的配置和生成的看板不计。
"""
import argparse
import hashlib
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


GUESS_PREFIXES = (".cursor/rules/", "workflow/", "wiki/templates/", "agent-gate/")
GUESS_SKIP = ("workflow/tests/", "workflow/config.json", "workflow/dashboard/index.html", "agent-gate/project.json",
              ".cursor/rules/custom/", ".cursor/rules/local/")


def blob_id(path: Path) -> str:
    data = path.read_bytes()
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def guess_base(root: Path, target: Path) -> int:
    target = target.resolve()
    if not target.is_dir():
        print("目标目录不存在：%s" % target)
        return 2
    commits = subprocess.run(["git", "rev-list", "HEAD"], cwd=root, text=True, capture_output=True,
                             check=True).stdout.split()
    rows = []
    for commit in commits:
        tree = subprocess.run(["git", "ls-tree", "-r", "-z", commit], cwd=root, capture_output=True,
                              check=True).stdout.decode("utf-8")
        same = present = total = 0
        for entry in tree.split("\0"):
            if not entry:
                continue
            meta, name = entry.split("\t", 1)
            if not name.startswith(GUESS_PREFIXES) or name.startswith(GUESS_SKIP):
                continue
            total += 1
            local = target / name
            if local.is_file():
                present += 1
                if blob_id(local) == meta.split()[2]:
                    same += 1
        rows.append((same, present, total, commit))
    rows.sort(key=lambda r: (-r[0], -r[1]))
    subjects = {}
    for _, _, _, commit in rows[:5]:
        subjects[commit] = subprocess.run(["git", "log", "-1", "--format=%h %ad %s", "--date=short", commit],
                                          cwd=root, text=True, capture_output=True).stdout.strip()
    print("逐字相同 / 目标里也有 / 该版本工作流文件数  提交")
    for same, present, total, commit in rows[:5]:
        print("%4d / %4d / %4d  %s" % (same, present, total, subjects[commit]))
    if not rows or rows[0][0] == 0:
        print("结论：没有一个版本的文件和目标逐字相同，定不下来，按「目标现状对比新版」两方比较。")
    elif len(rows) > 1 and rows[1][0] == rows[0][0]:
        tied = [subjects.get(r[3], r[3][:7]).split()[0] for r in rows if r[0] == rows[0][0]]
        print("结论：%s 相同数一样，定不下来；在这几个里看差异文件再判断，或按两方比较。" % "、".join(tied))
    else:
        print("结论：最接近 %s（推断，写进接入记录时注明）。" % subjects[rows[0][3]].split()[0])
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=ROOT)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true")
    group.add_argument("--list", metavar="部分")
    group.add_argument("--guess-base", type=Path, metavar="目标项目")
    parser.add_argument("--copy-to", type=Path, metavar="目标项目")
    parser.add_argument("--except", dest="excepts", default="", metavar="路径",
                        help="逗号分隔；适配时映射到别处、不按原位置带的文件或目录")
    args = parser.parse_args()
    if (args.copy_to or args.excepts) and not args.list:
        parser.error("--copy-to、--except 要和 --list 一起用")
    root = args.root.resolve()
    if args.guess_base:
        return guess_base(root, args.guess_base)
    if args.check:
        return check(root)
    excepts = [e.strip() for e in args.excepts.split(",") if e.strip()]
    return listing(root, [p.strip() for p in args.list.split(",") if p.strip()], args.copy_to, excepts)


if __name__ == "__main__":
    sys.exit(main())
