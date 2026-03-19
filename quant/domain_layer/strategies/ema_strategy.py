"""
EMA Strategy
=============
對齊 BaseStrategy 介面，消費 FeaturePipeline 產生的 EMA_X 欄位
"""
import pandas as pd
from typing import List, Optional
from datetime import date
import logging

from quant.domain_layer.strategies.base_strategy import TimeSeriesStrategy
from quant.domain_layer.trading.trade_proposal import TradeProposal, ProposalAction

logger = logging.getLogger(__name__)


class EMACrossoverStrategy(TimeSeriesStrategy):

    def __init__(self, short_window: int = 5, long_window: int = 20):
        if short_window >= long_window:
            raise ValueError("short_window must be < long_window")

        super().__init__(
            name=f"EMA_{short_window}_{long_window}",
            min_history=long_window + 1,
            parameters={"short_window": short_window, "long_window": long_window}
        )
        self.short_window = short_window
        self.long_window = long_window

    def get_required_features(self) -> List[str]:
        return [f"EMA_{self.short_window}", f"EMA_{self.long_window}"]

    def generate_signal(
        self,
        features: pd.DataFrame,
        as_of_date: Optional[date] = None
    ) -> pd.Series:
        short_col = f"EMA_{self.short_window}"
        long_col  = f"EMA_{self.long_window}"

        signals = pd.Series(0, index=features.index, dtype=int)
        valid = features[[short_col, long_col]].dropna()

        signals.loc[valid.index] = (
            (valid[short_col] > valid[long_col]).astype(int).replace(0, -1)
        )
        signals.name = "signal"
        return signals

    def generate_proposals(
            self,
            daily_data: pd.DataFrame,
            current_positions: dict
        ) -> list:
            short_col = f"EMA_{self.short_window}"
            long_col  = f"EMA_{self.long_window}"
            proposals = []

            for symbol in daily_data.index:
                row = daily_data.loc[symbol]
                s, l = row.get(short_col), row.get(long_col)

                if pd.isna(s) or pd.isna(l):
                    continue

                if s > l:
                    proposals.append(TradeProposal(
                        symbol=symbol,
                        action=ProposalAction.BUY,
                        target_weight=0.2,
                        reason="ema_cross_up",
                        strategy_name=self.name
                    ))

            return proposals