from abc import ABC, abstractmethod
from datetime import date

class IETLJob(ABC):
    """
    ETL Job 介面 (Interface Segregation / Dependency Inversion)
    所有具體的 ETL 任務 (盤後、營收、財報) 都必須實作此介面
    """

    def __init__(self):
        self._is_backfill_mode = False
        self._processed_keys = set()

    @abstractmethod
    def run(self, target_date: date) -> bool:
        """
        執行指定日期的 ETL

        Args:
            target_date: 目標日期

        Returns:
            bool: 執行是否成功
        """
        pass

    @property
    @abstractmethod
    def job_name(self) -> str:
        """回傳任務名稱供顯示用"""
        pass

    def enable_backfill_mode(self):
        """
        開啟回補模式
        在回補模式下，should_run 將會啟用自動去重機制，
        放寬對特定日期的嚴格檢查。
        """
        self._is_backfill_mode = True
        self._processed_keys = set()

    def get_execution_key(self, target_date: date) -> str:
        """
        定義任務的「執行週期 Key」
        用於回補模式下的去重。
        
        預設: 每日任務 (YYYY-MM-DD)
        月營收任務可覆寫為: YYYY-MM
        財報任務可覆寫為: YYYY-Qx
        """
        return target_date.strftime("%Y-%m-%d")

    def should_run(self, target_date: date) -> bool:
        """
        判斷該 Job 是否應該在指定日期執行 (Hook Method)
        
        邏輯:
        1. 若為回補模式 (Backfill): 
           檢查 get_execution_key 是否已存在於 _processed_keys。
           - 若已存在 -> False (去重，跳過)
           - 若不存在 -> 記錄 Key 並回傳 True (執行)
           
        2. 若為排程模式 (Schedule):
           維持預設行為 (True)，由子類別自行實作嚴格的日期檢查。
        """
        if getattr(self, '_is_backfill_mode', False):
            key = self.get_execution_key(target_date)
            if key in self._processed_keys:
                return False
            else:
                self._processed_keys.add(key)
                return True

        return True
