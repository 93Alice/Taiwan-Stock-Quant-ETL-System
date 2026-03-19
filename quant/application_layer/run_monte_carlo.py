"""
Monte Carlo 回測執行器
======================

流程：
1. 執行一次原始完整回測（使用現有 run_backtest_from_config）
2. 以原始回測的權益曲線為基礎，執行 Monte Carlo 模擬
3. 輸出統計報告與百分位數曲線

使用方式：
    from quant.application_layer.run_monte_carlo import run_monte_carlo

    result = run_monte_carlo(
        start_date=date(2016, 1, 1),
        end_date=date(2023, 12, 31),
        initial_capital=1_000_000,
        strategies_to_run=strategies,
        mc_config=MonteCarloConfig(n_simulations=1000, method="block_bootstrap"),
        risk_profile="moderate",
        sizing_method="equal_weight",
    )
"""

import logging
from datetime import date
from typing import Optional

from quant.backtest_layer.config import BacktestConfigBuilder
from quant.application_layer.orchestrators.backtest_orchestrator import run_backtest_from_config
from quant.backtest_layer.portfolio_construction import (
    PortfolioConstructionConfig,
    PortfolioConstraints,
    SizingMethod
)
from quant.risk_layer.risk_manager import RiskLimits
from quant.backtest_layer.monte_carlo import MonteCarloSimulator, MonteCarloConfig, MonteCarloResult
from core.logger import configure_logging

logger = logging.getLogger(__name__)


# ============================================================
# 風控 & PC 設定（與 run_backtest.py 共用邏輯）
# ============================================================

def _build_risk_limits(risk_profile: str) -> RiskLimits:
    profiles = {
        "conservative": RiskLimits(
            max_loss_per_trade=-0.015,
            max_profit_target=0.03,
            trailing_stop_pct=0.02,
            max_drawdown=-0.15,
            max_exposure=0.80,
            max_position_size=0.15,
        ),
        "moderate": RiskLimits(
            max_loss_per_trade=-0.02,
            max_profit_target=0.05,
            trailing_stop_pct=0.03,
            max_drawdown=-0.20,
            max_exposure=1.0,
            max_position_size=0.20,
        ),
        "aggressive": RiskLimits(
            max_loss_per_trade=-0.03,
            max_profit_target=0.10,
            trailing_stop_pct=0.05,
            max_drawdown=-0.25,
            max_exposure=1.0,
            max_position_size=0.25,
        ),
    }
    return profiles.get(risk_profile, profiles["moderate"])


def _build_pc_config(sizing_method: str, risk_profile: str) -> PortfolioConstructionConfig:
    profile_overrides = {
        "conservative": {"max_positions": 25, "max_position_size": 0.10, "cash_buffer": 0.10},
        "moderate":     {"max_positions": 20, "max_position_size": 0.15, "cash_buffer": 0.05},
        "aggressive":   {"max_positions": 15, "max_position_size": 0.25, "cash_buffer": 0.02},
    }
    ov = profile_overrides.get(risk_profile, profile_overrides["moderate"])
    return PortfolioConstructionConfig(
        sizing_method=SizingMethod(sizing_method),
        constraints=PortfolioConstraints(
            max_positions=ov["max_positions"],
            max_position_size=ov["max_position_size"],
            cash_buffer=ov["cash_buffer"],
        )
    )


# ============================================================
# 主函數
# ============================================================

def run_monte_carlo(
    start_date: date,
    end_date: date,
    initial_capital: float,
    strategies_to_run: list,
    mc_config: Optional[MonteCarloConfig] = None,
    risk_profile: str = "moderate",
    sizing_method: str = "equal_weight",
) -> dict:
    """
    執行 Monte Carlo 回測

    流程：
        ① 執行一次完整原始回測（取得真實權益曲線）
        ② 以真實日報酬序列進行 N 次 Bootstrap 模擬
        ③ 計算信心區間、VaR、回撤分佈等統計指標
        ④ 輸出格式化報告

    Args:
        start_date:        回測起始日
        end_date:          回測結束日
        initial_capital:   初始資金
        strategies_to_run: 策略列表（格式同 run_backtest_with_risk_controls）
                           [{"strategy_type": str, "strategy": BaseStrategy, "weight": float}]
        mc_config:         Monte Carlo 設定（None 則使用預設值）
        risk_profile:      風險偏好 (conservative / moderate / aggressive)
        sizing_method:     配置方法 (equal_weight / risk_parity / ...)

    Returns:
        dict: {
            "backtest_result":  原始回測結果,
            "mc_result":        MonteCarloResult 物件,
            "statistics":       統計指標 dict,
            "percentile_curves": pd.DataFrame（5條百分位曲線）,
            "report":           文字報告字串,
            "success":          bool
        }
    """
    if mc_config is None:
        mc_config = MonteCarloConfig()

    logger.info("\n" + "=" * 65)
    logger.info("Monte Carlo 回測啟動".center(65))
    logger.info("=" * 65)
    logger.info(f"模擬方法  : {mc_config.method}")
    logger.info(f"模擬次數  : {mc_config.n_simulations:,}")
    logger.info(f"風控偏好  : {risk_profile}")
    logger.info(f"配置方法  : {sizing_method}")
    logger.info("")

    # ── Step 1：建立 BacktestConfig ─────────────────────────
    config_builder = (
        BacktestConfigBuilder()
        .with_period(start_date, end_date)
        .with_capital(initial_capital)
    )
    for strat in strategies_to_run:
        config_builder.with_strategy(
            strat["strategy_type"],
            strat["strategy"],
            strat["weight"]
        )
    backtest_config = config_builder.build()

    risk_limits = _build_risk_limits(risk_profile)
    pc_config   = _build_pc_config(sizing_method, risk_profile)

    # ── Step 2：執行原始回測 ─────────────────────────────────
    logger.info("Step 1/3 ─ 執行原始完整回測...")
    backtest_result = run_backtest_from_config(
        config=backtest_config,
        risk_limits=risk_limits,
        pc_config=pc_config
    )

    if not backtest_result.get("success"):
        logger.error(f"原始回測失敗：{backtest_result.get('error')}")
        return {
            "backtest_result": backtest_result,
            "mc_result": None,
            "statistics": {},
            "percentile_curves": None,
            "report": "",
            "success": False
        }

    equity_curve = backtest_result.get("equity_curve")

    if equity_curve is None or equity_curve.empty:
        logger.error("原始回測未回傳有效的權益曲線，無法執行 Monte Carlo。")
        return {
            "backtest_result": backtest_result,
            "mc_result": None,
            "statistics": {},
            "percentile_curves": None,
            "report": "",
            "success": False
        }

    final_value  = equity_curve["total_value"].iloc[-1]
    total_return = (final_value - initial_capital) / initial_capital
    logger.info(f"原始回測完成 ✅ | 報酬率: {total_return:.2%} | 最終權益: {final_value:,.0f}")

    # ── Step 3：Monte Carlo 模擬 ─────────────────────────────
    logger.info(f"\nStep 2/3 ─ Monte Carlo 模擬 ({mc_config.n_simulations:,} 次)...")
    simulator  = MonteCarloSimulator(mc_config)
    mc_result  = simulator.run(equity_curve, initial_capital)

    # ── Step 4：計算統計 & 生成報告 ─────────────────────────
    logger.info("\nStep 3/3 ─ 計算統計指標...")
    statistics       = simulator.compute_statistics(mc_result)
    percentile_curves = simulator.get_percentile_curves(mc_result)
    report           = simulator.generate_report(mc_result)

    logger.info(report)

    original_summary = _format_original_backtest_summary(
        backtest_result, initial_capital
    )
    logger.info(original_summary)

    return {
        "backtest_result":   backtest_result,
        "mc_result":         mc_result,
        "statistics":        statistics,
        "percentile_curves": percentile_curves,
        "report":            original_summary + report,
        "success":           True
    }


def _format_original_backtest_summary(result: dict, initial_capital: float) -> str:
    """格式化原始回測摘要"""
    equity_curve = result.get("equity_curve")
    metrics      = result.get("metrics", {})

    lines = [
        "",
        "=" * 65,
        " 原始回測結果（模擬基準）".center(65),
        "=" * 65,
    ]

    if equity_curve is not None and not equity_curve.empty:
        final_value  = equity_curve["total_value"].iloc[-1]
        total_return = (final_value - initial_capital) / initial_capital
        lines += [
            f"  初始資金  : {initial_capital:>15,.0f}",
            f"  最終權益  : {final_value:>15,.0f}",
            f"  總報酬率  : {total_return:>10.2%}",
        ]

    if metrics:
        lines += [
            f"  Sharpe    : {metrics.get('Sharpe Ratio', 0):>10.3f}",
            f"  Max DD    : {metrics.get('Max Drawdown', 0):>10.2%}",
            f"  Win Rate  : {metrics.get('Win Rate', 0):>10.2%}",
            f"  Trades    : {metrics.get('Total Trades', 0):>10}",
        ]

    lines.append("=" * 65)
    return "\n".join(lines)


# ============================================================
# 主程式入口
# ============================================================

if __name__ == "__main__":
    from quant.domain_layer.strategies.sma_strategy import SimpleMovingAverageStrategy
    from quant.domain_layer.strategies.ema_strategy import EMACrossoverStrategy

    configure_logging(script_name="run_monte_carlo")
    logger.info("啟動 Monte Carlo 回測")

    sma_strategy = SimpleMovingAverageStrategy(short_window=5, long_window=20)
    ema_strategy = EMACrossoverStrategy(short_window=5, long_window=20)

    strategies = [
        {"strategy_type": "SMA", "strategy": sma_strategy, "weight": 0.5},
        {"strategy_type": "EMA", "strategy": ema_strategy, "weight": 0.5},
    ]

    # ── 測試三種方法 ──────────────────────────────────────────
    methods = ["bootstrap", "block_bootstrap", "parametric"]

    for method in methods:
        logger.info(f"\n\n### Monte Carlo Method: {method.upper()} ###\n")

        mc_cfg = MonteCarloConfig(
            n_simulations=500,
            method=method,
            block_size=20,
            confidence_levels=[0.90, 0.95, 0.99],
            random_seed=42
        )

        result = run_monte_carlo(
            start_date=date(2016, 1, 1),
            end_date=date(2016, 12, 31),
            initial_capital=1_000_000,
            strategies_to_run=strategies,
            mc_config=mc_cfg,
            risk_profile="moderate",
            sizing_method="equal_weight",
        )

        if result["success"]:
            stats = result["statistics"]
            logger.info(
                f"[{method}] 獲利機率: {stats['probability_of_profit']:.2%} | "
                f"中位數報酬: {stats['total_return']['median']:.2%} | "
                f"VaR 95%: {stats['var']['var_95']:.2%}"
            )
        logger.info("-" * 65)