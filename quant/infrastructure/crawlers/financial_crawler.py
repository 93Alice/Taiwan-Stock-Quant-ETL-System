import time
import logging
import requests
from bs4 import BeautifulSoup
from typing import Optional, Dict

from core.config import CRAWLER_RETRY, CRAWLER_SSL_VERIFY
from quant.infrastructure.crawlers.base_crawler import BaseCrawler

logger = logging.getLogger(__name__)


class FinancialCrawler(BaseCrawler):
    """
    MOPS 財務報表爬蟲
    
    職責:
    1. 發送 HTTP 請求到 MOPS
    2. 下載原始 HTML
    3. 返回 BeautifulSoup 物件
    """

    MOPS_URL_POST_2019 = "https://mopsov.twse.com.tw/server-java/t164sb01"

    def __init__(self):
        super().__init__(crawler_type="financial")

    def fetch_raw_html(
        self, 
        company_code: str, 
        year: int, 
        season: int, 
        report_type: str = "C"
    ) -> Optional[BeautifulSoup]:
        """
        抓取原始 HTML 並返回 BeautifulSoup 物件
        """
        url = self.MOPS_URL_POST_2019
        
        params = {
            "step": "1",
            "CO_ID": company_code,
            "SYEAR": str(year),
            "SSEASON": str(season),
            "REPORT_ID": report_type
        }
        
        logger.info(
            f"🕷 Fetching {company_code} Y{year}Q{season} ({report_type})..."
        )
        
        html_text = self._make_request_with_retry(url, params)
        
        if not html_text:
            logger.error(" Failed to fetch HTML")
            return None
        
        if "查詢無資料" in html_text:
            logger.warning(" No data found (查詢無資料)")
            return None

        try:
            return BeautifulSoup(html_text, "lxml")
        except:
            return BeautifulSoup(html_text, "html.parser")

    def _make_request_with_retry(self, url: str, params: Dict) -> Optional[str]:
        """
        發送 HTTP 請求並處理編碼
        """
        max_retries = CRAWLER_RETRY["max_retries"]
        
        for attempt in range(1, max_retries + 1):
            
            self.random_sleep()
            
            headers = self.get_random_headers()
            
            try:
                resp = requests.get(
                    url, 
                    params=params, 
                    headers=headers, 
                    timeout=CRAWLER_RETRY["timeout"], 
                    verify=CRAWLER_SSL_VERIFY
                )
                
                if resp.status_code == 200:
                    return self.smart_decode(resp.content)
                else:
                    logger.warning(
                        f" HTTP {resp.status_code}, "
                        f"attempt {attempt}/{max_retries}"
                    )

            except Exception as e:
                logger.warning(
                    f" Request error: {e}, "
                    f"attempt {attempt}/{max_retries}"
                )
                time.sleep(CRAWLER_RETRY["retry_sleep"])
        
        logger.error(" Max retries exceeded")
        return None