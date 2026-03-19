from datetime import date
from typing import Set
from sqlalchemy import select, distinct, extract
from sqlalchemy.orm import Session
from quant.data_layer.models.market_data import DailyQuote

class MarketStatusRepository:
    """
    市場狀態查詢庫
    
    職責: 提供「確認某日是否為交易日」的資料庫查詢服務
    """
    def __init__(self, session: Session):
        """
        初始化 Repository
        
        Args:
            session: SQLAlchemy Session 實例
        """
        self.session = session
        
    def has_trading_data(self, target_date: date) -> bool:
        """
        檢查指定日期是否有任何個股成交資料
        
        Args:
            target_date: 日期物件
            
        Returns:
            bool: 若有任何一筆 DailyQuote 資料則回傳 True
        """
        stmt = select(DailyQuote.company_code).where(
            DailyQuote.date == target_date
        ).limit(1)
        
        result = self.session.execute(stmt).first()
        return result is not None

    def get_trading_dates_in_year(self, year: int) -> Set[date]:
        """
        取得指定年份所有有交易資料的日期集合
        
        Args:
            year: 年份 (例如: 2024)
            
        Returns:
            Set[date]: 該年度所有交易日期的集合
            
        Example:
            >>> repo = MarketStatusRepository(session)
            >>> trading_dates = repo.get_trading_dates_in_year(2024)
            >>> date(2024, 1, 2) in trading_dates
            True
        """
        stmt = select(distinct(DailyQuote.date)).where(
            extract('year', DailyQuote.date) == year
        ).order_by(DailyQuote.date)
        
        result = self.session.execute(stmt).scalars().all()
        return set(result)