import time
import logging
from typing import Dict, Any, Optional
from datetime import date

from quant.infrastructure.crawlers.base_crawler import BaseCrawler

logger = logging.getLogger(__name__)

class ForeignHoldingCrawler(BaseCrawler):
    """
    負責抓取 TWSE 外資及陸資投資持股統計 (MI_QFIIS)
    """
    
    BASE_URL = "https://www.twse.com.tw/rwd/zh/fund/MI_QFIIS"
    
    def __init__(self):
        super().__init__(crawler_type="foreign")
    
    def fetch_data(self, target_date: date) -> Optional[Dict[str, Any]]:
        """
        抓取指定日期的原始資料
        """
        date_str = target_date.strftime("%Y%m%d")
        params = {
            "date": date_str,
            "selectType": "ALLBUT0999", # 全部(不含權證、牛熊證...)
            "response": "json",
            "_": int(time.time() * 1000)
        }
        
        logger.info(f"⏳ Preparing to fetch {date_str}...")
        self.random_sleep()
        
        headers = self.get_random_headers(
            referer="https://www.twse.com.tw/zh/page/trading/fund/MI_QFIIS.html"
        )
        headers["X-Requested-With"] = "XMLHttpRequest"
        response = self.fetch_response(self.BASE_URL, params=params, headers=headers)

        if not response:
            return None

        try:
            data = response.json()
            
            if data.get("stat") != "OK":
                logger.warning(f" API Response Stat not OK for {date_str}: {data.get('stat')}")
                if "查詢日期小於93年" in data.get("stat", ""):
                    return None
                if not data.get("data"):
                    logger.info(f"ℹ️ No data for {date_str} (possibly holiday)")
                    return None
            
            logger.info(f" Successfully fetched data for {date_str}")
            return data
            
        except ValueError as e:
            logger.error(f" Unexpected JSON format for {date_str}: {e}")
            return None