"""
Backtest Engine
===============

【核心職責】市場交易模擬協調器

嚴格分工：
  Strategy                     → 產生 combined_signal
  RiskPipeline                 → 過濾訊號為 adjusted_signal
  PortfolioConstructionManager → 決定 target_weight → TradeProposal
  RiskManager                  → 個股風控複核
  PositionSizer                → 精確股數計算
  ExecutionModel               → 撮合成交（Order → Fill）
  Portfolio                    → 持倉狀態管理
  BacktestEngine               → 協調所有組件（不做任何決策）

✘ Engine 禁止：
  - 修改訊號
  - 決定停損停利
  - 自行決定部位大小（須由 Sizer 計算）
"""

import logging
from datetime import datetime, date
from typing import Dict, List, Any, Optional

import pandas as pd

from core.domain_keys import StockField
from quant.domain_layer.trading.trade_proposal import TradeProposal, ProposalAction
from quant.backtest_layer.orders import (
    Order, Fill, OrderType, OrderSide,
    create_market_order, create_limit_order,
)
from quant.backtest_layer.portfolio import Portfolio
from quant.backtest_layer.execution_models import ExecutionModel, NextOpenExecution
from quant.backtest_layer.sizing import PositionSizer, FixedFractionalSizer
from quant.risk_layer.risk_manager import RiskManager, RiskLimits

logger = logging.getLogger(__name__)


class BacktestEngine:
    """
    回測引擎

    每個交易日的執行順序：
      1. check_drawdown()         → 最大回撤熔斷
      2. process_pending_orders() → 撮合上一日佇列中的訂單
      3. generate_risk_exits()    → RiskManager 強制平倉訊號
      4. process_proposals()      → Proposal → Order → 加入佇列
      5. update_prices()          → 更新持倉市值
      6. update_risk_state()      → 更新 RiskManager 狀態
    """

    def __init__(
        self,
        initial_capital: float                    = 1_000_000.0,
        sizer:           Optional[PositionSizer]  = None,
        execution_model: Optional[ExecutionModel] = None,
        risk_manager:    Optional[RiskManager]    = None,
    ):
        """
        Args:
            initial_capital: 初始資金
            sizer:           部位股數計算器（預設 FixedFractionalSizer 10%）
            execution_model: 成交模型（預設 NextOpenExecution）
            risk_manager:    風險管理器（預設標準 RiskLimits）
        """
        self.portfolio = Portfolio(initial_capital=initial_capital)

        self.sizer           = sizer or FixedFractionalSizer(fraction=0.1)
        self.execution_model = execution_model or NextOpenExecution()
        self.risk_manager    = risk_manager or RiskManager(
            limits=RiskLimits(),
            portfolio=self.portfolio,
        )

        self.pending_orders: List[Order] = []

        self.order_history: List[Order] = []
        self.fill_history:  List[Fill]  = []

    # ─────────────────────────────────────────────────────────
    # 主流程：每個交易日調用一次
    # ─────────────────────────────────────────────────────────

    def step(
        self,
        current_date:  date,
        proposals:     List[TradeProposal],
        market_data:   pd.DataFrame,
        next_bar_data: Optional[pd.DataFrame] = None,
    ):
        """
        單步執行（每個交易日）

        Args:
            current_date:  當前交易日
            proposals:     TradeProposal 列表（來自 PortfolioConstructionManager）
            market_data:   當日市場截面數據（index=symbol）
            next_bar_data: 次日市場截面數據（用於 NextOpenExecution 撮合）
        """
        logger.info(f"=== BacktestEngine.step: {current_date} ===")

        # ── 1. 最大回撤熔斷
        if self.risk_manager.check_drawdown_limit():
            logger.critical(
                f"[{current_date}] Max drawdown limit exceeded → halting all trading"
            )
            return

        # ── 2. 撮合上一日佇列訂單
        self._process_pending_orders(current_date, market_data, next_bar_data)

        # ── 3. RiskManager 強制平倉訊號
        current_prices = self._extract_prices(market_data)
        timestamp      = datetime.combine(current_date, datetime.min.time())
        exit_proposals = self.risk_manager.generate_exit_signals(
            current_prices, timestamp=timestamp
        )

        # ── 4. 合併：先 SELL（優先平倉），後 BUY
        sell_risk     = [p for p in exit_proposals if p.action == ProposalAction.SELL]
        sell_strategy = [p for p in proposals      if p.action == ProposalAction.SELL]
        buy_strategy  = [p for p in proposals      if p.action == ProposalAction.BUY]

        for proposal in sell_risk + sell_strategy + buy_strategy:
            self._process_proposal(proposal, current_prices, current_date)

        # ── 5. 更新持倉市值（計算未實現損益）
        self.portfolio.update_prices(current_prices, timestamp)

        # ── 6. 更新 RiskManager 狀態
        self.risk_manager.update_state(self.portfolio)

        logger.info(
            f"[{current_date}] "
            f"equity={self.portfolio.get_total_value():,.2f}  "
            f"cash={self.portfolio.cash:,.2f}  "
            f"positions={len(self.portfolio.positions)}  "
            f"pending={len(self.pending_orders)}"
        )

    # ─────────────────────────────────────────────────────────
    # Proposal → Order
    # ─────────────────────────────────────────────────────────

    def _process_proposal(
        self,
        proposal:       TradeProposal,
        current_prices: Dict[str, float],
        current_date:   date,
    ):
        """
        處理單一 TradeProposal

        流程：
          1. 取得當前價格
          2. RiskManager 複核（可調整 target_weight）
          3. 計算股數（Sizer）
          4. 建立 Order
          5. 加入 pending_orders 佇列
        """
        current_price = current_prices.get(proposal.symbol)
        if current_price is None:
            logger.warning(f"No price for {proposal.symbol}, skipping proposal")
            return

        approved = self.risk_manager.check_proposal(proposal, current_price)
        if approved is None:
            logger.info(f"Proposal rejected by RiskManager: {proposal.symbol}")
            return

        order = self._create_order_from_proposal(approved, current_price)
        if order is None:
            return

        self.pending_orders.append(order)
        self.order_history.append(order)
        logger.info(f"Queued: {order}")

    def _create_order_from_proposal(
        self,
        proposal:      TradeProposal,
        current_price: float,
    ) -> Optional[Order]:
        """
        從 Proposal 建立 Order

        BUY：
          - target_capital = total_equity × target_weight
          - Sizer.calculate_shares(capital=target_capital, price=current_price)
          - 現金不足則縮減股數

        SELL：
          - 取當前持倉股數全部平倉
        """
        total_equity = self.portfolio.get_total_value()

        if proposal.action == ProposalAction.BUY:
            # 以 target_weight × equity 作為目標資金傳入 Sizer
            target_capital = total_equity * proposal.target_weight

            shares = self.sizer.calculate_shares(
                capital=target_capital,
                price=current_price,
                data_row={"volatility": 0.0},
            )

            # 現金可用性檢查（含手續費估算）
            est_cost = shares * current_price * (1 + self.execution_model.commission_rate)
            if est_cost > self.portfolio.cash:
                shares = int(
                    self.portfolio.cash
                    / (current_price * (1 + self.execution_model.commission_rate))
                )

            if shares <= 0:
                logger.debug(f"Skip BUY {proposal.symbol}: insufficient capital")
                return None

            order = (
                create_limit_order(
                    symbol=proposal.symbol,
                    side=OrderSide.BUY,
                    qty=shares,
                    limit_price=proposal.limit_price,
                    strategy_name=proposal.strategy_name,
                )
                if proposal.limit_price
                else create_market_order(
                    symbol=proposal.symbol,
                    side=OrderSide.BUY,
                    qty=shares,
                    strategy_name=proposal.strategy_name,
                )
            )
            order.stop_loss   = proposal.stop_loss
            order.take_profit = proposal.take_profit
            return order

        elif proposal.action == ProposalAction.SELL:
            position = self.portfolio.get_position(proposal.symbol)
            if position.qty <= 0:
                logger.debug(f"Skip SELL {proposal.symbol}: no position")
                return None

            return (
                create_limit_order(
                    symbol=proposal.symbol,
                    side=OrderSide.SELL,
                    qty=position.qty,
                    limit_price=proposal.limit_price,
                    strategy_name=proposal.strategy_name,
                )
                if proposal.limit_price
                else create_market_order(
                    symbol=proposal.symbol,
                    side=OrderSide.SELL,
                    qty=position.qty,
                    strategy_name=proposal.strategy_name,
                )
            )

        return None

    # ─────────────────────────────────────────────────────────
    # 待成交訂單撮合
    # ─────────────────────────────────────────────────────────

    def _process_pending_orders(
        self,
        current_date: date,
        current_bar:  pd.DataFrame,
        next_bar:     Optional[pd.DataFrame],
    ):
        """
        撮合 pending_orders 佇列中的所有訂單

        current_bar：當日截面（index=symbol）
        next_bar：   次日截面（index=symbol），NextOpenExecution 需要
        """
        if not self.pending_orders:
            return

        logger.info(f"Filling {len(self.pending_orders)} pending orders")
        timestamp     = datetime.combine(current_date, datetime.min.time())
        filled_orders = []

        for order in list(self.pending_orders):
            cur_bar_s = _get_symbol_series(order.symbol, current_bar)
            nxt_bar_s = _get_symbol_series(order.symbol, next_bar) if next_bar is not None else None

            if cur_bar_s is None:
                logger.warning(f"No bar data for {order.symbol}, keeping pending")
                continue

            fill = self.execution_model.try_fill(
                order=order,
                current_bar=cur_bar_s,
                next_bar=nxt_bar_s,
                timestamp=timestamp,
            )

            if fill:
                try:
                    self.portfolio.process_fill(fill)
                    order.mark_filled(qty=fill.qty, price=fill.price, timestamp=fill.timestamp)
                    filled_orders.append(order)
                    self.fill_history.append(fill)
                    logger.info(f"Filled: {fill}")
                except Exception as e:
                    logger.error(f"Error processing fill for {order.symbol}: {e}")
                    order.mark_rejected(str(e))
                    filled_orders.append(order)

        for order in filled_orders:
            if order in self.pending_orders:
                self.pending_orders.remove(order)

        logger.info(
            f"Filled {len(filled_orders)} orders, "
            f"{len(self.pending_orders)} still pending"
        )

    # ─────────────────────────────────────────────────────────
    # 工具方法
    # ─────────────────────────────────────────────────────────

    def _extract_prices(self, market_data: pd.DataFrame) -> Dict[str, float]:
        """從市場截面 DataFrame 中提取收盤價字典。"""
        prices    = {}
        close_col = StockField.CLOSE_PRICE.value

        if close_col not in market_data.columns:
            logger.warning(f"Column '{close_col}' not found in market_data")
            return prices

        for symbol in market_data.index:
            try:
                price = market_data.loc[symbol, close_col]
                if not pd.isna(price) and float(price) > 0:
                    prices[symbol] = float(price)
            except (KeyError, TypeError, ValueError):
                continue

        return prices

    # ─────────────────────────────────────────────────────────
    # 結果輸出
    # ─────────────────────────────────────────────────────────

    def get_results(self) -> Dict[str, Any]:
        """
        取得完整回測結果 Dict

        Keys：
          equity_curve:       pd.DataFrame（權益曲線）
          fills:              pd.DataFrame（成交紀錄）
          orders:             pd.DataFrame（訂單歷史）
          portfolio_summary:  Dict（持倉摘要）
          risk_stats:         Dict（RiskManager 統計）
          execution_stats:    Dict（ExecutionModel 統計）
          metrics:            Dict（由外部 PerformanceAnalyzer 填充）
        """
        return {
            "equity_curve":      self.portfolio.get_equity_curve(),
            "fills":             self.portfolio.get_fills_dataframe(),
            "orders":            self._get_orders_dataframe(),
            "portfolio_summary": self.portfolio.get_summary(),
            "risk_stats":        self.risk_manager.get_statistics(),
            "execution_stats":   self.execution_model.get_statistics(),
            "metrics":           {},
        }

    def _get_orders_dataframe(self) -> pd.DataFrame:
        if not self.order_history:
            return pd.DataFrame()
        records = [
            {
                "order_id":      o.order_id,
                "symbol":        o.symbol,
                "side":          o.side.value,
                "qty":           o.qty,
                "order_type":    o.order_type.value,
                "limit_price":   o.limit_price,
                "status":        o.status.value,
                "filled_qty":    o.filled_qty,
                "filled_price":  o.filled_price,
                "created_at":    o.created_at,
                "filled_at":     o.filled_at,
                "strategy_name": o.strategy_name,
            }
            for o in self.order_history
        ]
        return pd.DataFrame(records)

    def __repr__(self) -> str:
        return (
            f"BacktestEngine("
            f"portfolio={self.portfolio}, "
            f"pending={len(self.pending_orders)}, "
            f"total_orders={len(self.order_history)})"
        )


# ─────────────────────────────────────────────────────────────
# 模組私有工具
# ─────────────────────────────────────────────────────────────

def _get_symbol_series(
    symbol:   str,
    df:       Optional[pd.DataFrame],
) -> Optional[pd.Series]:
    """
    從 DataFrame（index=symbol 或 MultiIndex）取出單一股票的 Series。
    """
    if df is None or df.empty:
        return None
    try:
        if isinstance(df.index, pd.MultiIndex):
            latest_date = df.index.get_level_values(0).max()
            day_df = df.loc[latest_date]
            return day_df.loc[symbol] if symbol in day_df.index else None
        else:
            return df.loc[symbol] if symbol in df.index else None
    except (KeyError, TypeError):
        return None