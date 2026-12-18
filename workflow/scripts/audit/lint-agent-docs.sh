#!/usr/bin/env bash
# 禁止在 Agent 入口文档中要求用户手动运行 额外命令或脚本；核对 AGENTS.md 规则表、.claude/rules 与 .mdc 原稿一致，agent-gate 副本与锁文件一致，钩子和入口提到的文件都存在
set -euo pipefail

# shellcheck source=_common.sh
source "$(dirname "$0")/../lib/_common.sh"
cd "$ROOT"

FAIL=0

check_file() {
  local f="$1"
  [ -f "$f" ] || return 0
  local hits
  hits="$(rg -n '请你运行|用户.*运行 workflow/scripts|手动 @ 引用' "$f" 2>/dev/null || true)"
  if [ -n "$hits" ]; then
    echo "FAIL: $f 含面向用户的 Agent 操作指引："
    echo "$hits" | sed 's/^/  /'
    FAIL=1
  fi
}

echo "== lint-agent-docs（用户零操作）=="

for f in \
  AGENTS.md \
  "$WORKFLOW_WIKI_ROOT/README.md" \
  "$WORKFLOW_WIKI_ROOT/index.md" \
  CLAUDE.md \
  "workflow/task-start.md" \
  "workflow/guides/agent-essentials.md" \
  "workflow/guides/task-routing.md"; do
  check_file "$f"
done

if [ -f AGENTS.md ]; then
  size="$(wc -c < AGENTS.md | tr -d ' ')"
  if [ "$size" -gt 32768 ]; then
    echo "FAIL: AGENTS.md ${size} 字节，超过 Codex 默认读取上限 32768，超出部分不会进入上下文"
    FAIL=1
  fi
  # 规则表和 .claude/rules 都由 .mdc 生成：漏同步、手改生成文件或手写规则都在这里失败。
  if ! python3 "$AGENT_DIR/rules/agent_rules.py" sync --check; then
    FAIL=1
  fi
fi

# agent-gate 是上游副本：被改动、缺文件或没有锁文件都失败；项目没带 agent-gate 时跳过。
if ! python3 "$AGENT_DIR/audit/agent-gate-vendor.py"; then
  FAIL=1
fi

# 钩子调用的脚本、入口提到的路径要真有；没装门禁时不留门禁的锁文件和说法。
if ! python3 "$AGENT_DIR/audit/lint-agent-entry.py" --root "$ROOT"; then
  FAIL=1
fi

if [ ! -f CLAUDE.md ] || ! rg -q '^@AGENTS\.md$' CLAUDE.md; then
  echo "FAIL: CLAUDE.md 不存在或未导入 @AGENTS.md，Claude Code 读不到项目约定"
  FAIL=1
fi

if [ "$FAIL" -eq 0 ]; then
  echo "OK: Agent 入口文档无用户手动操作指引，规则入口与 .mdc 原稿一致"
fi

exit "$FAIL"
