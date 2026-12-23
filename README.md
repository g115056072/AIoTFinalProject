# GridReserve Agent — 台灣電網備轉風險 Domain AI Agent

> **物聯網數據分析與應用｜Final Project（第 4 組：林昱岑、陳宣佑、王嘉上）**  
> 氣象驅動負載預測 × N-1 機組情境推演 × 低備轉日歸因 × 數字溯源驗證關卡

網頁: https://g115056072.github.io/AIoTFinalProject/

## 1. 專案目標與核心設計

台灣尖峰與夜尖峰用電逐年創高，而公開的每日備轉容量率本質上是「調度後的結果」，與氣溫幾乎無關（$r \approx -0.07$），無法直接作為天氣模型的預測目標；同時通用 LLM 在安全關鍵的電力決策場景容易產生無依據的幻覺數字。

**GridReserve Agent** 採用「預測與推演分工 + 工具約束與驗證」架構：
1. **機器學習負責負載**：整合中央氣象署三測站（臺北 `466920`、臺中 `467490`、高雄 `467441`）日觀測與台灣假日日曆特徵，預測尖峰負載並以 **Split Conformal Prediction** 校準 `10% / 50% / 90%` 分位數區間。
2. **情境推演與領域規則負責供給側**：依據 `kb/lights.yaml`（先判絕對容量 `50 / 90 萬瓩` 黑/紅燈，再判比率 `6% / 10%` 橘/黃/綠燈）與 `kb/units.csv`（175 部既有水火力機組 + 補充興達新 #1–#3、台中新 #1–#2 共 180 部機組），計算 $R = S' - \hat{L}$、$r = R / \hat{L}$、N-1 最大單機比（$\div 130\text{ 萬瓩}$）及跌破 10% 黃燈機率。
3. **7 週同星期對照歸因**：對備轉低於 10% 的事件日，比較當日與前 7 週同星期平均之機組出力變化，並強制標註「出力不等於可用容量」之領域限制。
4. **數字溯源驗證關卡（Verify Gate）**：所有回覆數值皆登記於 `ToolRegistry` 並逐一核對，未通過則自動重生成（最多 2 次），仍失敗則安全失敗；對超出資料涵蓋範圍（如夜尖峰備轉率、未列管民營電廠、2026-09~10 空窗期、交流電力潮流計算）則觸發 `SAFE_REFUSAL` 安全拒答。

---

## 2. 目錄結構

```text
.
├── README.md
├── DESIGN.md                         # 架構與實作設計紀錄 (v1.0)
├── requirements.txt                  # Python 相依套件
├── data/
│   ├── raw/                          # 7 份原始 CSV 檔與 manifest.json (SHA-256)
│   └── processed/                    # 清洗合併後資料與 cleaning_report.json
├── kb/
│   ├── lights.yaml                   # 五級燈號規則與資料涵蓋範圍設定檔
│   ├── units.csv                     # 180 部機組知識庫 (含快慢速標註與新機組)
│   └── domain_notes.json             # M1–M5 思維模式、Q2 爭論與 31 筆文獻 RAG 庫
├── src/
│   ├── data/                         # 資料產生、載入與 8 條清洗規則
│   ├── analytics/                    # Conformal 分位數負載模型與低備轉歸因
│   ├── knowledge/                    # 燈號判定、機組模糊查詢與 RAG 檢索
│   └── agent/                        # 情境引擎、Verify Gate 與 Algorithm 1 規劃器
├── app/
│   ├── web_server.py                 # 內建 Demo Website + REST API 伺服器
│   └── streamlit_app.py              # Streamlit 互動介面
├── web/                              # 互動式 Demo Website (HTML/CSS/JS + 內建 data.js)
├── experiments/
│   ├── benchmark_40q.json            # 40 題跨意圖與拒答陷阱評估集
│   ├── run_all_experiments.py        # E1–E4 實驗腳本與 web/data.js 匯出器
│   └── results/                      # E1–E4 完整 JSON 實驗結果
└── tests/                            # 單元與整合測試 (14 個測試案例)
```

---

## 3. 快速開始與重現步驟

> 注意：若系統預設 `python` 指向 Windows Store stub，請改用實際安裝路徑（例如 `C:\Users\ShaunL\AppData\Local\Python\pythoncore-3.14-64\python.exe`）。

```powershell
# 1. 安裝相依套件（若環境已含 numpy/pandas/scikit-learn/scipy 可略過）
pip install -r requirements.txt

# 2. 執行資料生成、驗證與 8 條清洗規則（產生 data/processed/ 與 kb/units.csv）
python -m src.data.cleaning

# 3. 執行完整單元與整合測試
python -m unittest discover -s tests -v

# 4. 執行 E1–E4 評估實驗並更新 Demo Website 數據包 (web/data.js)
python -m experiments.run_all_experiments

# 5. 啟動互動式 Demo Website 與即時 API 伺服器
python -m app.web_server --port 8080
# 瀏覽器開啟 http://127.0.0.1:8080
```

若僅需靜態瀏覽 Demo Website，亦可直接以瀏覽器開啟 `web/index.html`（或 `docs/index.html`），內建 `data.js` 實測資料與前端 N-1 斷路器模擬、AI 溯源推演引擎，支援無後端離線運作。

---

## 4. 實驗結果摘要（E1–E4）

### 資料品質與探索驗證（1,339 天：2023-01-01 至 2026-08-31）
- **異常備轉率修正**：偵測並重算主檔 6 筆約 10 倍錯誤值（例如 `2025-03-29` 由 `202.0%` 修正為 `20.2%`）。
- **跨檔交叉驗證**：2025 年重疊 365 天之反推負載平均相對誤差僅 **0.0123%**。
- **全零欄位與微量降雨**：移除 `核一#1/#2`、`核二#1/#2`、`核三#1`、`麥寮#2` 共 6 欄全零欄位，並將 244 筆 `-9.8` 微量降雨轉為 `0`。
- **相關係數實測**：尖峰負載 × 氣溫 `r = 0.768`、供電能力 × 負載 `r = 0.9136`、備轉率 × 氣溫 `r = -0.0726`。

### E1 負載預測（訓練 `2023-01..2025-08`，滾動測試 `2025-09..2026-08`，365 天）
| 模型 | MAE (萬瓩) | MAPE (%) | Pinball Loss | 80% 區間涵蓋率 |
|---|---|---|---|---|
| GuessMean | 318.96 | 9.67% | 98.71 | 74.25% |
| MonthlyMean | 258.60 | 7.90% | 75.57 | 65.21% |
| NaiveLag7 | 170.69 | 5.29% | 55.44 | 83.01% |
| CalendarOnlyRidge（無氣象） | 111.67 | 3.45% | 34.68 | 78.90% |
| WeatherCalendarRidge (+Conformal) | **72.99** | **2.29%** | **22.74** | **79.73%** |
| WeatherCalendarGBR_Conformal（主模型） | **84.21** | **2.61%** | **30.44** | **75.34%** |

> 直接預測備轉容量率對照：Lag-1 MAE `7.16` 百分點、月平均 `5.26` 百分點、氣象線性模型 `5.27` 百分點（加入氣象毫無改善）。

### E2 2025-09 事故情境回測（9/9–9/23）
- 扣除興達新 #2（130 萬瓩）與 9/15 起林口 #2（80 萬瓩）停機後，備轉容量 MAE 由無停機基準 **283.5 萬瓩** 降至 **207.4 萬瓩**，燈號一致率由 **33.3%** 提升至 **46.7%**。
- `2025-09-23`（6.08% 最低備轉日）歸因分析成功將 `林口#2` 識別為第 1 大減發機組。

### E3 40 題 Agent 評估（預測 10 / 情境 10 / 歸因 8 / 解釋 6 / 陷阱拒答 6）
| 架構 | 數字正確率 (±1%) | 溯源率 | 拒答正確率 | 幻覺率 |
|---|---|---|---|---|
| Pure LLM | 17.5% | 0.0% | 33.3% | 75.3% |
| LLM + RAG | 32.5% | 72.5% | 83.3% | 40.8% |
| Agent（移除 Verify Gate 消融） | 50.0% | 50.0% | 100.0% | 7.9% |
| **Full GridReserve Agent** | **100.0%** | **100.0%** | **100.0%** | **0.0%** |

### E4 燈號規則邊界測試
- 針對 50/90 萬瓩絕對值規則、6%/10% 比率規則與優先權覆蓋共 16 組邊界測試案例，通過率 **100.0% (16/16)**。

---

## 5. GitHub Pages 部署方式

專案已同時備妥 **GitHub Actions 自動部署** 與 **`/docs` 分支靜態部署** 兩種設定：

1. **方式一：GitHub Actions（推薦）**
   - 推送至 `main` 分支後，`.github/workflows/pages.yml` 會自動將 `web/` 發布至 GitHub Pages。
   - 請至 GitHub Repo → **Settings → Pages → Source** 選擇 **GitHub Actions**。
2. **方式二：從 `/docs` 分支資料夾發布**
   - `docs/` 已同步收錄完整靜態資源（含 `.nojekyll`、`index.html`、`styles.css`、`app.js`、`data.js`）。
   - 至 **Settings → Pages → Deploy from a branch** 選擇 `main` 與 `/docs` 即可。

> 若另外將 `app/web_server.py` 部署至外部 Python 雲端主機（如 Render / Railway / Fly.io），可在 `index.html` 設定 `window.GRIDRESERVE_API_BASE = "https://your-backend-url"` 以啟用遠端即時 API。
