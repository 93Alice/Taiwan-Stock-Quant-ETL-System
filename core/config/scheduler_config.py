import pytz

from .job_config import JOB_NAMES

# =========================================================
# 基礎設定 (General Settings)
# =========================================================

# 時區設定
TIMEZONE = pytz.timezone('Asia/Taipei')

# 執行模式設定
# process: 使用多進程 (適用於 CPU 密集或需隔離的任務，如 ETL)
# thread: 使用多執行緒 (適用於 IO 密集且輕量的任務)
EXECUTION_MODE = 'process'

# Worker 設定
MAX_WORKERS = 4

# 錯誤重試設定
MAX_RETRIES = 3
RETRY_DELAY_SECONDS = 300  # 5 分鐘

# =========================================================
# 任務識別與命名 (Job Identifiers)
# =========================================================

# JOB_ID_PREFIXES 用於生成排程 Job ID
JOB_ID_PREFIXES = {
    "daily_market": "daily_market",
    "institutional": "inst",
    "foreign_holding": "foreign",
    "revenue": "rev",
    "financial": "fin",
    "holiday": "holiday",
    "research": "research",
}

# =========================================================
# 每日/每週排程時間表 (Cron Schedules)
# =========================================================

# 1. 每日盤後資訊 (HH:MM)
SCHEDULE_DAILY_MARKET = ["15:30", "16:00", "19:00"]

# 2. 三大法人買賣超 (HH:MM)
SCHEDULE_INSTITUTIONAL = ["16:30", "17:00", "20:00"]

# 3. 外資持股統計 (HH:MM)
SCHEDULE_FOREIGN_HOLDING = ["17:30", "18:00", "23:30"]

# 4. 月營收 (Monthly Revenue)
# 每月 1-15 號的執行時間點
SCHEDULE_REVENUE_EARLY = ["18:30", "19:30", "20:30"]
# 每月 16-20 號的補抓時間點 (針對遲交)
SCHEDULE_REVENUE_LATE = ["19:30"]

# 5. 財務報表 (Financial Statement)
# 常態排程: 每週固定執行的時間
SCHEDULE_FINANCIAL_REGULAR_DAYS = "tue,fri"
SCHEDULE_FINANCIAL_TIME = "21:00"

# 6. 整合所有市場資料表更新 (Research Table Refresh) - 確保在所有排程後執行
SCHEDULE_RESEARCH = ["23:50"]

# 7. 年度休市行事曆 (Holiday Calendar)
# 每年 1 月 1 日 早上 10:00 執行
SCHEDULE_YEARLY_HOLIDAY_MONTH = 1
SCHEDULE_YEARLY_HOLIDAY_DAY = 1
SCHEDULE_YEARLY_HOLIDAY_TIME = "10:00"




# =========================================================
# 特殊邏輯配置 (Special Logic Config)
# =========================================================

FINANCIAL_CONFIG = {
    # 密集期定義: 截止日前 N 天開始每日檢查
    "intensive_lookback_days": 14,
    
    # 台灣財報法定截止日 (Month, Day)
    # 同時也是下一季開始提早上傳的觸發點：
    #   (3, 31) → Q4 年報截止（3/16）密集期結束，Q1 提早上傳開始
    #   (5, 15) → Q1 截止
    #   (8, 14) → Q2 截止
    #   (11, 14)→ Q3 截止
    "deadlines": [
        (3, 31),
        (5, 15),
        (8, 14),
        (11, 14)
    ]
}