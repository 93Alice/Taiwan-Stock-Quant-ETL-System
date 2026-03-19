import logging
from datetime import date

from quant.infrastructure.crawlers.holiday_crawler import HolidayCrawler
from quant.infrastructure.transformers.holiday_transformer import HolidayTransformer
from quant.infrastructure.loaders.holiday_loader import HolidayLoader
from quant.infrastructure.repositories.market_status_repository import MarketStatusRepository
from quant.infrastructure.database.postgres_client import db_client
from quant.application_layer.interfaces import IETLJob

logger = logging.getLogger(__name__)

class HolidayETLJob(IETLJob):
    """
    年度市場開休市日期更新作業
    
    Pipeline:
    1. Crawler: 抓取 TWSE 該年度資料 (若無資料則回傳 None)
    2. Repository: 查詢資料庫已有的交易日期
    3. Transformer: 結合週末規則、API 資料與交易日資料，生成 365/366 天的狀態
    4. Loader: 寫入 DB
    """
    
    def __init__(self, job_key: str = "holiday"):
        """
        初始化 Holiday ETL Job
        
        Args:
            job_key: Job 識別碼 (用於配置管理)
        """
        super().__init__()
        self.job_key = job_key
        self.crawler = HolidayCrawler()
        self.transformer = HolidayTransformer()
        self.loader = HolidayLoader()

    @property
    def job_name(self) -> str:
        """回傳任務名稱"""
        return "市場開休市日期 (Holiday Schedule)"

    def get_execution_key(self, target_date: date) -> str:
        """
        定義執行週期 Key (年度任務)
        
        Holiday Job 是年度任務，同一年只需執行一次
        """
        return str(target_date.year)

    def should_run(self, target_date: date) -> bool:
        """
        判斷是否應該執行
        
        Holiday Job 特性:
        - 每年只需執行一次
        - 在回補模式下，使用年份作為去重 Key
        """
        if getattr(self, '_is_backfill_mode', False):
            key = self.get_execution_key(target_date)
            if key in self._processed_keys:
                return False
            else:
                self._processed_keys.add(key)
                return True
        
        return True

    def run(self, target_date: date = None) -> bool:
        """
        執行指定年份的 ETL
        
        Args:
            target_date: 目標日期 (會取其年份)
            
        Returns:
            執行是否成功
        """
        if target_date is None:
            target_date = date.today()
            
        year = target_date.year
        logger.info(f"🚀 Starting Holiday Job for Year: {year}")
        
        try:
            # 1. Extract: 抓取 API 資料
            raw_data = self.crawler.fetch_data(year)
            
            # 2. Query: 取得該年度已有交易資料的日期集合
            trading_dates = self._get_trading_dates(year)
            logger.info(f"📊 Found {len(trading_dates)} trading dates in database for {year}")
            
            # 3. Transform: 結合規則、API、資料庫資料
            transformed_data = self.transformer.transform(year, raw_data, trading_dates)
            
            # 4. Load: 寫入資料庫
            self.loader.load(transformed_data)
            
            logger.info(f"✅ Holiday Job for {year} completed successfully.")
            return True
            
        except Exception as e:
            logger.error(f"❌ Holiday Job failed for {year}: {e}", exc_info=True)
            return False

    def _get_trading_dates(self, year: int) -> set:
        """
        查詢資料庫，取得該年度有交易資料的日期集合
        
        Args:
            year: 年份
            
        Returns:
            Set[date]: 交易日期集合
        """
        session = db_client.get_session()
        try:
            market_repo = MarketStatusRepository(session)
            trading_dates = market_repo.get_trading_dates_in_year(year)
            return trading_dates
        finally:
            session.close()