"""
Portfolio Construction - 投資組合建構器
========================================

【核心職責】將訊號轉為可投資組合 (Investable Portfolio Construction)

職責分工：
- Signal Pipeline  → 輸出訊號 (symbol | signal | score)
- Risk Pipeline    → 過濾訊號 (adjusted_signal)
- Portfolio Construction → 決定權重與部位大小
- Execution Engine → 實際下單撮合

支援的 Position Sizing 方法：
1. EqualWeight         - 等權重配置
2. RiskParity          - 風險平價 (每個持倉貢獻等量風險)
3. KellyCriterion      - Kelly 準則 (最大化長期幾何成長)
4. InverseVolatility   - 反波動率 (低波動率給高權重)
5. SignalWeighted       - 依訊號強度加權

約束條件：
- Max Positions        - 最大持倉數量
- Max Single Name      - 單一持倉上限
- Sector Cap           - 產業集中度上限
- Min Position Size    - 最小部位門檻 (避免碎股)
- Cash Buffer          - 保留現金比例

設計原則：
- Portfolio Construction ≠ Strategy（不計算 Alpha）
- Portfolio Construction ≠ RiskManager（不做停損）
- Portfolio Construction ≠ Execution（不撮合訂單）
"""

import logging
import numpy as np
import pandas as pd
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Any, Tuple
from enum import Enum

from quant.domain_layer.trading.trade_proposal import TradeProposal, ProposalAction

logger = logging.getLogger(__name__)


# ============================================================
# Enums
# ============================================================

class SizingMethod(str, Enum):
    """部位配置方法"""
    EQUAL_WEIGHT       = "equal_weight"       # 等權重
    RISK_PARITY        = "risk_parity"        # 風險平價
    KELLY_CRITERION    = "kelly_criterion"    # Kelly 準則
    INVERSE_VOLATILITY = "inverse_volatility" # 反波動率
    SIGNAL_WEIGHTED    = "signal_weighted"    # 訊號加權


# ============================================================
# Configuration
# ============================================================

@dataclass
class PortfolioConstraints:
    """
    投資組合約束條件
    
    Attributes:
        max_positions:      最大持倉股票數（預設 20）
        max_position_size:  單一持倉最大佔比（預設 20%）
        min_position_size:  最小部位佔比門檻（預設 1%，低於此值不建倉）
        cash_buffer:        保留現金比例（預設 5%）
        max_sector_weight:  單一產業最大佔比（預設 None = 不限制）
        allow_short:        是否允許放空（預設 False）
    """
    max_positions:     int   = 20
    max_position_size: float = 0.20
    min_position_size: float = 0.01
    cash_buffer:       float = 0.05
    max_sector_weight: Optional[float] = None
    allow_short:       bool  = False


@dataclass
class PortfolioConstructionConfig:
    """
    投資組合建構配置
    
    Attributes:
        sizing_method:   部位配置方法
        constraints:     約束條件
        vol_window:      波動率計算視窗（用於 RiskParity / InverseVol）
        kelly_fraction:  Kelly 分數（full kelly = 1.0，half kelly = 0.5）
        rebalance_threshold: 再平衡觸發門檻（偏離目標權重多少才再平衡）
    """
    sizing_method:       SizingMethod        = SizingMethod.EQUAL_WEIGHT
    constraints:         PortfolioConstraints = field(default_factory=PortfolioConstraints)
    vol_window:          int                 = 20
    kelly_fraction:      float               = 0.5
    rebalance_threshold: float               = 0.05


# ============================================================
# Result Dataclass
# ============================================================

@dataclass
class PortfolioTarget:
    """
    投資組合目標配置結果
    
    Attributes:
        targets:         {symbol: target_weight}  目標權重
        proposals:       TradeProposal 列表（供 Engine 執行）
        metadata:        建構過程的統計與中間資訊
    """
    targets:   Dict[str, float]
    proposals: List[TradeProposal]
    metadata:  Dict[str, Any]


# ============================================================
# Abstract Base
# ============================================================

class BasePortfolioConstructor(ABC):
    """
    投資組合建構器抽象基類
    
    所有建構器必須實作：
    - compute_weights(): 計算目標權重
    """

    def __init__(
        self,
        config: Optional[PortfolioConstructionConfig] = None
    ):
        self.config = config or PortfolioConstructionConfig()
        self.constraints = self.config.constraints

    @abstractmethod
    def compute_weights(
        self,
        signals:     pd.DataFrame,
        market_data: pd.DataFrame,
        current_positions: Dict[str, Any]
    ) -> Dict[str, float]:
        """
        計算目標權重

        Args:
            signals:           風控後訊號 DataFrame
                               index=(date, company_code)
                               columns=['adjusted_signal', 'risk_reason']
            market_data:       當日市場數據
                               index=company_code
                               columns=[close_price, volatility, ...]
            current_positions: 當前持倉 {symbol: Position}

        Returns:
            Dict[str, float]: {symbol: target_weight}  (所有權重之和 <= 1.0)
        """
        pass

    def build(
        self,
        signals:           pd.DataFrame,
        market_data:       pd.DataFrame,
        current_positions: Dict[str, Any],
        total_equity:      float
    ) -> PortfolioTarget:
        """
        建構投資組合

        流程：
        1. 篩選買入訊號
        2. 計算目標權重
        3. 套用約束條件
        4. 生成 TradeProposal 列表

        Args:
            signals:           風控後訊號
            market_data:       市場數據
            current_positions: 當前持倉
            total_equity:      總權益

        Returns:
            PortfolioTarget
        """
        logger.info(f"Portfolio Construction: {self.__class__.__name__}")

        # Step 1: 計算原始目標權重
        raw_weights = self.compute_weights(signals, market_data, current_positions)

        # Step 2: 套用約束
        constrained_weights = self._apply_constraints(
            raw_weights, market_data, current_positions
        )

        # Step 3: 生成 TradeProposal
        proposals = self._generate_proposals(
            constrained_weights, current_positions
        )

        # Step 4: 整理 metadata
        metadata = {
            'sizing_method':      self.config.sizing_method.value,
            'raw_weight_count':   len(raw_weights),
            'final_weight_count': len(constrained_weights),
            'total_weight':       sum(constrained_weights.values()),
            'buy_proposals':      sum(1 for p in proposals if p.action == ProposalAction.BUY),
            'sell_proposals':     sum(1 for p in proposals if p.action == ProposalAction.SELL),
            'cash_buffer':        self.constraints.cash_buffer,
        }

        logger.info(
            f"Portfolio built: {metadata['buy_proposals']} buys, "
            f"{metadata['sell_proposals']} sells, "
            f"total_weight={metadata['total_weight']:.2%}"
        )

        return PortfolioTarget(
            targets=constrained_weights,
            proposals=proposals,
            metadata=metadata
        )

    # ----------------------------------------------------------
    # 共用工具
    # ----------------------------------------------------------

    def _extract_buy_signals(self, signals: pd.DataFrame) -> List[str]:
        """
        從訊號 DataFrame 中提取買入訊號的 symbol 列表

        Args:
            signals: index=(date,company_code) 或只有 company_code

        Returns:
            List[str]: 有買入訊號的 symbol
        """
        if isinstance(signals.index, pd.MultiIndex):
            latest_date = signals.index.get_level_values(0).max()
            latest = signals.loc[latest_date]
        else:
            latest = signals

        signal_col = 'adjusted_signal' if 'adjusted_signal' in latest.columns else 'combined_signal'
        buy_mask = latest[signal_col] > 0
        return list(latest[buy_mask].index)

    def _extract_sell_signals(self, signals: pd.DataFrame) -> List[str]:
        """提取賣出訊號的 symbol 列表"""
        if isinstance(signals.index, pd.MultiIndex):
            latest_date = signals.index.get_level_values(0).max()
            latest = signals.loc[latest_date]
        else:
            latest = signals

        signal_col = 'adjusted_signal' if 'adjusted_signal' in latest.columns else 'combined_signal'
        sell_mask = latest[signal_col] < 0
        return list(latest[sell_mask].index)

    def _get_volatility(self, symbol: str, market_data: pd.DataFrame) -> Optional[float]:
        """
        從市場數據中取得波動率

        優先使用 HV_20 欄位，若無則使用 volatility 欄位
        """
        for col in ['HV_20', f'HV_{self.config.vol_window}', 'volatility']:
            if col in market_data.columns and symbol in market_data.index:
                val = market_data.loc[symbol, col]
                if pd.notna(val) and val > 0:
                    return float(val)
        return None

    def _apply_constraints(
        self,
        weights:           Dict[str, float],
        market_data:       pd.DataFrame,
        current_positions: Dict[str, Any]
    ) -> Dict[str, float]:
        """
        套用投資組合約束條件
        """
        if not weights:
            return {}

        result = dict(weights)
        investable = 1.0 - self.constraints.cash_buffer

        # 1. 限制最大持倉數量（保留原始評分/權重最高的前 N 檔）
        max_pos = self.constraints.max_positions
        if len(result) > max_pos:
            sorted_items = sorted(result.items(), key=lambda x: x[1], reverse=True)
            result = dict(sorted_items[:max_pos])

        # 2. 重新正規化放大權重 (將被捨棄的股票資金，重新分配給留下的前 N 檔)
        total = sum(result.values())
        if total > 0:
            scale = investable / total
            result = {s: w * scale for s, w in result.items()}

        # 3. 移除低於最小部位門檻
        min_size = self.constraints.min_position_size
        result = {s: w for s, w in result.items() if w >= min_size}

        # 4. 限制單一持倉上限
        max_single = self.constraints.max_position_size
        result = {s: min(w, max_single) for s, w in result.items()}

        return result


    def _generate_proposals(
        self,
        target_weights:    Dict[str, float],
        current_positions: Dict[str, Any]
    ) -> List[TradeProposal]:
        """
        比較目標權重與當前持倉，生成 TradeProposal 列表

        規則：
        - 目標權重 > 0 且未持有 → BUY
        - 目標權重 = 0 且持有中 → SELL
        - 持有中但不在目標列表 → SELL（訊號消失）
        """
        proposals = []
        target_symbols = set(target_weights.keys())
        current_symbols = set(
            s for s, p in current_positions.items()
            if hasattr(p, 'qty') and p.qty > 0
        )

        # 買入：有目標但未持有
        for symbol, weight in target_weights.items():
            if weight > 0:
                proposals.append(TradeProposal(
                    symbol=symbol,
                    action=ProposalAction.BUY,
                    target_weight=weight,
                    reason="Portfolio Construction: Target Weight",
                    strategy_name=self.__class__.__name__
                ))

        # 賣出：持有中但不在目標列表
        for symbol in current_symbols:
            if symbol not in target_symbols:
                proposals.append(TradeProposal(
                    symbol=symbol,
                    action=ProposalAction.SELL,
                    target_weight=0.0,
                    reason="Portfolio Construction: Exit Signal",
                    strategy_name=self.__class__.__name__
                ))

        return proposals


# ============================================================
# Concrete Implementations
# ============================================================

class EqualWeightConstructor(BasePortfolioConstructor):
    """
    等權重投資組合建構器

    所有有效訊號均分可投資資金。
    最簡單、最穩健的配置方式，適合訊號強度不明確的場景。

    Example:
        10 檔買入訊號，可投資 95%（cash_buffer=5%）
        → 每檔 9.5%，且不超過 max_position_size
    """

    def compute_weights(
        self,
        signals:           pd.DataFrame,
        market_data:       pd.DataFrame,
        current_positions: Dict[str, Any]
    ) -> Dict[str, float]:
        buy_symbols = self._extract_buy_signals(signals)

        if not buy_symbols:
            return {}

        # 均分可投資資金
        n = len(buy_symbols)
        equal_weight = (1.0 - self.constraints.cash_buffer) / n

        weights = {symbol: equal_weight for symbol in buy_symbols}

        logger.debug(f"EqualWeight: {n} symbols, weight per symbol = {equal_weight:.2%}")

        return weights


class InverseVolatilityConstructor(BasePortfolioConstructor):
    """
    反波動率投資組合建構器

    波動率越低的標的，分配越高的權重。
    適合追求穩定性的策略，可有效降低組合整體波動。

    公式：
        weight_i = (1 / vol_i) / sum(1 / vol_j for all j)
    """

    def compute_weights(
        self,
        signals:           pd.DataFrame,
        market_data:       pd.DataFrame,
        current_positions: Dict[str, Any]
    ) -> Dict[str, float]:
        buy_symbols = self._extract_buy_signals(signals)

        if not buy_symbols:
            return {}

        # 取得波動率
        inv_vol_map: Dict[str, float] = {}

        for symbol in buy_symbols:
            vol = self._get_volatility(symbol, market_data)
            if vol and vol > 0:
                inv_vol_map[symbol] = 1.0 / vol
            else:
                # 無波動率資料 → 給予中等權重（用等權重填補）
                inv_vol_map[symbol] = 1.0
                logger.warning(f"No volatility for {symbol}, using equal weight fallback")

        total_inv_vol = sum(inv_vol_map.values())

        if total_inv_vol == 0:
            return {}

        # 正規化為目標權重（乘以可投資比例）
        investable = 1.0 - self.constraints.cash_buffer
        weights = {
            symbol: (inv_vol / total_inv_vol) * investable
            for symbol, inv_vol in inv_vol_map.items()
        }

        return weights


class RiskParityConstructor(BasePortfolioConstructor):
    """
    風險平價投資組合建構器

    每個持倉對組合整體風險的貢獻相等。
    適合多資產或多策略組合，可有效分散風險集中度。

    公式：
        weight_i ∝ 1 / vol_i
    """

    def compute_weights(
        self,
        signals:           pd.DataFrame,
        market_data:       pd.DataFrame,
        current_positions: Dict[str, Any]
    ) -> Dict[str, float]:
        buy_symbols = self._extract_buy_signals(signals)

        if not buy_symbols:
            return {}

        vols: Dict[str, float] = {}

        for symbol in buy_symbols:
            vol = self._get_volatility(symbol, market_data)
            vols[symbol] = vol if (vol and vol > 0) else 0.15  # 預設 15% 年化波動率

        # 風險貢獻 ∝ weight * vol → 等風險貢獻: weight_i = k / vol_i
        inv_vols = {s: 1.0 / v for s, v in vols.items()}
        total = sum(inv_vols.values())

        if total == 0:
            return {}

        investable = 1.0 - self.constraints.cash_buffer
        weights = {s: (iv / total) * investable for s, iv in inv_vols.items()}

        return weights


class KellyConstructor(BasePortfolioConstructor):
    """
    Kelly Criterion 投資組合建構器

    基於訊號強度（score）估算期望報酬與勝率，用 Kelly 公式決定部位大小。
    適合有明確信心分數的策略，可最大化長期幾何成長率。

    Full Kelly 會帶來極大波動，建議使用 Fractional Kelly（預設 half kelly = 0.5）

    公式：
        f* = (p * b - q) / b
        where p = win_rate, q = 1 - p, b = profit/loss ratio
    
    由於回測中難以精確估計 p 和 b，本實作使用訊號強度作為代理變數。
    """

    def compute_weights(
        self,
        signals:           pd.DataFrame,
        market_data:       pd.DataFrame,
        current_positions: Dict[str, Any]
    ) -> Dict[str, float]:
        buy_symbols = self._extract_buy_signals(signals)

        if not buy_symbols:
            return {}

        # 取得最新訊號數據
        if isinstance(signals.index, pd.MultiIndex):
            latest_date = signals.index.get_level_values(0).max()
            latest_signals = signals.loc[latest_date]
        else:
            latest_signals = signals

        signal_col = 'adjusted_signal' if 'adjusted_signal' in latest_signals.columns else 'combined_signal'

        kelly_weights: Dict[str, float] = {}

        for symbol in buy_symbols:
            # 使用訊號強度作為 Kelly 輸入代理
            if symbol in latest_signals.index:
                signal_strength = float(latest_signals.loc[symbol, signal_col])
            else:
                signal_strength = 1.0

            vol = self._get_volatility(symbol, market_data) or 0.20

            # Kelly 公式：
            # 假設 E[r] = signal_strength * 某比例，風險 = vol
            # Kelly = E[r] / vol^2 (Merton's formula for continuous time)
            # 這裡 signal_strength 視為預期超額報酬的代理（例如 0~2 對應 0%~20%）
            expected_return = min(signal_strength * 0.05, 0.30)  # 上限 30%
            kelly_f = expected_return / (vol ** 2)

            # 套用 Fractional Kelly
            fractional_kelly = kelly_f * self.config.kelly_fraction

            # 避免過大（上限為 max_position_size）
            fractional_kelly = min(fractional_kelly, self.constraints.max_position_size)
            fractional_kelly = max(fractional_kelly, 0.0)

            if fractional_kelly > 0:
                kelly_weights[symbol] = fractional_kelly

        # 正規化（確保總和不超過可投資比例）
        total = sum(kelly_weights.values())
        investable = 1.0 - self.constraints.cash_buffer

        if total > investable:
            scale = investable / total
            kelly_weights = {s: w * scale for s, w in kelly_weights.items()}

        return kelly_weights


class SignalWeightedConstructor(BasePortfolioConstructor):
    """
    訊號加權投資組合建構器

    依訊號強度（combined_signal 的絕對值）分配資金。
    適合訊號強度有意義的多策略組合，強訊號獲得更多資金。

    公式：
        weight_i = |signal_i| / sum(|signal_j|) * investable
    """

    def compute_weights(
        self,
        signals:           pd.DataFrame,
        market_data:       pd.DataFrame,
        current_positions: Dict[str, Any]
    ) -> Dict[str, float]:
        buy_symbols = self._extract_buy_signals(signals)

        if not buy_symbols:
            return {}

        if isinstance(signals.index, pd.MultiIndex):
            latest_date = signals.index.get_level_values(0).max()
            latest_signals = signals.loc[latest_date]
        else:
            latest_signals = signals

        signal_col = 'adjusted_signal' if 'adjusted_signal' in latest_signals.columns else 'combined_signal'

        signal_strengths: Dict[str, float] = {}

        for symbol in buy_symbols:
            if symbol in latest_signals.index:
                strength = abs(float(latest_signals.loc[symbol, signal_col]))
                if strength > 0:
                    signal_strengths[symbol] = strength

        if not signal_strengths:
            # fallback: 等權重
            n = len(buy_symbols)
            investable = 1.0 - self.constraints.cash_buffer
            return {s: investable / n for s in buy_symbols}

        total_strength = sum(signal_strengths.values())
        investable = 1.0 - self.constraints.cash_buffer

        weights = {
            s: (strength / total_strength) * investable
            for s, strength in signal_strengths.items()
        }

        return weights


# ============================================================
# Portfolio Construction Manager
# ============================================================

class PortfolioConstructionManager:
    """
    投資組合建構管理器

    統一入口，負責：
    1. 選擇合適的建構器
    2. 執行建構流程
    3. 輸出 TradeProposal 列表供 Engine 使用

    架構位置：
    Signal Pipeline → Risk Pipeline → [PortfolioConstructionManager] → Engine
    """

    def __init__(self, config: Optional[PortfolioConstructionConfig] = None):
        self.config = config or PortfolioConstructionConfig()
        self.constructor = self._create_constructor()

        # 歷史記錄
        self._construction_log: List[Dict[str, Any]] = []

    def _create_constructor(self) -> BasePortfolioConstructor:
        """根據配置選擇建構器"""
        method = self.config.sizing_method

        constructors = {
            SizingMethod.EQUAL_WEIGHT:       EqualWeightConstructor,
            SizingMethod.RISK_PARITY:        RiskParityConstructor,
            SizingMethod.KELLY_CRITERION:    KellyConstructor,
            SizingMethod.INVERSE_VOLATILITY: InverseVolatilityConstructor,
            SizingMethod.SIGNAL_WEIGHTED:    SignalWeightedConstructor,
        }

        cls = constructors.get(method)
        if cls is None:
            raise ValueError(f"Unknown sizing method: {method}")

        return cls(config=self.config)

    def run(
        self,
        signals:           pd.DataFrame,
        market_data:       pd.DataFrame,
        current_positions: Dict[str, Any],
        total_equity:      float,
        current_date:      Any = None
    ) -> PortfolioTarget:
        """
        執行投資組合建構

        Args:
            signals:           風控後訊號 (來自 RiskPipeline)
            market_data:       當日市場數據（MultiIndex 或單日 DataFrame）
            current_positions: 當前持倉字典
            total_equity:      總權益
            current_date:      當前日期（用於日誌）

        Returns:
            PortfolioTarget: 含目標權重與 TradeProposal 列表
        """
        logger.info(
            f"PortfolioConstructionManager.run() "
            f"| date={current_date} "
            f"| method={self.config.sizing_method.value} "
            f"| equity={total_equity:,.0f}"
        )

        md = self._extract_current_market_data(market_data, current_date)

        result = self.constructor.build(
            signals=signals,
            market_data=md,
            current_positions=current_positions,
            total_equity=total_equity
        )

        self._construction_log.append({
            'date':          current_date,
            'buy_count':     result.metadata.get('buy_proposals', 0),
            'sell_count':    result.metadata.get('sell_proposals', 0),
            'total_weight':  result.metadata.get('total_weight', 0),
            'method':        self.config.sizing_method.value,
        })

        return result

    def _extract_current_market_data(
        self,
        market_data: pd.DataFrame,
        current_date: Any
    ) -> pd.DataFrame:
        """
        從 MultiIndex 市場數據中取出當日資料

        若已是單層 index 則直接返回。
        """
        if not isinstance(market_data.index, pd.MultiIndex):
            return market_data

        if current_date is None:
            current_date = market_data.index.get_level_values(0).max()

        try:
            return market_data.loc[current_date]
        except KeyError:
            logger.warning(f"No market data for {current_date}, returning empty DataFrame")
            return pd.DataFrame()

    def get_log(self) -> pd.DataFrame:
        """取得建構歷史記錄"""
        if not self._construction_log:
            return pd.DataFrame()
        return pd.DataFrame(self._construction_log)

    def switch_method(self, method: SizingMethod):
        """動態切換配置方法"""
        self.config.sizing_method = method
        self.constructor = self._create_constructor()
        logger.info(f"PortfolioConstructionManager switched to {method.value}")


# ============================================================
# Factory Functions
# ============================================================

def create_portfolio_constructor(
    method:        str                          = "equal_weight",
    max_positions: int                          = 20,
    max_pos_size:  float                        = 0.20,
    cash_buffer:   float                        = 0.05,
    **kwargs
) -> PortfolioConstructionManager:
    """
    工廠函數：快速建立投資組合建構管理器

    Args:
        method:        配置方法 ('equal_weight', 'risk_parity',
                       'kelly_criterion', 'inverse_volatility', 'signal_weighted')
        max_positions: 最大持倉數量
        max_pos_size:  單一持倉上限
        cash_buffer:   保留現金比例
        **kwargs:      傳給 PortfolioConstructionConfig 的其他參數

    Returns:
        PortfolioConstructionManager

    Example:
        >>> pm = create_portfolio_constructor(method="risk_parity", max_positions=15)
        >>> result = pm.run(signals, market_data, positions, equity)
    """
    sizing_method = SizingMethod(method.lower())

    constraints = PortfolioConstraints(
        max_positions=max_positions,
        max_position_size=max_pos_size,
        cash_buffer=cash_buffer
    )

    config = PortfolioConstructionConfig(
        sizing_method=sizing_method,
        constraints=constraints,
        **kwargs
    )

    return PortfolioConstructionManager(config=config)