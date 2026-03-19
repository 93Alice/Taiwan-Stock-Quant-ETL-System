"""
Signal Pipeline
===============

回測管線中的橋接層，位於策略訊號生成之後、RiskPipeline 之前。

完整流程：
    strategy.generate_proposals() → SignalPipeline.from_proposals()
    → RiskPipeline → PortfolioConstruction → Engine

職責：
- from_proposals()：接收單日 TradeProposal 列表，轉換為 RiskPipeline
                    期望的截面 combined_signal DataFrame（逐日回測介面）
- run()：保留供批次模式使用，對整段歷史資料執行多策略加權合成訊號
"""

import logging
import pandas as pd
from typing import List, Dict, Optional

from quant.backtest_layer.config import BacktestConfig, StrategyConfig
from quant.domain_layer.trading.trade_proposal import TradeProposal

logger = logging.getLogger(__name__)


class SignalPipeline:
    """
    Signal Pipeline - 多策略訊號合成器

    主要介面（逐日回測）：
      - from_proposals()：接收單日 TradeProposal 列表，
                          轉換為 RiskPipeline 期望的截面 DataFrame

    批次介面（整段歷史）：
      - run()：對整段歷史資料執行多策略加權合成訊號
    """

    def __init__(self, strategies: List[StrategyConfig], portfolio: Optional[Dict[str, float]] = None):
        """
        Args:
            strategies: 策略列表，每個元素包含 strategy_type, strategy_instance, weight
            portfolio: 現有持倉 dict，例如 {"2330": 100, "2317": 50}，可為空
        """
        self.strategies = strategies
        self.portfolio = portfolio or {}
        self.combined_signal: Optional[pd.DataFrame] = None

    def run(self, market_data: pd.DataFrame) -> pd.DataFrame:
        """
        對整段歷史資料執行多策略訊號計算並加權合成（批次模式）。

        逐日回測的主流程使用 from_proposals()，此方法適用於
        需要對整段歷史一次性產生訊號的批次場景。

        Args:
            market_data: FeaturePipeline.transform() 的輸出，
                         MultiIndex DataFrame，index=(date, company_code)

        Returns:
            pd.DataFrame: MultiIndex DataFrame，
                          index=(date, company_code)，columns=["combined_signal"]
        """
        logger.info("Running SignalPipeline...")
        all_signals = []

        for strat_cfg in self.strategies:
            strat = strat_cfg.strategy_instance
            weight = strat_cfg.weight


            logger.info(f"Running strategy: {strat_cfg.strategy_type}, weight: {weight}")
            strat_result = strat.run(market_data)
            signals = strat_result['signals']

            weighted_signals = signals * weight
            all_signals.append(weighted_signals)

        if not all_signals:
            raise ValueError("No signals generated from any strategy")

        # 將多策略 signals 加總（可再改進為加權平均、normalize 等）
        combined_signal = pd.concat(all_signals, axis=1).sum(axis=1)
        combined_signal = combined_signal.to_frame(name="combined_signal")
        self.combined_signal = combined_signal
        logger.info(f"SignalPipeline completed, {len(combined_signal)} signals generated")
        return combined_signal

    @staticmethod
    def from_proposals(
        proposals: List[TradeProposal],
        all_symbols: List[str]
    ) -> pd.DataFrame:
        """
        逐日模式：將單日 TradeProposal 列表轉換為 RiskPipeline 期望的截面 DataFrame。

        在管線中的位置：
            strategy.generate_proposals() → [本方法] → RiskPipeline.run()

        TradeProposal 的 action 映射規則：
            BUY  →  1
            SELL → -1
            其餘 →  0（未出現在 proposals 的 symbol 也填 0）

        Args:
            proposals:   當日各策略產生的 TradeProposal 列表
            all_symbols: 當日截面所有股票代碼，確保輸出 index 完整，
                         來源為 FeaturePipeline.get_daily_cross_section() 的 index

        Returns:
            pd.DataFrame
            - index   : company_code（與 all_symbols 一致）
            - columns : ["combined_signal"]
            - values  : int，1 / -1 / 0
        """
        signal_map = {p.symbol: (1 if p.is_buy() else -1) for p in proposals}

        combined = pd.Series(
            {sym: signal_map.get(sym, 0) for sym in all_symbols},
            name="combined_signal",
            dtype=int
        )
        return combined.to_frame()


# ============================================
# 便捷函數
# ============================================

def create_and_run_signal_pipeline(config: BacktestConfig, portfolio: Optional[Dict[str, float]] = None) -> pd.DataFrame:
    """
    從 BacktestConfig 批次執行 SignalPipeline（便捷函數）

    此函數適用於批次模式（一次性對整段歷史資料產生訊號）。
    逐日回測主流程請改用 SignalPipeline.from_proposals()，
    搭配 strategy.generate_proposals() 使用。

    Args:
        config:    BacktestConfig（需已設定 market_data）
        portfolio: 現有持倉
    Returns:
        pd.DataFrame: combined_signal，index=(date, company_code)
    """
    pipeline = SignalPipeline(config.strategies, portfolio)
    return pipeline.run(config.market_data)