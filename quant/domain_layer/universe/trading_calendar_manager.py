"""
Trading Calendar Manager
===============

職責：
- 計算出目標交易日
"""
import logging
import pandas as pd
from typing import List, Dict, Any, Optional
from datetime import date

class TradingCalendarManager:
    """
    領域層單例：負責處理交易日曆的偏移運算與狀態查詢。
    """

    def __init__(self, trading_calendar: pd.DataFrame, current_date: date, is_backtest: bool):
        """
        Args:
            trading_calendar: 判斷是否為交易日的總表
            current_date: 當前日期
            is_backtest: 是否用於回測用途
        """
        self.trading_calendar = trading_calendar
        self.current_date = current_date
        self.is_backtest = is_backtest
        
    def run(self, trading_calendar: pd.DataFrame, current_date: date, is_backtest: bool) -> date:
        """
        計算最近一個「小於 current_date」的交易日
        """

        df = trading_calendar.copy()

        if not isinstance(df.index, pd.DatetimeIndex):
            df.index = pd.to_datetime(df.index)

        current_ts = pd.Timestamp(current_date)

        past_trading_days = df[
            (df.index < current_ts) &
            (df["is_trading_day"] == True)
        ]

        if past_trading_days.empty:
            raise ValueError(f"No trading day found before {current_ts.date()}")

        last_trading_day = past_trading_days.index.max()

        return last_trading_day.date()

# ================================
# 便捷函數
# ================================

def get_last_trading(trading_calendar: pd.DataFrame, current_date: date, is_backtest: bool) -> date:
    """
    取得小於 current_date 的最近一個交易日（便捷函數）
    
    Args:
        trading_calendar: 判斷是否為交易日的總表
        current_date: 當前日期
        is_backtest: 是否用於回測用途
    Returns:
        date: 最近一個交易日
    """
    
    tradingCalendarManger = TradingCalendarManager(
        trading_calendar=trading_calendar,
        current_date=current_date,
        is_backtest=is_backtest
    )
    
    return tradingCalendarManger.run(
        trading_calendar=trading_calendar,
        current_date=current_date,
        is_backtest=is_backtest
    )