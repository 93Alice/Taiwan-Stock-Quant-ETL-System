"""
Configuration Management Package
=================================

集中管理系統配置，包括：
- 回補任務配置
- 爬蟲行為配置
- 排程時間表配置
- 執行參數設定
- Job 組件配置（新增）
"""

from .backfill_config import (
    BACKFILL_JOBS,
    BACKFILL_DEFAULTS,
    BACKFILL_UI_CONFIG,
    get_job_instance,
    get_all_job_instances,
    get_job_display_name
)

from .crawler_config import (
    CRAWLER_SLEEP,
    CRAWLER_RETRY,
    CRAWLER_SSL_VERIFY,
    USE_FAKE_UA,
    FALLBACK_USER_AGENTS
)

from .scheduler_config import (
    TIMEZONE,
    MAX_WORKERS,
    JOB_NAMES,
    JOB_ID_PREFIXES,
    SCHEDULE_DAILY_MARKET,
    SCHEDULE_INSTITUTIONAL,
    SCHEDULE_FOREIGN_HOLDING,
    SCHEDULE_REVENUE_EARLY,
    SCHEDULE_REVENUE_LATE,
    SCHEDULE_FINANCIAL_REGULAR_DAYS,
    SCHEDULE_FINANCIAL_TIME,
    FINANCIAL_CONFIG
)

from .job_config import (
    JOB_NAMES as JOB_DISPLAY_NAMES,
    JOB_COMPONENTS_CONFIG,
    get_job_config,
    get_job_name,
    get_component_path
)

__all__ = [
    # Backfill
    'BACKFILL_JOBS',
    'BACKFILL_DEFAULTS',
    'BACKFILL_UI_CONFIG',
    'get_job_instance',
    'get_all_job_instances',
    'get_job_display_name',
    
    # Crawler
    'CRAWLER_SLEEP',
    'CRAWLER_RETRY',
    'CRAWLER_SSL_VERIFY',
    'USE_FAKE_UA',
    'FALLBACK_USER_AGENTS',

    # Scheduler
    'TIMEZONE',
    'MAX_WORKERS',
    'JOB_NAMES',
    'JOB_ID_PREFIXES',
    'SCHEDULE_DAILY_MARKET',
    'SCHEDULE_INSTITUTIONAL',
    'SCHEDULE_FOREIGN_HOLDING',
    'SCHEDULE_REVENUE_EARLY',
    'SCHEDULE_REVENUE_LATE',
    'SCHEDULE_FINANCIAL_REGULAR_DAYS',
    'SCHEDULE_FINANCIAL_TIME',
    'FINANCIAL_CONFIG',
    
    # Job Components
    'JOB_DISPLAY_NAMES',
    'JOB_COMPONENTS_CONFIG',
    'get_job_config',
    'get_job_name',
    'get_component_path'
]