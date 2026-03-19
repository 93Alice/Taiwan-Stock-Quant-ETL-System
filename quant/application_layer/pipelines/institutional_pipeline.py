import logging
from datetime import date, timedelta

from quant.infrastructure.database.postgres_client import db_client
from quant.infrastructure.crawlers.institutional_crawler import InstitutionalCrawler
from quant.infrastructure.transformers.institutional_transformer import InstitutionalTransformer
from quant.infrastructure.loaders.institutional_loader import InstitutionalLoader

logger = logging.getLogger(__name__)


class InstitutionalETL:
    """
    三大法人買賣超 ETL Pipeline 編排器
    
    職責:
    1. 協調爬蟲、轉換器、載入器的執行順序
    2. 處理錯誤與異常
    3. 提供統一的執行介面
    """

    def __init__(
        self,
        crawler: InstitutionalCrawler = None,
        transformer: InstitutionalTransformer = None,
        loader: InstitutionalLoader = None
    ):
        """
        初始化 ETL Pipeline
        """
        self.crawler = crawler or InstitutionalCrawler()
        self.transformer = transformer or InstitutionalTransformer()
        self.loader = loader or InstitutionalLoader()

    def run(self, target_date: date) -> bool:
        """
        執行單日的 ETL Pipeline
        """
        logger.info(f" Starting ETL Pipeline for {target_date}")
        
        try:
            # === Step 1: Extract (爬取) ===
            logger.info("[Step 1/3] 📥 Extracting data...")
            raw_data = self.crawler.fetch_data(target_date)
            
            if not raw_data:
                logger.info("⭕ No data retrieved (Market might be closed)")
                return False
            
            # === Step 2: Transform (轉換) ===
            logger.info("[Step 2/3]  Transforming data...")
            clean_records = self.transformer.transform(raw_data, target_date)
            
            if not clean_records:
                logger.warning(" No valid records after transformation")
                return False
            
            # === Step 3: Load (載入) ===
            logger.info("[Step 3/3] 💾 Loading data...")
            session = db_client.get_session()
            
            try:
                self.loader.load(clean_records, session)
                logger.info(f" ETL Pipeline completed successfully for {target_date}")
                return True
                
            except Exception as load_error:
                logger.error(f" Load stage failed: {load_error}", exc_info=True)
                return False
                
            finally:
                session.close()
        
        except Exception as e:
            logger.error(f" ETL Pipeline failed: {e}", exc_info=True)
            return False

    def run_batch(self, start_date: date, end_date: date) -> dict:
        """
        批次執行多個日期
        """
        logger.info(f"📦 Starting batch ETL from {start_date} to {end_date}")
        
        results = {
            'success': 0,
            'failed': 0,
            'skipped': 0,
            'total': 0
        }
        
        current_date = start_date
        
        while current_date <= end_date:
            logger.info(f"\n{'='*70}")
            logger.info(f"Processing {current_date}")
            logger.info(f"{'='*70}")
            
            results['total'] += 1
            
            try:
                if self.run(current_date):
                    results['success'] += 1
                else:
                    results['skipped'] += 1
                    
            except Exception as e:
                logger.error(f" Failed to process {current_date}: {e}")
                results['failed'] += 1
            
            current_date += timedelta(days=1)
        
        logger.info(f"\n{'='*70}")
        logger.info(f" Batch ETL Summary:")
        logger.info(f"   Total Days: {results['total']}")
        logger.info(f"    Success: {results['success']}")
        logger.info(f"   ⭕ Skipped (No Data): {results['skipped']}")
        logger.info(f"    Failed: {results['failed']}")
        logger.info(f"{'='*70}")
        
        return results