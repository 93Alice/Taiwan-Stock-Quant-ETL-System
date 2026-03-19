"""
Trading Calendar Data Loader - 交易日資料載入器
====================================

職責：
- 載入交易日資料
"""

import logging
from sqlalchemy.orm import Session
import pandas as pd

from quant.data_layer.repositories.calendar_repository import CalendarRepository

logger = logging.getLogger(__name__)


class TradingCalendarDataLoader:
    """
    交易日資料載入器
    """
    
    def __init__(self, session: Session):
        """
        Args:
            session: SQLAlchemy Session
        """
        self.session = session
        self.calendar_repo = CalendarRepository(session)
        
        logger.info("Trading Calendar initialized")
    
    def run(self) -> pd.DataFrame:
        """
        載入交易日曆
        
        Returns:
            pd.DataFrame: Index (date), Columns: [is_trading_day]
        """
        logger.info("Loading trading calendar")
        trading_calendar = self.calendar_repo.get_trading_calendar()
        logger.info(f"Loaded {len(trading_calendar)} calendar entries")
        return trading_calendar
    