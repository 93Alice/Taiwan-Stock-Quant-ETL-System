import logging
from datetime import date
from quant.application_layer.interfaces import IETLJob
from quant.data_layer.repositories.research_table_repository import ResearchTableRepository
from quant.infrastructure.database.postgres_client import db_client

logger = logging.getLogger(__name__)

class ResearchETLJob(IETLJob):
    def __init__(self):
        super().__init__()
        self._collected_dates: list[date] = []

    @property
    def job_name(self) -> str:
        return "整合所有市場資料表更新 (Research Table Refresh)"

    def get_execution_key(self, target_date: date) -> str:
        return target_date.strftime("%Y-%m-%d")        

    def run(self, target_date: date) -> bool:
        """執行單日更新"""
        try:
            with db_client.get_session() as session:
                repo = ResearchTableRepository(session)
                
                if self._is_backfill_mode:
                    self._collected_dates.append(target_date)
                    logger.debug(f"📋 [Research] Collected date: {target_date}")
                    return True
                else:
                    logger.info(f"🚀 [Research] Starting single-day refresh: {target_date}")
                    return repo.refresh_research_table(
                        start_date=target_date, 
                        end_date=target_date
                    )
        except Exception as e:
            logger.error(f"❌ [Research] Single-day job failed: {e}")
            return False

    def flush(self) -> bool:
        """回補模式：執行批次更新"""
        if not self._collected_dates:
            return True

        start = min(self._collected_dates)
        end = max(self._collected_dates)

        try:
            with db_client.get_session() as session:
                repo = ResearchTableRepository(session)
                logger.info(f"🚀 [Research] Flushing batch: {start} ~ {end}")
                
                success = repo.refresh_research_table(start_date=start, end_date=end)
                if success:
                    self._collected_dates.clear()
                return success
        except Exception as e:
            logger.error(f"❌ [Research] Batch flush failed: {e}")
            return False