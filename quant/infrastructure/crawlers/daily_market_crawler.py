import time
import logging
from typing import Dict, Any, Optional
from datetime import date

from quant.infrastructure.crawlers.base_crawler import BaseCrawler

logger = logging.getLogger(__name__)

class DailyMarketCrawler(BaseCrawler):
    """
    負責抓取 TWSE 盤後資訊 (MI_INDEX)
    """
    BASE_URL = "https://www.twse.com.tw/rwd/zh/afterTrading/MI_INDEX"
    
    def __init__(self):
        super().__init__(crawler_type="market")

    def fetch_data(self, target_date: date) -> Optional[Dict[str, Any]]:
        """
        抓取指定日期的盤後資訊
        """
        date_str = target_date.strftime("%Y%m%d")
        params = {
            "date": date_str,
            "type": "ALLBUT0999", # 全部(不含權證、牛熊證)
            "response": "json",
            "_": str(int(time.time() * 1000))
        }

        logger.info(f"Crawling {date_str}...")
        self.random_sleep()

        headers = self.get_random_headers(
            referer="https://www.twse.com.tw/zh/page/trading/exchange/MI_INDEX.html"
        )

        response = self.fetch_response(self.BASE_URL, params=params, headers=headers)
        
        if not response:
            return None

        try:
            data = response.json()
            
            if data.get("stat") != "OK":
                logger.warning(f"API returned status: {data.get('stat')} for {date_str}")
                return None
                
            return data
            
        except ValueError as e:
            logger.error(f"Invalid JSON response for {date_str}: {e}")
            return None