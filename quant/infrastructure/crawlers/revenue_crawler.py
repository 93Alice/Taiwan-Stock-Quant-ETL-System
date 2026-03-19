import os
import logging
from typing import Optional

from core.config import CRAWLER_RETRY
from quant.infrastructure.crawlers.base_crawler import BaseCrawler

logger = logging.getLogger(__name__)


class MOPSRevenueCrawler(BaseCrawler):
    """
    MOPS 月營收爬蟲
    
    職責:
    1. 生成目標 URL
    2. 下載原始資料
    3. 儲存為 CSV (不進行任何解析或資料庫操作)
    """

    BASE_URL = "https://mopsov.twse.com.tw/nas/t21/sii/t21sc03_{year}_{month}.csv"

    def __init__(self, raw_data_dir: str = "data/raw/mops_revenue"):
        super().__init__(crawler_type="revenue")
        self.raw_data_dir = raw_data_dir
        os.makedirs(self.raw_data_dir, exist_ok=True)

    def fetch_data(self, year: int, month: int, force_download: bool = False) -> Optional[str]:
        """
        下載指定年月的原始 CSV 檔案
        """
        roc_year = year - 1911
        file_name = f"revenue_{year}_{month:02d}.csv"
        file_path = os.path.join(self.raw_data_dir, file_name)

        if os.path.exists(file_path) and not force_download:
            logger.info(f"📂 File already exists: {file_path}. Skipping download.")
            return file_path

        url = self.BASE_URL.format(year=roc_year, month=month)
        logger.info(f"🌐 Fetching URL: {url}")

        self.random_sleep()

        headers = self.get_random_headers()
        headers["Accept-Encoding"] = "gzip, deflate, br"
        
        response = self.fetch_response(
            url, 
            headers=headers, 
            timeout=CRAWLER_RETRY["long_timeout"]
        )
        
        if not response:
            return None

        try:
            with open(file_path, 'wb') as f:
                f.write(response.content)

            logger.info(f" Saved raw data to: {file_path}")
            return file_path

        except Exception as e:
            logger.error(f" Save failed: {e}")
            return None