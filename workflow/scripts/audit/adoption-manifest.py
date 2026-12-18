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
  python3 workflow/scripts/audit/adoption-manifest.py --list core,dashboard --upgrade <目标项目> --base <旧版> [--apply]
      按新版清单把每个文件和旧版、目标三方对比，分成已是新版、能直接更新、可自动合并、有冲突、
      新增、目标没有但旧版有，再列新版不再带的文件和要手动合并的文件（AGENTS.md 规则表标记、
      .gitignore 缺的行、settings.json 缺的钩子）。加 --apply 只落地能直接更新、可自动合并、新增三类，
      其余不动。适配项目同样可加 --except。
  python3 workflow/scripts/audit/adoption-manifest.py --list core,dashboard --verify <目标项目>
      接入或升级做完后的客观验收：目标里的检查都通过、原有文件只加不改、清单文件都在、
      没有清单外的多余文件（知识库换目录的按 wiki_root 映射对照）、接入记录写了来源提交号、
      回退命令没有 rm、规则同步钩子已合并。基础接入能不能报通过，以它为准。升级后加 --base <旧版>，
      核对 AGENTS.md 这类合并文件删掉的行都来自旧版工作流，项目自己写的一行没少。
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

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
    problems += carried_mentions_source_only(root, data, files)
    for item in problems:
        print("FAIL: " + item)
    if not problems:
        print("OK: 本仓 %d 个文件都在接入清单里归了类，带进项目的文件没有本仓专属的说法" % len(files))
    return 1 if problems else 0


# 会带进接入项目的文件里不能出现的说法：接入项目里没有这一节。
SOURCE_ONLY_WORDS = ("本仓库验证",)
MD_LINK = re.compile(r"\]\(([^)#\s]+)")


def carried_mentions_source_only(root: Path, data: dict, files: list) -> list:
    """带进项目的文件不许提只属于本仓的东西，否则接入项目里会有指向不存在内容的话。"""
    copy, _ = collect(data, list(data["parts"]), files)
    skip = data.get("source_only", [])
    found = []
    for name in copy:
        try:
            text = (root / name).read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for word in SOURCE_ONLY_WORDS:
            if word in text:
                found.append("%s 提到「%s」：接入项目里没有，改成项目里也成立的说法" % (name, word))
        for link in MD_LINK.findall(text):
            if link.startswith(("http://", "https://", "mailto:")):
                continue
            dest = (root / name).parent.joinpath(link).resolve()
            try:
                rel = dest.relative_to(root).as_posix()
            except ValueError:
                continue
            if any(covers(s, rel) for s in skip):
                found.append("%s 链接到只属于本仓的 %s：接入项目里没有这个文件" % (name, rel))
    return found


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


def merge_three(target_text: bytes, old_text: bytes, new_text: bytes):
    """三方合并，返回 (冲突块数, 合并结果)；冲突块数为 -1 表示没法按文本合并。"""
    with tempfile.TemporaryDirectory() as tmp:
        paths = []
        for name, data in (("target", target_text), ("old", old_text), ("new", new_text)):
            path = Path(tmp) / name
            path.write_bytes(data)
            paths.append(str(path))
        done = subprocess.run(["git", "merge-file", "-p"] + paths, capture_output=True)
        if done.returncode < 0 or b"\0" in new_text:
            return -1, b""
        return done.returncode, done.stdout


def git_blob(root: Path, commit: str, name: str):
    done = subprocess.run(["git", "show", "%s:%s" % (commit, name)], cwd=root, capture_output=True)
    return done.stdout if done.returncode == 0 else None


def upgrade(root: Path, data: dict, parts: list, target: Path, base: str, apply: bool) -> int:
    target = target.resolve()
    if target == root or root in target.parents or not target.is_dir():
        print("目标不对：%s（要是存在的目录，而且不是来源仓库本身）" % target)
        return 2
    check = subprocess.run(["git", "rev-parse", "--verify", "--quiet", base + "^{commit}"], cwd=root,
                           capture_output=True, text=True)
    if check.returncode != 0:
        print("旧版提交不存在：%s" % base)
        return 2
    files = [f for f in tracked(root) if (root / f).is_file()]
    copy, copy_as = collect(data, parts, files)
    pairs = [(f, f) for f in copy] + list(copy_as.items())
    groups = {k: [] for k in ("已是新版", "上游没改", "已含上游改动", "能直接更新", "可自动合并", "有冲突",
                              "项目内容不动", "新增", "目标没有但旧版有")}
    actions = []
    for src, dst in pairs:
        new = (root / src).read_bytes()
        old = git_blob(root, base, src)
        local = target / dst
        if not local.is_file():
            if old is None:
                groups["新增"].append(dst)
                actions.append((dst, new))
            else:
                groups["目标没有但旧版有"].append(dst)
            continue
        mine = local.read_bytes()
        if mine == new:
            groups["已是新版"].append(dst)
        elif old is not None and mine == old:
            groups["能直接更新"].append(dst)
            actions.append((dst, new))
        elif old is not None and old == new:
            groups["上游没改"].append(dst)
        elif project_owned(dst):
            groups["项目内容不动"].append(dst)
        elif old is None:
            groups["有冲突"].append("%s（旧版没有这个文件，只能两方比较）" % dst)
        else:
            count, merged = merge_three(mine, old, new)
            if count == 0 and merged == mine:
                groups["已含上游改动"].append(dst)
            elif count == 0:
                groups["可自动合并"].append(dst)
                actions.append((dst, merged))
            elif count < 0:
                groups["有冲突"].append("%s（不是文本，没法自动合并）" % dst)
            else:
                groups["有冲突"].append("%s（%d 个冲突块）" % (dst, count))
    new_set = {dst for _, dst in pairs}
    skip = data.get("source_only", [])
    old_tree = subprocess.run(["git", "ls-tree", "-r", "--name-only", "-z", base], cwd=root, capture_output=True,
                              check=True).stdout.decode("utf-8").split("\0")
    dropped = [f for f in old_tree if f and f.startswith(GUESS_PREFIXES) and not f.startswith(GUESS_SKIP)
               and f not in new_set and not any(covers(s, f) for s in skip) and (target / f).is_file()]
    print("# 升级计划：%s -> 当前，部分：%s" % (base, "、".join(parts)))
    notes = {
        "已是新版": "不用动",
        "上游没改": "目标自己改过，上游这段时间没改，不用动",
        "已含上游改动": "目标保留了自己的改动，上游的改动也已经在里面，不用动",
        "项目内容不动": "项目自己的配置或 Wiki 内容，目标改过、上游也改了；不合并，只把上游的变化告诉用户",
        "能直接更新": "目标和旧版逐字相同，换成新版",
        "可自动合并": "目标改过，三方合并没有冲突块",
        "有冲突": "要逐个看两边各改了什么再定",
        "新增": "新版清单里有、目标和旧版都没有",
        "目标没有但旧版有": "当初没带或后来删了，问用户要不要补",
    }
    for name, items in groups.items():
        print("\n## %s（%d）：%s" % (name, len(items), notes[name]))
        for item in items:
            print(item)
    print("\n## 新版不再带（%d）：旧版有、目标里还在、新版清单里没有，确认目标没有地方引用后再删" % len(dropped))
    for item in dropped:
        print(item)
    print("\n## 要手动合并的文件（不在上面）")
    hooks_json = ""
    for path, how in collect_merge(data, parts).items():
        state = "目标有" if (target / path).exists() else "目标没有"
        extra = ""
        if path == "AGENTS.md" and (target / path).is_file():
            text = (target / path).read_text(encoding="utf-8", errors="replace")
            extra = "；规则表标记 %s" % ("已有" if "agent-rules:start" in text else "没有，按新版加上成对的 agent-rules 标记后再 sync")
        if path == ".gitignore":
            have = set((target / path).read_text(encoding="utf-8", errors="replace").splitlines()) if (target / path).is_file() else set()
            lines = [l for name in parts for l in data["parts"][name].get("gitignore", [])]
            missing = [l for l in lines if l not in have]
            extra = "；还缺 %d 行：%s" % (len(missing), " ".join(missing)) if missing else "；需要的行都有"
        if path == ".claude/settings.json":
            text = (target / path).read_text(encoding="utf-8", errors="replace") if (target / path).is_file() else ""
            hooks = [h["command"] for name in parts for groups_ in data["parts"][name].get("claude_hooks", {}).values()
                     for g in groups_ for h in g["hooks"]]
            missing = [h for h in hooks if json.dumps(h)[1:-1] not in text and h not in text]
            extra = "；还缺 %d 条钩子，原文见下" % len(missing) if missing else "；需要的钩子都有"
            if missing:
                wanted = {}
                for name in parts:
                    for event, groups_ in data["parts"][name].get("claude_hooks", {}).items():
                        for g in groups_:
                            if any(h["command"] in missing for h in g["hooks"]):
                                wanted.setdefault(event, []).append(g)
                hooks_json = json.dumps({"hooks": wanted}, ensure_ascii=False, indent=2)
        print("%s（%s%s）：%s" % (path, state, extra, how))
        if path == ".claude/settings.json" and hooks_json:
            print("照抄下面的钩子合并进去，不要自己改写事件名和命令：")
            print(hooks_json)
    for name in parts:
        for path, how in data["parts"][name].get("generate", {}).items():
            print("生成 %s：%s" % (path, how))
    if apply:
        for dst, content in actions:
            (target / dst).parent.mkdir(parents=True, exist_ok=True)
            (target / dst).write_bytes(content)
        print("\n已落地「能直接更新」「可自动合并」「新增」共 %d 个文件；有冲突、目标没有但旧版有、新版不再带、"
              "要手动合并的都没动。" % len(actions))
    return 0


# 项目自己的配置和知识：目标改过就不合并上游，只提示。Wiki 模板和 schema 仍按工作流文件升级。
PROJECT_OWNED = ("workflow/config.json",)


def project_owned(path: str) -> bool:
    if path in PROJECT_OWNED:
        return True
    return path.startswith("wiki/") and not path.startswith("wiki/templates/")


def collect_merge(data: dict, parts: list) -> dict:
    merge = {}
    for name in parts:
        merge.update(data["parts"][name].get("merge", {}))
    return merge


def run_in(target: Path, *cmd):
    done = subprocess.run(list(cmd), cwd=target, text=True, capture_output=True)
    return done.returncode, (done.stdout + done.stderr).strip()


def verify(root: Path, data: dict, parts: list, target: Path, base=None) -> int:
    """接入后的客观验收：结果只看命令和文件，不看 Agent 怎么说。"""
    target = target.resolve()
    if target == root or root in target.parents or not (target / "workflow/config.json").is_file():
        print("目标不对：%s（要是已经接入、有 workflow/config.json 的项目，而且不是来源仓库本身）" % target)
        return 2
    fails, notes = [], []
    config = json.loads((target / "workflow/config.json").read_text(encoding="utf-8"))
    wiki_root = (config.get("wiki_root") or "wiki").strip("/")
    packs = config.get("packs") or []

    checks = [("lint-agent-docs", ["bash", "workflow/scripts/audit/lint-agent-docs.sh"])]
    if "wiki" in packs:
        checks += [(name, ["bash", "workflow/scripts/wiki/%s.sh" % name])
                   for name in ("lint-wiki-format", "lint-wiki-index", "lint-wiki-symptoms")]
    else:
        fails.append("workflow/config.json 的 packs 里没有 wiki：Wiki 是必需能力，不能关掉")
    if "dashboard" in parts:
        checks.append(("看板", ["python3", "workflow/dashboard/build-workflow-page.py", "--check"]))
    page = target / "workflow/dashboard/index.html"
    if "dashboard" in parts and page.is_file():
        left = sorted(set(re.findall(r"__[A-Z][A-Z0-9_]*__", page.read_text(encoding="utf-8", errors="replace"))))
        if left:
            fails.append("看板 index.html 里还有没替换的占位符 %s：模板用了生成脚本不认识的占位符" % "、".join(left))
    # 用来源里最新的入口检查再查一遍：目标里的副本可能还是旧版，查不出新版才有的问题。
    checks.append(("入口检查（来源最新版）",
                   ["python3", str(root / "workflow/scripts/audit/lint-agent-entry.py"), "--root", str(target)]))
    for name, cmd in checks:
        code, out = run_in(target, *cmd)
        if code != 0:
            bad = [l for l in out.splitlines() if "FAIL" in l or "differs" in l][:5] or out.splitlines()[-3:]
            fails.append("%s 没通过：%s" % (name, " | ".join(bad)))

    files = [f for f in tracked(root) if (root / f).is_file()]
    copy, copy_as = collect(data, parts, files)
    mapped = wiki_root != "wiki"
    expected = set(copy_as.values())
    for f in copy:
        dst = wiki_root + f[len("wiki"):] if mapped and f.startswith("wiki/") else f
        expected.add(dst)
        if not (target / dst).is_file():
            fails.append("清单里的 %s 没带进来" % dst)

    allowed = {"AGENTS.md", "CLAUDE.md"} | set(collect_merge(data, parts))
    generated = [p for name in parts for p in data["parts"][name].get("generate", {})]

    # 基线里已经有工作流，就是升级：工作流文件本来就要改，只有项目自己的文件必须只加不改。
    upgrading = run_in(target, "git", "cat-file", "-e", "HEAD:workflow/config.json")[0] == 0
    code, out = run_in(target, "git", "diff", "--numstat", "HEAD")
    for line in out.splitlines():
        cells = line.split("\t")
        if len(cells) != 3 or cells[1] in ("0", "-"):
            continue
        name = cells[2]
        workflow_file = name in expected or any(covers(g, name) for g in generated)
        if upgrading and workflow_file:
            continue
        if upgrading and name in allowed:
            if not base:
                notes.append("升级改了 %s（删 %s 行）：加 --base <旧版> 再跑，核对删掉的都是旧版工作流内容" % (name, cells[1]))
                continue
            old_lines = set((git_blob(root, base, name) or b"").decode("utf-8", "replace").splitlines())
            record = target / ".local/knowtrail/adoption.md"
            record_text = record.read_text(encoding="utf-8", errors="replace") if record.is_file() else ""
            diff = run_in(target, "git", "diff", "-U0", "HEAD", "--", name)[1]
            for removed in diff.splitlines():
                if not removed.startswith("-") or removed.startswith("---"):
                    continue
                line = removed[1:]
                if not line.strip() or line in old_lines or line.strip() in record_text:
                    continue
                fails.append("%s 删了旧版工作流里没有的一行（像是项目自己写的）：「%s」。恢复它；确是接入时改写的"
                             "工作流文字，就把这一行原文写进接入记录并说明" % (name, line.strip()[:80]))
            continue
        fails.append("原有文件 %s 删改了 %s 行：合并只能加行" % (name, cells[1]))
    code, out = run_in(target, "git", "ls-files", "-o", "--exclude-standard", "-z")
    for f in out.split("\0"):
        if not f or f in expected or f in allowed or f.startswith(".local/"):
            continue
        if any(covers(g, f) for g in generated):
            continue
        fails.append("清单外多出 %s：删掉，或者在接入记录里说明为什么要它" % f)

    record = target / ".local/knowtrail/adoption.md"
    if not record.is_file():
        fails.append("没有接入记录 .local/knowtrail/adoption.md")
    else:
        text = record.read_text(encoding="utf-8", errors="replace")
        found = False
        for word in set(re.findall(r"\b[0-9a-f]{7,40}\b", text)):
            if subprocess.run(["git", "cat-file", "-e", word + "^{commit}"], cwd=root, capture_output=True).returncode == 0:
                found = True
                break
        if not found:
            fails.append("接入记录里没有来源仓库的提交号：以后升级要靠它找旧版")
        if re.search(r"(^|[\s;&|`])rm\s+-", text, re.M):
            fails.append("接入记录里的回退命令用了 rm：改成 git clean -fd -- <新增路径> 和 git checkout -- <合并过的文件>")

    hooks = [h["command"] for name in parts for g in data["parts"][name].get("claude_hooks", {}).values()
             for item in g for h in item["hooks"]]
    settings = target / ".claude/settings.json"
    text = settings.read_text(encoding="utf-8", errors="replace") if settings.is_file() else ""
    missing = [h for h in hooks if json.dumps(h)[1:-1] not in text]
    if missing:
        fails.append(".claude/settings.json 还缺 %d 条规则同步钩子" % len(missing))

    for item in notes:
        print("NOTE: " + item)
    for item in fails:
        print("FAIL: " + item)
    if fails:
        print("基础接入自动检查：未通过（%d 项）。修好再报通过；修不了的，基础接入写「部分」并逐条列出。" % len(fails))
        return 1
    print("基础接入自动检查：通过（%s）" % "、".join(name for name, _ in checks))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=ROOT)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--check", action="store_true")
    group.add_argument("--list", metavar="部分")
    group.add_argument("--guess-base", type=Path, metavar="目标项目")
    parser.add_argument("--copy-to", type=Path, metavar="目标项目")
    parser.add_argument("--upgrade", type=Path, metavar="目标项目")
    parser.add_argument("--base", metavar="旧版提交")
    parser.add_argument("--verify", type=Path, metavar="目标项目")
    # --base 也给 --verify 用：升级时核对合并文件删掉的行都来自旧版工作流。
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--except", dest="excepts", default="", metavar="路径",
                        help="逗号分隔；适配时映射到别处、不按原位置带的文件或目录")
    args = parser.parse_args()
    if (args.copy_to or args.excepts or args.upgrade or args.verify) and not args.list:
        parser.error("--copy-to、--except、--upgrade、--verify 要和 --list 一起用")
    if (args.upgrade and not args.base) or (args.base and not (args.upgrade or args.verify)) \
            or (args.apply and not args.upgrade):
        parser.error("--upgrade 要配 --base；--base 只能和 --upgrade、--verify 一起用；--apply 只能和 --upgrade 一起用")
    if args.upgrade and args.copy_to:
        parser.error("--upgrade 和 --copy-to 不能一起用")
    root = args.root.resolve()
    if args.guess_base:
        return guess_base(root, args.guess_base)
    if args.check:
        return check(root)
    excepts = [e.strip() for e in args.excepts.split(",") if e.strip()]
    if args.verify:
        parts = [p.strip() for p in args.list.split(",") if p.strip()]
        data = load(root)
        return verify(root, data, parts, args.verify, args.base)
    if args.upgrade:
        parts = [p.strip() for p in args.list.split(",") if p.strip()]
        data = load(root)
        unknown = [p for p in parts if p not in data["parts"]]
        if unknown:
            print("没有这个部分：%s" % "、".join(unknown))
            return 2
        data["source_only"] = list(data.get("source_only", [])) + [
            e.rstrip("/") + "/" if (root / e).is_dir() else e for e in excepts]
        return upgrade(root, data, parts, args.upgrade, args.base, args.apply)
    return listing(root, [p.strip() for p in args.list.split(",") if p.strip()], args.copy_to, excepts)


if __name__ == "__main__":
    sys.exit(main())
