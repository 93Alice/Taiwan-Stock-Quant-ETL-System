"""
Risk Pipeline - 風險控制管線
============================

職責：
- 接收 Signal Pipeline 的訊號
- 應用股票層風控（停損/停利）
- 應用投資組合層風控（Max DD / Exposure）
- 輸出風控後的調整訊號

設計原則：
- Risk Overlay（可覆蓋任何策略）
- 與 Strategy 完全解耦
- 提升策略長期存活機率
"""

import logging
import pandas as pd
from typing import List, Dict, Any, Optional
from datetime import datetime

from quant.risk_layer.risk_manager import RiskManager, RiskLimits

logger = logging.getLogger(__name__)


class RiskPipeline:
    """
    Risk Pipeline - 風險控制管線
    
    流程：
    1. 接收原始訊號（來自 Signal Pipeline）
    2. 應用股票層風控（Stop Loss / Take Profit）
    3. 應用投資組合層風控（Max Drawdown / Exposure Cap）
    4. 輸出調整後訊號
    """

    def __init__(
        self,
        risk_manager: RiskManager,
        portfolio: Optional[Any] = None,
        enable_stock_level: bool = True,
        enable_portfolio_level: bool = True
    ):
        """
        Args:
            risk_manager: 風險管理器實例
            portfolio: 當前投資組合（用於計算風險指標）
            enable_stock_level: 是否啟用股票層風控
            enable_portfolio_level: 是否啟用投資組合層風控
        """
        self.risk_manager = risk_manager
        self.portfolio = portfolio
        self.enable_stock_level = enable_stock_level
        self.enable_portfolio_level = enable_portfolio_level
        
        self.stats = {
            'total_signals': 0,
            'stock_level_overrides': 0,
            'portfolio_level_overrides': 0,
            'emergency_stops': 0
        }

    def run(
        self,
        signals: pd.DataFrame,
        market_data: pd.DataFrame,
        current_date: pd.Timestamp
    ) -> pd.DataFrame:
        """
        執行風險控制流程

        Args:
            signals: 原始訊號 DataFrame（由 SignalPipeline.from_proposals() 產生）
                - index: company_code（單層）
                - columns: ["combined_signal"]
            market_data: 歷史市場數據（截至 current_date）
                - index: MultiIndex (date, company_code)
                - columns: [close_price, trade_volume, ...]
            current_date: 當前日期（用於從 market_data 取截面與風控計算）

        Returns:
            pd.DataFrame: 風控後的訊號
                - index: company_code（單層，與 signals 相同）
                - columns: ["adjusted_signal", "risk_reason"]
        """
        logger.info(f"Running RiskPipeline for {current_date}")
        
        # 初始化調整後訊號
        adjusted_signals = signals.copy()
        adjusted_signals['adjusted_signal'] = signals['combined_signal']
        adjusted_signals['risk_reason'] = ''
        
        self.stats['total_signals'] += len(signals)
        
        # ==========================================
        # 1. 投資組合層風控（優先級最高）
        # ==========================================
        if self.enable_portfolio_level:
            adjusted_signals = self._apply_portfolio_risk_controls(
                adjusted_signals,
                current_date
            )
        
        # ==========================================
        # 2. 股票層風控
        # ==========================================
        if self.enable_stock_level:
            adjusted_signals = self._apply_stock_level_risk_controls(
                adjusted_signals,
                market_data,
                current_date
            )
        
        # ==========================================
        # 3. 記錄風控統計
        # ==========================================
        self._log_risk_statistics(signals, adjusted_signals)
        
        logger.info(
            f"Risk Pipeline completed: "
            f"{len(adjusted_signals)} signals processed, "
            f"{self.stats['stock_level_overrides']} stock-level overrides, "
            f"{self.stats['portfolio_level_overrides']} portfolio-level overrides"
        )
        
        return adjusted_signals

    def _apply_portfolio_risk_controls(
        self,
        signals: pd.DataFrame,
        current_date: pd.Timestamp
    ) -> pd.DataFrame:
        """
        應用投資組合層風控
        
        風控項目：
        1. Max Drawdown Limit（最大回撤限制）
        2. Exposure Cap（持倉曝險上限）
        3. Leverage Control（槓桿控制）
        """
        # 檢查最大回撤
        if self.risk_manager.check_drawdown_limit():
            logger.critical("Max Drawdown Limit Exceeded - Emergency Stop Triggered")
            
            # 緊急停止：強制平倉所有部位
            signals['adjusted_signal'] = -1  # 全部賣出
            signals['risk_reason'] = 'Max Drawdown Limit Exceeded'
            
            self.stats['emergency_stops'] += 1
            self.stats['portfolio_level_overrides'] += len(signals)
            
            return signals
        
        # 檢查持倉曝險
        if self.portfolio is not None:
            exposure_ratio = self._calculate_exposure_ratio()
            
            if exposure_ratio > self.risk_manager.limits.max_exposure:
                logger.warning(
                    f"Exposure ratio {exposure_ratio:.2%} exceeds limit "
                    f"{self.risk_manager.limits.max_exposure:.2%}"
                )
                
                # 禁止新開倉，但允許平倉
                buy_signals = signals['adjusted_signal'] > 0
                signals.loc[buy_signals, 'adjusted_signal'] = 0
                signals.loc[buy_signals, 'risk_reason'] = 'Exposure Cap Exceeded'
                
                self.stats['portfolio_level_overrides'] += buy_signals.sum()
        
        return signals

    def _apply_stock_level_risk_controls(
        self,
        signals: pd.DataFrame,
        market_data: pd.DataFrame,
        current_date: pd.Timestamp
    ) -> pd.DataFrame:
        """
        應用股票層風控
        
        風控項目：
        1. Stop Loss（停損）
        2. Take Profit（停利）
        3. Trailing Stop（移動停損）
        4. Time Stop（時間停損）
        """
        if self.portfolio is None:
            return signals
        
        # 取得當前價格
        current_prices = self._extract_current_prices(market_data, current_date)
        
        # 生成風控平倉訊號
        exit_proposals = self.risk_manager.generate_exit_signals(
            current_prices,
            timestamp=current_date
        )
        
        if exit_proposals:
            logger.info(f"Generated {len(exit_proposals)} risk-based exit signals")
            
            # 將風控平倉訊號疊加到原始訊號
            # signals.index 為單層 company_code
            for proposal in exit_proposals:
                symbol = proposal.symbol
                
                # 在 MultiIndex 中定位該股票
                if (current_date, symbol) in signals.index:
                    # 強制平倉
                    signals.loc[(current_date, symbol), 'adjusted_signal'] = -1
                    signals.loc[(current_date, symbol), 'risk_reason'] = proposal.reason or 'Risk Exit'
                    
                    self.stats['stock_level_overrides'] += 1
        
        return signals

    def _calculate_exposure_ratio(self) -> float:
        """
        計算當前持倉曝險比率
        
        Returns:
            float: 持倉市值 / 總權益
        """
        if self.portfolio is None:
            return 0.0
        
        total_value = self.portfolio.get_total_value()
        positions_value = self.portfolio.get_positions_value()
        
        if total_value == 0:
            return 0.0
        
        return positions_value / total_value

    def _extract_current_prices(
        self,
        market_data: pd.DataFrame,
        current_date: pd.Timestamp
    ) -> Dict[str, float]:
        """
        從市場數據中提取當前價格

        Args:
            market_data: 歷史市場數據，MultiIndex (date, company_code)
            current_date: 目標日期，用於從 MultiIndex 取當日截面

        Returns:
            Dict[str, float]: {symbol: close_price}
        """
        prices = {}
        
        # 處理 MultiIndex
        if isinstance(market_data.index, pd.MultiIndex):
            try:
                # 取得當日數據
                current_data = market_data.loc[current_date]
                
                # 提取收盤價
                if 'close_price' in current_data.columns:
                    for symbol in current_data.index:
                        price = current_data.loc[symbol, 'close_price']
                        if not pd.isna(price) and price > 0:
                            prices[symbol] = float(price)
            except KeyError:
                logger.warning(f"No market data for date {current_date}")
        
        return prices

    def _log_risk_statistics(
        self,
        original_signals: pd.DataFrame,
        adjusted_signals: pd.DataFrame
    ):
        """記錄風控統計"""
        # 計算訊號變更比例
        changed = (
            original_signals['combined_signal'] != adjusted_signals['adjusted_signal']
        ).sum()
        
        if len(original_signals) > 0:
            change_rate = changed / len(original_signals)
            
            logger.info(
                f"Risk Control Impact: {changed}/{len(original_signals)} "
                f"signals modified ({change_rate:.2%})"
            )

    def get_statistics(self) -> Dict[str, Any]:
        """
        獲取風控統計數據
        
        Returns:
            Dict: 風控統計
        """
        total = self.stats['total_signals']
        
        if total == 0:
            return self.stats
        
        return {
            **self.stats,
            'stock_override_rate': self.stats['stock_level_overrides'] / total,
            'portfolio_override_rate': self.stats['portfolio_level_overrides'] / total,
            'total_override_rate': (
                self.stats['stock_level_overrides'] + 
                self.stats['portfolio_level_overrides']
            ) / total
        }

    def reset_statistics(self):
        """重置統計數據"""
        self.stats = {
            'total_signals': 0,
            'stock_level_overrides': 0,
            'portfolio_level_overrides': 0,
            'emergency_stops': 0
        }


# ============================================
# 便捷函數
# ============================================

def create_risk_pipeline(
    portfolio: Any,
    risk_limits: Optional[RiskLimits] = None,
    **kwargs
) -> RiskPipeline:
    """
    創建 Risk Pipeline（便捷函數）
    
    Args:
        portfolio: Portfolio 實例
        risk_limits: 風險限制參數
        **kwargs: 其他參數
        
    Returns:
        RiskPipeline: Risk Pipeline 實例
    """
    if risk_limits is None:
        risk_limits = RiskLimits()
    
    risk_manager = RiskManager(limits=risk_limits, portfolio=portfolio)
    
    return RiskPipeline(
        risk_manager=risk_manager,
        portfolio=portfolio,
        **kwargs
    )