import logging
from datetime import date, timedelta
from typing import List, Dict, Any, Optional, Set

from core.date_utils import DateRangeGenerator

logger = logging.getLogger(__name__)

class HolidayTransformer:
    """
    休市資料轉換器
    
    Principles:
    1. Single Responsibility: 專注於資料轉換邏輯,不直接查詢資料庫
    2. Rule-based Logic: 應用週末規則、API 資料、交易日檢查
    3. Data Cleaning: 輸出符合 DB Schema 的標準化格式
    
    職責:
    1. 生成全年度日期序列
    2. 應用週末規則 (Rule-based)
    3. 解析 API 回傳資料 (Data-based) - 包含"說明"欄位
    4. 整合外部提供的交易日集合 (DB-based fallback)
    5. 輸出符合 DB Schema 的字典列表
    """
    
    # 用於判斷是否為交易日的關鍵字
    TRADING_DAY_KEYWORDS = ["開始交易", "最後交易"]
    
    def transform(
        self, 
        year: int, 
        raw_data: Optional[Dict[str, Any]] = None,
        trading_dates: Optional[Set[date]] = None
    ) -> List[Dict[str, Any]]:
        """
        主轉換邏輯
        
        Args:
            year: 目標年份
            raw_data: API 回傳的原始資料(可能為 None)
            trading_dates: 該年度已有交易記錄的日期集合(用於 Fallback 判定)
            
        Returns:
            轉換後的資料列表
        """
  
        all_dates = self._generate_full_year_dates(year)
        
        api_data_map = self._parse_api_data(raw_data)
        
        results = []
        
        logger.info(f"🔄 Transforming holiday data for {year}...")
        
        for d in all_dates:
            record = self._process_single_date(
                d, 
                api_data_map, 
                trading_dates or set()
            )
            results.append(record)
        
        holiday_count = sum(1 for r in results if not r["is_trading_day"])
        logger.info(
            f"✅ Transformed {len(results)} days for year {year} "
            f"({holiday_count} holidays, {len(results) - holiday_count} trading days)"
        )
        
        return results

    def _process_single_date(
        self,
        target_date: date,
        api_data_map: Dict[date, Dict[str, str]],
        trading_dates: Set[date]
    ) -> Dict[str, Any]:
        """
        處理單一日期的邏輯
        
        Args:
            target_date: 要處理的日期
            api_data_map: API 回傳的日期資料映射表 (包含 reason 和 description)
            trading_dates: 已有交易記錄的日期集合
            
        Returns:
            單日的資料記錄
        """
        record = {
            "date": target_date,
            "is_trading_day": True,
            "holiday_reason": "",
            "holiday_category": "Trading Day"
        }
        
        is_weekend = DateRangeGenerator.is_weekend(target_date)
        api_info = api_data_map.get(target_date)
        
        # 判斷日期類型
        from datetime import date as date_class
        today = date_class.today()
        is_future = target_date > today  # 未來日期（明天之後）
        is_past = target_date < today    # 過去日期（昨天之前）
        
        # 1. 週末規則
        if is_weekend:
            record["is_trading_day"] = False
            record["holiday_category"] = "Weekend"
            record["holiday_reason"] = "星期六/日"
            
            # 但如果 API 明確說明這天有交易,則覆蓋
            if api_info and self._is_trading_day_by_description(api_info["description"]):
                record["is_trading_day"] = True
                record["holiday_category"] = "Trading Day"
                record["holiday_reason"] = f"{api_info['reason']} ({api_info['description']})"
                logger.info(f"⚠️ Weekend override: {target_date} is a TRADING day per API")
            elif api_info:
                # 週末 + API 有標註 (例如週末剛好是國定假日)
                record["holiday_reason"] = f"星期六/日 ({api_info['reason']})"
        
        # 2. 官方 API 公告
        elif api_info:
            description = api_info["description"]
            
            # 檢查說明欄位是否包含交易日關鍵字
            if self._is_trading_day_by_description(description):
                record["is_trading_day"] = True
                record["holiday_category"] = "Trading Day"
                record["holiday_reason"] = f"{api_info['reason']} ({description})"
            else:
                # 確實為休市日
                record["is_trading_day"] = False
                record["holiday_category"] = "Official Holiday"
                record["holiday_reason"] = f"{api_info['reason']}"
                
                if description and description != api_info['reason']:
                    record["holiday_reason"] += f" ({description})"
        
        # 3. 資料庫成交檢查 (Fallback: 僅適用於「過去日期」，不含今天)
        elif target_date not in trading_dates:
            # 只有當日期是「過去」（今天之前），且不是週末時，才判定為休市
            # 今天和未來日期不會因為沒有交易資料而被判定為休市
            if is_past and not is_weekend:
                record["is_trading_day"] = False
                record["holiday_category"] = "No Trading Data"
                record["holiday_reason"] = "無成交資料(自動判定)"
                logger.debug(f"Date {target_date} detected as holiday due to no trading data.")
        
        return record

    def _is_trading_day_by_description(self, description: str) -> bool:
        """
        根據 API 的「說明」欄位判斷是否為交易日
        
        邏輯:
        - 如果包含「開始交易」或「最後交易」→ 交易日
        - 如果包含「僅辦理結算交割」或「不交易」→ 非交易日
        - 否則 → 預設非交易日
        
        Args:
            description: API 回傳的「說明」欄位內容
            
        Returns:
            True 表示為交易日, False 表示非交易日
        """
        if not description:
            return False
        
        for keyword in self.TRADING_DAY_KEYWORDS:
            if keyword in description:
                return True

        return False

    def _generate_full_year_dates(self, year: int) -> List[date]:
        """
        產生整年日期
        
        Args:
            year: 年份
            
        Returns:
            日期列表 (1/1 ~ 12/31)
        """
        start = date(year, 1, 1)
        end = date(year, 12, 31)
        delta = (end - start).days
        return [start + timedelta(days=i) for i in range(delta + 1)]

    def _parse_api_data(self, data: Optional[Dict]) -> Dict[date, Dict[str, str]]:
        """
        解析 TWSE API 回傳格式
        
        API Response Structure:
        {
            "stat": "ok",
            "fields": ["日期", "名稱", "說明"],
            "data": [
                ["2021-01-01", "中華民國開國紀念日", "依規定放假1日。"],
                ["2021-01-04", "國曆新年開始交易日", "國曆新年開始交易。"],
                ...
            ]
        }
        
        Args:
            data: API 回傳的原始資料
            
        Returns:
            {date: {"reason": str, "description": str}} 的映射表
        """
        if not data or not isinstance(data, dict):
            logger.warning("API data is None or invalid format, using empty holiday map.")
            return {}
        
        if data.get("stat") != "ok":
            logger.warning(f"API returned non-ok status: {data.get('stat')}")
            return {}
            
        result = {}
        raw_list = data.get("data", [])
        
        fields = data.get("fields", [])
        if not fields or len(fields) < 3:
            logger.warning("API fields missing or incomplete")
            return {}
        
        date_idx = 0
        name_idx = 1
        desc_idx = 2
        
        for row in raw_list:
            if not row or not isinstance(row, list) or len(row) < 3:
                continue
            
            date_str = row[date_idx]
            reason = row[name_idx]
            description = row[desc_idx]
            
            try:
                d = date.fromisoformat(date_str)
                result[d] = {
                    "reason": reason,
                    "description": description
                }
            except (ValueError, TypeError) as e:
                logger.warning(f"Invalid date format in API data: {date_str}, error: {e}")
                continue
        
        logger.info(f"📋 Parsed {len(result)} entries from API data.")
        
        trading_days_count = sum(
            1 for info in result.values() 
            if self._is_trading_day_by_description(info["description"])
        )
        logger.info(f"   └─ {trading_days_count} entries marked as TRADING days by API")
        
        return result