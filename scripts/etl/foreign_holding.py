"""
外資持股統計 ETL 執行腳本
========================

執行方式:
    python -m scripts.cli.etl_commands foreign-holding --date 2024-01-01
    python -m scripts.cli.etl_commands foreign-holding --days 5
"""

import logging
from datetime import datetime, timedelta, date
from typing import Optional

from quant.infrastructure.crawlers.foreign_holding_crawler import ForeignHoldingCrawler
from quant.infrastructure.transformers.foreign_holding_transformer import ForeignHoldingTransformer
from quant.infrastructure.loaders.foreign_holding_loader import ForeignHoldingLoader

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def run_single_date(target_date: date) -> bool:
    """執行單日 ETL"""
    logger.info(f"🚀 Starting ETL for {target_date}")
    
    try:
        # 1. Extract
        crawler = ForeignHoldingCrawler()
        raw_data = crawler.fetch_data(target_date)
        
        if not raw_data:
            logger.info(f"⏹️  No data for {target_date}")
            return True
        
        # 2. Transform
        transformer = ForeignHoldingTransformer()
        clean_data = transformer.transform(raw_data, target_date)
        print(f'clean_data{clean_data}')
        logger.info(f"   Transformed {len(clean_data)} records")
        
        # 3. Load
        loader = ForeignHoldingLoader()
        loader.load(clean_data)
        
        logger.info(f"✅ ETL Finished for {target_date}")
        return True
        
    except Exception as e:
        logger.error(f"❌ ETL Failed for {target_date}: {e}")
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
    logger.info("Foreign Holding ETL")
    logger.info("=" * 60)
    
    dates_to_run = []
    
    if date:
        dates_to_run.append(date)
    else:
        today = datetime.now().date()
        for i in range(days):
            dates_to_run.append(today - timedelta(days=i))
    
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