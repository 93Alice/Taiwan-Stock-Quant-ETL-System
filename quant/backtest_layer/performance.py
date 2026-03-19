"""
Performance Analytics - 策略績效評估
===============================================

【核心職責】策略績效評估 (Performance Analysis)

評估指標：
  ✔ CAGR（年化報酬率）
  ✔ Sharpe Ratio（風險調整後報酬）
  ✔ Sortino Ratio（下行風險調整）
  ✔ Calmar Ratio（CAGR / Max Drawdown）
  ✔ Max Drawdown（最大回撤）
  ✔ Max Drawdown Duration（最大回撤持續期）
  ✔ Win Rate / Profit Factor（勝率 / 獲利因子）
  ✔ Average Win / Average Loss
  ✔ Turnover Rate（換手率）
  ✔ Trade Count / Avg Holding Period
  ✔ VaR / CVaR（95% 信心水準）

設計原則：
  - PerformanceAnalyzer 只計算，不做決策
  - 輸入：equity_curve（DataFrame） + fills（List[Fill]）
  - 輸出：指標字典，可直接用於報表或進一步分析
"""

from typing import Dict, List, Any, Optional
import logging

import numpy as np
import pandas as pd

from quant.backtest_layer.orders import Fill, OrderSide

logger = logging.getLogger(__name__)

# 年交易日數（使用常見標準 252）
TRADING_DAYS_PER_YEAR = 252


class PerformanceAnalyzer:
    """
    策略績效分析器

    Usage:
        analyzer = PerformanceAnalyzer(risk_free_rate=0.02)

        # 標準計算
        metrics = analyzer.calculate(equity_df, fills)

        # 只計算資金曲線指標
        equity_metrics = analyzer.calculate_equity_metrics(equity_df)

        # 只計算交易指標
        trade_metrics = analyzer.calculate_trade_metrics(fills)
    """

    def __init__(
        self,
        risk_free_rate:   float = 0.02,
        trading_days:     int   = TRADING_DAYS_PER_YEAR,
    ):
        """
        Args:
            risk_free_rate: 無風險年利率（預設 2%，用於 Sharpe / Sortino）
            trading_days:   每年交易日數（預設 252）
        """
        self.risk_free_rate = risk_free_rate
        self.trading_days   = trading_days

    # ─────────────────────────────────────────────────────────
    # 主介面
    # ─────────────────────────────────────────────────────────

    def calculate(
        self,
        equity_df:         pd.DataFrame,
        fills:             List[Fill],
        initial_capital:   Optional[float] = None,
    ) -> Dict[str, Any]:
        """
        計算完整績效報告

        Args:
            equity_df:       權益曲線 DataFrame
                             index: timestamp
                             必要欄位: total_value
                             選用欄位: cash, positions_value
            fills:           成交紀錄列表（List[Fill]）
            initial_capital: 初始資金（None 時從 equity_df 第一筆讀取）

        Returns:
            Dict[str, Any]: 完整績效指標
        """
        if equity_df is None or equity_df.empty:
            logger.warning("Empty equity_df, returning empty metrics")
            return self._get_empty_metrics()

        value_col = self._detect_value_column(equity_df)
        if value_col is None:
            logger.warning("Cannot find total_value column in equity_df")
            return self._get_empty_metrics()

        equity_series = equity_df[value_col].dropna()
        if len(equity_series) < 2:
            return self._get_empty_metrics()

        # 計算各類指標
        equity_metrics  = self.calculate_equity_metrics(equity_series, initial_capital)
        trade_metrics   = self.calculate_trade_metrics(fills)
        turnover_metrics = self.calculate_turnover_metrics(fills, equity_series)

        return {
            **equity_metrics,
            **trade_metrics,
            **turnover_metrics,
        }

    # ─────────────────────────────────────────────────────────
    # 資金曲線指標
    # ─────────────────────────────────────────────────────────

    def calculate_equity_metrics(
        self,
        equity:          pd.Series,
        initial_capital: Optional[float] = None,
    ) -> Dict[str, Any]:
        """
        計算基於資金曲線的時間加權指標

        Args:
            equity:          權益曲線 Series（index=datetime, values=total_value）
            initial_capital: 初始資金（None 時取 equity.iloc[0]）

        Returns:
            Dict: Sharpe, Sortino, Calmar, CAGR, MaxDD, VaR, CVaR, ...
        """
        equity  = equity.sort_index().dropna()

        if len(equity) < 2:
            return self._get_empty_equity_metrics()

        initial = initial_capital if initial_capital is not None else float(equity.iloc[0])
        final   = float(equity.iloc[-1])

        # ── 日報酬率
        daily_return = equity.pct_change().dropna()

        # ── 基本報酬
        total_return = (final - initial) / initial if initial > 0 else 0.0

        # ── CAGR
        cagr = self._calculate_cagr(equity)

        # ── 最大回撤（MDD）
        mdd, mdd_duration = self._calculate_max_drawdown(equity)

        # ── Sharpe Ratio（年化）
        sharpe = self._calculate_sharpe(daily_return)

        # ── Sortino Ratio（只懲罰下行波動）
        sortino = self._calculate_sortino(daily_return)

        # ── Calmar Ratio = CAGR / |MDD|
        calmar = abs(cagr / mdd) if mdd < 0 else 0.0

        # ── 波動率（年化）
        annual_vol = daily_return.std() * np.sqrt(self.trading_days)

        # ── VaR & CVaR（95% 信心水準，日報酬）
        var_95  = self._calculate_var(daily_return, confidence=0.95)
        cvar_95 = self._calculate_cvar(daily_return, confidence=0.95)

        # ── 正報酬天數比例
        up_days = (daily_return > 0).sum()
        up_ratio = up_days / len(daily_return) if len(daily_return) > 0 else 0.0

        return {
            # 報酬
            "total_return":           round(total_return,  6),
            "cagr":                   round(cagr,          6),
            "annual_volatility":      round(annual_vol,    6),

            # 風險調整後報酬
            "sharpe_ratio":           round(sharpe,        4),
            "sortino_ratio":          round(sortino,       4),
            "calmar_ratio":           round(calmar,        4),

            # 回撤
            "max_drawdown":           round(mdd,           6),
            "max_drawdown_duration":  int(mdd_duration),

            # 尾端風險
            "var_95":                 round(var_95,        6),
            "cvar_95":                round(cvar_95,       6),

            # 基本統計
            "up_day_ratio":           round(up_ratio,      4),
            "initial_capital":        round(initial,       2),
            "final_equity":           round(final,         2),
            "backtest_days":          len(equity),
        }

    # ─────────────────────────────────────────────────────────
    # 交易績效指標
    # ─────────────────────────────────────────────────────────

    def calculate_trade_metrics(self, fills: List[Fill]) -> Dict[str, Any]:
        """
        計算基於成交紀錄的交易加權指標

        使用 FIFO 配對買賣 Fill，計算完整 round-trip 損益。

        Args:
            fills: 成交紀錄列表

        Returns:
            Dict: Win Rate, Profit Factor, Avg Win, Avg Loss, ...
        """
        if not fills:
            return self._get_empty_trade_metrics()

        trades = self._pair_fills_to_trades(fills)

        if not trades:
            return self._get_empty_trade_metrics()

        pnls       = [t["pnl"] for t in trades]
        wins       = [p for p in pnls if p > 0]
        losses     = [p for p in pnls if p <= 0]
        break_even = [p for p in pnls if p == 0]

        total_trades = len(trades)
        win_count    = len(wins)

        win_rate     = win_count / total_trades if total_trades > 0 else 0.0
        avg_win      = np.mean(wins)  if wins   else 0.0
        avg_loss     = np.mean(losses) if losses else 0.0

        gross_profit = sum(wins)
        gross_loss   = abs(sum(losses))
        profit_factor = gross_profit / gross_loss if gross_loss > 0 else float("inf")

        # 期望值 = 勝率 × 平均獲利 + 敗率 × 平均損失
        expectancy = (win_rate * avg_win) + ((1 - win_rate) * avg_loss)

        # 最大連敗
        max_consecutive_losses = self._max_consecutive_losses(pnls)

        # 平均持倉期
        holding_periods = [
            (t["exit_fill"].timestamp - t["entry_fill"].timestamp).days
            for t in trades
            if t.get("entry_fill") and t.get("exit_fill")
        ]
        avg_holding = np.mean(holding_periods) if holding_periods else 0.0

        return {
            "total_trades":             total_trades,
            "win_count":                win_count,
            "loss_count":               len(losses),
            "break_even_count":         len(break_even),
            "win_rate":                 round(win_rate,       4),
            "profit_factor":            round(profit_factor,  4),
            "avg_win":                  round(avg_win,        2),
            "avg_loss":                 round(avg_loss,       2),
            "largest_win":              round(max(wins),      2) if wins   else 0.0,
            "largest_loss":             round(min(losses),    2) if losses else 0.0,
            "expectancy":               round(expectancy,     2),
            "max_consecutive_losses":   max_consecutive_losses,
            "avg_holding_days":         round(avg_holding,    1),
        }

    # ─────────────────────────────────────────────────────────
    # 換手率指標
    # ─────────────────────────────────────────────────────────

    def calculate_turnover_metrics(
        self,
        fills:  List[Fill],
        equity: pd.Series,
    ) -> Dict[str, Any]:
        """
        計算換手率 (Turnover Rate)

        換手率 = 交易金額 / 平均投資組合市值

        Args:
            fills:  成交紀錄
            equity: 權益曲線（用於計算平均市值）

        Returns:
            Dict: annual_turnover, avg_daily_turnover, ...
        """
        if not fills or equity.empty:
            return {"annual_turnover": 0.0, "total_traded_value": 0.0}

        total_buy_value  = sum(f.qty * f.price for f in fills if f.side == OrderSide.BUY)
        total_sell_value = sum(f.qty * f.price for f in fills if f.side == OrderSide.SELL)
        total_traded     = total_buy_value + total_sell_value

        avg_equity = float(equity.mean())
        backtest_days = len(equity)

        annual_turnover = (
            (total_traded / avg_equity) * (self.trading_days / backtest_days)
            if avg_equity > 0 and backtest_days > 0
            else 0.0
        )

        return {
            "annual_turnover":  round(annual_turnover,   4),
            "total_buy_value":  round(total_buy_value,   2),
            "total_sell_value": round(total_sell_value,  2),
            "total_traded_value": round(total_traded,    2),
        }

    # ─────────────────────────────────────────────────────────
    # 私有計算工具
    # ─────────────────────────────────────────────────────────

    def _calculate_cagr(self, equity: pd.Series) -> float:
        """
        計算 CAGR（複合年化成長率）

        CAGR = (final / initial) ^ (1 / years) - 1
        """
        if len(equity) < 2:
            return 0.0

        initial = float(equity.iloc[0])
        final   = float(equity.iloc[-1])

        if initial <= 0:
            return 0.0

        # 計算回測年數
        start = equity.index[0]
        end   = equity.index[-1]

        try:
            days  = (pd.Timestamp(end) - pd.Timestamp(start)).days
            years = days / 365.25
        except Exception:
            years = len(equity) / self.trading_days

        if years <= 0:
            return 0.0

        return (final / initial) ** (1.0 / years) - 1.0

    def _calculate_max_drawdown(self, equity: pd.Series) -> tuple:
        """
        計算最大回撤（MDD）及其持續期（天數）

        Returns:
            (mdd: float, duration: int)
            mdd 為負值（如 -0.25 代表 25% 回撤）
        """
        rolling_max = equity.cummax()
        drawdown    = (equity - rolling_max) / rolling_max
        mdd         = float(drawdown.min())

        # 計算最大回撤持續期
        in_drawdown    = drawdown < 0
        duration       = 0
        max_duration   = 0
        current_dur    = 0
        for dd in in_drawdown:
            if dd:
                current_dur += 1
                max_duration = max(max_duration, current_dur)
            else:
                current_dur = 0
        duration = max_duration

        return mdd, duration

    def _calculate_sharpe(self, daily_return: pd.Series) -> float:
        """
        年化 Sharpe Ratio

        Sharpe = (annual_return - rf) / annual_std
        """
        if daily_return.empty or daily_return.std() == 0:
            return 0.0

        daily_rf   = self.risk_free_rate / self.trading_days
        excess_ret = daily_return - daily_rf
        sharpe     = (
            excess_ret.mean() * self.trading_days
            / (daily_return.std() * np.sqrt(self.trading_days))
        )
        return float(sharpe)

    def _calculate_sortino(self, daily_return: pd.Series) -> float:
        """
        年化 Sortino Ratio

        Sortino = (annual_return - rf) / downside_std
        只懲罰負報酬的標準差。
        """
        if daily_return.empty:
            return 0.0

        daily_rf      = self.risk_free_rate / self.trading_days
        excess_ret    = daily_return - daily_rf
        downside_ret  = excess_ret[excess_ret < 0]

        if downside_ret.empty or downside_ret.std() == 0:
            return 0.0

        annual_excess = excess_ret.mean() * self.trading_days
        downside_std  = downside_ret.std() * np.sqrt(self.trading_days)

        return float(annual_excess / downside_std)

    def _calculate_var(self, daily_return: pd.Series, confidence: float = 0.95) -> float:
        """
        Value at Risk (歷史模擬法)

        Returns: 負值，表示最壞情況下的單日損失比例
        """
        if daily_return.empty:
            return 0.0
        percentile = (1 - confidence) * 100
        return float(np.percentile(daily_return, percentile))

    def _calculate_cvar(self, daily_return: pd.Series, confidence: float = 0.95) -> float:
        """
        Conditional VaR / Expected Shortfall

        Returns: VaR 以下的平均損失（負值）
        """
        if daily_return.empty:
            return 0.0
        var   = self._calculate_var(daily_return, confidence)
        cvar  = daily_return[daily_return <= var].mean()
        return float(cvar) if not pd.isna(cvar) else var

    def _pair_fills_to_trades(self, fills: List[Fill]) -> List[Dict]:
        """
        FIFO 配對買賣 Fill，計算 round-trip 損益

        Returns:
            List[Dict]: [{symbol, pnl, entry_fill, exit_fill}, ...]
        """
        trades    = []
        positions: Dict[str, List[Fill]] = {}

        for fill in sorted(fills, key=lambda f: f.timestamp):
            symbol = fill.symbol
            if symbol not in positions:
                positions[symbol] = []

            if fill.side == OrderSide.BUY:
                positions[symbol].append(fill)

            elif fill.side == OrderSide.SELL:
                sell_qty  = fill.qty
                sell_cost = fill.total_cost()

                while sell_qty > 0 and positions.get(symbol):
                    buy_fill = positions[symbol][0]

                    matched_qty = min(sell_qty, buy_fill.qty)
                    frac_buy    = matched_qty / buy_fill.qty

                    buy_gross = matched_qty * buy_fill.price
                    buy_cost  = buy_gross + buy_fill.total_cost() * frac_buy

                    sell_gross    = matched_qty * fill.price
                    sell_proceeds = sell_gross - sell_cost * (matched_qty / fill.qty)

                    pnl = sell_proceeds - buy_cost

                    trades.append({
                        "symbol":     symbol,
                        "pnl":        pnl,
                        "qty":        matched_qty,
                        "entry_fill": buy_fill,
                        "exit_fill":  fill,
                    })

                    sell_qty -= matched_qty
                    buy_fill.qty -= matched_qty

                    if buy_fill.qty <= 0:
                        positions[symbol].pop(0)

        return trades

    def _max_consecutive_losses(self, pnls: List[float]) -> int:
        """計算最大連續虧損次數"""
        max_streak = 0
        current    = 0
        for p in pnls:
            if p <= 0:
                current += 1
                max_streak = max(max_streak, current)
            else:
                current = 0
        return max_streak

    # ─────────────────────────────────────────────────────────
    # 格式化輸出
    # ─────────────────────────────────────────────────────────

    def format_report(self, metrics: Dict[str, Any]) -> str:
        """
        將指標字典格式化為可讀的績效報告字串

        Args:
            metrics: calculate() 的輸出

        Returns:
            str: 多行報告文字
        """
        lines = [
            "=" * 55,
            "           Strategy Performance Report",
            "=" * 55,
            "",
            "── 報酬 ────────────────────────────────────────",
            f"  Total Return:         {metrics.get('total_return', 0):>10.2%}",
            f"  CAGR:                 {metrics.get('cagr', 0):>10.2%}",
            f"  Annual Volatility:    {metrics.get('annual_volatility', 0):>10.2%}",
            "",
            "── 風險調整後報酬 ──────────────────────────────",
            f"  Sharpe Ratio:         {metrics.get('sharpe_ratio', 0):>10.4f}",
            f"  Sortino Ratio:        {metrics.get('sortino_ratio', 0):>10.4f}",
            f"  Calmar Ratio:         {metrics.get('calmar_ratio', 0):>10.4f}",
            "",
            "── 回撤 ────────────────────────────────────────",
            f"  Max Drawdown:         {metrics.get('max_drawdown', 0):>10.2%}",
            f"  MDD Duration (days):  {metrics.get('max_drawdown_duration', 0):>10}",
            "",
            "── 尾端風險 ────────────────────────────────────",
            f"  VaR 95% (daily):      {metrics.get('var_95', 0):>10.2%}",
            f"  CVaR 95% (daily):     {metrics.get('cvar_95', 0):>10.2%}",
            "",
            "── 交易統計 ────────────────────────────────────",
            f"  Total Trades:         {metrics.get('total_trades', 0):>10}",
            f"  Win Rate:             {metrics.get('win_rate', 0):>10.2%}",
            f"  Profit Factor:        {metrics.get('profit_factor', 0):>10.4f}",
            f"  Avg Win:              {metrics.get('avg_win', 0):>10.2f}",
            f"  Avg Loss:             {metrics.get('avg_loss', 0):>10.2f}",
            f"  Largest Win:          {metrics.get('largest_win', 0):>10.2f}",
            f"  Largest Loss:         {metrics.get('largest_loss', 0):>10.2f}",
            f"  Expectancy:           {metrics.get('expectancy', 0):>10.2f}",
            f"  Max Consec. Losses:   {metrics.get('max_consecutive_losses', 0):>10}",
            f"  Avg Holding (days):   {metrics.get('avg_holding_days', 0):>10.1f}",
            "",
            "── 換手率 ──────────────────────────────────────",
            f"  Annual Turnover:      {metrics.get('annual_turnover', 0):>10.2%}",
            f"  Total Traded Value:   {metrics.get('total_traded_value', 0):>12,.0f}",
            "",
            "── 基本資訊 ────────────────────────────────────",
            f"  Initial Capital:      {metrics.get('initial_capital', 0):>12,.0f}",
            f"  Final Equity:         {metrics.get('final_equity', 0):>12,.0f}",
            f"  Backtest Days:        {metrics.get('backtest_days', 0):>10}",
            "=" * 55,
        ]
        return "\n".join(lines)

    # ─────────────────────────────────────────────────────────
    # 工具方法
    # ─────────────────────────────────────────────────────────

    def _detect_value_column(self, df: pd.DataFrame) -> Optional[str]:
        """自動偵測權益曲線欄位名稱。"""
        candidates = ["total_value", "equity", "portfolio_value", "value"]
        for col in candidates:
            if col in df.columns:
                return col
        if len(df.columns) == 1:
            return df.columns[0]
        return None

    def _get_empty_metrics(self) -> Dict[str, Any]:
        return {**self._get_empty_equity_metrics(), **self._get_empty_trade_metrics()}

    def _get_empty_equity_metrics(self) -> Dict[str, Any]:
        return {
            "total_return":          0.0,
            "cagr":                  0.0,
            "annual_volatility":     0.0,
            "sharpe_ratio":          0.0,
            "sortino_ratio":         0.0,
            "calmar_ratio":          0.0,
            "max_drawdown":          0.0,
            "max_drawdown_duration": 0,
            "var_95":                0.0,
            "cvar_95":               0.0,
            "up_day_ratio":          0.0,
            "initial_capital":       0.0,
            "final_equity":          0.0,
            "backtest_days":         0,
        }

    def _get_empty_trade_metrics(self) -> Dict[str, Any]:
        return {
            "total_trades":           0,
            "win_count":              0,
            "loss_count":             0,
            "break_even_count":       0,
            "win_rate":               0.0,
            "profit_factor":          0.0,
            "avg_win":                0.0,
            "avg_loss":               0.0,
            "largest_win":            0.0,
            "largest_loss":           0.0,
            "expectancy":             0.0,
            "max_consecutive_losses": 0,
            "avg_holding_days":       0.0,
            "annual_turnover":        0.0,
            "total_buy_value":        0.0,
            "total_sell_value":       0.0,
            "total_traded_value":     0.0,
        }