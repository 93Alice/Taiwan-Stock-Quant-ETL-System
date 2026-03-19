"""
Research Table Data Loader - 統一資料載入器
===================================

職責：
- 載入整合後的資料
"""

import logging
from datetime import date
from sqlalchemy.orm import Session
import polars as pl

from quant.data_layer.repositories.research_table_repository import ResearchTableRepository

logger = logging.getLogger(__name__)


class ResearchTableDataLoader:
    """
    統一資料載入器
    """
    
    def __init__(self, session: Session):
        self.session = session
        self.research_table_repo = ResearchTableRepository(session)

        logger.info("ResearchTableDataLoader initialized")

    def run(
        self,
        start_date: date,
        end_date: date,
    ) -> pl.DataFrame:
        """
        載入整合後的資料
        
        Args:
            start_date: 回測起始日
            end_date: 回測結束日

        Returns:
            pl.DataFrame
        """
        logger.info(f"Loading unified dataset from {start_date} to {end_date}")
        
        df = self.research_table_repo.load_research_table(start_date, end_date)

        return df