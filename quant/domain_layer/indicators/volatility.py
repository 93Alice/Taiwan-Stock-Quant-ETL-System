"""
Volatility Indicators
===================================

- Historical Volatility: 使用 [t-window, t-1] 的報酬率計算
- ATR: 使用 [t-window, t-1] 的真實波幅計算
"""

import pandas as pd
import numpy as np
from typing import Optional
from datetime import date

from quant.domain_layer.indicators.base_indicator import (
    BaseIndicator,
    IndicatorType
)
from core.domain_keys import StockField


class HistoricalVolatilityIndicator(BaseIndicator):
    """
    歷史波動率
    
    計算邏輯：
    - HV(t) = Std(LogReturns[t-window:t-1]) * sqrt(252)
    - 使用對數報酬率
    - 年化處理
    """
    
    def __init__(
        self,
        window: int = 20,
        price_field: StockField = StockField.CLOSE_PRICE,
        annualize: bool = True,
        annualize_factor: int = 252,
        name: Optional[str] = None
    ):
        """
        Args:
            window: 計算視窗
            price_field: 價格欄位
            annualize: 是否年化
            annualize_factor: 年化因子 (日頻=252)
            name: 指標名稱
        """
        if window < 2:
            raise ValueError("Window must be >= 2")
        
        self.window = window
        self.price_field = price_field
        self.annualize = annualize
        self.annualize_factor = annualize_factor
        
        if name is None:
            name = f"HV_{window}"
        
        super().__init__(
            name=name,
            indicator_type=IndicatorType.VOLATILITY,
            lag_days=1,
            min_periods=window + 1  # 需要 window+1 筆價格才能算 window 筆報酬率
        )
    
    def calculate(
        self,
        data: pd.DataFrame,
        as_of_date: Optional[date] = None
    ) -> pd.Series:
        """計算歷史波動率"""
        self._validate_data(data)
        
        price_col = self.price_field.value
        
        if price_col not in data.columns:
            raise ValueError(f"Column '{price_col}' not found in data")
        
        df = self._filter_by_date(data, as_of_date)
        
        if len(df) < self.min_periods:
            return pd.Series(np.nan, index=df.index, name=self.name)
        
        # --- 核心計算 ---
        price_series = df[price_col]
        
        # 1. 計算對數報酬率
        log_returns = np.log(price_series / price_series.shift(1))
        
        # 2. 滑動標準差
        rolling_std = log_returns.rolling(
            window=self.window,
            min_periods=self.window
        ).std()
        
        # 3. 年化
        if self.annualize:
            volatility = rolling_std * np.sqrt(self.annualize_factor)
        else:
            volatility = rolling_std
        
        lagged_vol = self._apply_lag(volatility)
        
        self.log_calculation(
            as_of_date=df.index[-1].date() if as_of_date is None else as_of_date,
            data_start=df.index[0].date(),
            data_end=df.index[-1].date(),
            result_count=len(lagged_vol),
            window=self.window,
            annualized=self.annualize
        )
        
        return lagged_vol
    
    def get_required_history(self) -> int:
        return self.window + 1  # 需要多 1 筆計算首個報酬率


class ATRIndicator(BaseIndicator):
    """
    Average True Range (ATR)
    
    計算邏輯：
    - TR(t) = Max(High(t-1) - Low(t-1), |High(t-1) - Close(t-2)|, |Low(t-1) - Close(t-2)|)
    - ATR(t) = EMA(TR[t-window:t-1])
    """
    
    def __init__(
        self,
        window: int = 14,
        name: Optional[str] = None
    ):
        """
        Args:
            window: ATR 計算週期
            name: 指標名稱
        """
        if window < 1:
            raise ValueError("Window must be >= 1")
        
        self.window = window
        
        if name is None:
            name = f"ATR_{window}"
        
        super().__init__(
            name=name,
            indicator_type=IndicatorType.VOLATILITY,
            lag_days=1,
            min_periods=window + 1
        )
    
    def calculate(
        self,
        data: pd.DataFrame,
        as_of_date: Optional[date] = None
    ) -> pd.Series:
        """計算 ATR"""
        self._validate_data(data)
        
        high_col = StockField.HIGH_PRICE.value
        low_col = StockField.LOW_PRICE.value
        close_col = StockField.CLOSE_PRICE.value
        
        required_cols = [high_col, low_col, close_col]
        missing = [c for c in required_cols if c not in data.columns]
        
        if missing:
            raise ValueError(f"Missing columns: {missing}")
        
        df = self._filter_by_date(data, as_of_date)
        
        if len(df) < self.min_periods:
            return pd.Series(np.nan, index=df.index, name=self.name)
        
        # --- 核心計算：True Range ---
        high = df[high_col]
        low = df[low_col]
        close = df[close_col]
        
        prev_close = close.shift(1)
        
        # TR 的三種定義
        tr1 = high - low
        tr2 = (high - prev_close).abs()
        tr3 = (low - prev_close).abs()
        
        # 取最大值
        true_range = pd.concat([tr1, tr2, tr3], axis=1).max(axis=1)
        
        # --- ATR：使用 Wilder's Smoothing (等同於 EMA) ---
        alpha = 1.0 / self.window
        
        atr = true_range.ewm(
            alpha=alpha,
            min_periods=self.window,
            adjust=False
        ).mean()
        
        lagged_atr = self._apply_lag(atr)
        
        return lagged_atr
    
    def get_required_history(self) -> int:
        return self.window + 1


class RealizedVolatilityIndicator(BaseIndicator):
    """
    Realized Volatility (高頻波動率估計)
    
    使用 Garman-Klass 估計器 (比簡單報酬率更精確)
    
    GK = sqrt((1/2) * (log(H/L))^2 - (2*log(2) - 1) * (log(C/O))^2)
    """
    
    def __init__(
        self,
        window: int = 20,
        annualize: bool = True,
        annualize_factor: int = 252,
        name: Optional[str] = None
    ):
        """
        Args:
            window: 計算視窗
            annualize: 是否年化
            annualize_factor: 年化因子
            name: 指標名稱
        """
        if window < 1:
            raise ValueError("Window must be >= 1")
        
        self.window = window
        self.annualize = annualize
        self.annualize_factor = annualize_factor
        
        if name is None:
            name = f"RV_GK_{window}"
        
        super().__init__(
            name=name,
            indicator_type=IndicatorType.VOLATILITY,
            lag_days=1,
            min_periods=window
        )
    
    def calculate(
        self,
        data: pd.DataFrame,
        as_of_date: Optional[date] = None
    ) -> pd.Series:
        """計算 Garman-Klass Realized Volatility"""
        self._validate_data(data)
        
        high_col = StockField.HIGH_PRICE.value
        low_col = StockField.LOW_PRICE.value
        open_col = StockField.OPEN_PRICE.value
        close_col = StockField.CLOSE_PRICE.value
        
        required_cols = [high_col, low_col, open_col, close_col]
        missing = [c for c in required_cols if c not in data.columns]
        
        if missing:
            raise ValueError(f"Missing columns: {missing}")
        
        df = self._filter_by_date(data, as_of_date)
        
        if len(df) < self.min_periods:
            return pd.Series(np.nan, index=df.index, name=self.name)
        
        # --- Garman-Klass 公式 ---
        high = df[high_col]
        low = df[low_col]
        open_price = df[open_col]
        close = df[close_col]
        
        # 避免 log(0)
        hl_ratio = (high / low).replace(0, np.nan)
        co_ratio = (close / open_price).replace(0, np.nan)
        
        term1 = 0.5 * np.log(hl_ratio) ** 2
        term2 = (2 * np.log(2) - 1) * np.log(co_ratio) ** 2
        
        daily_variance = term1 - term2
        
        # 滑動平均
        rolling_variance = daily_variance.rolling(
            window=self.window,
            min_periods=self.window
        ).mean()
        
        # 轉換為波動率
        volatility = np.sqrt(rolling_variance)
        
        # 年化
        if self.annualize:
            volatility = volatility * np.sqrt(self.annualize_factor)
        
        # 套用延遲
        lagged_vol = self._apply_lag(volatility)
        
        return lagged_vol
    
    def get_required_history(self) -> int:
        return self.window


def create_volatility_indicator(
    window: int = 20,
    method: str = "historical",
    **kwargs
) -> BaseIndicator:
    """
    工廠函數：建立波動率指標
    
    Args:
        window: 計算視窗
        method: 方法 ("historical", "atr", "realized")
        **kwargs: 其他參數
        
    Returns:
        BaseIndicator: 波動率指標實例
    """
    if method == "historical":
        return HistoricalVolatilityIndicator(window=window, **kwargs)
    elif method == "atr":
        return ATRIndicator(window=window, **kwargs)
    elif method == "realized":
        return RealizedVolatilityIndicator(window=window, **kwargs)
    else:
        raise ValueError(f"Unknown method: {method}")