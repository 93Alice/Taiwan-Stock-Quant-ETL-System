"""
每日盤後資料 ETL 執行腳本
========================

執行方式:
    python -m scripts.cli.etl_commands daily-market --date 2024-01-01
    python -m scripts.cli.etl_commands daily-market --days 5
"""

import logging
from datetime import datetime, date, timedelta
from typing import Optional

from quant.application_layer.jobs.daily_market_job import DailyMarketETLJob

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def run_single_date(target_date: date) -> bool:
    """執行單日 ETL"""
    job = DailyMarketETLJob()
    try:
        return job.run(target_date)
    except Exception as e:
        logger.error(f"Failed to run ETL for {target_date}: {e}")
        return False


def main(date: Optional[date] = None, days: int = 1, **kwargs) -> int:
    """
    主執行函數
    
    Args:
        date: 指定日期
        days: 執行最近 N 天
        
    Returns:
        0: 成功, 1: 失敗
    """
    logger.info("=" * 60)
    logger.info("Daily Market Data ETL")
    logger.info("=" * 60)
    
    dates_to_run = []
    
    if date:
        dates_to_run.append(date)
        logger.info(f"Target: {date}")
    else:
        today = datetime.now().date()
        for i in range(days):
            dates_to_run.append(today - timedelta(days=i))
        logger.info(f"Target: Last {days} days")
    
    success_count = 0
    for target_date in dates_to_run:
        if run_single_date(target_date):
            success_count += 1
    
    total = len(dates_to_run)
    logger.info(f"Completed: {success_count}/{total} successful")
    
    return 0 if success_count == total else 1


if __name__ == "__main__":
    import sys
    sys.exit(main())