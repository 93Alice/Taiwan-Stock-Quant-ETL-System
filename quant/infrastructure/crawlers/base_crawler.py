import time
import random
import logging
import requests
import urllib3
from typing import Dict, Optional
from fake_useragent import UserAgent

from core.config import (
    CRAWLER_SLEEP,
    CRAWLER_RETRY,
    CRAWLER_SSL_VERIFY,
    USE_FAKE_UA,
    FALLBACK_USER_AGENTS
)

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

logger = logging.getLogger(__name__)

class BaseCrawler:
    """
    爬蟲基礎類別 (Base Crawler)
    
    職責:
    1. 管理 HTTP Headers 與 User-Agent 輪替 
    2. 執行隨機延遲 (Throttling)
    3. 封裝基礎 requests 請求與錯誤處理
    4. 提供通用的編碼解碼工具
    """

    def __init__(self, crawler_type: str = "default"):
        """
        初始化爬蟲
        :param crawler_type: 對應 config/crawler_config.py 中的 CRAWLER_SLEEP key
        """
        self.crawler_type = crawler_type
        self.use_fake_ua = USE_FAKE_UA
        
        if self.use_fake_ua:
            try:
                self.ua_provider = UserAgent()
            except Exception:
                logger.warning("Failed to initialize fake_useragent, falling back to static list.")
                self.use_fake_ua = False

    def get_random_headers(self, referer: str = None) -> Dict[str, str]:
        """生成帶有隨機 User-Agent 的 Headers"""
        headers = {
            "User-Agent": self._get_random_ua(),
            "Accept": "application/json, text/javascript, text/html, */*; q=0.01",
            "Accept-Language": "zh-TW,zh;q=0.9,en-US;q=0.8,en;q=0.7",
            "Connection": "keep-alive",
        }
        if referer:
            headers["Referer"] = referer
        return headers

    def _get_random_ua(self) -> str:
        """獲取隨機 User-Agent"""
        if self.use_fake_ua:
            try:
                return self.ua_provider.random
            except Exception:
                pass
        return random.choice(FALLBACK_USER_AGENTS)

    def random_sleep(self):
        """
        執行隨機延遲
        根據 self.crawler_type 從 CRAWLER_SLEEP 獲取對應的時間區間
        """
        sleep_range = CRAWLER_SLEEP.get(self.crawler_type, CRAWLER_SLEEP["default"])
        min_sec, max_sec = sleep_range
        
        sleep_time = random.uniform(min_sec, max_sec)
        logger.info(f"⏳ Sleeping for {sleep_time:.2f}s ({self.crawler_type})...")
        time.sleep(sleep_time)

    def fetch_response(
        self, 
        url: str, 
        params: Optional[Dict] = None, 
        headers: Optional[Dict] = None,
        timeout: Optional[int] = None,
        verify: Optional[bool] = None
    ) -> Optional[requests.Response]:
        """
        發送 HTTP GET 請求
        
        :return: requests.Response 物件，若發生 RequestException 則返回 None
        """
        if headers is None:
            headers = self.get_random_headers()
        
        request_timeout = timeout if timeout is not None else CRAWLER_RETRY["timeout"]
        ssl_verify = verify if verify is not None else CRAWLER_SSL_VERIFY

        try:
            response = requests.get(
                url, 
                params=params, 
                headers=headers, 
                timeout=request_timeout, 
                verify=ssl_verify
            )
            response.raise_for_status()
            return response
        except requests.exceptions.RequestException as e:
            logger.error(f"❌ Network error fetching {url}: {e}")
            return None

    @staticmethod
    def smart_decode(content: bytes) -> str:
        """
        處理 Big5/UTF-8
        """
        try:
            decoded_text = content.decode('utf-8')
            if decoded_text.count('') > 10:
                raise UnicodeDecodeError("utf-8", content, 0, 1, "Too many replacement chars")
            return decoded_text
        except UnicodeDecodeError:
            pass

        try:
            return content.decode('big5')
        except UnicodeDecodeError:
            pass

        return content.decode('big5', errors='ignore')