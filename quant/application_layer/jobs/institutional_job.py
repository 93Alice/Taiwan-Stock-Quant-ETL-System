import logging
from datetime import date
from typing import Optional

from quant.application_layer.interfaces import IETLJob
from quant.application_layer.pipelines.institutional_pipeline import InstitutionalETL
from core.config.job_config import JOB_NAMES, get_job_config
from core.component_factory import get_component_factory

logger = logging.getLogger(__name__)


class InstitutionalETLJob(IETLJob):
    """
    三大法人買賣超 ETL 任務
    
    適配既有的 InstitutionalETL 流程至統一的 Job 介面。
    支持依賴注入。
    """
    
    def __init__(
        self, 
        pipeline: Optional[InstitutionalETL] = None,
        job_key: str = "institutional"
    ):
        """
        初始化 Job
        
        Args:
            pipeline: Pipeline 實例
            job_key: Job 識別碼
        """
        super().__init__()
        self.job_key = job_key
        
        if pipeline is None:
            components = self._create_default_components(job_key)
            self.etl = InstitutionalETL(
                crawler=components["crawler"],
                transformer=components["transformer"],
                loader=components["loader"]
            )
        else:
            self.etl = pipeline

    @property
    def job_name(self) -> str:
        """從配置取得 Job 名稱"""
        return JOB_NAMES.get(self.job_key, "三大法人買賣超")

    def run(self, target_date: date) -> bool:
        """
        執行 ETL 流程
        
        Args:
            target_date: 目標日期
            
        Returns:
            bool: 執行是否成功
        """
        return self.etl.run(target_date)
    
    def should_run(self, target_date: date) -> bool:
        """
        三大法人資料為每日更新 (週末除外，但這交由 Crawler 判斷是否有資料)
        """
        return super().should_run(target_date)
    
    @staticmethod
    def _create_default_components(job_key: str) -> dict:
        """
        從配置創建預設組件
        
        Args:
            job_key: Job 識別碼
            
        Returns:
            dict: 組件字典
        """
        factory = get_component_factory()
        config = get_job_config(job_key)
        
        return factory.create_components_from_config(config["components"])