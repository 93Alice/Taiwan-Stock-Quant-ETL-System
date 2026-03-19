"""
Risk Manager - 風險管理器
=========================

職責：
1. 股票層風控：Stop Loss / Take Profit / Trailing Stop / Time Stop
2. 投資組合層風控：Max Drawdown / Exposure Cap / Leverage Control
3. 風控訊號生成：產生強制平倉 TradeProposal

設計原則：
- Risk Overlay（可覆蓋任何策略）
- 與 Strategy 完全解耦
- 提升策略長期存活機率
"""

import logging
from typing import Dict, List, Optional, Any
from dataclasses import dataclass
from datetime import datetime, timedelta
import pandas as pd

from quant.domain_layer.trading.trade_proposal import TradeProposal, ProposalAction

logger = logging.getLogger(__name__)


@dataclass
class RiskLimits:
    """
    風險限制參數
    
    股票層風控：
        max_loss_per_trade: 單筆最大虧損比例（預設 -2%）
        max_profit_target: 單筆獲利目標比例（預設 +5%）
        trailing_stop_pct: 移動停損百分比（預設 3%）
        max_holding_days: 最長持有天數（預設 None）
    
    投資組合層風控：
        max_drawdown: 最大回撤限制（預設 -20%）
        max_exposure: 最大持倉曝險比例（預設 100%）
        max_leverage: 最大槓桿倍數（預設 1.0）
        max_position_size: 單一持倉最大佔比（預設 20%）
    """
    # === 股票層風控 ===
    max_loss_per_trade: float = -0.02      # -2% 停損
    max_profit_target: float = 0.05        # +5% 停利
    trailing_stop_pct: float = 0.03        # 3% 移動停損
    max_holding_days: Optional[int] = None # 最長持有天數
    
    # === 投資組合層風控 ===
    max_drawdown: float = -0.20            # -20% 最大回撤
    max_exposure: float = 1.0              # 100% 曝險上限
    max_leverage: float = 1.0              # 不使用槓桿
    max_position_size: float = 0.20        # 單一持倉 20%
    
    # === 風控行為 ===
    enable_stop_loss: bool = True
    enable_take_profit: bool = True
    enable_trailing_stop: bool = True
    enable_time_stop: bool = False
    enable_drawdown_control: bool = True


@dataclass
class PositionRiskState:
    """
    持倉風險狀態追蹤
    
    追蹤每個持倉的：
    - 入場價格
    - 最高價格（用於移動停損）
    - 持有天數
    - 當前損益
    """
    symbol: str
    entry_price: float
    entry_date: datetime
    highest_price: float
    stop_loss_price: Optional[float] = None
    take_profit_price: Optional[float] = None
    trailing_stop_price: Optional[float] = None


class RiskManager:
    """
    風險管理器
    
    負責：
    1. 監控持倉風險
    2. 生成風控平倉訊號
    3. 檢查投資組合風險限制
    """
    
    def __init__(
        self,
        limits: RiskLimits,
        portfolio: Any
    ):
        """
        Args:
            limits: 風險限制參數
            portfolio: Portfolio 實例（用於查詢持倉與權益）
        """
        self.limits = limits
        self.portfolio = portfolio
        
        # 持倉風險狀態追蹤
        self.position_states: Dict[str, PositionRiskState] = {}
        
        # 投資組合風險狀態
        self.peak_equity: float = portfolio.initial_capital
        self.current_drawdown: float = 0.0
        
        self.stats = {
            'stop_loss_triggers': 0,
            'take_profit_triggers': 0,
            'trailing_stop_triggers': 0,
            'time_stop_triggers': 0,
            'drawdown_alerts': 0
        }

    def check_proposal(
        self,
        proposal: TradeProposal,
        current_price: float
    ) -> Optional[TradeProposal]:
        """
        檢查交易提議是否符合風控規則
        
        Args:
            proposal: 交易提議
            current_price: 當前價格
            
        Returns:
            Optional[TradeProposal]: 
                - 通過風控：返回原提議
                - 未通過：返回 None
        """
        # 檢查單一持倉大小限制
        if proposal.action == ProposalAction.BUY:
            target_value = self.portfolio.get_total_value() * proposal.target_weight
            total_value = self.portfolio.get_total_value()
            
            if total_value > 0:
                position_ratio = target_value / total_value
                
                if position_ratio > self.limits.max_position_size:
                    logger.warning(
                        f"Position size {position_ratio:.2%} exceeds limit "
                        f"{self.limits.max_position_size:.2%} for {proposal.symbol}"
                    )
                    
                    # 調整目標權重
                    proposal.target_weight = self.limits.max_position_size
                    
                    logger.info(
                        f"Adjusted target weight to {proposal.target_weight:.2%}"
                    )
        
        return proposal

    def generate_exit_signals(
        self,
        current_prices: Dict[str, float],
        timestamp: datetime
    ) -> List[TradeProposal]:
        """
        生成風控平倉訊號
        
        Args:
            current_prices: {symbol: price} 字典
            timestamp: 當前時間
            
        Returns:
            List[TradeProposal]: 風控平倉提議列表
        """
        exit_proposals = []
        
        for symbol, position in self.portfolio.positions.items():
            if position.qty <= 0:
                continue
            
            current_price = current_prices.get(symbol)
            
            if current_price is None:
                logger.warning(f"No price data for {symbol}, skipping risk check")
                continue
            
            self._update_position_state(symbol, position, current_price, timestamp)
            
            exit_reason = self._check_exit_conditions(
                symbol,
                position,
                current_price,
                timestamp
            )
            
            if exit_reason:
                proposal = TradeProposal(
                    symbol=symbol,
                    action=ProposalAction.SELL,
                    target_weight=0.0,
                    reason=exit_reason,
                    strategy_name="RiskManager"
                )
                
                exit_proposals.append(proposal)
                
                logger.info(
                    f"Risk Exit Signal: {symbol} @ {current_price:.2f}, "
                    f"Reason: {exit_reason}"
                )
        
        return exit_proposals

    def _update_position_state(
        self,
        symbol: str,
        position: Any,
        current_price: float,
        timestamp: datetime
    ):
        """
        更新持倉風險狀態
        
        Args:
            symbol: 股票代碼
            position: Position 物件
            current_price: 當前價格
            timestamp: 當前時間
        """
        if symbol not in self.position_states:
            state = PositionRiskState(
                symbol=symbol,
                entry_price=position.avg_cost,
                entry_date=timestamp,
                highest_price=current_price
            )
            
            if self.limits.enable_stop_loss:
                state.stop_loss_price = position.avg_cost * (
                    1 + self.limits.max_loss_per_trade
                )
            
            if self.limits.enable_take_profit:
                state.take_profit_price = position.avg_cost * (
                    1 + self.limits.max_profit_target
                )
            
            self.position_states[symbol] = state
        
        else:
            state = self.position_states[symbol]
            
            if current_price > state.highest_price:
                state.highest_price = current_price
                
                if self.limits.enable_trailing_stop:
                    state.trailing_stop_price = state.highest_price * (
                        1 - self.limits.trailing_stop_pct
                    )

    def _check_exit_conditions(
        self,
        symbol: str,
        position: Any,
        current_price: float,
        timestamp: datetime
    ) -> Optional[str]:
        """
        檢查是否觸發風控出場條件
        
        Args:
            symbol: 股票代碼
            position: Position 物件
            current_price: 當前價格
            timestamp: 當前時間
            
        Returns:
            Optional[str]: 觸發原因
        """
        state = self.position_states.get(symbol)
        
        if state is None:
            return None
        
        # ==========================================
        # 1. 固定停損 (Stop Loss)
        # ==========================================
        if self.limits.enable_stop_loss and state.stop_loss_price:
            if current_price <= state.stop_loss_price:
                self.stats['stop_loss_triggers'] += 1
                
                loss_pct = (current_price - state.entry_price) / state.entry_price
                
                return f"Stop Loss ({loss_pct:.2%})"
        
        # ==========================================
        # 2. 固定停利 (Take Profit)
        # ==========================================
        if self.limits.enable_take_profit and state.take_profit_price:
            if current_price >= state.take_profit_price:
                self.stats['take_profit_triggers'] += 1
                
                profit_pct = (current_price - state.entry_price) / state.entry_price
                
                return f"Take Profit ({profit_pct:.2%})"
        
        # ==========================================
        # 3. 移動停損 (Trailing Stop)
        # ==========================================
        if self.limits.enable_trailing_stop and state.trailing_stop_price:
            if current_price <= state.trailing_stop_price:
                self.stats['trailing_stop_triggers'] += 1
                
                profit_pct = (current_price - state.entry_price) / state.entry_price
                
                return f"Trailing Stop ({profit_pct:.2%})"
        
        # ==========================================
        # 4. 時間停損 (Time Stop)
        # ==========================================
        if self.limits.enable_time_stop and self.limits.max_holding_days:
            holding_days = (timestamp - state.entry_date).days
            
            if holding_days >= self.limits.max_holding_days:
                self.stats['time_stop_triggers'] += 1
                
                return f"Time Stop ({holding_days} days)"
        
        return None

    def check_drawdown_limit(self) -> bool:
        """
        檢查是否觸發最大回撤限制
        
        Returns:
            bool: True = 已觸發最大回撤限制（需緊急停止）
        """
        if not self.limits.enable_drawdown_control:
            return False
        
        current_equity = self.portfolio.get_total_value()
        
        # 更新峰值權益
        if current_equity > self.peak_equity:
            self.peak_equity = current_equity
        
        # 計算當前回撤
        if self.peak_equity > 0:
            self.current_drawdown = (current_equity - self.peak_equity) / self.peak_equity
        
        # 檢查是否超過限制
        if self.current_drawdown < self.limits.max_drawdown:
            self.stats['drawdown_alerts'] += 1
            
            logger.critical(
                f"Max Drawdown Limit Exceeded: {self.current_drawdown:.2%} < "
                f"{self.limits.max_drawdown:.2%}"
            )
            
            return True
        
        return False

    def update_state(self, portfolio: Any):
        """
        更新風險管理器狀態
        
        Args:
            portfolio: Portfolio 實例
        """
        self.portfolio = portfolio
        
        closed_positions = [
            symbol for symbol in self.position_states.keys()
            if symbol not in portfolio.positions or portfolio.positions[symbol].qty == 0
        ]
        
        for symbol in closed_positions:
            del self.position_states[symbol]

    def get_statistics(self) -> Dict[str, Any]:
        """
        獲取風控統計數據
        
        Returns:
            Dict: 風控統計
        """
        return {
            **self.stats,
            'current_drawdown': self.current_drawdown,
            'peak_equity': self.peak_equity,
            'active_positions': len(self.position_states)
        }

    def reset_statistics(self):
        """重置統計數據"""
        self.stats = {
            'stop_loss_triggers': 0,
            'take_profit_triggers': 0,
            'trailing_stop_triggers': 0,
            'time_stop_triggers': 0,
            'drawdown_alerts': 0
        }

    def __repr__(self) -> str:
        return (
            f"RiskManager("
            f"positions={len(self.position_states)}, "
            f"drawdown={self.current_drawdown:.2%})"
        )


# ============================================
# 便捷函數
# ============================================

def create_conservative_risk_manager(portfolio: Any) -> RiskManager:
    """
    創建保守型風險管理器
    
    特點：
    - 較緊的停損 (-1.5%)
    - 較緊的停利 (+3%)
    - 較低的最大回撤 (-15%)
    """
    limits = RiskLimits(
        max_loss_per_trade=-0.015,
        max_profit_target=0.03,
        max_drawdown=-0.15,
        max_exposure=0.8,
        max_position_size=0.15
    )
    
    return RiskManager(limits=limits, portfolio=portfolio)


def create_aggressive_risk_manager(portfolio: Any) -> RiskManager:
    """
    創建積極型風險管理器
    
    特點：
    - 較寬的停損 (-3%)
    - 較高的停利 (+10%)
    - 較高的最大回撤 (-25%)
    """
    limits = RiskLimits(
        max_loss_per_trade=-0.03,
        max_profit_target=0.10,
        max_drawdown=-0.25,
        max_exposure=1.0,
        max_position_size=0.25,
        enable_trailing_stop=True,
        trailing_stop_pct=0.05
    )
    
    return RiskManager(limits=limits, portfolio=portfolio)