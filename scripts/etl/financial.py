"""
財務報表 ETL 執行腳本
====================

執行方式:
    python -m scripts.cli.etl_commands financial --code 2330 --year 2023 --season 2
"""

import logging
import sys
from datetime import datetime

from quant.infrastructure.database.postgres_client import db_client
from quant.application_layer.pipelines.financial_pipeline import FinancialStatementPipeline

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def main(
    code: str,
    year: int,
    season: int,
    type: str = "C",
    **kwargs
) -> int:
    """
    主執行函數
    
    Args:
        code: 公司代號
        year: 年度
        season: 季度 (1-4)
        type: 報表類型 (A: 個別, C: 合併)
        
    Returns:
        0: 成功, 1: 失敗
    """
    logger.info("=" * 60)
    logger.info("Financial Statement ETL")
    logger.info("=" * 60)
    logger.info(f"Target: {code} {year} Q{season} ({type})")
    
    session = db_client.get_session()
    
    try:
        pipeline = FinancialStatementPipeline(session)
        
        success = pipeline.run(
            company_code=code,
            year=year,
            season=season,
            report_type=type
        )
        
        if success:
            session.commit()
            logger.info("✅ ETL Process Completed Successfully")
            return 0
        else:
            session.rollback()
            logger.error("❌ ETL Process Failed")
            return 1
            
    except Exception as e:
        session.rollback()
        logger.critical(f"💥 Critical Error: {e}", exc_info=True)
        return 1
    finally:
        session.close()


if __name__ == "__main__":
    sys.exit(main(
        code="2330",
        year=2023,
        season=2,
        type="C"
    ))