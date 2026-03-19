"""
Portfolio Manager - 持倉管理器
=============================

職責:
- 管理現金與持倉
- 記錄交易歷史
- 計算權益曲線
- 提供持倉查詢
"""

from typing import Dict, List, Optional
from datetime import datetime, date
from dataclasses import dataclass, field
import pandas as pd

from quant.backtest_layer.orders import Fill, OrderSide


@dataclass
class Position:
    """
    持倉物件
    
    Attributes:
        symbol: 股票代碼
        qty: 持倉股數
        avg_cost: 平均成本
        last_price: 最新價格
        unrealized_pnl: 未實現損益
    """
    symbol: str
    qty: int = 0
    avg_cost: float = 0.0
    last_price: float = 0.0
    
    def market_value(self) -> float:
        """市值"""
        return self.qty * self.last_price
    
    def cost_basis(self) -> float:
        """成本基礎"""
        return self.qty * self.avg_cost
    
    def unrealized_pnl(self) -> float:
        """未實現損益"""
        return self.market_value() - self.cost_basis()
    
    def pnl_percent(self) -> float:
        """損益百分比"""
        if self.cost_basis() == 0:
            return 0.0
        return self.unrealized_pnl() / self.cost_basis()
    
    def __repr__(self) -> str:
        return (
            f"Position({self.symbol}: {self.qty} @ {self.avg_cost:.2f}, "
            f"PnL={self.unrealized_pnl():.2f})"
        )


class Portfolio:
    """
    投資組合管理器
    
    職責:
    - 追蹤現金餘額
    - 管理持倉
    - 記錄交易
    - 計算權益
    """
    
    def __init__(self, initial_capital: float):
        """
        Args:
            initial_capital: 初始資金
        """
        self.initial_capital = initial_capital
        self.cash = initial_capital
        
        # 持倉字典: symbol -> Position
        self.positions: Dict[str, Position] = {}
        
        # 交易歷史
        self.fills: List[Fill] = []
        
        # 權益曲線記錄
        self.equity_history: List[Dict] = []
    
    def get_position(self, symbol: str) -> Position:
        """
        取得持倉 (若無則回傳空持倉)
        
        Args:
            symbol: 股票代碼
            
        Returns:
            Position: 持倉物件
        """
        if symbol not in self.positions:
            self.positions[symbol] = Position(symbol=symbol)
        return self.positions[symbol]
    
    def has_position(self, symbol: str) -> bool:
        """是否持有該股票"""
        return symbol in self.positions and self.positions[symbol].qty > 0
    
    def process_fill(self, fill: Fill):
        """
        處理成交 (更新持倉與現金)
        
        Args:
            fill: 成交紀錄
        """
        position = self.get_position(fill.symbol)
        
        if fill.side == OrderSide.BUY:
            # 買入: 增加持倉, 減少現金
            total_cost = fill.gross_value() + fill.total_cost()
            
            if total_cost > self.cash:
                raise ValueError(f"Insufficient cash: need {total_cost}, have {self.cash}")
            
            # 更新平均成本
            total_qty = position.qty + fill.qty
            total_value = position.cost_basis() + fill.gross_value()
            position.avg_cost = total_value / total_qty if total_qty > 0 else 0.0
            position.qty = total_qty
            
            self.cash -= total_cost
            
        else:  # SELL
            # 賣出: 減少持倉, 增加現金
            if fill.qty > position.qty:
                raise ValueError(
                    f"Insufficient position: trying to sell {fill.qty}, "
                    f"only have {position.qty}"
                )
            
            position.qty -= fill.qty
            
            net_proceeds = fill.gross_value() - fill.total_cost()
            self.cash += net_proceeds
            
            # 若已清倉, 移除持倉
            if position.qty == 0:
                del self.positions[fill.symbol]
        
        # 記錄成交
        self.fills.append(fill)
    
    def update_prices(self, prices: Dict[str, float], timestamp: datetime):
        """
        更新持倉價格 (計算未實現損益)
        
        Args:
            prices: {symbol: price} 字典
            timestamp: 更新時間
        """
        for symbol, position in self.positions.items():
            if symbol in prices:
                position.last_price = prices[symbol]
        
        # 記錄權益曲線
        self._record_equity(timestamp)
    
    def get_total_value(self) -> float:
        """總權益 = 現金 + 持倉市值"""
        positions_value = sum(p.market_value() for p in self.positions.values())
        return self.cash + positions_value
    
    def get_positions_value(self) -> float:
        """持倉總市值"""
        return sum(p.market_value() for p in self.positions.values())
    
    def get_unrealized_pnl(self) -> float:
        """總未實現損益"""
        return sum(p.unrealized_pnl() for p in self.positions.values())
    
    def get_realized_pnl(self) -> float:
        """
        總已實現損益（從成交記錄加總）。

        以所有成交的 net_value 加總：買入為負值、賣出為正值。
        
        Returns:
            float: 已實現損益
        """
        realized = 0.0
        
        for fill in self.fills:
            if fill.side == OrderSide.SELL:
                realized += fill.net_value()
            elif fill.side == OrderSide.BUY:
                realized += fill.net_value()  # 買入為負值
        
        return realized
    
    def get_return(self) -> float:
        """總報酬率"""
        if self.initial_capital == 0:
            return 0.0
        return (self.get_total_value() - self.initial_capital) / self.initial_capital
    
    def _record_equity(self, timestamp: datetime):
        """記錄權益曲線"""
        self.equity_history.append({
            'timestamp': timestamp,
            'cash': self.cash,
            'positions_value': self.get_positions_value(),
            'total_value': self.get_total_value(),
            'unrealized_pnl': self.get_unrealized_pnl(),
            'realized_pnl': self.get_realized_pnl()
        })
    
    def get_equity_curve(self) -> pd.DataFrame:
        """取得權益曲線 DataFrame"""
        if not self.equity_history:
            return pd.DataFrame()
        
        df = pd.DataFrame(self.equity_history)
        df.set_index('timestamp', inplace=True)
        return df
    
    def get_fills_dataframe(self) -> pd.DataFrame:
        """取得成交紀錄 DataFrame"""
        if not self.fills:
            return pd.DataFrame()
        
        records = []
        for fill in self.fills:
            records.append({
                'fill_id': fill.fill_id,
                'order_id': fill.order_id,
                'timestamp': fill.timestamp,
                'symbol': fill.symbol,
                'side': fill.side.value,
                'qty': fill.qty,
                'price': fill.price,
                'commission': fill.commission,
                'tax': fill.tax,
                'net_value': fill.net_value()
            })
        
        return pd.DataFrame(records)
    
    def get_summary(self) -> Dict:
        """取得投資組合摘要"""
        return {
            'initial_capital': self.initial_capital,
            'cash': self.cash,
            'positions_value': self.get_positions_value(),
            'total_value': self.get_total_value(),
            'unrealized_pnl': self.get_unrealized_pnl(),
            'realized_pnl': self.get_realized_pnl(),
            'total_return': self.get_return(),
            'num_positions': len(self.positions),
            'num_fills': len(self.fills)
        }
    
    def __repr__(self) -> str:
        return (
            f"Portfolio(value={self.get_total_value():.2f}, "
            f"cash={self.cash:.2f}, positions={len(self.positions)})"
        )