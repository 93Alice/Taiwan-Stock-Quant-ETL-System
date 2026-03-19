"""
Risk Layer - 風險管理層
========================

提供完整的風險控制功能：
- RiskManager: 風險管理器核心
- RiskLimits: 風險限制參數配置
- PositionRiskState: 持倉風險狀態追蹤
"""

from quant.risk_layer.risk_manager import (
    RiskManager,
    RiskLimits,
    PositionRiskState,
    create_conservative_risk_manager,
    create_aggressive_risk_manager
)

__all__ = [
    'RiskManager',
    'RiskLimits',
    'PositionRiskState',
    'create_conservative_risk_manager',
    'create_aggressive_risk_manager'
]

__version__ = '1.0.0'