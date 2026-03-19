from dataclasses import dataclass
from typing import List, Optional, Any
from datetime import date

# ============================================
# Strategy Configuration
# ============================================

@dataclass
class StrategyConfig:
    """策略配置"""
    strategy_type: str
    strategy_instance: Any
    name: Optional[str] = None
    weight: float = 1.0

# ============================================
# Data Configuration
# ============================================

@dataclass
class DataConfig:
    """回測資料期間"""
    start_date: date
    end_date: date
    warmup_days: int = 60

# ============================================
# Main Backtest Configuration
# ============================================

@dataclass
class BacktestConfig:
    data: DataConfig
    strategies: List[StrategyConfig]
    initial_capital: float = 1_000_000.0
    market_data: Optional[Any] = None 
    trading_calendar: Optional[Any] = None

# ============================================
# Config Builder (Fluent API)
# ============================================

class BacktestConfigBuilder:
    def __init__(self):
        self._data: Optional[DataConfig] = None
        self._strategies: List[StrategyConfig] = []
        self._initial_capital: float = 1_000_000.0
        self._market_data: Optional[Any] = None
        self._trading_calendar: Optional[Any] = None

    def with_period(self, start_date: date, end_date: date, warmup_days: int = 60):
        self._data = DataConfig(start_date=start_date, end_date=end_date, warmup_days=warmup_days)
        return self

    def with_strategy(self, strategy_type: str, strategy_instance: Any, weight: float = 1.0):
        self._strategies.append(
            StrategyConfig(strategy_type=strategy_type, strategy_instance=strategy_instance, weight=weight)
        )
        return self

    def with_capital(self, capital: float):
        self._initial_capital = capital
        return self

    def with_market_data(self, df: Any):
        """傳入已整理好的 MultiIndex (date, company_code) DataFrame"""
        self._market_data = df
        return self

    def with_trading_calendar(self, df: Any):
        """傳入交易日曆 DataFrame（DatetimeIndex，含 is_trading_day 欄位）"""
        self._trading_calendar = df
        return self
    
    
    def build(self) -> BacktestConfig:
        if self._data is None:
            raise ValueError("Data period must be specified")
        return BacktestConfig(
            data=self._data,
            strategies=self._strategies,
            initial_capital=self._initial_capital,
            market_data=self._market_data,
            trading_calendar=self._trading_calendar,
        )

# ============================================
# 便捷函數
# ============================================

def create_simple_backtest_config(
    start_date: date,
    end_date: date,
    strategies: List[dict]
) -> BacktestConfig:
    builder = BacktestConfigBuilder().with_period(start_date, end_date)
    for strat in strategies:
        builder.with_strategy(
            strat['strategy_type'],
            strat['strategy_instance'],
            weight=strat.get('weight', 1.0)
        )
    return builder.build()
