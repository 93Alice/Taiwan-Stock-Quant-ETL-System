"""
資料庫初始化腳本
===============

執行方式:
    python -m scripts.cli.ops_commands init-db
"""

import datetime
from datetime import date, timedelta
import logging
from sqlalchemy import text

from quant.infrastructure.database.postgres_client import db_client
from quant.data_layer.models.market_data import Base

from quant.data_layer.models.market_data import (
    InstitutionalDaily,
    ForeignHolding,
    MonthlyRevenue,
    CompanyBasicInfo,
    FinancialAccountDef,
    FinancialStatement,
    DailyQuote,
    MarketIndex,
    DailyMarketStat,
    DailyMarketBreadth,
    MarketHoliday,
    ResearchEquityDaily
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# SECURITY: DDL 操作白名單
ALLOWED_PARTITION_TABLES = {
    "financial_statements",
    "foreign_holdings",
    "institutional_daily",
    "monthly_revenues",
    "daily_quotes",
    "market_indices",
    "daily_market_stats",
    "daily_market_breadth",
    "trading_calendar",
    "research_equity_daily"
}

def create_partitions(engine, start_year=2010, years_ahead=3):
    """
    動態檢測並建立分割表
    
    SECURITY WARNING:
    此函式包含動態 SQL 構建 (Dynamic DDL)。
    不可直接接外部輸入 (如 API 參數、使用者輸入)。
    請確保傳入參數經過嚴格型別檢查與白名單驗證。
    
    Args:
        engine: SQLAlchemy Engine 物件
        start_year: 歷史資料的起始年份 (int)
        years_ahead: 預先建立未來多少年的表 (int)
    """
    
    if not isinstance(start_year, int):
        raise TypeError(f"Security Check: start_year must be int, got {type(start_year)}")
    if not isinstance(years_ahead, int):
        raise TypeError(f"Security Check: years_ahead must be int, got {type(years_ahead)}")

    current_year = datetime.date.today().year
    target_end_year = current_year + years_ahead

    if not (1900 <= start_year <= target_end_year <= 2150):
        raise ValueError(f"計算出的年份範圍無效或過大: {start_year} - {target_end_year}")
    
    logger.info(f"🔄 [Partition Manager] 啟動檢查範圍: {start_year} -> {target_end_year} (基準年: {current_year}, 緩衝: {years_ahead}年)")
    
    # 定義分割表資訊
    partition_targets = [
        {"table": "financial_statements", "column": "year", "type": "range_int"},
        {"table": "foreign_holdings", "column": "date", "type": "range_date"},
        {"table": "institutional_daily", "column": "date", "type": "range_date"},
        {"table": "monthly_revenues", "column": "year", "type": "range_int"},
        {"table": "daily_quotes", "column": "date", "type": "range_date"},
        {"table": "market_indices", "column": "date", "type": "range_date"},
        {"table": "daily_market_stats", "column": "date", "type": "range_date"},
        {"table": "daily_market_breadth", "column": "date", "type": "range_date"},
        {"table": "trading_calendar", "column": "date", "type": "range_date"},
        {"table": "research_equity_daily", "column": "date", "type": "range_date"},
    ]

    stats = {"success": 0, "skipped": 0, "failed": 0}
    failed_partitions = []

    with engine.connect() as conn:
        for year in range(start_year, target_end_year + 1):
            for target in partition_targets:
                table_base = target["table"]
                
                # 2. 白名單檢查 (Whitelist Check)
                if table_base not in ALLOWED_PARTITION_TABLES:
                    raise ValueError(f"Security Alert: Table '{table_base}' is not in the ALLOWED_PARTITION_TABLES list.")

                part_name = f"{table_base}_{year}"
                
                check_sql = text("SELECT to_regclass(:name)")
                try:
                    exists = conn.execute(check_sql, {"name": part_name}).scalar()
                except Exception as e:
                    logger.error(f"❌ 檢查表存在失敗 {part_name}: {e}")
                    continue
                
                if exists:
                    stats["skipped"] += 1
                    continue
                
                # 2. 建立 Partition SQL
                if target["type"] == "range_int":
                    sql = f"""
                        CREATE TABLE {part_name} 
                        PARTITION OF {table_base}
                        FOR VALUES FROM ({year}) TO ({year + 1});
                    """
                elif target["type"] == "range_date":
                    sql = f"""
                        CREATE TABLE {part_name}
                        PARTITION OF {table_base}
                        FOR VALUES FROM ('{year}-01-01') TO ('{year + 1}-01-01');
                    """
                
                try:
                    conn.execute(text(sql))
                    conn.commit()
                    logger.info(f"✅ 已建立新分區: {part_name}")
                    stats["success"] += 1
                except Exception as e:
                    conn.rollback()
                    logger.error(f"❌ 建立失敗 {part_name}: {e}")
                    stats["failed"] += 1
                    failed_partitions.append((part_name, str(e)))

    logger.info(f"🏁 [Partition Manager] 維護完成: {stats}")
    if failed_partitions:
        logger.warning(f"⚠️ 以下分區建立失敗: {failed_partitions}")

        

def init_database():
    """初始化資料庫的主要入口函數"""
    logger.info("🔌 [Init] Connecting to database...")
    
    if not db_client.check_connection():
        logger.error("🔥 [Init] Failed to connect to Database. Check your .env file.")
        raise ConnectionError("Database connection failed")

    engine = db_client._engine
    
    logger.info("🛠️ [Init] Creating parent tables if not exist...")
    # 建立主表 (Parent Tables)
    Base.metadata.create_all(engine)
    
    logger.info("📅 [Init] Configuring Partitions (Auto-Detect)...")
    # 設定起始年為 2015，並自動維護到未來 3 年
    create_partitions(engine, start_year=2015, years_ahead=3)
    
    logger.info("✨ [Init] Database initialized successfully.")


def main(**kwargs) -> int:
    """
    主執行函數
    
    Returns:
        0: 成功, 1: 失敗
    """
    logger.info("=" * 60)
    logger.info("Database Initialization")
    logger.info("=" * 60)
    
    try:
        init_database()
        return 0
    except Exception as e:
        logger.error(f"❌ Fatal error during init: {e}", exc_info=True)
        return 1


if __name__ == "__main__":
    import sys
    sys.exit(main())
