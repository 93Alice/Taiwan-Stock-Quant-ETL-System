"""
資料回補管理腳本
===============

支援兩種模式:
1. CLI 模式: 透過參數執行（適合自動化）
2. 互動模式: 選單式操作（適合手動執行）

執行方式:
    # CLI 模式
    python -m scripts.cli.ops_commands backfill --year 2024 --month 1
    
    # 互動模式
    python -m scripts.cli.ops_commands backfill --interactive
"""

import logging
from datetime import datetime, date
from typing import Optional, List

from core.date_utils import DateRangeGenerator
from core.config.backfill_config  import (
    BACKFILL_DEFAULTS,
    get_jobs_by_names,
    get_job_display_name
)
from quant.application_layer.backfill_manager import BackfillManager

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


def parse_date_str(date_str: str) -> date:
    """解析日期字串"""
    return datetime.strptime(date_str, "%Y-%m-%d").date()


def main(
    interactive: bool = False,
    year: Optional[int] = None,
    month: Optional[int] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    jobs: Optional[List[str]] = None,
    **kwargs
) -> int:
    """
    主執行函數
    
    Args:
        interactive: 是否使用互動模式
        year: 年度（用於年度回補）
        month: 月份（用於月度回補）
        start_date: 起始日期（YYYY-MM-DD）
        end_date: 結束日期（YYYY-MM-DD）
        jobs: 要執行的 Job 列表
        
    Returns:
        0: 成功, 1: 失敗
    """
    if interactive:
        try:
            from scripts.ops.backfill_interactive import BackfillInteractive
            app = BackfillInteractive()
            return app.run()
        except ImportError as e:
            logger.error(f"❌ Failed to import interactive module: {e}")
            logger.info("💡 Make sure backfill_interactive.py exists in scripts/ops/")
            return 1
    
    logger.info("=" * 60)
    logger.info("Data Backfill Manager (CLI Mode)")
    logger.info("=" * 60)
    
    try:
        # 決定日期範圍
        if start_date and end_date:
            # 自訂範圍
            start = parse_date_str(start_date)
            end = parse_date_str(end_date)
            date_list = DateRangeGenerator.get_custom_range(start, end)
            logger.info(f"📅 Custom range: {start} to {end}")
            
        elif year and month:
            # 單月回補
            date_list = DateRangeGenerator.get_month_range(year, month)
            logger.info(f"📅 Month range: {year}-{month:02d}")
            
        elif year:
            # 整年回補
            date_list = DateRangeGenerator.get_year_range(year)
            logger.info(f"📅 Year range: {year}")
            
        else:
            logger.error("❌ Please specify either --year, --month, or --start-date & --end-date")
            logger.info("💡 Tip: Use --interactive for menu-based interface")
            logger.info("    Example: python -m scripts.cli.ops_commands backfill --interactive")
            return 1

        job_instances = get_jobs_by_names(jobs)
        
        if not job_instances:
            logger.error("❌ No valid jobs specified")
            return 1
        
        logger.info(f"🎯 Jobs to run: {[j.job_name for j in job_instances]}")
        logger.info(f"📊 Total dates: {len(date_list)}")
        
        # 執行回補
        delay_range = (
            BACKFILL_DEFAULTS["delay_min"],
            BACKFILL_DEFAULTS["delay_max"]
        )
        
        manager = BackfillManager(job_instances)
        manager.execute(date_list, delay_range=delay_range)
        
        logger.info("✅ Backfill completed")
        return 0
        
    except Exception as e:
        logger.error(f"❌ Backfill failed: {e}", exc_info=True)
        return 1


if __name__ == "__main__":
    import sys
    sys.exit(main(interactive=True))