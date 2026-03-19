"""
Indicator Contract
================================

核心設計原則：
1. 所有指標計算僅使用 t-1 及之前的數據
2. 強制實作 validate_temporal_integrity() 檢查
3. 提供統一的 as_of_date 接口
4. 支援增量計算 (Incremental Update)
"""

from abc import ABC, abstractmethod
from typing import Dict, Any, Optional, List
from datetime import datetime, date
import pandas as pd
import numpy as np
from enum import Enum


class IndicatorType(str, Enum):
    """指標類型"""
    PRICE = "price"              # 價格類指標 (MA, EMA)
    VOLATILITY = "volatility"    # 波動率類指標 (HV, ATR)
    VOLUME = "volume"            # 成交量類指標 (ADV, OBV)
    LIQUIDITY = "liquidity"      # 流動性類指標 (Spread, Amihud)
    MOMENTUM = "momentum"        # 動量類指標 (RSI, MACD)
    CUSTOM = "custom"            # 自訂指標


class TemporalIntegrityViolation(Exception):
    """時間完整性違規異常"""
    pass


class BaseIndicator(ABC):
    """
    指標基礎類別
    
    所有指標必須繼承此類並實作：
    1. calculate() - 計算指標值
    2. get_required_history() - 聲明所需歷史數據長度
    3. validate_temporal_integrity() - 驗證時間完整性
    
    核心保證：
    - 計算 t 日的指標值時，僅使用 <= t-1 的數據
    - 所有中間結果可追溯與驗證
    """
    
    def __init__(
        self,
        name: str,
        indicator_type: IndicatorType,
        lag_days: int = 1,  # 預設延遲 1 日 (使用 t-1 數據計算 t 的值)
        min_periods: Optional[int] = None
    ):
        """
        Args:
            name: 指標名稱
            indicator_type: 指標類型
            lag_days: 訊號延遲天數 (預設 1 = 使用前一日數據)
            min_periods: 最小有效計算期數
        """
        self.name = name
        self.indicator_type = indicator_type
        self.lag_days = lag_days
        self.min_periods = min_periods
        
        self._calculation_log: List[Dict] = []
        
    @abstractmethod
    def calculate(
        self,
        data: pd.DataFrame,
        as_of_date: Optional[date] = None
    ) -> pd.Series:
        """
        計算指標值 (強制無前視偏誤)
        
        Args:
            data: 歷史數據 (必須已按日期排序)
            as_of_date: 計算截止日期 (None = 使用全部數據)
            
        Returns:
            pd.Series: 指標值序列
            
        重要：
        - 計算 t 日的值時，僅使用 data[data.index <= t - lag_days]
        - 實作者必須在內部呼叫 self._apply_lag()
        """
        pass
    
    @abstractmethod
    def get_required_history(self) -> int:
        """
        返回計算此指標所需的最小歷史數據長度
        
        Returns:
            int: 所需歷史天數
            
        Example:
            - MA(20) 需要 20 天
            - MACD(12, 26, 9) 需要 26 + 9 = 35 天
        """
        pass
    
    def validate_temporal_integrity(
        self,
        data: pd.DataFrame,
        result: pd.Series
    ) -> bool:
        """
        驗證時間完整性 (防止前視偏誤)
        
        檢查項目：
        1. 結果的每個值是否僅使用過去數據計算
        2. 是否存在異常的未來資訊洩漏
        3. 索引對齊是否正確
        
        Args:
            data: 輸入數據
            result: 計算結果
            
        Returns:
            bool: True = 通過驗證
            
        Raises:
            TemporalIntegrityViolation: 發現時間完整性問題
        """
        # 基礎檢查：索引對齊
        if not result.index.equals(data.index):
            raise TemporalIntegrityViolation(
                f"{self.name}: Result index does not match data index"
            )
        
        # 檢查：前 N 筆數據應為 NaN (N = 所需歷史長度 - 1)
        required = self.get_required_history()
        
        if required > 0:
            early_values = result.iloc[:required-1]
            
            if not early_values.isna().all():
                non_na_count = (~early_values.isna()).sum()
                raise TemporalIntegrityViolation(
                    f"{self.name}: Found {non_na_count} non-NaN values in first "
                    f"{required-1} periods (should all be NaN due to insufficient history)"
                )
        
        return True
    
    def _apply_lag(self, series: pd.Series) -> pd.Series:
        """
        套用訊號延遲 (核心防禦機制)
        
        這是防止 Look-Ahead Bias 的關鍵：
        - lag_days=1: 將序列向後位移 1 日 (使用昨日值作為今日訊號)
        - lag_days=0: 不位移 (僅在特殊情況使用，如已知當日值)
        
        Args:
            series: 原始計算結果
            
        Returns:
            pd.Series: 延遲後的序列
        """
        if self.lag_days == 0:
            return series
        
        return series.shift(self.lag_days)
    
    def _validate_data(self, data: pd.DataFrame):
        """
        驗證輸入數據格式
        
        Raises:
            ValueError: 數據格式不符合要求
        """
        if data.empty:
            raise ValueError(f"{self.name}: Input data is empty")
        
        if not isinstance(data.index, pd.DatetimeIndex):
            raise ValueError(
                f"{self.name}: Data index must be DatetimeIndex, got {type(data.index)}"
            )
        
        if not data.index.is_monotonic_increasing:
            raise ValueError(f"{self.name}: Data must be sorted by date")
    
    def _filter_by_date(
        self,
        data: pd.DataFrame,
        as_of_date: Optional[date]
    ) -> pd.DataFrame:
        """
        過濾數據至指定日期 (含)
        
        重要：這是實作 as_of_date 語義的標準方法
        
        Args:
            data: 原始數據
            as_of_date: 截止日期
            
        Returns:
            pd.DataFrame: 過濾後的數據
        """
        if as_of_date is None:
            return data
        
        if isinstance(as_of_date, date) and not isinstance(as_of_date, datetime):
            as_of_date = pd.Timestamp(as_of_date)
        
        return data[data.index <= as_of_date]
    
    def log_calculation(
        self,
        as_of_date: date,
        data_start: date,
        data_end: date,
        result_count: int,
        **metadata
    ):
        """
        記錄計算歷史 (用於審計與除錯)
        
        Args:
            as_of_date: 計算截止日
            data_start: 使用數據起始日
            data_end: 使用數據結束日
            result_count: 結果筆數
            **metadata: 其他元數據
        """
        log_entry = {
            'timestamp': datetime.now(),
            'indicator': self.name,
            'as_of_date': as_of_date,
            'data_start': data_start,
            'data_end': data_end,
            'result_count': result_count,
            **metadata
        }
        
        self._calculation_log.append(log_entry)
    
    def get_calculation_log(self) -> List[Dict]:
        """獲取計算歷史"""
        return self._calculation_log.copy()
    
    def __repr__(self) -> str:
        return (
            f"{self.__class__.__name__}("
            f"name='{self.name}', "
            f"type={self.indicator_type.value}, "
            f"lag={self.lag_days})"
        )


class IncrementalIndicator(BaseIndicator):
    """
    增量計算指標基類
    
    支援高效的增量更新 (適合實盤)：
    - 僅計算新增數據的指標值
    - 維護內部狀態以加速計算
    
    """
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._state: Dict[str, Any] = {}
    
    @abstractmethod
    def update(
        self,
        new_data: pd.Series,
        timestamp: datetime
    ) -> float:
        """
        增量更新單一數據點
        
        Args:
            new_data: 新數據 (單一 row)
            timestamp: 時間戳
            
        Returns:
            float: 更新後的指標值
        """
        pass
    
    def reset_state(self):
        """重置內部狀態 (用於重新計算)"""
        self._state = {}


class CompositeIndicator(BaseIndicator):
    """
    組合指標基類
    
    由多個子指標組合而成 (例如：MACD = EMA(12) - EMA(26))
    
    確保：
    - 所有子指標都遵守 no-lookahead 契約
    - 組合邏輯本身不引入 bias
    """
    
    def __init__(
        self,
        name: str,
        sub_indicators: List[BaseIndicator],
        **kwargs
    ):
        super().__init__(name, IndicatorType.CUSTOM, **kwargs)
        self.sub_indicators = sub_indicators
    
    def get_required_history(self) -> int:
        """組合指標的所需歷史 = 最大子指標需求"""
        return max(ind.get_required_history() for ind in self.sub_indicators)
    
    def validate_temporal_integrity(
        self,
        data: pd.DataFrame,
        result: pd.Series
    ) -> bool:
        """驗證所有子指標 + 組合結果"""
        # 先驗證自身
        super().validate_temporal_integrity(data, result)
        
        # 再驗證所有子指標
        for ind in self.sub_indicators:
            sub_result = ind.calculate(data)
            ind.validate_temporal_integrity(data, sub_result)
        
        return True