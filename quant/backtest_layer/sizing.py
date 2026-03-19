from abc import ABC, abstractmethod
from typing import Dict, Any, Optional

class PositionSizer(ABC):
    """
    部位管理抽象基類 (Interface)
    負責計算在特定時間點應持有的「股數」。
    """
    
    @abstractmethod
    def calculate_shares(
        self, 
        capital: float, 
        price: float, 
        data_row: Dict[str, Any]
    ) -> int:
        """
        計算建議買入股數
        
        Args:
            capital: 目前可用總權益 (Total Equity)
            price:   目前的資產價格 (Entry Price)
            data_row: 當下的市場數據 (包含 volatility, atr 等欄位)
            
        Returns:
            int: 建議買入股數 (必須為整數)
        """
        pass


class FixedFractionalSizer(PositionSizer):
    """
    固定比例資金模型 (Fixed Fractional)
    每次交易投入帳戶總權益的固定百分比。
    """
    
    def __init__(self, fraction: float = 0.1):
        """
        Args:
            fraction: 資金比例 (0.0 ~ 1.0)。例如 0.1 代表投入 10% 資金。
        """
        if not (0 < fraction <= 1.0):
            raise ValueError("Fraction must be between 0 and 1.")
        self.fraction = fraction

    def calculate_shares(self, capital: float, price: float, data_row: Dict[str, Any]) -> int:
        if price <= 0:
            return 0
            
        target_capital = capital * self.fraction
        shares = int(target_capital // price)
        return shares


class VolatilityTargetSizer(PositionSizer):
    """
    波動率目標模型 (Volatility Targeting)
    根據目標年化波動率調整倉位大小。
    公式: Target Exposure = (Capital * Target Vol) / Asset Vol
    """
    
    def __init__(self, target_volatility: float = 0.15, vol_col: str = "volatility"):
        """
        Args:
            target_volatility: 目標年化波動率 (e.g., 0.15 代表 15%)
            vol_col: DataFrame 中代表波動率的欄位名稱
        """
        self.target_vol = target_volatility
        self.vol_col = vol_col

    def calculate_shares(self, capital: float, price: float, data_row: Dict[str, Any]) -> int:
        # 從數據中取得當下波動率
        asset_vol = data_row.get(self.vol_col)
        
        # 若無波動率數據(例如前幾筆資料尚未算出來)或數據無效，回傳 0
        if asset_vol is None or asset_vol <= 0 or price <= 0:
            return 0
        
        # 計算目標部位價值
        target_exposure = (capital * self.target_vol) / asset_vol
        
        # 限制部位不能超過 100% 資金 (避免過度槓桿，可視需求移除)
        target_exposure = min(target_exposure, capital)
        
        shares = int(target_exposure // price)
        return shares


class LiquidityConstrainedSizer(PositionSizer):
    """
    流動性約束部位管理器 (Liquidity-Constrained Sizer)
    
    整合流動性約束到部位計算中，確保部位不超過市場容量。
    可與其他 Sizer 組合使用（Decorator Pattern）。
    
    職責：
    1. 先用基礎 Sizer 計算目標部位
    2. 檢查流動性約束 (ADV limit, market impact)
    3. 必要時自動縮減部位
    """
    
    def __init__(
        self,
        base_sizer: PositionSizer,
        max_adv_participation: float = 0.03,  # 3% ADV limit
        adv_col: str = "adv",  # ADV 欄位名稱
        volume_col: str = "trade_volume"  # 若無 ADV 則用當日成交量
    ):
        """
        Args:
            base_sizer: 基礎部位管理器
            max_adv_participation: 最大 ADV 參與率 (預設 3%)
            adv_col: 數據中 ADV 欄位名稱
            volume_col: 數據中成交量欄位名稱
        """
        self.base_sizer = base_sizer
        self.max_adv_participation = max_adv_participation
        self.adv_col = adv_col
        self.volume_col = volume_col
        
        self.total_calculations = 0
        self.constrained_count = 0
    
    def calculate_shares(self, capital: float, price: float, data_row: Dict[str, Any]) -> int:
        """
        計算部位（含流動性約束）
        
        流程：
        1. 用基礎 Sizer 計算初始部位
        2. 獲取 ADV
        3. 檢查是否超過限制
        4. 必要時縮減部位
        """
        self.total_calculations += 1
        
        # Step 1: 基礎計算
        base_shares = self.base_sizer.calculate_shares(capital, price, data_row)
        
        if base_shares == 0:
            return 0
        
        # Step 2: 獲取 ADV
        adv = self._get_adv(data_row)
        
        if adv is None or adv <= 0:
            # 無流動性數據，直接返回基礎計算結果
            return base_shares
        
        # Step 3: 計算 ADV 限制
        max_allowed_shares = int(adv * self.max_adv_participation)
        
        # Step 4: 應用約束
        if base_shares > max_allowed_shares:
            self.constrained_count += 1
            return max_allowed_shares
        
        return base_shares
    
    def _get_adv(self, data_row: Dict[str, Any]) -> Optional[float]:
        """
        從數據中獲取 ADV
        
        優先順序：
        1. 預計算的 ADV 欄位
        2. 當日成交量（作為保守估計）
        """
        # 優先使用預計算的 ADV
        if self.adv_col in data_row:
            adv = data_row[self.adv_col]
            if adv is not None and adv > 0:
                return float(adv)
        
        if self.volume_col in data_row:
            volume = data_row[self.volume_col]
            if volume is not None and volume > 0:
                return float(volume)
        
        return None
    
    def get_statistics(self) -> Dict[str, Any]:
        """
        獲取流動性約束統計
        
        Returns:
            dict: 包含約束次數、比例等資訊
        """
        if self.total_calculations == 0:
            constraint_rate = 0.0
        else:
            constraint_rate = self.constrained_count / self.total_calculations
        
        return {
            'total_calculations': self.total_calculations,
            'constrained_count': self.constrained_count,
            'constraint_rate': constraint_rate
        }
    
    def reset_statistics(self):
        """重置統計數據"""
        self.total_calculations = 0
        self.constrained_count = 0