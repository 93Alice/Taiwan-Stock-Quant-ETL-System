"""
Orchestrators - 業務流程編排器
==============================

負責調度整個量化研究流程，但不包含計算邏輯。

Available Orchestrators:
- BacktestOrchestrator: 回測流程編排
- (Future) MonteCarloOrchestrator: 蒙地卡羅模擬編排
- (Future) WalkForwardOrchestrator: 走勢前推編排
"""

from quant.application_layer.orchestrators.backtest_orchestrator import (
    BacktestOrchestrator,
    run_backtest_from_config
)

__all__ = [
    'BacktestOrchestrator',
    'run_backtest_from_config'
]