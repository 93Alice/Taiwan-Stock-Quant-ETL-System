import time
import logging
from typing import List, Dict, Any
from datetime import date

from core.domain_keys import StockField
from core.schema_manager import SchemaRegistry
from quant.infrastructure.crawlers.base_crawler import BaseCrawler

logger = logging.getLogger(__name__)


class InstitutionalCrawler(BaseCrawler):
    """
    三大法人買賣超日報爬蟲
    
    職責:
    1. 抓取 TWSE T86 API 原始數據
    2. 映射動態欄位到 Domain Keys
    3. 返回標準化的字典列表
    """
    
    BASE_URL = "https://www.twse.com.tw/rwd/zh/fund/T86"
    
    def __init__(self):
        super().__init__(crawler_type="institutional")

    def fetch_data(self, target_date: date) -> List[Dict[StockField, Any]]:
        """
        抓取指定日期的三大法人資料
        """
        date_str = target_date.strftime("%Y%m%d")
        
        params = {
            "date": date_str,
            "selectType": "ALLBUT0999",  # 全部(不含權證、牛熊證)
            "response": "json",
            "_": int(time.time() * 1000)
        }
        
        headers = self.get_random_headers(
            referer="https://www.twse.com.tw/zh/page/trading/fund/T86.html"
        )
        
        logger.info(f"🕸 Fetching T86 data for {date_str}...")
        self.random_sleep()
        
        response = self.fetch_response(self.BASE_URL, params=params, headers=headers)
        
        if not response:
            return []
        
        try:
            data = response.json()
        except ValueError:
            logger.error(f" Invalid JSON response for {date_str}")
            return []
        
        stat = data.get("stat", "")
        if stat != "OK":
            if "很抱歉,沒有符合條件的資料" in stat:
                logger.warning(f" No data found for {date_str} (Market might be closed).")
            else:
                logger.error(f" API returned error status: {stat}")
            return []

        raw_fields = data.get("fields", [])
        raw_data = data.get("data", [])
        
        if not raw_fields or not raw_data:
            logger.warning(" Received empty fields or data.")
            return []
        index_map = self._build_field_map(raw_fields)
        
        results = []
        for row in raw_data:
            if len(row) != len(raw_fields):
                continue
                
            entry = {}
            for idx, stock_field in index_map.items():
                entry[stock_field] = row[idx]
            
            results.append(entry)
            
        logger.info(f" Successfully fetched {len(results)} records.")
        return results

    def _build_field_map(self, raw_fields: List[str]) -> Dict[int, StockField]:
        """
        將 API 回傳的中文欄位名稱映射到 StockField Enum
        """
        mapping = {}
        zh_map = SchemaRegistry._zh_map
        
        for idx, field_name in enumerate(raw_fields):
            field_clean = field_name.strip()
            
            if field_clean in zh_map:
                mapping[idx] = zh_map[field_clean]
            else:
                logger.debug(f"❓ Unknown field in T86: {field_clean}")
        
        return mapping