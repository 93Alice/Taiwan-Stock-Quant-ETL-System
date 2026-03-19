"""
月營收 ETL 執行腳本
==================

執行方式:
    python -m scripts.cli.etl_commands revenue --year 2024 --month 1
    python -m scripts.cli.etl_commands revenue --year 2024 --backfill
"""

import logging
from datetime import datetime

from quant.infrastructure.database.postgres_client import db_client
from quant.infrastructure.crawlers.revenue_crawler import MOPSRevenueCrawler
from quant.infrastructure.transformers.revenue_transformer import MOPSRevenueTransformer
from quant.infrastructure.loaders.revenue_loader import MOPSRevenueLoader

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class MOPSRevenueETL:
    """月營收 ETL Pipeline"""
    
    def __init__(self):
        self.crawler = MOPSRevenueCrawler()
        self.transformer = MOPSRevenueTransformer()
        self.loader = MOPSRevenueLoader()
    
    def run(self, year: int, month: int, force_download: bool = False) -> bool:
        """執行完整的 ETL Pipeline"""
        logger.info(f"🚀 Starting ETL Pipeline for {year}-{month:02d}")
        
        try:
            # 1. Extract
            logger.info("[Step 1/3] 📥 Extracting data...")
            raw_file = self.crawler.fetch_data(year, month, force_download)
            
            if not raw_file:
                logger.error("❌ Extraction failed: No file downloaded")
                return False
            
            # 2. Transform
            logger.info("[Step 2/3] 🔄 Transforming data...")
            cleaned_df = self.transformer.transform(raw_file, year, month)
            
            if cleaned_df.empty:
                logger.warning("⚠️  Transformation resulted in empty dataset")
                return False
            
            # 3. Load
            logger.info("[Step 3/3] 💾 Loading data...")
            session = db_client.get_session()
            
            try:
                self.loader.load(cleaned_df, session)
                logger.info(f"✅ ETL Pipeline completed for {year}-{month:02d}")
                return True
                
            except Exception as load_error:
                logger.error(f"❌ Load stage failed: {load_error}", exc_info=True)
                return False
                
            finally:
                session.close()
        
        except Exception as e:
            logger.error(f"❌ ETL Pipeline failed: {e}", exc_info=True)
            return False
    
    def run_batch(self, year: int, start_month: int = 1, end_month: int = 12) -> dict:
        """批次執行多個月份"""
        logger.info(f"📦 Starting batch ETL for {year} M{start_month}-M{end_month}")
        
        results = {'success': 0, 'failed': 0, 'total': 0}
        
        for month in range(start_month, end_month + 1):
            logger.info(f"\n{'='*70}")
            logger.info(f"Processing {year}-{month:02d}")
            logger.info(f"{'='*70}")
            
            results['total'] += 1
            
            if self.run(year, month):
                results['success'] += 1
            else:
                results['failed'] += 1
        
        logger.info(f"\n{'='*70}")
        logger.info(f"📊 Batch ETL Summary:")
        logger.info(f"   Total: {results['total']}")
        logger.info(f"   ✅ Success: {results['success']}")
        logger.info(f"   ❌ Failed: {results['failed']}")
        logger.info(f"{'='*70}")
        
        return results


def main(
    year: int,
    month: int,
    backfill: bool = False,
    start_month: int = 1,
    end_month: int = 12,
    force: bool = False,
    **kwargs
) -> int:
    """
    主執行函數
    
    Args:
        year: 年度
        month: 月份
        backfill: 是否批次執行
        start_month: 批次起始月
        end_month: 批次結束月
        force: 強制重新下載
        
    Returns:
        0: 成功, 1: 失敗
    """
    logger.info("=" * 60)
    logger.info("Monthly Revenue ETL")
    logger.info("=" * 60)
    
    etl = MOPSRevenueETL()
    
    # 執行模式判斷
    if backfill:
        # 批次模式
        logger.info(f"📅 Batch mode enabled for year {year}")
        results = etl.run_batch(year, start_month, end_month)
        return 0 if results['failed'] == 0 else 1
    else:
        # 單月模式
        target_year = year
        target_month = month
        
        # 處理跨年問題 (例如 1 月時要抓去年 12 月)
        if target_month == 0:
            target_month = 12
            target_year -= 1
        
        logger.info(f"📅 Single month mode: {target_year}-{target_month:02d}")
        success = etl.run(target_year, target_month, force)
        
        return 0 if success else 1


if __name__ == "__main__":
    import sys
    sys.exit(main(
        year=datetime.now().year,
        month=datetime.now().month - 1,
        backfill=False,
        force=False
    ))