import logging
from datetime import date
from typing import Optional

from quant.application_layer.interfaces import IETLJob
from quant.infrastructure.database.postgres_client import db_client
from core.date_utils import DateRangeGenerator
from core.config.job_config import JOB_NAMES, get_job_config
from core.component_factory import get_component_factory

logger = logging.getLogger(__name__)


class RevenueETLJob(IETLJob):
    """
    月營收資料 ETL 任務 (MOPS Monthly Revenue)
    
    在實例化時替換任何組件。
    """
    
    def __init__(
        self, 
        crawler=None, 
        transformer=None, 
        loader=None,
        job_key: str = "revenue"
    ):
        """
        初始化 Job
        
        Args:
            crawler: 爬蟲實例
            transformer: 轉換器實例
            loader: 載入器實例
            job_key: Job 識別碼
        """
        super().__init__()
        self.job_key = job_key
        
        if crawler is None or transformer is None or loader is None:
            components = self._create_default_components(job_key)
            self.crawler = crawler or components["crawler"]
            self.transformer = transformer or components["transformer"]
            self.loader = loader or components["loader"]
        else:
            self.crawler = crawler
            self.transformer = transformer
            self.loader = loader

    @property
    def job_name(self) -> str:
        """從配置取得 Job 名稱"""
        return JOB_NAMES.get(self.job_key, "月營收資料")

    def get_execution_key(self, target_date: date) -> str:
        """
        回補模式去重鍵: 年-月 (基於資料月份)
        """
        data_date = DateRangeGenerator.get_last_month_first_day(target_date)
        return f"{data_date.year}-{data_date.month:02d}"

    def should_run(self, target_date: date) -> bool:
        """執行判斷邏輯"""
        return super().should_run(target_date)

    def run(self, target_date: date) -> bool:
        """
        執行 ETL 流程
        
        Args:
            target_date: 目標日期
            
        Returns:
            bool: 執行是否成功
        """
        data_date = DateRangeGenerator.get_last_month_first_day(target_date)
        year = data_date.year
        month = data_date.month

        logger.info(f"🗓️ [Revenue Data] Execution Date: {target_date} → Data Month: {year}-{month:02d}")

        try:
            logger.info(f"🏁 [Job: {self.job_name}] Starting Pipeline for {year}-{month:02d}")
            
            # 1. Extract
            force_download = not getattr(self, '_is_backfill_mode', False)
            raw_file_path = self.crawler.fetch_data(year, month, force_download=force_download)
            
            if not raw_file_path:
                logger.warning(f"   ⚠️ No revenue data file found/downloaded for {year}-{month:02d}.")
                return False

            # 2. Transform
            df = self.transformer.transform(raw_file_path, year, month)
            
            if df.empty:
                logger.warning(f"   ⚠️ Transformed data is empty for {year}-{month:02d}.")
                return False

            # 3. Load
            session = db_client.get_session()
            try:
                self.loader.load(df, session)
                session.commit() 
                logger.info(f"   ✅ Successfully processed Revenue for {year}-{month:02d}")
                return True
            except Exception as db_err:
                session.rollback()
                logger.error(f"   ❌ Database Load Error: {db_err}")
                return False
            finally:
                session.close()

        except Exception as e:
            logger.error(f"   ❌ Job Failed: {e}", exc_info=True)
            return False
    
    @staticmethod
    def _create_default_components(job_key: str) -> dict:
        """從配置創建預設組件"""
        factory = get_component_factory()
        config = get_job_config(job_key)
        
        return factory.create_components_from_config(config["components"])