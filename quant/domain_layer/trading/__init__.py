"""
Trading Domain - 交易領域模型
=============================

定義交易相關的領域物件：
- TradeProposal: 交易提議（Strategy → Engine 介面）
- ProposalAction: 交易動作枚舉
"""

from quant.domain_layer.trading.trade_proposal import (
    TradeProposal,
    ProposalAction,
    create_buy_proposal,
    create_sell_proposal,
    create_hold_proposal
)

__all__ = [
    'TradeProposal',
    'ProposalAction',
    'create_buy_proposal',
    'create_sell_proposal',
    'create_hold_proposal'
]

__version__ = '1.0.0'