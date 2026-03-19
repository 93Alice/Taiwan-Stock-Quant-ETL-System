import requests
import time
import random
import logging
from typing import Dict, Any, Optional
from fake_useragent import UserAgent

from core.config.crawler_config import (
    CRAWLER_SLEEP,
    CRAWLER_RETRY,
    CRAWLER_SSL_VERIFY,
    USE_FAKE_UA,
    FALLBACK_USER_AGENTS
)

logger = logging.getLogger(__name__)

class HolidayCrawler:
    """
    TWSE 開休市日期爬蟲 (Infrastructure Layer)
    
    職責:
    1. 僅負責抓取 Raw Data (JSON)
    2. 處理 HTTP 請求、Retry、Headers
    """
    
    BASE_URL = "https://www.twse.com.tw/rwd/zh/holidaySchedule/holidaySchedule"

    def __init__(self):
        self.ua = UserAgent() if USE_FAKE_UA else None
        self.sleep_min, self.sleep_max = CRAWLER_SLEEP.get("holiday", (2.0, 5.0))

    def _get_headers(self) -> Dict[str, str]:
        """產生 Request Headers"""
        try:
            user_agent = self.ua.random if self.ua else random.choice(FALLBACK_USER_AGENTS)
        except Exception:
            user_agent = random.choice(FALLBACK_USER_AGENTS)

        return {
            "User-Agent": user_agent,
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "Accept-Language": "zh-TW,zh;q=0.9,en-US;q=0.8,en;q=0.7",
            "Referer": "https://www.twse.com.tw/zh/holiday/schedule.html",
            "X-Requested-With": "XMLHttpRequest"
        }

    def fetch_data(self, year: int) -> Optional[Dict[str, Any]]:
        """
        抓取指定年份的開休市 JSON 資料
        """
        params = {
            "date": f"{year}0101",
            "response": "json"
        }
        
        sleep_time = random.uniform(self.sleep_min, self.sleep_max)
        logger.info(f"Crawling holiday schedule for {year}... sleeping {sleep_time:.2f}s")
        time.sleep(sleep_time)
        
        retries = CRAWLER_RETRY["max_retries"]
        
        for attempt in range(retries):
            try:
                response = requests.get(
                    self.BASE_URL, 
                    params=params, 
                    headers=self._get_headers(), 
                    timeout=CRAWLER_RETRY["timeout"],
                    verify=CRAWLER_SSL_VERIFY
                )
                response.raise_for_status()
                
                data = response.json()
                
                if data.get("stat") != "ok":
                    logger.warning(f"TWSE API returned stat!=ok for {year}: {data.get('stat')}")
                    return None
                    
                return data

            except requests.exceptions.RequestException as e:
                logger.error(f"Request failed (Attempt {attempt+1}/{retries}): {e}")
                time.sleep(CRAWLER_RETRY["retry_sleep"])
            except Exception as e:
                logger.critical(f"Unexpected error crawling {year}: {e}")
                return None
        
        logger.error(f"Failed to crawl holiday schedule for {year} after retries.")
        return None