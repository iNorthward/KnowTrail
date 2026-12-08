#!/usr/bin/env bash
# 待沉淀收件箱：同类 slug ≥2 或积压过多、过久则 WARN（不阻断、不定级）。
# 用法：workflow/scripts/wiki/check-precipitate.sh
set -euo pipefail

# shellcheck source=_common.sh
source "$(dirname "$0")/../lib/_common.sh"
cd "$ROOT"
workflow_has_pack wiki || { echo "SKIP: wiki pack 未启用"; exit 0; }

INBOX="$WORKFLOW_WIKI_ROOT/common/weekly-summary.md"

echo "== check-precipitate =="
echo "ASK: 交付说明里写明「沉淀：有/无」和依据。有用户纠正或规则/脚本拦不住的险些写错时追加 §待沉淀（同类：slug，不定级）；模块 Wiki 已写明的不重复追加"

if [ ! -f "$INBOX" ]; then
  echo "PRECIPITATE_WARN=no"
  echo "PRECIPITATE_BACKLOG=no"
  exit 0
fi

# 待沉淀积压：达到 5 条，或最早一条超过 14 天，就提醒用户处理（只提醒，不阻断、不定级）。
backlog="$(python3 - "$INBOX" <<'PY'
import datetime
import re
import sys

dates, inside = [], False
for line in open(sys.argv[1], encoding="utf-8"):
    if line.startswith("## "):
        inside = line.startswith("## 待沉淀")
        continue
    match = re.match(r"- (\d{4}-\d{2}-\d{2})：", line) if inside else None
    if match:
        dates.append(match.group(1))
if dates:
    oldest = min(dates)
    age = (datetime.date.today() - datetime.date.fromisoformat(oldest)).days
    if len(dates) >= 5 or age > 14:
        print("%d条,最早%s,已%d天" % (len(dates), oldest, age))
PY
)"
if [ -n "$backlog" ]; then
  echo "WARN: 待沉淀积压 ${backlog}，会话结束须提醒用户处理（整理进模块 Wiki 或规则，仍不定级）"
fi

slugs="$(awk '
  /^## 待沉淀/ { p=1; next }
  /^## / { p=0 }
  p && $0 !~ /<!--/ { print }
' "$INBOX" | sed -n 's/.*同类：\([A-Za-z0-9_-][A-Za-z0-9_-]*\).*/\1/p')"

WARN=no
if [ -n "$slugs" ]; then
  while IFS= read -r slug; do
    [ -z "$slug" ] && continue
    n="$(printf '%s\n' "$slugs" | grep -cx "$slug" || true)"
    if [ "${n:-0}" -ge 2 ]; then
      echo "WARN: 同类「${slug}」已 ${n} 条未评估，会话结束须警示用户处理（仍不定级）"
      WARN=yes
    fi
  done < <(printf '%s\n' "$slugs" | sort -u)
fi

echo "PRECIPITATE_WARN=$WARN"
echo "PRECIPITATE_BACKLOG=${backlog:-no}"
exit 0
