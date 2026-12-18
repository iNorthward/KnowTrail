#!/bin/sh
# 把本目录下的技能（目前是 kt）链接到各工具的用户级技能目录，并把本仓库记为 kt 的 KnowTrail 来源。
# Claude Code 和 Grok 读 ~/.claude/skills，Codex 读 ~/.agents/skills，Cursor 读 ~/.cursor/skills。
# 重复执行没有副作用；仓库换了位置，在新位置再执行一次即可。
set -e
HERE=$(cd "$(dirname "$0")" && pwd -P)
REPO=$(cd "$HERE/.." && pwd -P)
for skill in "$HERE"/*/; do
  name=$(basename "$skill")
  [ -f "$skill/SKILL.md" ] || continue
  for dir in "$HOME/.claude/skills" "$HOME/.agents/skills" "$HOME/.cursor/skills"; do
    mkdir -p "$dir"
    target="$dir/$name"
    if [ -e "$target" ] && [ ! -L "$target" ]; then
      echo "跳过 ${target}：已有同名的真实目录，请先手动处理"; continue
    fi
    ln -sfn "${skill%/}" "$target"
    echo "已链接 $target"
  done
done
mkdir -p "$HOME/.kt"
old=$(cat "$HOME/.kt/来源.md" 2>/dev/null || true)
if [ "$old" != "$REPO" ]; then
  printf '%s\n' "$REPO" > "$HOME/.kt/来源.md"
  if [ -n "$old" ]; then echo "已把 ~/.kt/来源.md 从 $old 改成 $REPO"; else echo "已写入 ~/.kt/来源.md：${REPO}"; fi
fi
echo "装好了。在要接入的 Java 项目里打开 Claude Code、Codex、Cursor 或 Grok，输入 /kt 接入（Codex 写 \$kt 接入）。"
