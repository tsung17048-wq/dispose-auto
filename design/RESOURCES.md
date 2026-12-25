# 可以直接拿來用的開源面板元件（2026-12-21 查）

結論：**外觀用我們自己的 panel.css（版型 A–F）**，功能上缺的才借開源套件。
現成的「後台儀表板模板」（Tabler、AdminLTE、Tremor、shadcn 類）都是圓角卡片＋大數字＋留白，正是 AI 味的來源，不建議整套拿來用。

版本與授權由 npm registry 查得。

## 表格（主角，最值得借）

| 套件 | 授權 | 版本 | 適合 | 備註 |
|---|---|---|---|---|
| Tabulator (`tabulator-tables`) | MIT | 6.7.1 | **首選**。單一 JS/CSS 檔、不用打包；凍結欄、多欄排序、篩選、分組、匯出 Excel/CSV | 可套我們的 CSS 變數 |
| AG Grid Community (`ag-grid-community`) | MIT | 37.0.0 | 上千列、欄位很多、要像券商報價表 | 較重；內建緊湊主題很像金融終端 |
| FINOS Perspective (`@finos/perspective`) | Apache-2.0 | 3.8.0 | 樞紐分析、即時串流、大量資料（摩根大通開源給交易台用） | WebAssembly，最重；做統計研究頁才用 |
| Grid.js (`gridjs`) | MIT | 6.2.0 | 小表格、輕量 | 功能少 |

## 圖表

| 套件 | 授權 | 版本 | 適合 | 備註 |
|---|---|---|---|---|
| TradingView Lightweight Charts (`lightweight-charts`) | Apache-2.0 | 5.4.0 | **K 線首選**，和 TradingView 同手感、很輕 | 授權要求頁面保留 TradingView 標示（預設會顯示小 logo） |
| KLineChart (`klinecharts`) | Apache-2.0 | 10.1.1 | K 線＋內建技術指標（MA、MACD、KD…） | 中文社群做的，指標比上面多 |
| uPlot (`uplot`) | MIT | 1.6.32 | 時間序列折線、很小很快 | 適合振幅走勢、配對價差 |
| Apache ECharts (`echarts`) | Apache-2.0 | 6.1.0 | 熱力圖、日曆圖、分布圖 | 功能最多；預設樣式要關掉漸層動畫 |

## 純外觀參考（MIT）

- `terminal.css` 0.7.5：終端機風，和版型 C 類似，可參考字級與間距。
- `98.css` 0.1.21：Windows 98 復古風，好玩但不適合看盤。

## 建議組合

- 處置雷達：panel.css 版型 + Tabulator（主表、處置中表）+ Lightweight Charts（點列看 K 線、標進處置價）
- 配對儀表板：panel.css + uPlot（價差走勢）
- 振幅日曆：panel.css 的日曆格即可；要月熱力圖再用 ECharts
