"""
回補系統配置檔案
===============

集中管理所有回補相關的配置，包括：
1. Job 註冊與對應關係
2. CLI / Interactive 共用的常數
3. 顯示與 UX 相關設定
"""

from typing import Dict, List, Optional, Any
from datetime import timedelta


# ============================================================================
# 1. Job 註冊與對應關係
# ============================================================================

BACKFILL_JOBS = {
    "daily": {
        "display_name": "每日盤後資料",
        "job_class": "quant.application_layer.jobs.daily_market_job.DailyMarketETLJob",
        "job_config_key": "daily_market",  # 對應 job_config.py 中的 key
        "order": 1,
        "description": "包含個股收盤行情、大盤指數、市場廣度等資料",
        "cli_name": "daily",
        "interactive_key": "1"
    },
    "institutional": {
        "display_name": "三大法人買賣超",
        "job_class": "quant.application_layer.jobs.institutional_job.InstitutionalETLJob",
        "job_config_key": "institutional",
        "order": 2,
        "description": "外資、投信、自營商每日買賣超統計",
        "cli_name": "institutional",
        "interactive_key": "2"
    },
    "foreign": {
        "display_name": "外資持股統計",
        "job_class": "quant.application_layer.jobs.foreign_holding_job.ForeignHoldingETLJob",
        "job_config_key": "foreign_holding",
        "order": 3,
        "description": "外資及陸資投資持股比率統計",
        "cli_name": "foreign",
        "interactive_key": "3"
    },
    "revenue": {
        "display_name": "月營收資料",
        "job_class": "quant.application_layer.jobs.revenue_job.RevenueETLJob",
        "job_config_key": "revenue",
        "order": 4,
        "description": "上市櫃公司每月營收公告資料",
        "cli_name": "revenue",
        "interactive_key": "4"
    },
    "financial": {
        "display_name": "財務報表",
        "job_class": "quant.application_layer.jobs.financial_job.FinancialETLJob",
        "job_config_key": "financial",
        "order": 5,
        "description": "季度財務報表（資產負債表、損益表、現金流量表）",
        "cli_name": "financial",
        "interactive_key": "5"
    },
    # --- Holiday Job ---
    "holiday": {
        "display_name": "市場開休市日期",
        "job_class": "quant.application_layer.jobs.holiday_job.HolidayETLJob",
        "job_config_key": "holiday",
        "order": 6,
        "description": "年度開休市行事曆 (含週末、國定假日、補班補假判定)",
        "cli_name": "holiday",
        "interactive_key": "6"
    },
    "research": {
        "display_name": "整合所有市場資料表更新",
        "job_class": "quant.application_layer.jobs.research_job.ResearchETLJob",
        "job_config_key": "research",
        "order": 7,
        "description": "整合回測用所有市場資料表",
        "cli_name": "research",
        "interactive_key": "7"
    }
}

# ============================================================================
# 2. 回補執行預設參數
# ============================================================================

BACKFILL_DEFAULTS = {
    # 執行延遲範圍（秒）
    "delay_min": 1.5,
    "delay_max": 3.0,
    
    # 預設回填天數
    "default_days": 1,
    
    # 歷史資料起始年份
    "historical_start_year": 2015,
    
    # 未來資料緩衝年份
    "future_buffer_years": 3,
    
    # 批次處理設定
    "batch_size": 100,  # 批次寫入大小
    "max_retries": 3,   # 失敗重試次數
    
    # 日期範圍限制
    "min_year": 2010,
    "max_year": 2030
}


# ============================================================================
# 3. UI 顯示配置
# ============================================================================

BACKFILL_UI_CONFIG = {
    # 橫幅與分隔線
    "banner": {
        "width": 70,
        "title": "📊 資料回補工具 📊",
        "separator": "="
    },
    
    # 步驟標題
    "steps": {
        "select_jobs": "【步驟 1/3】選擇要回補的資料類型",
        "select_dates": "【步驟 2/3】選擇回補時間範圍",
        "confirm": "【步驟 3/3】確認執行內容"
    },
    
    # 日期範圍選項
    "date_options": {
        "1": {"name": "今天", "description": "僅執行今天的資料"},
        "2": {"name": "最近 N 天", "description": "從今天往回推 N 天"},
        "3": {"name": "指定月份 (YYYY-MM)", "description": "整個月份的資料"},
        "4": {"name": "指定年度 (YYYY)", "description": "整年度的資料"},
        "5": {"name": "自訂日期範圍 (YYYY-MM-DD ~ YYYY-MM-DD)", "description": "自訂起訖日期"}
    },
    
    # 顯示閾值（超過此數量時簡化顯示）
    "display_threshold": {
        "date_list_full": 5,  # 日期列表完整顯示的上限
        "job_list_full": 10   # Job 列表完整顯示的上限
    },
    
    # 確認訊息
    "messages": {
        "confirm_prompt": "確定要執行嗎？(y/n): ",
        "cancelled": "\n❌ 已取消執行",
        "interrupted": "\n\n❌ 使用者中斷執行",
        "invalid_input": "❌ 輸入錯誤，請重新選擇\n",
        "invalid_option": "❌ 無效的選項，請重新選擇\n"
    }
}


# ============================================================================
# Helper Functions
# ============================================================================

def get_job_instance(job_key: str):
    """
    根據 job_key 取得 Job 實例
    
    Args:
        job_key: Job 識別碼 (如 'daily', 'institutional')
        
    Returns:
        Job 實例
        
    Raises:
        ValueError: 如果 job_key 不存在
    """
    if job_key not in BACKFILL_JOBS:
        raise ValueError(f"Unknown job key: {job_key}")
    
    job_config = BACKFILL_JOBS[job_key]
    class_path = job_config["job_class"]
    
    module_path, class_name = class_path.rsplit(".", 1)
    module = __import__(module_path, fromlist=[class_name])
    job_class = getattr(module, class_name)
    
    # 從 job_config 取得對應的 config_key
    job_config_key = job_config.get("job_config_key", job_key)
    
    return job_class()

def get_all_job_instances() -> List:
    """
    取得所有 Job 實例（按 order 排序）
    
    Returns:
        List: Job 實例列表
    """
    sorted_jobs = sorted(
        BACKFILL_JOBS.items(),
        key=lambda x: x[1]["order"]
    )
    
    return [get_job_instance(key) for key, _ in sorted_jobs]


def get_jobs_by_names(job_names: Optional[List[str]] = None) -> List:
    """
    根據 job names 取得對應的 Job 實例
    
    Args:
        job_names: Job 名稱列表（CLI 格式），None 表示全選
        
    Returns:
        List: Job 實例列表
    """
    if not job_names:
        return get_all_job_instances()
    
    return [get_job_instance(name) for name in job_names if name in BACKFILL_JOBS]


def get_job_display_name(job_key: str) -> str:
    """
    取得 Job 的顯示名稱
    
    Args:
        job_key: Job 識別碼
        
    Returns:
        str: 顯示名稱
    """
    return BACKFILL_JOBS.get(job_key, {}).get("display_name", job_key)

def get_interactive_job_mapping() -> Dict[str, tuple]:
    """
    為互動式介面生成 Job 映射表
    
    Returns:
        Dict: {interactive_key: (display_name, job_instance)}
    """
    mapping = {}
    for job_key, config in BACKFILL_JOBS.items():
        interactive_key = config["interactive_key"]
        display_name = config["display_name"]
        job_instance = get_job_instance(job_key)
        mapping[interactive_key] = (display_name, job_instance)
    
    return mapping


def validate_date_range(start_year: int, end_year: int) -> bool:
    """
    驗證日期範圍是否合理
    
    Args:
        start_year: 起始年份
        end_year: 結束年份
        
    Returns:
        bool: 是否有效
    """
    min_year = BACKFILL_DEFAULTS["min_year"]
    max_year = BACKFILL_DEFAULTS["max_year"]
    
    return (
        min_year <= start_year <= max_year and
        min_year <= end_year <= max_year and
        start_year <= end_year
    )