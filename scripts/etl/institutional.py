"""
三大法人買賣超 ETL 執行腳本
==========================

執行方式:
    python -m scripts.cli.etl_commands institutional --today
    python -m scripts.cli.etl_commands institutional --days 5
    python -m scripts.cli.etl_commands institutional --start-date 2024-01-01 --end-date 2024-01-31
"""

import logging
from datetime import datetime, timedelta, date
from typing import Optional

from quant.application_layer.pipelines.institutional_pipeline import InstitutionalETL

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger(__name__)


def main(
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    days: int = 1,
    today: bool = False,
    **kwargs
) -> int:
    """
    主執行函數
    
    Args:
        start_date: 起始日期
        end_date: 結束日期
        days: 回填天數
        today: 是否只執行今天
        
    Returns:
        0: 成功, 1: 失敗
    """
    logger.info("=" * 60)
    logger.info("Institutional Trading ETL")
    logger.info("=" * 60)
    
    etl = InstitutionalETL()
    
    # 判斷執行模式
    if today:
        # 單日模式 (今天)
        target_date = datetime.now().date()
        logger.info(f"📅 Single day mode: {target_date}")
        success = etl.run(target_date)
        return 0 if success else 1
        
    elif start_date and end_date:
        # 指定日期範圍
        logger.info(f"📅 Date range mode: {start_date} to {end_date}")
        results = etl.run_batch(start_date, end_date)
        return 0 if results['failed'] == 0 else 1
        
    else:
        # 回填模式 (從今天往回推 N 天)
        end = datetime.now().date()
        start = end - timedelta(days=days - 1)
        logger.info(f"📅 Backfill mode: {start} to {end} ({days} days)")
        results = etl.run_batch(start, end)
        return 0 if results['failed'] == 0 else 1


if __name__ == "__main__":
    import sys
    sys.exit(main())