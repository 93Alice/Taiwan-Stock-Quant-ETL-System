"""
Monte Carlo 回測模擬器
======================

設計理念：
- 以原始回測的「每日報酬率序列」為基礎，進行隨機重採樣 (Bootstrap)
- 不重複執行完整策略回測，而是對已知的報酬率序列做模擬
- 輸出信心區間、風險指標分佈、最差情境分析

三種模擬方法：
1. Bootstrap Resampling  — 有放回地對日報酬序列重新排列（保留實際分佈）
2. Block Bootstrap       — 以滑動區塊採樣（保留短期自相關）
3. Parametric (GBM)      — 以 GBM 假設常態分佈模擬（理論推導）

使用方式：
    from quant.backtest_layer.monte_carlo import MonteCarloSimulator, MonteCarloConfig

    config = MonteCarloConfig(n_simulations=1000, method="bootstrap")
    simulator = MonteCarloSimulator(config)
    result = simulator.run(equity_curve_df, initial_capital=1_000_000)
    report = simulator.generate_report(result)
"""

import logging
import numpy as np
import pandas as pd
from dataclasses import dataclass, field
from typing import Optional, Literal
from datetime import date

logger = logging.getLogger(__name__)


# ============================================================
# 設定類別
# ============================================================

@dataclass
class MonteCarloConfig:
    """
    Monte Carlo 模擬設定

    Attributes:
        n_simulations:   模擬次數（建議 500~5000）
        method:          採樣方法（"bootstrap" / "block_bootstrap" / "parametric"）
        block_size:      Block Bootstrap 的區塊大小（天數）
        confidence_levels: 計算信心區間的信心水準列表
        random_seed:     隨機種子（None = 不固定）
        trading_days:    每年交易日數（台灣市場約 248 天）
    """
    n_simulations: int = 1000
    method: Literal["bootstrap", "block_bootstrap", "parametric"] = "bootstrap"
    block_size: int = 20              # Block Bootstrap 用，約 1 個月
    confidence_levels: list = field(default_factory=lambda: [0.90, 0.95, 0.99])
    random_seed: Optional[int] = 42
    trading_days: int = 248


@dataclass
class MonteCarloResult:
    """
    Monte Carlo 模擬結果

    Attributes:
        simulated_equity_curves: shape (n_simulations, n_days)，每列是一條模擬路徑
        final_values:            每條模擬的最終權益值
        config:                  使用的設定
        initial_capital:         初始資金
        n_trading_days:          模擬天數
        daily_returns:           原始日報酬率（模擬來源）
    """
    simulated_equity_curves: np.ndarray  # (n_simulations, n_days+1)
    final_values: np.ndarray             # (n_simulations,)
    config: MonteCarloConfig
    initial_capital: float
    n_trading_days: int
    daily_returns: np.ndarray            # 原始日報酬序列


# ============================================================
# 核心模擬器
# ============================================================

class MonteCarloSimulator:
    """
    Monte Carlo 模擬器

    接收原始回測的權益曲線，產生 N 條模擬路徑，
    並計算信心區間與風險指標分佈。
    """

    def __init__(self, config: MonteCarloConfig):
        self.config = config
        if config.random_seed is not None:
            np.random.seed(config.random_seed)

    # ----------------------------------------------------------
    # 主入口
    # ----------------------------------------------------------

    def run(
        self,
        equity_curve: pd.DataFrame,
        initial_capital: float
    ) -> MonteCarloResult:
        """
        執行 Monte Carlo 模擬

        Args:
            equity_curve:    原始回測的權益曲線 DataFrame
                             必須含 'total_value' 欄位，index 為 DatetimeIndex
            initial_capital: 初始資金

        Returns:
            MonteCarloResult: 模擬結果物件
        """
        logger.info(
            f"Starting Monte Carlo simulation: "
            f"n={self.config.n_simulations}, method={self.config.method}"
        )

        # 1. 從權益曲線萃取日報酬率
        daily_returns = self._extract_daily_returns(equity_curve)

        if len(daily_returns) < 5:
            raise ValueError(
                f"Insufficient data for Monte Carlo: only {len(daily_returns)} returns. "
                "Need at least 5 trading days."
            )

        n_days = len(daily_returns)
        n_sims = self.config.n_simulations

        # 2. 根據方法產生模擬路徑矩陣
        logger.info(f"Simulating {n_sims} paths over {n_days} trading days...")

        if self.config.method == "bootstrap":
            sim_returns = self._bootstrap(daily_returns, n_sims, n_days)
        elif self.config.method == "block_bootstrap":
            sim_returns = self._block_bootstrap(daily_returns, n_sims, n_days)
        elif self.config.method == "parametric":
            sim_returns = self._parametric_gbm(daily_returns, n_sims, n_days)
        else:
            raise ValueError(f"Unknown method: {self.config.method}")

        # 3. 將日報酬率轉換為權益曲線（累積乘積）
        # shape: (n_sims, n_days+1)，第 0 列為初始資金
        growth_factors = 1 + sim_returns               # (n_sims, n_days)
        cumulative     = np.cumprod(growth_factors, axis=1)
        ones           = np.ones((n_sims, 1))
        simulated_equity = initial_capital * np.hstack([ones, cumulative])

        final_values = simulated_equity[:, -1]

        logger.info(
            f"Simulation complete. "
            f"Median final value: {np.median(final_values):,.0f}"
        )

        return MonteCarloResult(
            simulated_equity_curves=simulated_equity,
            final_values=final_values,
            config=self.config,
            initial_capital=initial_capital,
            n_trading_days=n_days,
            daily_returns=daily_returns
        )

    # ----------------------------------------------------------
    # 採樣方法
    # ----------------------------------------------------------

    def _bootstrap(
        self,
        returns: np.ndarray,
        n_sims: int,
        n_days: int
    ) -> np.ndarray:
        """
        Bootstrap 重採樣（有放回）

        完全打亂日期順序，保留真實報酬率分佈，
        但不保留序列自相關（適用於 i.i.d. 假設）。

        Returns:
            np.ndarray: shape (n_sims, n_days)
        """
        indices = np.random.randint(0, len(returns), size=(n_sims, n_days))
        return returns[indices]

    def _block_bootstrap(
        self,
        returns: np.ndarray,
        n_sims: int,
        n_days: int
    ) -> np.ndarray:
        """
        Block Bootstrap（滑動區塊重採樣）

        以連續的 block_size 天為一個區塊進行採樣，
        保留短期的序列相關性（動量、均值回歸效果）。

        Returns:
            np.ndarray: shape (n_sims, n_days)
        """
        block_size = self.config.block_size
        T = len(returns)
        max_start = T - block_size

        if max_start < 1:
            logger.warning(
                f"block_size ({block_size}) >= len(returns) ({T}), "
                "falling back to standard bootstrap."
            )
            return self._bootstrap(returns, n_sims, n_days)

        # 計算需要多少個區塊才能覆蓋 n_days
        n_blocks = int(np.ceil(n_days / block_size))

        result = np.empty((n_sims, n_days))

        for i in range(n_sims):
            # 隨機選擇 n_blocks 個起始位置
            starts = np.random.randint(0, max_start + 1, size=n_blocks)

            # 拼接區塊
            path = np.concatenate([
                returns[s: s + block_size] for s in starts
            ])

            # 截斷至 n_days
            result[i] = path[:n_days]

        return result

    def _parametric_gbm(
        self,
        returns: np.ndarray,
        n_sims: int,
        n_days: int
    ) -> np.ndarray:
        """
        Parametric GBM（幾何布朗運動）

        從歷史報酬率估計 mu、sigma，
        再以常態分佈模擬未來路徑。

        公式：r_t ~ N(mu - 0.5*sigma^2, sigma)

        Returns:
            np.ndarray: shape (n_sims, n_days)
        """
        mu    = np.mean(returns)
        sigma = np.std(returns, ddof=1)

        # GBM 漂移修正
        drift = mu - 0.5 * sigma ** 2

        # 模擬
        random_shocks = np.random.normal(0, 1, size=(n_sims, n_days))
        sim_returns   = drift + sigma * random_shocks

        return sim_returns

    # ----------------------------------------------------------
    # 統計分析
    # ----------------------------------------------------------

    def compute_statistics(self, result: MonteCarloResult) -> dict:
        """
        計算模擬統計指標

        Args:
            result: MonteCarloResult

        Returns:
            dict: 包含各種統計指標
        """
        C          = result.initial_capital
        ev         = result.simulated_equity_curves  # (n_sims, n_days+1)
        final      = result.final_values
        returns_arr = (final - C) / C                # 總報酬率分佈

        # 每條路徑的最大回撤
        max_drawdowns = self._compute_max_drawdowns(ev)

        # 每條路徑的年化 Sharpe（使用日報酬重算）
        # ev[:, 1:] / ev[:, :-1] - 1 = 日報酬率矩陣
        daily_ret_matrix = ev[:, 1:] / ev[:, :-1] - 1
        sharpes = self._compute_sharpes(daily_ret_matrix, result.config.trading_days)

        stats = {
            # --- 最終報酬率分佈 ---
            "total_return": {
                "mean":   float(np.mean(returns_arr)),
                "median": float(np.median(returns_arr)),
                "std":    float(np.std(returns_arr, ddof=1)),
                "min":    float(np.min(returns_arr)),
                "max":    float(np.max(returns_arr)),
            },

            # --- 最終權益分佈 ---
            "final_equity": {
                "mean":   float(np.mean(final)),
                "median": float(np.median(final)),
                "std":    float(np.std(final, ddof=1)),
                "min":    float(np.min(final)),
                "max":    float(np.max(final)),
            },

            # --- 信心區間（最終報酬率）---
            "confidence_intervals": self._compute_confidence_intervals(
                returns_arr, result.config.confidence_levels
            ),

            # --- Value at Risk ---
            "var": {
                "var_95": float(np.percentile(returns_arr, 5)),
                "var_99": float(np.percentile(returns_arr, 1)),
                "cvar_95": float(np.mean(returns_arr[returns_arr <= np.percentile(returns_arr, 5)])),
                "cvar_99": float(np.mean(returns_arr[returns_arr <= np.percentile(returns_arr, 1)])),
            },

            # --- 最大回撤分佈 ---
            "max_drawdown": {
                "mean":    float(np.mean(max_drawdowns)),
                "median":  float(np.median(max_drawdowns)),
                "worst":   float(np.min(max_drawdowns)),
                "p5":      float(np.percentile(max_drawdowns, 5)),
                "p95":     float(np.percentile(max_drawdowns, 95)),
            },

            # --- Sharpe Ratio 分佈 ---
            "sharpe_ratio": {
                "mean":   float(np.mean(sharpes)),
                "median": float(np.median(sharpes)),
                "p5":     float(np.percentile(sharpes, 5)),
                "p95":    float(np.percentile(sharpes, 95)),
            },

            # --- 獲利機率 ---
            "probability_of_profit": float(np.mean(returns_arr > 0)),
            "probability_of_loss_gt_10pct": float(np.mean(returns_arr < -0.10)),
            "probability_of_loss_gt_20pct": float(np.mean(returns_arr < -0.20)),

            # --- 元數據 ---
            "n_simulations": result.config.n_simulations,
            "n_trading_days": result.n_trading_days,
            "method": result.config.method,
        }

        return stats

    def _compute_confidence_intervals(
        self,
        returns_arr: np.ndarray,
        levels: list
    ) -> dict:
        """計算各信心水準的雙尾區間"""
        ci = {}
        for level in levels:
            alpha = 1 - level
            lower = float(np.percentile(returns_arr, alpha / 2 * 100))
            upper = float(np.percentile(returns_arr, (1 - alpha / 2) * 100))
            ci[f"{int(level*100)}%"] = {"lower": lower, "upper": upper}
        return ci

    def _compute_max_drawdowns(self, equity_curves: np.ndarray) -> np.ndarray:
        """
        計算每條路徑的最大回撤

        Args:
            equity_curves: shape (n_sims, n_days+1)

        Returns:
            np.ndarray: shape (n_sims,)，每個值均為負數或零
        """
        # 累積最大值（running maximum）
        running_max = np.maximum.accumulate(equity_curves, axis=1)
        # 避免除以零
        running_max = np.where(running_max == 0, 1, running_max)
        drawdowns   = (equity_curves - running_max) / running_max
        return drawdowns.min(axis=1)

    def _compute_sharpes(
        self,
        daily_ret_matrix: np.ndarray,
        trading_days: int
    ) -> np.ndarray:
        """
        計算每條路徑的年化 Sharpe（無風險利率 = 0）

        Args:
            daily_ret_matrix: shape (n_sims, n_days)

        Returns:
            np.ndarray: shape (n_sims,)
        """
        means  = daily_ret_matrix.mean(axis=1)
        stds   = daily_ret_matrix.std(axis=1, ddof=1)
        # 避免除以零
        stds   = np.where(stds == 0, np.nan, stds)
        sharpes = (means / stds) * np.sqrt(trading_days)
        return np.nan_to_num(sharpes, nan=0.0)

    # ----------------------------------------------------------
    # 報告輸出
    # ----------------------------------------------------------

    def generate_report(self, result: MonteCarloResult) -> str:
        """
        生成文字報告

        Args:
            result: MonteCarloResult

        Returns:
            str: 格式化報告文字
        """
        stats = self.compute_statistics(result)
        C     = result.initial_capital
        cfg   = result.config

        lines = [
            "",
            "=" * 65,
            " Monte Carlo 模擬報告".center(65),
            "=" * 65,
            f"  模擬方法  : {cfg.method}",
            f"  模擬次數  : {cfg.n_simulations:,}",
            f"  模擬天數  : {result.n_trading_days} 個交易日",
            f"  初始資金  : {C:>15,.0f}",
            "",
            "─" * 65,
            " 最終報酬率分佈",
            "─" * 65,
        ]

        tr = stats["total_return"]
        lines += [
            f"  平均報酬率   : {tr['mean']:>10.2%}",
            f"  中位數報酬率 : {tr['median']:>10.2%}",
            f"  標準差       : {tr['std']:>10.2%}",
            f"  最佳情境     : {tr['max']:>10.2%}",
            f"  最差情境     : {tr['min']:>10.2%}",
        ]

        fe = stats["final_equity"]
        lines += [
            "",
            "─" * 65,
            " 最終權益分佈",
            "─" * 65,
            f"  平均最終權益 : {fe['mean']:>15,.0f}",
            f"  中位數       : {fe['median']:>15,.0f}",
            f"  最佳情境     : {fe['max']:>15,.0f}",
            f"  最差情境     : {fe['min']:>15,.0f}",
        ]

        ci = stats["confidence_intervals"]
        lines += [
            "",
            "─" * 65,
            " 信心區間（最終報酬率）",
            "─" * 65,
        ]
        for level, bounds in ci.items():
            lines.append(
                f"  {level} CI : [{bounds['lower']:>8.2%}, {bounds['upper']:>8.2%}]"
            )

        var = stats["var"]
        lines += [
            "",
            "─" * 65,
            " Value at Risk",
            "─" * 65,
            f"  VaR  95% : {var['var_95']:>10.2%}  （5% 機率虧損超過此值）",
            f"  VaR  99% : {var['var_99']:>10.2%}  （1% 機率虧損超過此值）",
            f"  CVaR 95% : {var['cvar_95']:>10.2%}  （尾端平均損失）",
            f"  CVaR 99% : {var['cvar_99']:>10.2%}  （尾端平均損失）",
        ]

        md = stats["max_drawdown"]
        lines += [
            "",
            "─" * 65,
            " 最大回撤分佈",
            "─" * 65,
            f"  平均最大回撤 : {md['mean']:>10.2%}",
            f"  中位數       : {md['median']:>10.2%}",
            f"  最差情境     : {md['worst']:>10.2%}",
            f"  90% CI       : [{md['p5']:>8.2%}, {md['p95']:>8.2%}]",
        ]

        sr = stats["sharpe_ratio"]
        lines += [
            "",
            "─" * 65,
            " Sharpe Ratio 分佈",
            "─" * 65,
            f"  平均 Sharpe  : {sr['mean']:>8.3f}",
            f"  中位數       : {sr['median']:>8.3f}",
            f"  90% CI       : [{sr['p5']:>6.3f}, {sr['p95']:>6.3f}]",
        ]

        lines += [
            "",
            "─" * 65,
            " 機率分析",
            "─" * 65,
            f"  獲利機率            : {stats['probability_of_profit']:>8.2%}",
            f"  虧損 > 10% 的機率   : {stats['probability_of_loss_gt_10pct']:>8.2%}",
            f"  虧損 > 20% 的機率   : {stats['probability_of_loss_gt_20pct']:>8.2%}",
            "",
            "=" * 65,
            "",
        ]

        return "\n".join(lines)

    def get_percentile_curves(
        self,
        result: MonteCarloResult,
        percentiles: list = None
    ) -> pd.DataFrame:
        """
        取得各百分位數的權益曲線（供繪圖用）

        Args:
            result:      MonteCarloResult
            percentiles: 百分位數列表，預設 [5, 25, 50, 75, 95]

        Returns:
            pd.DataFrame: columns = percentile labels，index = 0..n_days
        """
        if percentiles is None:
            percentiles = [5, 25, 50, 75, 95]

        ev = result.simulated_equity_curves  # (n_sims, n_days+1)
        data = {}
        for p in percentiles:
            data[f"p{p}"] = np.percentile(ev, p, axis=0)

        return pd.DataFrame(data)

    # ----------------------------------------------------------
    # 輔助
    # ----------------------------------------------------------

    def _extract_daily_returns(self, equity_curve: pd.DataFrame) -> np.ndarray:
        """
        從權益曲線 DataFrame 萃取日報酬率序列

        Args:
            equity_curve: 含 'total_value' 欄位的 DataFrame

        Returns:
            np.ndarray: 日報酬率陣列（去除 NaN）
        """
        if "total_value" not in equity_curve.columns:
            raise ValueError(
                "equity_curve must contain 'total_value' column. "
                f"Got columns: {list(equity_curve.columns)}"
            )

        values  = equity_curve["total_value"].values.astype(float)
        returns = np.diff(values) / values[:-1]

        # 去除 NaN 和 Inf
        mask    = np.isfinite(returns)
        returns = returns[mask]

        logger.info(f"Extracted {len(returns)} daily returns from equity curve.")
        return returns