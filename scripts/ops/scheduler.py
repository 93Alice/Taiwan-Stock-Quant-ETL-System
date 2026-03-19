"""
排程管理器啟動腳本
==================

執行方式:
    python -m scripts.cli.ops_commands scheduler
"""

import sys
import logging

from quant.application_layer.scheduler_manager import SchedulerManager
from core.logger import configure_logging
from core.config import scheduler_config as cfg

def format_time_list(times):
    return ", ".join(times)

def main(**kwargs) -> int:
    """
    主執行函數
    
    Returns:
        0: 成功, 1: 失敗
    """
    logger = configure_logging("scheduler")
    
    logger.info("=" * 60)
    logger.info("Quant ETL System - Automatic Scheduler")
    logger.info("=" * 60)
    logger.info(f"Architecture  : Multi-Processing (ProcessPoolExecutor)")
    logger.info(f"Max Workers   : {cfg.MAX_WORKERS}")
    logger.info(f"Timezone      : {cfg.TIMEZONE}")
    logger.info("-" * 60)
    
    logger.info("Schedule Strategy (Loaded from Config):")
    logger.info(f"1. Daily Market   : {format_time_list(cfg.SCHEDULE_DAILY_MARKET)}")
    logger.info(f"2. Institutional  : {format_time_list(cfg.SCHEDULE_INSTITUTIONAL)}")
    logger.info(f"3. Foreign Holding: {format_time_list(cfg.SCHEDULE_FOREIGN_HOLDING)}")
    
    rev_early = format_time_list(cfg.SCHEDULE_REVENUE_EARLY)
    logger.info(f"4. Revenue        : Days 1-15 [{rev_early}] (Retry on Days 16-20)")
    
    fin_days = cfg.SCHEDULE_FINANCIAL_REGULAR_DAYS
    fin_time = cfg.SCHEDULE_FINANCIAL_TIME
    logger.info(f"5. Financial      : {fin_days} at {fin_time} + Intensive Mode Check")
    
    holiday_time = cfg.SCHEDULE_YEARLY_HOLIDAY_TIME
    logger.info(f"6. Holiday        : Every {cfg.SCHEDULE_YEARLY_HOLIDAY_MONTH}/{cfg.SCHEDULE_YEARLY_HOLIDAY_DAY} at {holiday_time}")
    logger.info(f"7. Research       : {format_time_list(cfg.SCHEDULE_RESEARCH)}")

    logger.info("-" * 60)
    
    try:
        manager = SchedulerManager()
        manager.start()
        return 0
    except KeyboardInterrupt:
        logger.info("🛑 Scheduler stopped by user.")
        return 0
    except Exception as e:
        logger.critical(f"🔥 System Crash: {e}", exc_info=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())