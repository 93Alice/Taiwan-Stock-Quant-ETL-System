import logging
from datetime import date
from typing import Optional

from quant.application_layer.interfaces import IETLJob
from core.config.job_config import JOB_NAMES, get_job_config
from core.component_factory import get_component_factory

logger = logging.getLogger(__name__)


class ForeignHoldingETLJob(IETLJob):
    """
    外資持股統計 ETL 任務
    
    來源: TWSE MI_QFIIS
    頻率: 每日 (交易日)
    支持依賴注入
    """
    
    def __init__(
        self, 
        crawler=None, 
        transformer=None, 
        loader=None,
        job_key: str = "foreign_holding"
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
        return JOB_NAMES.get(self.job_key, "外資持股統計")

    def should_run(self, target_date: date) -> bool:
        """基本上每日都要檢查"""
        return super().should_run(target_date)

    def run(self, target_date: date) -> bool:
        """
        執行 ETL 流程
        
        Args:
            target_date: 目標日期
            
        Returns:
            bool: 執行是否成功
        """
        try:
            # 1. Extract
            raw_data = self.crawler.fetch_data(target_date)
            if not raw_data:
                logger.info(f"[{self.job_name}] No data found for {target_date} (Holiday or Empty).")
                return True

            # 2. Transform
            clean_data = self.transformer.transform(raw_data, target_date)
            if not clean_data:
                logger.warning(f"[{self.job_name}] Data fetched but transformation returned empty for {target_date}.")
                return False

            # 3. Load
            self.loader.load(clean_data)
            logger.info(f"[{self.job_name}] Successfully loaded {len(clean_data)} records.")
            return True

        except Exception as e:
            logger.error(f"[{self.job_name}] ETL Failed for {target_date}: {e}")
            return False
    
    @staticmethod
    def _create_default_components(job_key: str) -> dict:
        """從配置創建預設組件"""
        factory = get_component_factory()
        config = get_job_config(job_key)
        
        return factory.create_components_from_config(config["components"])