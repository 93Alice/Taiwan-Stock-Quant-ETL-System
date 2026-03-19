"""
Trade Proposal - 交易提議
=========================

定義 Strategy → Engine 之間的標準介面。

設計原則：
- Strategy 產生 Proposal（意圖）
- RiskManager 檢查 Proposal（風控）
- Sizer 計算股數（部位）
- Engine 執行 Proposal（成交）

關鍵：Proposal ≠ Order
- Proposal 是「意圖」（想做什麼）
- Order 是「指令」（實際下單）
"""

from dataclasses import dataclass
from typing import Optional
from enum import Enum
from datetime import datetime


class ProposalAction(str, Enum):
    """交易動作"""
    BUY = "BUY" 
    SELL = "SELL"
    HOLD = "HOLD"


@dataclass
class TradeProposal:
    """
    交易提議（Strategy 產生）
    
    Attributes:
        symbol: 股票代碼
        action: 交易動作（BUY / SELL / HOLD）
        target_weight: 目標權重（佔總資金比例）
        limit_price: 限價
        stop_loss: 停損價
        take_profit: 停利價
        reason: 提議理由（用於審計）
        strategy_name: 策略名稱
        confidence: 信心分數（0-1）
        timestamp: 提議時間
    
    範例：
        >>> proposal = TradeProposal(
        ...     symbol="2330",
        ...     action=ProposalAction.BUY,
        ...     target_weight=0.1,  # 配置 10% 資金
        ...     reason="MA Crossover",
        ...     strategy_name="SMA_Strategy"
        ... )
    """
    symbol: str
    action: ProposalAction
    target_weight: float = 0.0
    
    limit_price: Optional[float] = None
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None
    
    reason: str = ""
    strategy_name: str = ""
    confidence: Optional[float] = None
    timestamp: Optional[datetime] = None
    
    def __post_init__(self):
        """驗證提議合法性"""
        if self.action == ProposalAction.BUY:
            if not (0 < self.target_weight <= 1.0):
                raise ValueError(
                    f"Invalid target_weight for BUY: {self.target_weight}, "
                    f"must be in (0, 1]"
                )
        
        elif self.action == ProposalAction.SELL:
            if self.target_weight != 0.0:
                # 賣出時 target_weight 應為 0（全部平倉）
                pass
        
        if self.confidence is not None:
            if not (0 <= self.confidence <= 1.0):
                raise ValueError(
                    f"Invalid confidence: {self.confidence}, must be in [0, 1]"
                )
        
        # 自動填入時間戳
        if self.timestamp is None:
            self.timestamp = datetime.now()
    
    def is_buy(self) -> bool:
        """是否為買入提議"""
        return self.action == ProposalAction.BUY
    
    def is_sell(self) -> bool:
        """是否為賣出提議"""
        return self.action == ProposalAction.SELL
    
    def is_hold(self) -> bool:
        """是否為持有"""
        return self.action == ProposalAction.HOLD
    
    def has_stop_loss(self) -> bool:
        """是否設定停損"""
        return self.stop_loss is not None
    
    def has_take_profit(self) -> bool:
        """是否設定停利"""
        return self.take_profit is not None
    
    def __repr__(self) -> str:
        return (
            f"TradeProposal("
            f"{self.action.value} {self.symbol}, "
            f"weight={self.target_weight:.2%}, "
            f"strategy={self.strategy_name})"
        )


# ============================================
# 便捷函數
# ============================================

def create_buy_proposal(
    symbol: str,
    target_weight: float,
    strategy_name: str = "",
    reason: str = "",
    **kwargs
) -> TradeProposal:
    """
    創建買入提議（便捷函數）
    
    Args:
        symbol: 股票代碼
        target_weight: 目標權重
        strategy_name: 策略名稱
        reason: 提議理由
        **kwargs: 其他參數
        
    Returns:
        TradeProposal: 買入提議
    """
    return TradeProposal(
        symbol=symbol,
        action=ProposalAction.BUY,
        target_weight=target_weight,
        strategy_name=strategy_name,
        reason=reason,
        **kwargs
    )


def create_sell_proposal(
    symbol: str,
    strategy_name: str = "",
    reason: str = "",
    **kwargs
) -> TradeProposal:
    """
    創建賣出提議（便捷函數）
    
    Args:
        symbol: 股票代碼
        strategy_name: 策略名稱
        reason: 提議理由
        **kwargs: 其他參數
        
    Returns:
        TradeProposal: 賣出提議
    """
    return TradeProposal(
        symbol=symbol,
        action=ProposalAction.SELL,
        target_weight=0.0,
        strategy_name=strategy_name,
        reason=reason,
        **kwargs
    )


def create_hold_proposal(
    symbol: str,
    strategy_name: str = ""
) -> TradeProposal:
    """
    創建持有提議（便捷函數）
    
    Args:
        symbol: 股票代碼
        strategy_name: 策略名稱
        
    Returns:
        TradeProposal: 持有提議
    """
    return TradeProposal(
        symbol=symbol,
        action=ProposalAction.HOLD,
        target_weight=0.0,
        strategy_name=strategy_name
    )