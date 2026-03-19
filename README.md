# 台股量化研究系統

台灣股市資料蒐集、整合與量化回測的端到端系統，涵蓋自動化 ETL、排程管理、技術指標計算、策略回測、風險控管與容量分析的完整框架。

## 專案結構

```
.
├── core/
│   ├── config/
│   │   ├── backfill_config.py
│   │   ├── crawler_config.py
│   │   ├── db_config.py
│   │   ├── job_config.py
│   │   └── scheduler_config.py
│   ├── account_code_mapper.py
│   ├── component_factory.py
│   ├── date_utils.py
│   ├── domain_keys.py
│   ├── logger.py
│   ├── schema_manager.py
│   └── utils.py
├── quant/
│   ├── application_layer/
│   ├── backtest_layer/          # FeaturePipeline、SignalPipeline、RiskPipeline、PortfolioConstruction、BacktestEngine
│   ├── data_layer/
│   ├── domain_layer/            # 指標、策略、交易
│   ├── infrastructure/          # 爬蟲 (Crawler) → 轉換器 (Transformer) → 載入器 (Loader)
│   └── risk_layer/              # 風控管理
├── scripts/
│   ├── cli/
│   │   ├── etl_commands.py
│   │   └── ops_commands.py
│   ├── etl/
│   └── ops/
├── main.py
└── .env
```

---

### 核心設計原則

- **嚴格分層**：每層只做一件事，不跨層直接存取
- **No-Lookahead 保證**：所有回測決策僅使用前一個交易日資料，防止前視偏誤
- **Repository Pattern**：資料存取邏輯封裝於 Repository，不洩漏 SQL 細節
- **Strategy Pattern**：ETL 解析策略可依年份切換（財報 2019 前後採不同邏輯）
- **Upsert 冪等性**：所有資料載入均使用 `INSERT ON CONFLICT DO UPDATE`，支援重複執行

---

## 功能概覽

### 資料收集 (ETL)

- 每日個股收盤行情 (TWSE MI_INDEX)
- 三大法人買賣超日報 (TWSE T86)
- 外資及陸資投資持股統計 (TWSE MI_QFIIS)
- 月營收 (MOPS t21sc03)
- 財務報表 — 資產負債表 / 綜合損益表 / 現金流量表 (MOPS t164sb01)
- 市場開休市日期 (TWSE holidaySchedule)

### 回測引擎

- 多策略加權訊號組合 (Signal Pipeline)
- 風險管理覆蓋層 (Risk Pipeline)
- 投資組合模擬 (Portfolio)

---

## 環境設定

### 必要環境變數

建立 `.env` 檔案，填入 PostgreSQL 連線資訊：

```env
POSTGRES_USER=your_user
POSTGRES_PASSWORD=your_password
POSTGRES_HOST=localhost
POSTGRES_PORT=5432
POSTGRES_DB=your_db
```

---

## 資料庫初始化

```bash
make init-db
# 或
python -m scripts.cli.ops_commands init-db
```

所有 Table 均在 `quant/data_layer/models/market_data.py` 定義，使用 SQLAlchemy ORM。需要分區的 Table 均採用 PostgreSQL **Range Partition**（依年度切分），由 `init_db.py` 自動建立。

| Table                    | 說明                                     |
| ------------------------ | ---------------------------------------- |
| `daily_quotes`           | 每日個股收盤行情                         |
| `institutional_daily`    | 三大法人買賣超日報                       |
| `foreign_holdings`       | 外資及陸資持股統計                       |
| `monthly_revenues`       | 月營收彙總                               |
| `financial_statements`   | 財務報表（BS / IS / CF，含合併與個別）   |
| `financial_account_defs` | 會計科目定義表                           |
| `company_basic_info`     | 公司基本資料（代號、名稱、產業別）       |
| `market_indices`         | 大盤指數                                 |
| `daily_market_stats`     | 大盤成交統計（金額/股數/筆數）           |
| `daily_market_breadth`   | 市場廣度（漲跌家數統計）                 |
| `trading_calendar`       | 市場開休市日期                           |
| `research_equity_daily`  | 整合每日個股完整市場資料（含財報 JSONB） |

`research_equity_daily` 是核心整合表，透過 `ResearchTableRepository.refresh_research_table()` 以 SQL LATERAL JOIN 合併上述各表資料，同時處理財報公告日期偏移（防止前視偏誤）與月營收發布時間偏移（每月 10 日前後使用不同月份資料）。

---

## ETL 資料管線

每個 ETL 任務均實作 `IETLJob` 介面，統一的生命週期為：

```
Crawler.fetch_data()  →  Transformer.transform()  →  Loader.load()
```

### 執行方式

```bash
# 每日盤後資料（今日）
make etl-daily
python -m scripts.cli.etl_commands daily-market --days 1

# 財務報表（需指定公司、年度、季度）
make etl-financial CODE=2330 YEAR=2025 SEASON=2
python -m scripts.cli.etl_commands financial --code 2330 --year 2025 --season 2 --type C

# 月營收
make etl-revenue YEAR=2025 MONTH=1
python -m scripts.cli.etl_commands revenue --year 2025 --month 1

# 三大法人（今日）
make etl-institutional
python -m scripts.cli.etl_commands institutional --today

# 外資持股（今日）
make etl-foreign
python -m scripts.cli.etl_commands foreign-holding --days 1

# 市場開休市日期
python -m scripts.cli.etl_commands holiday --year 2025
```

### 各 ETL 說明

**每日盤後 (daily-market)**

- 來源：TWSE MI_INDEX
- 解析表格：個股收盤行情、大盤指數、大盤統計、漲跌家數
- 全部使用 Upsert 寫入

**三大法人 (institutional)**

- 來源：TWSE T86
- 透過 `SchemaRegistry` 動態映射 API 欄位名稱至 `StockField`

**外資持股 (foreign-holding)**

- 來源：TWSE MI_QFIIS
- 動態欄位映射，依 `SchemaRegistry` 中文別名對應索引

**月營收 (revenue)**

- 來源：MOPS CSV (t21sc03*{roc_year}*{month}.csv)
- 分離維度表（`company_basic_info`）與事實表（`monthly_revenues`）
- 自動建立缺失的年份分區表

**財務報表 (financial)**

- 來源：MOPS HTML (t164sb01)
- 支援 2019 年（含）後（有官方代號）與 2019 年前兩種解析策略
- 解析 BS / IS / CF 三張報表
- 以 `AccountCodeMapper` 管理會計科目代號標準化

**休市日期 (holiday)**

- 來源：TWSE holidaySchedule
- 以週末規則、API 公告、DB 成交記錄三層優先序判定交易日
- 寫入整年 365/366 筆記錄至 `trading_calendar`

---

## 排程器

```bash
make scheduler
python -m scripts.cli.ops_commands scheduler
```

使用 APScheduler `BlockingScheduler` + `ProcessPoolExecutor`（max_workers=4，Asia/Taipei 時區）。

各任務排程時間（可在 `scheduler_config.py` 調整）：

| 任務              | 排程時間              |
| ----------------- | --------------------- |
| 每日盤後          | 15:30 / 16:00 / 19:00 |
| 三大法人          | 16:30 / 17:00 / 20:00 |
| 外資持股          | 17:30 / 18:00 / 23:30 |
| 月營收（1–15日）  | 18:30 / 19:30 / 20:30 |
| 月營收（16–20日） | 19:30                 |
| 財務報表          | 每週二、五 21:00      |
| 研究資料表刷新    | 每日 23:50            |
| 年度假日          | 1月1日 10:00          |

每個任務含最多 3 次重試（間隔 300 秒），並在財報截止日前後 14 天啟動密集抓取模式。

---

## 資料回補 (Backfill)

### 互動式模式

```bash
make backfill-interactive
python -m scripts.cli.ops_commands backfill --interactive
```

### CLI 模式

```bash
# 回補整年
python -m scripts.cli.ops_commands backfill --year 2025

# 回補特定月份
make backfill YEAR=2025 MONTH=6
python -m scripts.cli.ops_commands backfill --year 2025 --month 6

# 回補自訂日期區間
python -m scripts.cli.ops_commands backfill --start-date 2025-01-01 --end-date 2025-01-31

# 指定特定任務
python -m scripts.cli.ops_commands backfill --year 2025 --jobs daily institutional
```

可指定的任務名稱：`daily` / `institutional` / `foreign` / `revenue` / `financial` / `holiday`

`BackfillManager` 執行時會：

1. 對所有 Job 啟用 backfill mode（啟用執行 key 去重）
2. 依日期順序逐日執行，每筆之間套用隨機延遲（1.5–3 秒）
3. 批次型任務（如 `ResearchJob`）最後統一呼叫 `flush()` 執行

---

## 回測系統

### 執行回測

```bash
make backtest
python -m quant.application_layer.run_backtest
```

回測系統位於 `quant/backtest_layer/`，分為五個執行階段：

```
FeaturePipeline  →  SignalPipeline  →  RiskPipeline  →  PortfolioConstruction  →  Engine
```

### FeaturePipeline

接受 Polars 或 Pandas DataFrame，統一轉換為 Pandas MultiIndex `(date, company_code)` 後批次計算技術指標。

支援的特徵：

| 特徵名稱   | 說明                                          | 所需欄位                                 |
| ---------- | --------------------------------------------- | ---------------------------------------- |
| `SMA_N`    | N 日簡單移動平均                              | `close_price`                            |
| `EMA_N`    | N 日指數移動平均                              | `close_price`                            |
| `HV_N`     | N 日年化歷史波動率（對數報酬率標準差 × √252） | `close_price`                            |
| `ATR_N`    | N 日平均真實振幅                              | `high_price`, `low_price`, `close_price` |
| `VOLUME_Z` | 成交量 Z-score（相對 20 日均量）              | `trade_volume`                           |

### SignalPipeline

遍歷所有 `StrategyConfig`，對每個策略呼叫 `strategy.run(market_data)` 後加權合成訊號，輸出 MultiIndex `(date, company_code)` 的 `combined_signal` DataFrame。

### RiskPipeline

對 Signal Pipeline 輸出施加兩層風控：

1. **投資組合層**（優先）：Max Drawdown 超限時緊急停止所有新開倉；Exposure 超限時禁止新增倉位
2. **股票層**：停損（Stop Loss）、停利（Take Profit）、移動停損（Trailing Stop）、時間停損（Time Stop）

---

## 風險管理

`RiskManager` 作為獨立風控覆蓋層，可套用於任何策略之上。

### RiskLimits 參數

| 參數                 | 預設值 | 說明             |
| -------------------- | ------ | ---------------- |
| `max_loss_per_trade` | -2%    | 固定停損         |
| `max_profit_target`  | +5%    | 固定停利         |
| `trailing_stop_pct`  | 3%     | 移動停損距最高點 |
| `max_holding_days`   | None   | 時間停損         |
| `max_drawdown`       | -20%   | 最大回撤限制     |
| `max_exposure`       | 100%   | 最大曝險比例     |
| `max_position_size`  | 20%    | 單一持倉上限     |

提供三個便捷工廠函式：`create_conservative_risk_manager()`、`create_aggressive_risk_manager()` 及自訂 `RiskLimits`。

### 部位計算（Sizing）

| Sizer                       | 說明                                                |
| --------------------------- | --------------------------------------------------- |
| `FixedFractionalSizer`      | 固定比例資金                                        |
| `VolatilityTargetSizer`     | 波動率目標模型                                      |
| `LiquidityConstrainedSizer` | Decorator Pattern，為任意 Sizer 附加 ADV 流動性約束 |

`run_backtest.py` 中支援的 sizing_method：`equal_weight`、`risk_parity`、`inverse_volatility`、`kelly_criterion`、`signal_weighted`。

---

## 策略開發

所有策略繼承 `BaseStrategy`，必須實作：

```python
class MyStrategy(TimeSeriesStrategy):

    def get_required_features(self) -> List[str]:
        # 聲明需要的特徵欄位名稱
        return ["SMA_20", "SMA_60"]

    def generate_signal(
        self,
        features: pd.DataFrame,
        as_of_date: Optional[date] = None
    ) -> pd.Series:
        # 返回訊號序列：1 (買入) / -1 (賣出) / 0 (持有)
        ...

    def generate_proposals(
        self,
        daily_data: pd.DataFrame,
        current_positions: dict
    ) -> list:
        # 返回 TradeProposal 列表
        ...
```

---

## Makefile 快速指令

```bash
make help

# 維運
make init-db
make scheduler

# ETL
make etl-daily
make etl-financial CODE=2330 YEAR=2025 SEASON=2
make etl-revenue YEAR=2025 MONTH=1
make etl-institutional                         # 三大法人（今日）
make etl-foreign                               # 外資持股（今日）

# 回補
make backfill-interactive                      # 互動式回補
make backfill YEAR=2025 MONTH=6               # CLI 回補

# 回測
make backtest
make monte_carlo
```

---

## FastAPI 服務

目前提供的 API Endpoint：

| Method | Path      | 說明         |
| ------ | --------- | ------------ |
| GET    | `/health` | 服務健康檢查 |
