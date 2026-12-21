#!/bin/bash
# 把兩個 App 組成 GitHub Pages 網站：/radar/ 處置雷達、/pairs/ 配對儀表板
set -euo pipefail
rm -rf _site; mkdir -p _site/radar _site/pairs
cp dispose/ui/index.html dispose/data/app/data.json _site/radar/
cp dispose_pairs/ui/index.html dispose_pairs/data/data.json _site/pairs/
cat > _site/index.html <<'H'
<!DOCTYPE html><html lang="zh-Hant"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>處置工具</title><body style="font:17px/1.6 system-ui;max-width:640px;margin:40px auto;padding:0 16px">
<h1>處置工具</h1><ul><li><a href="radar/">處置雷達</a></li><li><a href="pairs/">處置配對儀表板</a></li></ul>
<p style="color:#666">每個交易日晚上約 8 點半由 GitHub 自動更新，只用證交所、櫃買中心、期交所官方資料。</p></body></html>
H
date "+built %F %T" > _site/built.txt
