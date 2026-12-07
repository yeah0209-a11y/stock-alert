#!/bin/bash
# 安全存檔:先把這次抓的檔案備份,同步到最新的 main,只補上原本沒有的檔案,再推送(避免和每晚流程衝突)
# 用法: bash scripts_save.sh <資料夾> "<訊息>"
set -e
DIR="$1"; MSG="$2"
git config user.name "stock-alert-bot"; git config user.email "actions@users.noreply.github.com"
rm -rf /tmp/bk && mkdir -p /tmp/bk && cp -r "$DIR" /tmp/bk/
for i in 1 2 3 4 5 6; do
  git fetch -q origin main && git reset -q --hard origin/main
  mkdir -p "$DIR"
  cp -rn /tmp/bk/$(basename "$DIR")/. "$DIR"/ 2>/dev/null || true
  if [ -f /tmp/bk/$(basename "$DIR")/_nodata.txt ]; then
    cat /tmp/bk/$(basename "$DIR")/_nodata.txt "$DIR/_nodata.txt" 2>/dev/null | sort -u > /tmp/nd && mv /tmp/nd "$DIR/_nodata.txt"
  fi
  git add "$DIR"
  git diff --cached --quiet && exit 0
  git commit -q -m "$MSG"
  git push -q && exit 0
  sleep 20
done
exit 1
