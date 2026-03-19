"""
完整回測範例（含 Risk Pipeline + Portfolio Construction）
==========================================================

設定 BacktestConfig 並呼叫 run_backtest_from_config()，
由 BacktestOrchestrator 執行以下 5 層流程：

1. Feature Pipeline       - 批次計算所有技術特徵
2. Strategy Proposals     - 逐日呼叫 generate_proposals() 產生交易意圖
3. Risk Pipeline          - 風控過濾與部位限制
4. Portfolio Construction - 目標權重決定
5. Execution Engine       - 交易執行與成交模擬
"""

import logging
from datetime import date

from quant.backtest_layer.config import BacktestConfigBuilder
from quant.application_layer.orchestrators.backtest_orchestrator import run_backtest_from_config
from quant.backtest_layer.portfolio_construction import (
    PortfolioConstructionConfig,
    PortfolioConstraints,
    SizingMethod
)
from quant.domain_layer.strategies.ema_strategy import EMACrossoverStrategy
from quant.domain_layer.strategies.sma_strategy import SimpleMovingAverageStrategy
from quant.risk_layer.risk_manager import RiskLimits
from core.logger import configure_logging

logger = logging.getLogger(__name__)


# ============================================================
# 預設風控 Profile
# ============================================================

def _build_risk_limits(risk_profile: str) -> RiskLimits:
    """根據風險偏好建立 RiskLimits"""
    profiles = {
        "conservative": RiskLimits(
            max_loss_per_trade=-0.015,
            max_profit_target=0.03,
            trailing_stop_pct=0.02,
            max_drawdown=-0.15,
            max_exposure=0.80,
            max_position_size=0.15,
            enable_stop_loss=True,
            enable_take_profit=True,
            enable_trailing_stop=True,
            enable_drawdown_control=True
        ),
        "moderate": RiskLimits(
            max_loss_per_trade=-0.02,
            max_profit_target=0.05,
            trailing_stop_pct=0.03,
            max_drawdown=-0.20,
            max_exposure=1.0,
            max_position_size=0.20,
            enable_stop_loss=True,
            enable_take_profit=True,
            enable_trailing_stop=True,
            enable_drawdown_control=True
        ),
        "aggressive": RiskLimits(
            max_loss_per_trade=-0.03,
            max_profit_target=0.10,
            trailing_stop_pct=0.05,
            max_drawdown=-0.25,
            max_exposure=1.0,
            max_position_size=0.25,
            enable_stop_loss=True,
            enable_take_profit=True,
            enable_trailing_stop=True,
            enable_drawdown_control=True
        ),
    }
    return profiles.get(risk_profile, profiles["moderate"])


# ============================================================
# 預設 Portfolio Construction Profile
# ============================================================

def _build_pc_config(
    sizing_method:     str   = "equal_weight",
    max_positions:     int   = 20,
    max_position_size: float = 0.20,
    cash_buffer:       float = 0.05,
    risk_profile:      str   = "moderate"
) -> PortfolioConstructionConfig:
    """
    根據風險偏好建立 Portfolio Construction Config

    不同風險偏好會影響：
    - 持倉上限（保守型持倉更分散）
    - 現金緩衝（保守型留更多現金）
    """
    profile_overrides = {
        "conservative": {
            "max_positions":     25,
            "max_position_size": 0.10,
            "cash_buffer":       0.10
        },
        "moderate": {
            "max_positions":     20,
            "max_position_size": 0.15,
            "cash_buffer":       0.05
        },
        "aggressive": {
            "max_positions":     15,
            "max_position_size": 0.25,
            "cash_buffer":       0.02
        }
    }

    overrides = profile_overrides.get(risk_profile, {})
    final_max_pos      = overrides.get("max_positions",     max_positions)
    final_max_pos_size = overrides.get("max_position_size", max_position_size)
    final_cash_buffer  = overrides.get("cash_buffer",       cash_buffer)

    return PortfolioConstructionConfig(
        sizing_method=SizingMethod(sizing_method),
        constraints=PortfolioConstraints(
            max_positions=final_max_pos,
            max_position_size=final_max_pos_size,
            cash_buffer=final_cash_buffer
        )
    )


# ============================================================
# 主函數
# ============================================================

def run_backtest_with_risk_controls(
    start_date:        date,
    end_date:          date,
    initial_capital:   float,
    strategies_to_run: list,
    risk_profile:      str  = "moderate",
    sizing_method:     str  = "equal_weight",
):
    """
    執行含風控與 Portfolio Construction 的完整回測

    Args:
        start_date:        回測起始日
        end_date:          回測結束日
        initial_capital:   初始資金
        strategies_to_run: 策略列表
        risk_profile:      風險偏好（conservative / moderate / aggressive）
        sizing_method:     Portfolio Construction 方法
                           ('equal_weight', 'risk_parity',
                            'inverse_volatility', 'kelly_criterion', 'signal_weighted')

    Returns:
        Dict: 回測結果
    """

    # ── 1. BacktestConfig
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

    # ── 2. Risk Limits
    risk_limits = _build_risk_limits(risk_profile)

    # ── 3. Portfolio Construction 配置
    pc_config = _build_pc_config(
        sizing_method=sizing_method,
        risk_profile=risk_profile
    )

    logger.info(f"\n{'='*65}")
    logger.info(f"風控設定（{risk_profile.upper()}）× PC 方法（{sizing_method.upper()}）")
    logger.info(f"{'='*65}")
    logger.info(f"停損:         {risk_limits.max_loss_per_trade:.1%}")
    logger.info(f"停利:         {risk_limits.max_profit_target:.1%}")
    logger.info(f"移動停損:     {risk_limits.trailing_stop_pct:.1%}")
    logger.info(f"最大回撤:     {risk_limits.max_drawdown:.1%}")
    logger.info(f"最大曝險:     {risk_limits.max_exposure:.1%}")
    logger.info(f"單一持倉上限: {risk_limits.max_position_size:.1%}")
    logger.info(f"--- Portfolio Construction ---")
    logger.info(f"配置方法:     {pc_config.sizing_method.value}")
    logger.info(f"最大持倉數:   {pc_config.constraints.max_positions}")
    logger.info(f"單倉上限:     {pc_config.constraints.max_position_size:.1%}")
    logger.info(f"現金緩衝:     {pc_config.constraints.cash_buffer:.1%}")
    logger.info(f"{'='*65}\n")

    result = run_backtest_from_config(
        config=backtest_config,
        risk_limits=risk_limits,
        pc_config=pc_config
    )

    if result["success"]:
        logger.info(f"\n{'='*65}")
        logger.info(f"回測完成 ✅")
        logger.info(f"{'='*65}")

        equity_curve = result.get('equity_curve')
        if equity_curve is not None and not equity_curve.empty:
            final_value  = equity_curve['total_value'].iloc[-1]
            total_return = (final_value - initial_capital) / initial_capital
            logger.info(f"初始資金: ${initial_capital:>12,.0f}")
            logger.info(f"最終權益: ${final_value:>12,.0f}")
            logger.info(f"總報酬率: {total_return:>11.2%}")

        metrics = result.get('metrics', {})
        if metrics:
            logger.info(f"\n--- 績效指標 ---")
            logger.info(f"Sharpe Ratio: {metrics.get('Sharpe Ratio', 0):.3f}")
            logger.info(f"Max Drawdown: {metrics.get('Max Drawdown', 0):.2%}")
            logger.info(f"Win Rate:     {metrics.get('Win Rate', 0):.2%}")
            logger.info(f"Total Trades: {metrics.get('Total Trades', 0)}")

        risk_stats = result.get('risk_statistics', {})

        if 'risk_pipeline' in risk_stats:
            rp = risk_stats['risk_pipeline']
            logger.info(f"\n--- Risk Pipeline ---")
            logger.info(f"總訊號:          {rp['total_signals']}")
            logger.info(f"股票層覆蓋:      {rp['stock_level_overrides']}")
            logger.info(f"投資組合層覆蓋:  {rp['portfolio_level_overrides']}")
            logger.info(f"緊急停止次數:    {rp['emergency_stops']}")

        if 'risk_manager' in risk_stats:
            rm = risk_stats['risk_manager']
            logger.info(f"\n--- Risk Manager ---")
            logger.info(f"停損觸發: {rm['stop_loss_triggers']}")
            logger.info(f"停利觸發: {rm['take_profit_triggers']}")
            logger.info(f"移動停損: {rm['trailing_stop_triggers']}")
            logger.info(f"當前回撤: {rm['current_drawdown']:.2%}")
            logger.info(f"峰值權益: ${rm['peak_equity']:,.0f}")

        pc_log = result.get('pc_log')
        if pc_log is not None and not pc_log.empty:
            logger.info(f"\n--- Portfolio Construction ---")
            logger.info(f"總交易日:       {len(pc_log)}")
            logger.info(f"平均每日買入:   {pc_log['buy_count'].mean():.1f}")
            logger.info(f"平均每日賣出:   {pc_log['sell_count'].mean():.1f}")
            logger.info(f"平均目標權重:   {pc_log['total_weight'].mean():.2%}")

        logger.info(f"{'='*65}\n")

    else:
        logger.info(f"\n回測失敗 ❌")
        logger.info(f"錯誤: {result.get('error')}\n")

    return result


# ============================================================
# 主程式入口
# ============================================================

if __name__ == "__main__":

    configure_logging(script_name="run_backtest_with_risk")
    logger.info("啟動風控 + Portfolio Construction 回測")

    sma_strategy = SimpleMovingAverageStrategy(short_window=5, long_window=20)
    ema_strategy = EMACrossoverStrategy(short_window=5, long_window=20)

    strategies = [
        {"strategy_type": "SMA", "strategy": sma_strategy, "weight": 0.5},
        {"strategy_type": "EMA", "strategy": ema_strategy, "weight": 0.5},
    ]

    logger.info("\n" + "=" * 80)
    logger.info("風控 + Portfolio Construction 回測範例".center(80))
    logger.info("=" * 80)

    test_cases = [
        ("conservative", "equal_weight"),
        ("moderate",     "risk_parity"),
        ("moderate",     "inverse_volatility"),
        ("aggressive",   "signal_weighted"),
    ]

    for risk_profile, sizing_method in test_cases:
        logger.info(f"\n\n### {risk_profile.upper()} × {sizing_method.upper()} ###\n")

        run_backtest_with_risk_controls(
            start_date=date(2016, 1, 1),
            end_date=date(2016, 3, 31),
            initial_capital=1_000_000,
            strategies_to_run=strategies,
            risk_profile=risk_profile,
            sizing_method=sizing_method
        )

        logger.info("-" * 80)