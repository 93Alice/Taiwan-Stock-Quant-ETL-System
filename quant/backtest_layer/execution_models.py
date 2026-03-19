"""
Execution Models - 成交模型
======================================

【核心職責】市場交易模擬 (Market Simulation)
  → Execution 是市場裁判，不是決策者

職責範圍：
  ✔ 撮合邏輯：Order → Fill
  ✔ 滑價模擬 (Slippage)
  ✔ 手續費 / 交易稅計算
  ✔ 漲跌停板限制（台灣市場 ±10%）
  ✔ 部分成交 (Partial Fill)
  ✔ 市場衝擊成本（平方根模型）
  ✔ 成交統計追蹤 (ExecutionStats)

  ✘ 不修改訊號
  ✘ 不干預風控
  ✘ 不做投資決策

設計原則：
  - 嚴格防止 Look-Ahead Bias：永遠使用 next_bar 決定成交
  - 子類只覆寫 _get_fill_price()，共用邏輯全在基類
  - ExecutionStats 提供可審計的成交品質指標
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import datetime
from enum import Enum
from typing import Dict, Any, Optional, Tuple
import logging

import numpy as np
import pandas as pd

from core.domain_keys import StockField
from quant.backtest_layer.orders import Order, Fill, OrderType, OrderSide

logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════
# Enums
# ══════════════════════════════════════════════════════════════

class ExecutionTiming(str, Enum):
    """成交時機類型"""
    NEXT_OPEN  = "next_open"
    NEXT_CLOSE = "next_close"
    NEXT_VWAP  = "next_vwap"


# ══════════════════════════════════════════════════════════════
# ExecutionStats
# ══════════════════════════════════════════════════════════════

@dataclass
class ExecutionStats:
    """
    成交統計追蹤器

    記錄整個回測期間的成交品質指標，
    供事後分析執行摩擦力（Execution Friction）使用。
    """
    total_orders_attempted: int   = 0
    total_orders_filled:    int   = 0
    total_orders_partial:   int   = 0
    total_orders_rejected:  int   = 0
    total_orders_expired:   int   = 0

    total_buy_value:        float = 0.0
    total_sell_value:       float = 0.0
    total_commission:       float = 0.0
    total_tax:              float = 0.0
    total_slippage_cost:    float = 0.0
    total_impact_cost:      float = 0.0

    limit_up_rejections:    int   = 0
    limit_down_rejections:  int   = 0
    partial_fill_events:    int   = 0

    def fill_rate(self) -> float:
        if self.total_orders_attempted == 0:
            return 0.0
        return self.total_orders_filled / self.total_orders_attempted

    def rejection_rate(self) -> float:
        if self.total_orders_attempted == 0:
            return 0.0
        return self.total_orders_rejected / self.total_orders_attempted

    def total_friction_cost(self) -> float:
        return (
            self.total_commission
            + self.total_tax
            + self.total_slippage_cost
            + self.total_impact_cost
        )

    def friction_rate(self) -> float:
        vol = self.total_buy_value + self.total_sell_value
        return self.total_friction_cost() / vol if vol > 0 else 0.0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "total_orders_attempted": self.total_orders_attempted,
            "total_orders_filled":    self.total_orders_filled,
            "total_orders_partial":   self.total_orders_partial,
            "total_orders_rejected":  self.total_orders_rejected,
            "total_orders_expired":   self.total_orders_expired,
            "fill_rate":              round(self.fill_rate(), 4),
            "rejection_rate":         round(self.rejection_rate(), 4),
            "total_buy_value":        round(self.total_buy_value, 2),
            "total_sell_value":       round(self.total_sell_value, 2),
            "total_commission":       round(self.total_commission, 2),
            "total_tax":              round(self.total_tax, 2),
            "total_slippage_cost":    round(self.total_slippage_cost, 2),
            "total_impact_cost":      round(self.total_impact_cost, 2),
            "total_friction_cost":    round(self.total_friction_cost(), 2),
            "friction_rate":          round(self.friction_rate(), 6),
            "limit_up_rejections":    self.limit_up_rejections,
            "limit_down_rejections":  self.limit_down_rejections,
            "partial_fill_events":    self.partial_fill_events,
        }


# ══════════════════════════════════════════════════════════════
# MarketImpactModel — 平方根市場衝擊模型
# ══════════════════════════════════════════════════════════════

class MarketImpactModel:
    """
    市場衝擊成本估算器

    平方根模型（業界廣泛使用）：
        impact_pct = impact_coeff × √(order_qty / ADV)

    疊加在基礎滑價之上，適合大額資金的容量測試。
    """

    def __init__(
        self,
        impact_coefficient: float = 0.10,
        adv_col:            str   = StockField.TRADE_VOLUME.value,
        max_impact_pct:     float = 0.05,
    ):
        self.impact_coefficient = impact_coefficient
        self.adv_col            = adv_col
        self.max_impact_pct     = max_impact_pct

    def apply(
        self,
        base_price: float,
        order_qty:  int,
        bar_data:   pd.Series,
        side:       OrderSide,
    ) -> Tuple[float, float]:
        """
        套用市場衝擊

        Returns:
            (adjusted_price, total_impact_cost)
        """
        adv = _safe_get(bar_data, self.adv_col, None)
        if adv is None or adv <= 0:
            return base_price, 0.0

        participation = order_qty / float(adv)
        impact_pct    = min(
            self.impact_coefficient * np.sqrt(participation),
            self.max_impact_pct
        )

        impact_per_share = base_price * impact_pct
        total_cost       = impact_per_share * order_qty

        if side == OrderSide.BUY:
            return base_price + impact_per_share, total_cost
        else:
            return base_price - impact_per_share, total_cost


# ══════════════════════════════════════════════════════════════
# ExecutionModel — 抽象基類
# ══════════════════════════════════════════════════════════════

class ExecutionModel(ABC):
    """
    成交模型抽象基類

    子類只需實作 _get_fill_price() 返回原始撮合價格。
    所有共用邏輯（滑價、成本、市場衝擊、停板、部分成交、統計）
    由基類的 try_fill() 統一處理。
    """

    PRICE_LIMIT_PCT: float = 0.10  # 台灣市場漲跌停 ±10%

    def __init__(
        self,
        slippage_rate:        float                        = 0.0005,
        commission_rate:      float                        = 0.001425,
        tax_rate:             float                        = 0.003,
        enable_price_limit:   bool                         = True,
        enable_partial_fill:  bool                         = False,
        partial_fill_ratio:   float                        = 1.0,
        market_impact_model:  Optional[MarketImpactModel]  = None,
    ):
        self.slippage_rate       = slippage_rate
        self.commission_rate     = commission_rate
        self.tax_rate            = tax_rate
        self.enable_price_limit  = enable_price_limit
        self.enable_partial_fill = enable_partial_fill
        self.partial_fill_ratio  = partial_fill_ratio
        self.market_impact_model = market_impact_model
        self.stats               = ExecutionStats()

    # ── 子類必須實作 ──────────────────────────────────────────

    @abstractmethod
    def _get_fill_price(
        self,
        order:       Order,
        current_bar: pd.Series,
        next_bar:    pd.Series,
    ) -> Optional[float]:
        """
        決定成交價格（原始值，尚未套用滑價）

        - current_bar: 僅用於漲跌停基準（禁止用於撮合，防止 look-ahead）
        - next_bar:    實際撮合基準

        Returns:
            float: 原始成交價，若條件不符則 None（未成交）
        """
        pass

    # ── 主要公開介面 ─────────────────────────────────────────

    def try_fill(
        self,
        order:       Order,
        current_bar: pd.Series,
        next_bar:    Optional[pd.Series] = None,
        timestamp:   Optional[datetime]  = None,
    ) -> Optional[Fill]:
        """
        嘗試撮合訂單（統一入口）

        流程：
          1. 檢查 next_bar
          2. _get_fill_price() → 原始撮合價
          3. 套用滑價
          4. 套用市場衝擊（可選）
          5. 漲跌停保護（可選）
          6. 部分成交（可選）
          7. 建立 Fill，更新 ExecutionStats
        """
        self.stats.total_orders_attempted += 1

        if next_bar is None:
            self.stats.total_orders_expired += 1
            logger.debug(f"[{self.__class__.__name__}] {order.symbol}: no next_bar")
            return None

        raw_price = self._get_fill_price(order, current_bar, next_bar)
        if raw_price is None:
            return None

        # ── 套用滑價
        fill_price = self._apply_slippage(raw_price, order.side)

        # ── 套用市場衝擊
        impact_cost = 0.0
        if self.market_impact_model is not None:
            fill_price, impact_cost = self.market_impact_model.apply(
                base_price=fill_price,
                order_qty=order.qty,
                bar_data=next_bar,
                side=order.side,
            )
            self.stats.total_impact_cost += impact_cost

        # ── 漲跌停保護
        prev_close = _safe_get(current_bar, StockField.CLOSE_PRICE.value, 0.0)
        valid, reason = self._check_price_limit(fill_price, float(prev_close), order.side)
        if not valid:
            logger.info(f"[{self.__class__.__name__}] {order.symbol} rejected: {reason}")
            self.stats.total_orders_rejected += 1
            if order.side == OrderSide.BUY:
                self.stats.limit_up_rejections += 1
            else:
                self.stats.limit_down_rejections += 1
            return None

        # ── 部分成交
        filled_qty = self._apply_partial_fill(order.qty)

        # ── 建立 Fill
        ts   = _resolve_timestamp(timestamp, next_bar)
        fill = self._create_fill(order, fill_price, ts, filled_qty)

        if filled_qty < order.qty:
            self.stats.total_orders_partial += 1
            self.stats.partial_fill_events  += 1
        else:
            self.stats.total_orders_filled += 1

        logger.debug(
            f"[{self.__class__.__name__}] {order.symbol} "
            f"{order.side.value} {filled_qty}/{order.qty} @ {fill_price:.2f}"
        )
        return fill

    # ── 共用工具 ─────────────────────────────────────────────

    def _apply_slippage(self, base_price: float, side: OrderSide) -> float:
        if side == OrderSide.BUY:
            return base_price * (1 + self.slippage_rate)
        return base_price * (1 - self.slippage_rate)

    def _check_price_limit(
        self, fill_price: float, prev_close: float, side: OrderSide
    ) -> Tuple[bool, str]:
        if not self.enable_price_limit or prev_close <= 0:
            return True, ""
        limit_up   = round(prev_close * (1 + self.PRICE_LIMIT_PCT), 2)
        limit_down = round(prev_close * (1 - self.PRICE_LIMIT_PCT), 2)
        if fill_price > limit_up * 1.001:
            return False, f"{fill_price:.2f} > limit-up {limit_up:.2f}"
        if fill_price < limit_down * 0.999:
            return False, f"{fill_price:.2f} < limit-down {limit_down:.2f}"
        return True, ""

    def _apply_partial_fill(self, requested_qty: int) -> int:
        if not self.enable_partial_fill or self.partial_fill_ratio >= 1.0:
            return requested_qty
        ratio = np.random.uniform(self.partial_fill_ratio, 1.0)
        return max(1, int(requested_qty * ratio))

    def _calculate_costs(
        self, qty: int, price: float, side: OrderSide
    ) -> Dict[str, float]:
        gross = qty * price
        return {
            "commission": gross * self.commission_rate,
            "tax":        gross * self.tax_rate if side == OrderSide.SELL else 0.0,
            "slippage":   gross * self.slippage_rate,  # 記錄用
        }

    def _create_fill(
        self,
        order:      Order,
        fill_price: float,
        timestamp:  datetime,
        filled_qty: Optional[int] = None,
    ) -> Fill:
        qty   = filled_qty if filled_qty is not None else order.qty
        costs = self._calculate_costs(qty, fill_price, order.side)

        gross = qty * fill_price
        if order.side == OrderSide.BUY:
            self.stats.total_buy_value  += gross
        else:
            self.stats.total_sell_value += gross
        self.stats.total_commission    += costs["commission"]
        self.stats.total_tax           += costs["tax"]
        self.stats.total_slippage_cost += costs["slippage"]

        return Fill(
            order_id=order.order_id,
            symbol=order.symbol,
            side=order.side,
            qty=qty,
            price=fill_price,
            timestamp=timestamp,
            commission=costs["commission"],
            tax=costs["tax"],
            slippage=costs["slippage"],
        )

    def get_statistics(self) -> Dict[str, Any]:
        return self.stats.to_dict()

    def reset_statistics(self):
        self.stats = ExecutionStats()

    def __repr__(self) -> str:
        return (
            f"{self.__class__.__name__}("
            f"slip={self.slippage_rate:.4%}, "
            f"comm={self.commission_rate:.4%}, "
            f"tax={self.tax_rate:.3%})"
        )


# ══════════════════════════════════════════════════════════════
# 具體成交模型
# ══════════════════════════════════════════════════════════════

class NextOpenExecution(ExecutionModel):
    """
    次日開盤成交模型

    - 市價單：次日開盤價成交
    - 限價單：開盤價 ≤ limit（買）或 ≥ limit（賣）才成交
    """

    def _get_fill_price(
        self, order: Order, current_bar: pd.Series, next_bar: pd.Series
    ) -> Optional[float]:
        open_price = _safe_get(next_bar, StockField.OPEN_PRICE.value)
        if open_price is None or open_price <= 0:
            return None

        if order.order_type == OrderType.MARKET:
            return float(open_price)

        if order.order_type == OrderType.LIMIT:
            lp = order.limit_price
            if order.side == OrderSide.BUY and float(open_price) <= lp:
                return min(float(open_price), lp)
            if order.side == OrderSide.SELL and float(open_price) >= lp:
                return max(float(open_price), lp)

        return None


class NextCloseExecution(ExecutionModel):
    """
    次日收盤成交模型

    - 市價單：次日收盤價成交
    - 限價單：收盤價符合條件才成交
    """

    def _get_fill_price(
        self, order: Order, current_bar: pd.Series, next_bar: pd.Series
    ) -> Optional[float]:
        close_price = _safe_get(next_bar, StockField.CLOSE_PRICE.value)
        if close_price is None or close_price <= 0:
            return None

        if order.order_type == OrderType.MARKET:
            return float(close_price)

        if order.order_type == OrderType.LIMIT:
            lp = order.limit_price
            if order.side == OrderSide.BUY and float(close_price) <= lp:
                return min(float(close_price), lp)
            if order.side == OrderSide.SELL and float(close_price) >= lp:
                return max(float(close_price), lp)

        return None


class LimitOnlyExecution(ExecutionModel):
    """
    嚴格限價單模型

    - 拒絕市價單
    - 買單：次日 Low ≤ limit_price
    - 賣單：次日 High ≥ limit_price
    """

    def _get_fill_price(
        self, order: Order, current_bar: pd.Series, next_bar: pd.Series
    ) -> Optional[float]:
        if order.order_type == OrderType.MARKET:
            logger.debug(f"[LimitOnlyExecution] {order.symbol}: MARKET rejected")
            self.stats.total_orders_rejected += 1
            return None

        high = _safe_get(next_bar, StockField.HIGH_PRICE.value)
        low  = _safe_get(next_bar, StockField.LOW_PRICE.value)
        if high is None or low is None:
            return None

        lp = order.limit_price
        if order.side == OrderSide.BUY and float(low) <= lp:
            return lp
        if order.side == OrderSide.SELL and float(high) >= lp:
            return lp

        return None


class VWAPExecution(ExecutionModel):
    """
    VWAP 近似成交模型

    VWAP ≈ (Open + High + Low + Close) / 4
    代表一天內均勻分散執行的理想成本。

    適用場景：大額訂單估算、演算法交易基準、容量測試。
    """

    def _get_fill_price(
        self, order: Order, current_bar: pd.Series, next_bar: pd.Series
    ) -> Optional[float]:
        o = _safe_get(next_bar, StockField.OPEN_PRICE.value)
        h = _safe_get(next_bar, StockField.HIGH_PRICE.value)
        l = _safe_get(next_bar, StockField.LOW_PRICE.value)
        c = _safe_get(next_bar, StockField.CLOSE_PRICE.value)

        if any(v is None or v <= 0 for v in [o, h, l, c]):
            return None

        return (float(o) + float(h) + float(l) + float(c)) / 4.0


# ══════════════════════════════════════════════════════════════
# 私有輔助函數
# ══════════════════════════════════════════════════════════════

def _safe_get(bar: pd.Series, key: str, default=None):
    """從 Series 取值，NaN 回傳 default。"""
    val = bar.get(key, default)
    if val is None:
        return default
    try:
        fval = float(val)
        return default if pd.isna(fval) else fval
    except (TypeError, ValueError):
        return default


def _resolve_timestamp(timestamp: Optional[datetime], bar_data: pd.Series) -> datetime:
    """解析成交時間戳。"""
    if timestamp is not None:
        return timestamp
    date_val = bar_data.get(StockField.DATE.value)
    if date_val is not None:
        try:
            return pd.Timestamp(date_val).to_pydatetime()
        except Exception:
            pass
    return datetime.now()


# ══════════════════════════════════════════════════════════════
# Factory Functions
# ══════════════════════════════════════════════════════════════

def create_execution_model(
    timing:               ExecutionTiming           = ExecutionTiming.NEXT_OPEN,
    slippage_rate:        float                      = 0.0005,
    commission_rate:      float                      = 0.001425,
    tax_rate:             float                      = 0.003,
    enable_price_limit:   bool                       = True,
    enable_partial_fill:  bool                       = False,
    partial_fill_ratio:   float                      = 1.0,
    enable_market_impact: bool                       = False,
    impact_coefficient:   float                      = 0.10,
) -> ExecutionModel:
    """
    成交模型工廠函數（統一入口）

    Args:
        timing:               成交時機（NEXT_OPEN / NEXT_CLOSE / NEXT_VWAP）
        slippage_rate:        基礎滑價率（預設 0.05%）
        commission_rate:      手續費率（預設 0.1425%，台灣最低折扣）
        tax_rate:             交易稅率（預設 0.3%，台灣賣出）
        enable_price_limit:   是否啟用台灣漲跌停保護（±10%）
        enable_partial_fill:  是否模擬部分成交
        partial_fill_ratio:   部分成交下限（0.7 = 最少成交 70%）
        enable_market_impact: 是否啟用市場衝擊模型（容量測試用）
        impact_coefficient:   市場衝擊係數

    Returns:
        ExecutionModel 實例

    Examples:
        # 標準日線回測
        model = create_execution_model()

        # 含漲跌停 + 部分成交
        model = create_execution_model(
            enable_price_limit=True,
            enable_partial_fill=True,
            partial_fill_ratio=0.7
        )

        # 容量測試（VWAP + 市場衝擊）
        model = create_execution_model(
            timing=ExecutionTiming.NEXT_VWAP,
            enable_market_impact=True,
            impact_coefficient=0.10
        )
    """
    market_impact_model = (
        MarketImpactModel(impact_coefficient=impact_coefficient)
        if enable_market_impact else None
    )

    kwargs = dict(
        slippage_rate=slippage_rate,
        commission_rate=commission_rate,
        tax_rate=tax_rate,
        enable_price_limit=enable_price_limit,
        enable_partial_fill=enable_partial_fill,
        partial_fill_ratio=partial_fill_ratio,
        market_impact_model=market_impact_model,
    )

    model_map = {
        ExecutionTiming.NEXT_OPEN:  NextOpenExecution,
        ExecutionTiming.NEXT_CLOSE: NextCloseExecution,
        ExecutionTiming.NEXT_VWAP:  VWAPExecution,
    }

    cls = model_map.get(timing)
    if cls is None:
        raise ValueError(f"Unknown ExecutionTiming: {timing}")

    return cls(**kwargs)


def create_realistic_execution_model(
    capital_scale: float = 1_000_000.0
) -> ExecutionModel:
    """
    根據資金規模自動建立貼近真實的成交模型

    | 資金規模      | 滑價    | 市場衝擊     | 部分成交   |
    |--------------|---------|-------------|-----------|
    | < 10M        | 0.05%   | 無           | 否        |
    | 10M ~ 100M   | 0.10%   | 輕微 (5bps)  | 否        |
    | > 100M       | 0.20%   | 顯著 (10bps) | 是 (≥70%) |
    """
    if capital_scale < 10_000_000:
        return NextOpenExecution(
            slippage_rate=0.0005,
            enable_price_limit=True,
        )
    elif capital_scale < 100_000_000:
        return NextOpenExecution(
            slippage_rate=0.001,
            enable_price_limit=True,
            market_impact_model=MarketImpactModel(impact_coefficient=0.05),
        )
    else:
        return NextOpenExecution(
            slippage_rate=0.002,
            enable_price_limit=True,
            enable_partial_fill=True,
            partial_fill_ratio=0.7,
            market_impact_model=MarketImpactModel(impact_coefficient=0.10),
        )