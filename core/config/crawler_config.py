"""
爬蟲系統配置檔案
===============

集中管理爬蟲相關的技術設定，包括：
1. 隨機延遲區間 (Throttling)
2. 重試機制 (Retry Policy)
3. 網路請求設定 (SSL, Timeout)
4. User-Agent 策略
"""

# ============================================================================
# 1. 隨機延遲區間 (Throttling)
# 格式: "crawler_type": (min_seconds, max_seconds)
# ============================================================================
CRAWLER_SLEEP = {
    "default": (2.0, 5.0),
    "market": (2.0, 5.0),          # DailyMarketCrawler
    "institutional": (2.5, 5.0),   # InstitutionalCrawler
    "foreign": (3.5, 6.0),         # ForeignHoldingCrawler
    "revenue": (3.0, 8.0),         # RevenueCrawler
    "financial": (3.0, 6.0),       # FinancialCrawler
    "holiday": (3.0, 5.0),         # [Added] HolidayCrawler
}

# ============================================================================
# 2. 請求與重試策略 (Request & Retry)
# ============================================================================
CRAWLER_RETRY = {
    "max_retries": 3,
    "timeout": 15,          # 預設請求超時 (秒)
    "long_timeout": 30,     # 用於下載大檔案的超時 (秒)
    "retry_sleep": 2,       # 重試間隔 (秒)
}

# ============================================================================
# 3. 網路安全與環境設定
# ============================================================================
# SSL 憑證驗證
CRAWLER_SSL_VERIFY = False

# 是否啟用 Fake User-Agent
USE_FAKE_UA = True

# User-Agents
FALLBACK_USER_AGENTS = [
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:109.0) Gecko/20100101 Firefox/121.0",
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/118.0.0.0 Safari/537.36"
]