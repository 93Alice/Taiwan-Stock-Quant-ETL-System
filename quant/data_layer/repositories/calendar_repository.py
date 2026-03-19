"""
Calendar Repository - 交易日資料存取層
===========================================

職責：
- 封裝所有與 trading_calendar 表的查詢邏輯
"""

from datetime import date, datetime
from typing import List, Optional, Dict, Any
from sqlalchemy import select, and_, func
from sqlalchemy.orm import Session
import pandas as pd

from quant.data_layer.repositories.base_repository import BaseRepository
from quant.data_layer.models.market_data import MarketHoliday


class CalendarRepository(BaseRepository[MarketHoliday]):
    """
    MarketHoliday 專屬的資料存取層
    職責：封裝所有針對 trading_calendar 表格的查詢邏輯
    """
    
    def __init__(self, session: Session):
        super().__init__(session, MarketHoliday)
        
    
    def get_trading_calendar(self) -> pd.DataFrame:
        """
        載入交易日對照表。

        使用 pd.read_sql 直接查詢，避免 ORM entity materialization。

        Returns:
            pd.DataFrame: index=date，columns=[is_trading_day]，按日期升序排序
        """
        
        columns = [
            MarketHoliday.date,
            MarketHoliday.is_trading_day
        ]
    
        stmt = (
            select(*columns)
            .order_by(
                MarketHoliday.date.asc(),
            )
        )
        
        df = pd.read_sql(stmt, self.session.bind)
        
        df.sort_values(["date"], inplace=True)

        df.set_index(["date"], inplace=True)

        return df