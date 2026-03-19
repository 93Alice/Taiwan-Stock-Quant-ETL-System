"""
Base Strategy - 策略基礎類別
=============================

定義統一的策略介面，符合 Open-Closed Principle。

核心理念：
- Strategy 只做一件事：產生訊號（Signal Generation）
- 不處理資料取得（由 Repository 負責）
- 不處理特徵計算（由 FeaturePipeline 負責）
- 不處理交易執行（由 Engine 負責）

輸入：Feature DataFrame
輸出：
- generate_signal() → pd.Series（1 / -1 / 0 訊號序列）
- generate_proposals() → List[TradeProposal]（逐日回測主介面）
- run() → Dict[str, Any]（含 signals 與 metadata）
"""

from abc import ABC, abstractmethod
from typing import Dict, Any, Optional, List
import pandas as pd
import numpy as np
from datetime import date
import logging

logger = logging.getLogger(__name__)


class BaseStrategy(ABC):
    """
    策略基礎類別
    
    所有策略必須繼承此類並實作：
    1. generate_signal() - 產生交易訊號
    2. get_required_features() - 聲明所需特徵
    3. validate() - 驗證策略邏輯
    
    核心保證：
    - 策略不直接存取資料庫
    - 策略不自行計算指標
    - 策略只負責訊號邏輯
    """
    
    def __init__(
        self,
        name: str,
        description: str = "",
        parameters: Optional[Dict[str, Any]] = None
    ):
        """
        Args:
            name: 策略名稱
            description: 策略描述
            parameters: 策略參數
        """
        self.name = name
        self.description = description
        self.parameters = parameters or {}
        
        self._signal_log: List[Dict] = []
    
    @abstractmethod
    def generate_signal(
        self,
        features: pd.DataFrame,
        as_of_date: Optional[date] = None
    ) -> pd.Series:
        """
        產生交易訊號（核心方法）
        
        Args:
            features: 特徵矩陣（來自 FeaturePipeline）
                - index: DatetimeIndex
                - columns: 特徵名稱（例如：SMA_20, HV_20）
            as_of_date: 計算截止日期
            
        Returns:
            pd.Series: 訊號序列
                - index: DatetimeIndex
                - values: 1 (買入), -1 (賣出), 0 (持有)
        
        - 此方法僅計算訊號，不執行交易
        - 訊號延遲由 Signal Pipeline 處理
        - 不可在此方法內存取資料庫或計算指標
        """
        pass
    
    @abstractmethod
    def get_required_features(self) -> List[str]:
        """
        聲明策略所需的特徵列表
        
        Returns:
            List[str]: 特徵名稱列表
            
        Example:
            return ['SMA_20', 'SMA_60', 'HV_20']
        """
        pass
    
    def validate(self, features: pd.DataFrame) -> Dict[str, Any]:
        """
        驗證策略可行性（檢查特徵是否齊全）
        
        Args:
            features: 特徵矩陣
            
        Returns:
            Dict[str, Any]: 驗證結果
                - passed: bool（是否通過）
                - errors: List[str]（錯誤訊息）
                - warnings: List[str]（警告訊息）
        """
        result = {
            'passed': True,
            'errors': [],
            'warnings': []
        }
        
        # 檢查必要特徵
        required_features = self.get_required_features()
        missing_features = [f for f in required_features if f not in features.columns]
        
        if missing_features:
            result['passed'] = False
            result['errors'].append(
                f"Missing required features: {missing_features}"
            )
        
        # 檢查資料完整性
        if features.empty:
            result['passed'] = False
            result['errors'].append("Feature DataFrame is empty")
        
        # 檢查索引類型
        if not isinstance(features.index, pd.DatetimeIndex):
            result['passed'] = False
            result['errors'].append(
                f"Index must be DatetimeIndex, got {type(features.index)}"
            )
        
        return result
    
    def run(
        self,
        features: pd.DataFrame,
        as_of_date: Optional[date] = None,
        validate_first: bool = True
    ) -> Dict[str, Any]:
        """
        執行策略
        
        Args:
            features: 特徵矩陣
            as_of_date: 計算截止日期
            validate_first: 是否先驗證
            
        Returns:
            Dict[str, Any]: 包含訊號與元數據
        """
        logger.info(f"Running strategy: {self.name}")
        
        if validate_first:
            validation = self.validate(features)
            
            if not validation['passed']:
                logger.error(f"Strategy validation failed: {validation['errors']}")
                raise ValueError(f"Strategy validation failed: {validation['errors']}")
            
            if validation['warnings']:
                for warning in validation['warnings']:
                    logger.warning(warning)
        
        signals = self.generate_signal(features, as_of_date)
        
        self._log_signal_generation(signals, as_of_date)

        return {
            'signals': signals,
            'metadata': {
                'strategy_name': self.name,
                'parameters': self.parameters,
                'signal_count': (signals != 0).sum(),
                'buy_signals': (signals == 1).sum(),
                'sell_signals': (signals == -1).sum(),
                'hold_signals': (signals == 0).sum()
            }
        }
    
    def _log_signal_generation(
        self,
        signals: pd.Series,
        as_of_date: Optional[date]
    ):
        """記錄訊號生成歷史"""
        log_entry = {
            'timestamp': pd.Timestamp.now(),
            'strategy_name': self.name,
            'as_of_date': as_of_date,
            'total_signals': len(signals),
            'non_zero_signals': (signals != 0).sum(),
            'buy_signals': (signals == 1).sum(),
            'sell_signals': (signals == -1).sum()
        }
        
        self._signal_log.append(log_entry)
    
    def get_signal_log(self) -> pd.DataFrame:
        """獲取訊號記錄"""
        if not self._signal_log:
            return pd.DataFrame()
        
        return pd.DataFrame(self._signal_log)
    
    def __repr__(self) -> str:
        return (
            f"{self.__class__.__name__}("
            f"name='{self.name}', "
            f"params={self.parameters})"
        )


class CrossSectionalStrategy(BaseStrategy):
    """
    橫斷面策略基礎類別（多股票排序策略）

    適用於：
    - 選股策略
    - 因子策略
    - 排序策略

    核心方法：
    - score_stocks(): 對所有股票打分數
    """

    def __init__(
        self,
        name: str,
        top_n: int = 20,
        long_only: bool = True,
        **kwargs
    ):
        """
        Args:
            name: 策略名稱
            top_n: 選擇前 N 檔股票
            long_only: 是否僅做多（True = 不放空）
            **kwargs: 其他參數
        """
        super().__init__(name, **kwargs)
        self.top_n = top_n
        self.long_only = long_only
    
    @abstractmethod
    def score_stocks(
        self,
        features: pd.DataFrame,
        date: pd.Timestamp
    ) -> pd.Series:
        """
        對股票打分數（橫斷面）
        
        Args:
            features: 特徵矩陣（Wide format: columns=stocks）
            date: 評分日期
            
        Returns:
            pd.Series: 分數（index=stock_code, values=score）
        """
        pass
    
    def generate_signal(
        self,
        features: pd.DataFrame,
        as_of_date: Optional[date] = None
    ) -> pd.Series:
        """
        生成訊號（基於打分）
        
        流程：
        1. 對每個日期打分
        2. 選擇 Top N
        3. 生成買入/賣出訊號
        """
        if features.empty:
            return pd.Series(dtype=int)
        
        signals = pd.Series(0, index=features.index, dtype=int)
        
        logger.warning(
            "CrossSectionalStrategy requires multi-stock features. "
            "Current implementation is simplified."
        )
        
        return signals


class TimeSeriesStrategy(BaseStrategy):
    """
    時間序列策略基礎類別（單一資產趨勢策略）
    
    適用於：
    - 均線策略
    - 動量策略
    - 波動率策略
    
    特點：
    - 基於單一資產的歷史數據
    - 關注時間序列特性（趨勢、動量、均值回歸）
    """
    
    def __init__(
        self,
        name: str,
        min_history: int = 30,
        **kwargs
    ):
        """
        Args:
            name: 策略名稱
            min_history: 最小歷史數據長度
            **kwargs: 其他參數
        """
        super().__init__(name, **kwargs)
        self.min_history = min_history
    
    def validate(self, features: pd.DataFrame) -> Dict[str, Any]:
        """驗證時間序列策略的特殊要求"""
        result = super().validate(features)
        
        if len(features) < self.min_history:
            result['passed'] = False
            result['errors'].append(
                f"Insufficient history: {len(features)} < {self.min_history}"
            )
        
        return result


# ========================================
# 工廠函數
# ========================================

def create_strategy(
    strategy_type: str,
    **kwargs
) -> BaseStrategy:
    """
    策略工廠函數
    
    Args:
        strategy_type: 策略類型（'time_series', 'cross_sectional'）
        **kwargs: 策略參數
        
    Returns:
        BaseStrategy: 策略實例
    """
    raise NotImplementedError("Strategy factory not implemented")