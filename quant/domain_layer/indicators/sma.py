"""
Simple Moving Average (SMA)
=========================================

嚴格實作：
- t 日的 SMA 值使用 [t-window, t-1] 的數據計算
- 自動套用 1 日延遲
- 提供增量計算支援
"""

import pandas as pd
import numpy as np
from typing import Optional
from datetime import date

from quant.domain_layer.indicators.base_indicator import (
    BaseIndicator,
    IncrementalIndicator,
    IndicatorType
)
from core.domain_keys import StockField


class SMAIndicator(IncrementalIndicator):
    """
    簡單移動平均
    
    計算邏輯：
    - SMA(t) = Mean(Price[t-window:t-1])  # 使用前 window 天的數據
    - 自動延遲 1 日 (lag_days=1)
    
    Example:
        >>> sma = SMAIndicator(window=20, price_field=StockField.CLOSE_PRICE)
        >>> result = sma.calculate(data)
        >>> # result[t] 是基於 data[t-window:t-1] 計算的
    """
    
    def __init__(
        self,
        window: int,
        price_field: StockField = StockField.CLOSE_PRICE,
        name: Optional[str] = None
    ):
        """
        Args:
            window: 移動平均視窗 (例如 5, 20, 60)
            price_field: 價格欄位 (預設收盤價)
            name: 指標名稱 (預設自動生成)
        """
        if window < 1:
            raise ValueError("Window must be >= 1")
        
        self.window = window
        self.price_field = price_field
        
        if name is None:
            name = f"SMA_{window}"
        
        super().__init__(
            name=name,
            indicator_type=IndicatorType.PRICE,
            lag_days=1,
            min_periods=window
        )
        
        # 增量計算狀態
        self._state = {
            'buffer': [],  # 保存最近 window 筆數據
            'sum': 0.0
        }
    
    def calculate(
        self,
        data: pd.DataFrame,
        as_of_date: Optional[date] = None
    ) -> pd.Series:
        """
        計算 SMA (批次模式)
        
        Args:
            data: 歷史數據 (必須包含 price_field)
            as_of_date: 計算截止日期
            
        Returns:
            pd.Series: SMA 值序列
        """
        self._validate_data(data)
        
        price_col = self.price_field.value
        
        if price_col not in data.columns:
            raise ValueError(f"Column '{price_col}' not found in data")
        
        # 過濾至指定日期
        df = self._filter_by_date(data, as_of_date)
        
        if len(df) < self.window:
            # 數據不足，返回全 NaN
            return pd.Series(np.nan, index=df.index, name=self.name)
        
        # --- 核心計算：滑動平均 ---
        price_series = df[price_col]
        
        # 使用 rolling() 計算
        # 這裡計算的是 [t-window+1, t] 的平均
        raw_sma = price_series.rolling(
            window=self.window,
            min_periods=self.window
        ).mean()
        
        # 將結果向後位移，使得 SMA(t) 實際上是基於 [t-window, t-1] 計算
        lagged_sma = self._apply_lag(raw_sma)
        
        self.log_calculation(
            as_of_date=df.index[-1].date() if as_of_date is None else as_of_date,
            data_start=df.index[0].date(),
            data_end=df.index[-1].date(),
            result_count=len(lagged_sma),
            window=self.window
        )
        
        return lagged_sma
    
    def get_required_history(self) -> int:
        """需要至少 window 天的歷史數據"""
        return self.window
    
    def update(self, new_data: pd.Series, timestamp) -> float:
        """
        增量更新 (實盤模式)
        
        Args:
            new_data: 新數據點
            timestamp: 時間戳
            
        Returns:
            float: 更新後的 SMA 值
        """
        price_col = self.price_field.value
        
        if price_col not in new_data.index:
            raise ValueError(f"Column '{price_col}' not found in new_data")
        
        new_price = float(new_data[price_col])
        
        # 更新緩衝區
        buffer = self._state['buffer']
        buffer.append(new_price)
        
        # 維持視窗大小
        if len(buffer) > self.window:
            old_price = buffer.pop(0)
            self._state['sum'] -= old_price
        
        self._state['sum'] += new_price
        
        # 計算 SMA
        if len(buffer) < self.window:
            return np.nan
        
        return self._state['sum'] / self.window
    
    def reset_state(self):
        """重置增量狀態"""
        self._state = {
            'buffer': [],
            'sum': 0.0
        }


class EMASMAIndicator(BaseIndicator):
    """
    指數移動平均 (EMA) - No-Lookahead 版本
    
    計算邏輯：
    - EMA(t) = α * Price(t-1) + (1-α) * EMA(t-1)
    - α = 2 / (window + 1)
    """
    
    def __init__(
        self,
        window: int,
        price_field: StockField = StockField.CLOSE_PRICE,
        name: Optional[str] = None
    ):
        """
        Args:
            window: EMA 週期
            price_field: 價格欄位
            name: 指標名稱
        """
        if window < 1:
            raise ValueError("Window must be >= 1")
        
        self.window = window
        self.price_field = price_field
        self.alpha = 2.0 / (window + 1)
        
        if name is None:
            name = f"EMA_{window}"
        
        super().__init__(
            name=name,
            indicator_type=IndicatorType.PRICE,
            lag_days=1,
            min_periods=window
        )
    
    def calculate(
        self,
        data: pd.DataFrame,
        as_of_date: Optional[date] = None
    ) -> pd.Series:
        """計算 EMA"""
        self._validate_data(data)
        
        price_col = self.price_field.value
        
        if price_col not in data.columns:
            raise ValueError(f"Column '{price_col}' not found in data")
        
        df = self._filter_by_date(data, as_of_date)
        
        if len(df) < self.window:
            return pd.Series(np.nan, index=df.index, name=self.name)
        
        # 計算 EMA (使用 pandas ewm)
        price_series = df[price_col]
        
        raw_ema = price_series.ewm(
            span=self.window,
            min_periods=self.window,
            adjust=False
        ).mean()
        
        lagged_ema = self._apply_lag(raw_ema)
        
        return lagged_ema
    
    def get_required_history(self) -> int:
        return self.window


def create_sma_indicator(
    window: int,
    price_field: StockField = StockField.CLOSE_PRICE
) -> SMAIndicator:
    """
    工廠函數：建立 SMA 指標
    
    Args:
        window: 移動平均視窗
        price_field: 價格欄位
        
    Returns:
        SMAIndicator: 指標實例
    """
    return SMAIndicator(window=window, price_field=price_field)


def create_ema_indicator(
    window: int,
    price_field: StockField = StockField.CLOSE_PRICE
) -> EMASMAIndicator:
    """
    工廠函數：建立 EMA 指標
    
    Args:
        window: EMA 週期
        price_field: 價格欄位
        
    Returns:
        EMASMAIndicator: 指標實例
    """
    return EMASMAIndicator(window=window, price_field=price_field)