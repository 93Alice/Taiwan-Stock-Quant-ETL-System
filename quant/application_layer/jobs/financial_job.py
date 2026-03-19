import logging
import time
import random
from datetime import date
from typing import List, Optional

from quant.application_layer.interfaces import IETLJob
from quant.infrastructure.database.postgres_client import db_client
from quant.data_layer.models.market_data import CompanyBasicInfo
from quant.application_layer.pipelines.financial_pipeline import FinancialStatementPipeline
from core.config.job_config import JOB_NAMES

logger = logging.getLogger(__name__)


class FinancialETLJob(IETLJob):
    """
    財務報表 ETL 任務 (批次全市場)
    
    支持依賴注入 Pipeline。
    """

    def __init__(
        self, 
        pipeline_factory=None,
        job_key: str = "financial"
    ):
        """
        初始化 Job
        
        Args:
            pipeline_factory: Pipeline 工廠函數（接受 session 參數）
            job_key: Job 識別碼
        """
        super().__init__()
        self.job_key = job_key
        self.pipeline_factory = pipeline_factory or self._default_pipeline_factory

    @property
    def job_name(self) -> str:
        """從配置取得 Job 名稱"""
        return JOB_NAMES.get(self.job_key, "財務報表")

    def get_execution_key(self, target_date: date) -> str:
        """回補模式去重鍵: 年-季度"""
        year, season = self._date_to_report_period(target_date)
        return f"{year}-Q{season}"

    def should_run(self, target_date: date) -> bool:
        """執行判斷邏輯"""
        return super().should_run(target_date)

    def run(self, target_date: date) -> bool:
        """
        執行全市場財報補齊
        
        Args:
            target_date: 執行日期
            
        Returns:
            bool: 執行是否成功
        """
        # 根據執行日期，推算「目前應該關注的財報季度」
        year, season = self._date_to_report_period(target_date)
        logger.info(f"🚀 Starting Financial ETL (Run Date: {target_date}) -> Target: {year} Q{season}")

        session = db_client.get_session()
        
        pipeline = self.pipeline_factory(session)

        try:
            companies = session.query(CompanyBasicInfo.company_code).all()
            
            if not companies:
                logger.warning("⚠️ No companies found in CompanyBasicInfo.")
                return False

            company_codes = [c[0] for c in companies]
            total_companies = len(company_codes)
            
            success_count = 0
            fail_count = 0

            for idx, code in enumerate(company_codes, 1):
                try:
                    if idx % 100 == 0:
                        logger.info(f"[{idx}/{total_companies}] Processing...")

                    pipeline.run(
                        company_code=code,
                        year=year,
                        season=season,
                        report_type="C"
                    )
                    success_count += 1
                    
                    time.sleep(random.uniform(0.5, 1.2))

                except Exception as e:
                    fail_count += 1
                    continue
            
            logger.info(f"🏁 Financial ETL Finished. Success: {success_count}, Failed: {fail_count}")
            return True if success_count > 0 else False

        except Exception as e:
            logger.error(f"💥 Critical error in FinancialETLJob: {e}", exc_info=True)
            return False
        finally:
            session.close()

    def _date_to_report_period(self, target_date: date) -> tuple:
        """
        將執行日期映射到「目前應積極抓取」的財報季度。

        抓取期間設計原則：
          - 企業可在截止日前提早上傳，故從季末最後一天起即開始抓取
          - 確保不遺漏晚上傳的公司（持續抓取至截止日）

        對應抓取期間：
          Q1  (3/31 → 5/15) : 3/31 起企業開始提早上傳，故當天切換至 Q1
          Q2  (6/30 → 8/14) : 6 月起切換至 Q2
          Q3  (9/30 → 11/14): 9 月起切換至 Q3
          Q4  (12/31 → 3/16): 12 月起切換至 Q4（年報），1~3/30 持續補抓
        """
        m = target_date.month
        y = target_date.year

        if m == 3 and target_date.day >= 31:
            # 3/31 起 Q1 已開始提早上傳，切換至當年 Q1
            return (y, 1)
        elif 1 <= m <= 3:
            # 1/1 ~ 3/30：年報（Q4）截止日為 3/16，持續補抓上年 Q4
            return (y - 1, 4)
        elif 4 <= m <= 5:
            # Q1 截止日 5/15
            return (y, 1)
        elif 6 <= m <= 8:
            # Q2 截止日 8/14
            return (y, 2)
        elif 9 <= m <= 11:
            # Q3 截止日 11/14
            return (y, 3)
        else:
            # 12 月：Q4（年報）已開始提早上傳，切換至當年 Q4
            return (y, 4)
    
    @staticmethod
    def _default_pipeline_factory(session):
        """預設的 Pipeline 工廠"""
        return FinancialStatementPipeline(session)