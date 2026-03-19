import logging
from datetime import date
from typing import Optional

from quant.application_layer.interfaces import IETLJob
from core.config.job_config import JOB_NAMES, get_job_config
from core.component_factory import get_component_factory

logger = logging.getLogger(__name__)


class DailyMarketETLJob(IETLJob):
    """
    每日盤後資料 ETL 任務
    
    支持依賴注入，可在實例化時替換任何組件。
    """
    
    def __init__(
        self, 
        crawler=None, 
        transformer=None, 
        loader=None,
        job_key: str = "daily_market"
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
        return JOB_NAMES.get(self.job_key, "每日盤後資料")

    def run(self, target_date: date) -> bool:
        """
        執行 ETL 流程
        
        Args:
            target_date: 目標日期
            
        Returns:
            bool: 執行是否成功
        """
        try:
            logger.info(f"🏁 [Job: {self.job_name}] Starting for {target_date}")
            
            # 1. Extract
            raw_data = self.crawler.fetch_data(target_date)
            if not raw_data:
                logger.warning(f"    No data fetched for {target_date}. Skipping.")
                return False

            # 2. Transform
            transformed_data = self.transformer.transform(raw_data, target_date)
            
            stats_count = len(transformed_data.get('stats', []))
            quotes_count = len(transformed_data.get('quotes', []))
            
            if stats_count == 0 and quotes_count == 0:
                logger.warning(f"    Data fetched but empty content for {target_date}.")
                return False

            # 3. Load
            self.loader.load(transformed_data)
            logger.info(f"    Successfully processed {target_date}")
            return True

        except Exception as e:
            logger.error(f"    Failed on {target_date}: {e}", exc_info=True)
            return False
    
    @staticmethod
    def _create_default_components(job_key: str) -> dict:
        """
        從配置創建預設組件
        
        Args:
            job_key: Job 識別碼
            
        Returns:
            dict: 組件字典 {"crawler": instance, "transformer": instance, "loader": instance}
        """
        factory = get_component_factory()
        config = get_job_config(job_key)
        
        return factory.create_components_from_config(config["components"])