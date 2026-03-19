"""
Order Layer - 市場訂單
====================

定義真正的訂單物件
TradeProposal → Order → Fill
"""

from dataclasses import dataclass, field
from typing import Optional
from datetime import datetime
from enum import Enum
import uuid


class OrderType(str, Enum):
    """訂單類型"""
    MARKET = "MARKET"  # 市價單
    LIMIT = "LIMIT"    # 限價單


class OrderStatus(str, Enum):
    """訂單狀態"""
    PENDING = "PENDING"      # 待處理
    SUBMITTED = "SUBMITTED"  # 已提交
    FILLED = "FILLED"        # 已成交
    PARTIAL = "PARTIAL"      # 部分成交
    CANCELLED = "CANCELLED"  # 已取消
    REJECTED = "REJECTED"    # 被拒絕


class OrderSide(str, Enum):
    """訂單方向"""
    BUY = "BUY"
    SELL = "SELL"


@dataclass
class Order:
    """
    訂單物件 (準備送進市場)
    
    Attributes:
        order_id: 訂單 ID
        symbol: 股票代碼
        side: 買/賣
        qty: 股數 (已由 Sizer 計算完成)
        order_type: 訂單類型
        limit_price: 限價 (LIMIT 單必填)
        status: 訂單狀態
        created_at: 建立時間
        submitted_at: 提交時間
        filled_at: 成交時間
        filled_qty: 已成交股數
        filled_price: 平均成交價
    """
    order_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    symbol: str = ""
    side: OrderSide = OrderSide.BUY
    qty: int = 0
    order_type: OrderType = OrderType.MARKET
    
    # 限價單參數
    limit_price: Optional[float] = None
    
    # 狀態追蹤
    status: OrderStatus = OrderStatus.PENDING
    created_at: datetime = field(default_factory=datetime.now)
    submitted_at: Optional[datetime] = None
    filled_at: Optional[datetime] = None
    
    # 成交資訊
    filled_qty: int = 0
    filled_price: Optional[float] = None
    
    # 風控參數
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None
    
    strategy_name: str = ""
    notes: str = ""
    
    def __post_init__(self):
        """驗證訂單合法性"""
        if self.qty <= 0:
            raise ValueError(f"Order quantity must be > 0, got {self.qty}")
        
        if self.order_type == OrderType.LIMIT and self.limit_price is None:
            raise ValueError("LIMIT order requires limit_price")
    
    def is_buy(self) -> bool:
        """是否為買單"""
        return self.side == OrderSide.BUY
    
    def is_filled(self) -> bool:
        """是否已完全成交"""
        return self.status == OrderStatus.FILLED
    
    def is_active(self) -> bool:
        """是否為活躍訂單"""
        return self.status in [OrderStatus.PENDING, OrderStatus.SUBMITTED, OrderStatus.PARTIAL]
    
    def mark_submitted(self, timestamp: datetime):
        """標記為已提交"""
        self.status = OrderStatus.SUBMITTED
        self.submitted_at = timestamp
    
    def mark_filled(self, qty: int, price: float, timestamp: datetime):
        """標記為已成交"""
        self.filled_qty += qty
        self.filled_price = price
        self.filled_at = timestamp
        
        if self.filled_qty >= self.qty:
            self.status = OrderStatus.FILLED
        else:
            self.status = OrderStatus.PARTIAL
    
    def mark_cancelled(self):
        """標記為已取消"""
        self.status = OrderStatus.CANCELLED
    
    def mark_rejected(self, reason: str = ""):
        """標記為被拒絕"""
        self.status = OrderStatus.REJECTED
        self.notes = f"Rejected: {reason}"
    
    def __repr__(self) -> str:
        return (
            f"Order({self.side.value} {self.qty} {self.symbol} @ "
            f"{self.limit_price if self.order_type == OrderType.LIMIT else 'MKT'}, "
            f"status={self.status.value})"
        )


@dataclass
class Fill:
    """
    成交紀錄
    
    Attributes:
        fill_id: 成交 ID
        order_id: 對應訂單 ID
        symbol: 股票代碼
        side: 買/賣
        qty: 成交股數
        price: 成交價格
        timestamp: 成交時間
        commission: 手續費
        tax: 交易稅
        slippage: 滑價
    """
    fill_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    order_id: str = ""
    symbol: str = ""
    side: OrderSide = OrderSide.BUY
    qty: int = 0
    price: float = 0.0
    timestamp: datetime = field(default_factory=datetime.now)
    
    # 交易成本
    commission: float = 0.0
    tax: float = 0.0
    slippage: float = 0.0
    
    def total_cost(self) -> float:
        """計算總成本"""
        return self.commission + self.tax + abs(self.slippage)
    
    def gross_value(self) -> float:
        """成交總金額 (未扣成本)"""
        return self.qty * self.price
    
    def net_value(self) -> float:
        """淨金額 (扣除成本)"""
        if self.side == OrderSide.BUY:
            return -(self.gross_value() + self.total_cost())
        else:  # SELL
            return self.gross_value() - self.total_cost()
    
    def __repr__(self) -> str:
        return (
            f"Fill({self.side.value} {self.qty} {self.symbol} @ {self.price:.2f}, "
            f"cost={self.total_cost():.2f})"
        )


def create_market_order(
    symbol: str,
    side: OrderSide,
    qty: int,
    strategy_name: str = ""
) -> Order:
    """
    建立市價單
    
    Args:
        symbol: 股票代碼
        side: 買/賣
        qty: 股數
        strategy_name: 策略名稱
        
    Returns:
        Order: 市價單物件
    """
    return Order(
        symbol=symbol,
        side=side,
        qty=qty,
        order_type=OrderType.MARKET,
        strategy_name=strategy_name
    )


def create_limit_order(
    symbol: str,
    side: OrderSide,
    qty: int,
    limit_price: float,
    strategy_name: str = ""
) -> Order:
    """
    建立限價單
    
    Args:
        symbol: 股票代碼
        side: 買/賣
        qty: 股數
        limit_price: 限價
        strategy_name: 策略名稱
        
    Returns:
        Order: 限價單物件
    """
    return Order(
        symbol=symbol,
        side=side,
        qty=qty,
        order_type=OrderType.LIMIT,
        limit_price=limit_price,
        strategy_name=strategy_name
    )