"""
Liquidity Filter - 流動性過濾器
==============================

職責：在交易執行前檢查流動性約束，防止策略超出市場容量。

核心功能：
1. ADV 限制檢查
2. 市場衝擊估算
3. 流動性評分閾值
4. 動態部位調整
"""

import pandas as pd
import numpy as np
from typing import Optional, Dict, Any
from dataclasses import dataclass
from enum import Enum

from core.domain_keys import StockField
from quant.domain_layer.indicators.liquidity import (
    calculate_adv,
    calculate_market_impact,
    calculate_liquidity_score
)


class LiquidityFilterMode(str, Enum):
    """流動性過濾模式"""
    STRICT = "strict"
    ADAPTIVE = "adaptive"
    WARNING = "warning" 


@dataclass
class LiquidityConstraints:
    """
    流動性約束條件
    
    Attributes:
        max_adv_participation: 最大 ADV 參與率 (預設 3%)
        max_market_impact: 最大可接受市場衝擊 (預設 50 bps)
        min_liquidity_score: 最低流動性評分 (0-100，預設 30)
        min_adv: 最低 ADV 要求 (股數，預設 None)
        adv_window: ADV 計算視窗 (日，預設 20)
    """
    max_adv_participation: float = 0.03     # 3%
    max_market_impact: float = 0.005        # 50 bps
    min_liquidity_score: float = 30.0       # 0-100
    min_adv: Optional[float] = None         # 最低 ADV (股數)
    adv_window: int = 20


@dataclass
class LiquidityCheckResult:
    """
    流動性檢查結果
    
    Attributes:
        passed: 是否通過檢查
        adjusted_shares: 調整後的股數 (若需要)
        violation_reasons: 違規原因列表
        metrics: 相關指標
    """
    passed: bool
    adjusted_shares: int
    violation_reasons: list
    metrics: Dict[str, float]


class LiquidityFilter:
    """
    流動性過濾器
    
    在交易執行前檢查是否滿足流動性約束。
    支援三種模式：嚴格、適應、警告。
    """
    
    def __init__(
        self,
        constraints: Optional[LiquidityConstraints] = None,
        mode: LiquidityFilterMode = LiquidityFilterMode.ADAPTIVE
    ):
        """
        Args:
            constraints: 流動性約束條件
            mode: 過濾模式
        """
        self.constraints = constraints if constraints else LiquidityConstraints()
        self.mode = mode
        
        self.stats = {
            'total_checks': 0,
            'passed': 0,
            'adjusted': 0,
            'rejected': 0
        }
    
    def check(
        self,
        target_shares: int,
        market_data: pd.Series,
        historical_data: Optional[pd.DataFrame] = None
    ) -> LiquidityCheckResult:
        """
        檢查交易是否符合流動性約束
        
        Args:
            target_shares: 目標交易股數
            market_data: 當日市場數據 (Series)
            historical_data: 歷史數據 (用於計算 ADV)
            
        Returns:
            LiquidityCheckResult: 檢查結果
        """
        self.stats['total_checks'] += 1
        
        violations = []
        metrics = {}
        adjusted_shares = target_shares
        
        # =============================================
        # 1. ADV 檢查
        # =============================================
        adv = self._get_adv(market_data, historical_data)
        
        if adv is not None and adv > 0:
            metrics['adv'] = adv
            
            # 計算參與率
            participation_rate = target_shares / adv
            metrics['participation_rate'] = participation_rate
            
            # 檢查是否超過最大參與率
            if participation_rate > self.constraints.max_adv_participation:
                violations.append(
                    f"ADV participation rate {participation_rate:.2%} exceeds limit "
                    f"{self.constraints.max_adv_participation:.2%}"
                )
                
                # 適應模式：調整部位
                if self.mode == LiquidityFilterMode.ADAPTIVE:
                    adjusted_shares = int(adv * self.constraints.max_adv_participation)
            
            # 檢查最低 ADV 要求
            if self.constraints.min_adv and adv < self.constraints.min_adv:
                violations.append(
                    f"ADV {adv:,.0f} below minimum requirement {self.constraints.min_adv:,.0f}"
                )
        
        # =============================================
        # 2. 市場衝擊檢查
        # =============================================
        if adv is not None and adv > 0:
            impact = self._estimate_market_impact(adjusted_shares, adv)
            metrics['estimated_impact'] = impact
            
            if impact > self.constraints.max_market_impact:
                violations.append(
                    f"Estimated market impact {impact:.4%} exceeds limit "
                    f"{self.constraints.max_market_impact:.4%}"
                )
                
                # 適應模式：進一步調整部位
                if self.mode == LiquidityFilterMode.ADAPTIVE:
                    # 反推可接受的最大部位
                    max_shares = self._calculate_max_shares_by_impact(
                        adv,
                        self.constraints.max_market_impact
                    )
                    adjusted_shares = min(adjusted_shares, max_shares)
        
        # =============================================
        # 3. 流動性評分檢查
        # =============================================
        if historical_data is not None and not historical_data.empty:
            try:
                liq_score = calculate_liquidity_score(historical_data)
                current_score = liq_score.iloc[-1]
                metrics['liquidity_score'] = current_score
                
                if current_score < self.constraints.min_liquidity_score:
                    violations.append(
                        f"Liquidity score {current_score:.1f} below minimum "
                        f"{self.constraints.min_liquidity_score:.1f}"
                    )
            except Exception:
                # 若計算失敗，不阻止交易
                pass
        
        # =============================================
        # 4. 決定結果
        # =============================================
        if not violations:
            # 無違規
            self.stats['passed'] += 1
            return LiquidityCheckResult(
                passed=True,
                adjusted_shares=target_shares,
                violation_reasons=[],
                metrics=metrics
            )
        
        # 有違規情況
        if self.mode == LiquidityFilterMode.STRICT:
            # 嚴格模式：拒絕交易
            self.stats['rejected'] += 1
            return LiquidityCheckResult(
                passed=False,
                adjusted_shares=0,
                violation_reasons=violations,
                metrics=metrics
            )
        
        elif self.mode == LiquidityFilterMode.ADAPTIVE:
            # 適應模式：調整部位
            if adjusted_shares < target_shares:
                self.stats['adjusted'] += 1
                return LiquidityCheckResult(
                    passed=True,
                    adjusted_shares=adjusted_shares,
                    violation_reasons=violations,
                    metrics=metrics
                )
            else:
                # 無法調整（例如流動性評分過低）
                self.stats['rejected'] += 1
                return LiquidityCheckResult(
                    passed=False,
                    adjusted_shares=0,
                    violation_reasons=violations,
                    metrics=metrics
                )
        
        else:  # WARNING mode
            # 警告模式：允許交易但記錄違規
            self.stats['passed'] += 1
            return LiquidityCheckResult(
                passed=True,
                adjusted_shares=target_shares,
                violation_reasons=violations,
                metrics=metrics
            )
    
    def _get_adv(
        self,
        current_data: pd.Series,
        historical_data: Optional[pd.DataFrame]
    ) -> Optional[float]:
        """
        獲取 ADV（平均日成交量）
        
        優先使用歷史數據計算，否則使用當日成交量
        """
        vol_col = StockField.TRADE_VOLUME.value
        
        # 優先：從歷史數據計算
        if historical_data is not None and not historical_data.empty:
            if vol_col in historical_data.columns:
                adv_series = calculate_adv(
                    historical_data[vol_col],
                    window=self.constraints.adv_window
                )
                if not adv_series.empty:
                    return adv_series.iloc[-1]
        
        # 備案：使用當日成交量
        if vol_col in current_data.index:
            return float(current_data[vol_col])
        
        return None
    
    def _estimate_market_impact(self, shares: int, adv: float) -> float:
        """
        估算市場衝擊
        
        使用簡化的平方根模型：
        Impact = k * sqrt(shares / ADV)
        """
        if adv <= 0:
            return 0.0
        
        participation = shares / adv
        
        # 衝擊係數 (依市場調整)
        impact_coefficient = 0.1  # 10 bps base
        
        impact = impact_coefficient * np.sqrt(participation)
        
        return impact
    
    def _calculate_max_shares_by_impact(
        self,
        adv: float,
        max_impact: float
    ) -> int:
        """
        根據最大可接受衝擊反推最大部位
        
        從 Impact = k * sqrt(shares / ADV) 反推：
        shares = (Impact / k)^2 * ADV
        """
        impact_coefficient = 0.1
        
        max_participation = (max_impact / impact_coefficient) ** 2
        max_shares = int(max_participation * adv)
        
        return max_shares
    
    def get_statistics(self) -> Dict[str, Any]:
        """獲取過濾統計數據"""
        total = self.stats['total_checks']
        
        if total == 0:
            return self.stats
        
        return {
            **self.stats,
            'pass_rate': self.stats['passed'] / total,
            'adjust_rate': self.stats['adjusted'] / total,
            'reject_rate': self.stats['rejected'] / total
        }
    
    def reset_statistics(self):
        """重置統計數據"""
        self.stats = {
            'total_checks': 0,
            'passed': 0,
            'adjusted': 0,
            'rejected': 0
        }


def create_liquidity_filter(
    max_adv_pct: float = 0.03,
    mode: str = "adaptive"
) -> LiquidityFilter:
    """
    工廠函數：快速創建流動性過濾器
    
    Args:
        max_adv_pct: 最大 ADV 參與率 (預設 3%)
        mode: 模式 ('strict', 'adaptive', 'warning')
        
    Returns:
        LiquidityFilter: 過濾器實例
        
    Example:
        >>> filter = create_liquidity_filter(max_adv_pct=0.05, mode="strict")
    """
    constraints = LiquidityConstraints(
        max_adv_participation=max_adv_pct
    )
    
    filter_mode = LiquidityFilterMode(mode.lower())
    
    return LiquidityFilter(
        constraints=constraints,
        mode=filter_mode
    )