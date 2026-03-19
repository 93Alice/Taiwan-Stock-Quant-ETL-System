import logging
import time
import random
from typing import List
from datetime import date
from quant.application_layer.interfaces import IETLJob

logger = logging.getLogger(__name__)

class BackfillManager:
    """
    補資料管理器
    負責協調：日期範圍生成 -> 任務調度 -> 執行監控
    """
    def __init__(self, jobs: List[IETLJob]):
        self.jobs = jobs

    def execute(self, date_list: List[date], delay_range: tuple = (1.5, 3.0)):
        """
        執行補資料流程
        :param date_list: 待執行的日期列表
        :param delay_range: 隨機延遲範圍 (避免對來源網站造成 DDoS)
        """
        total_days = len(date_list)
        logger.info(f" Starting Backfill Process. Total range days: {total_days}")
        logger.info(f" Registered Jobs: {[j.job_name for j in self.jobs]}")

        # === 啟用回補模式 ===
        for job in self.jobs:
            if hasattr(job, 'enable_backfill_mode'):
                job.enable_backfill_mode()

        success_count = 0
        fail_count = 0
        skipped_days = 0

        failed_dates: List[date] = []

        sorted_dates = sorted(date_list)

        for idx, target_date in enumerate(sorted_dates, 1):

            active_jobs = [job for job in self.jobs if job.should_run(target_date)]

            if not active_jobs:
                skipped_days += 1
                continue

            logger.info(f"--- Processing {idx}/{total_days} : {target_date} ---")

            day_success = True

            for job in active_jobs:
                try:
                    result = job.run(target_date)
                    if not result:
                        day_success = False
                except Exception as e:
                    logger.error(f"Unexpected error in job execution: {e}")
                    day_success = False

            if day_success:
                success_count += 1
            else:
                fail_count += 1
                failed_dates.append(target_date)

            if idx < total_days:
                sleep_time = random.uniform(*delay_range)
                logger.info(f" Sleeping for {sleep_time:.2f}s...")
                time.sleep(sleep_time)

        for job in self.jobs:
            if hasattr(job, 'flush'):
                logger.info(f"🔄 Flushing batch job: {job.job_name}")
                try:
                    job.flush()
                except Exception as e:
                    logger.error(f"❌ Flush failed for {job.job_name}: {e}")

        self._print_summary(total_days, success_count, fail_count, skipped_days, failed_dates)

    def _print_summary(self, total, success, fail, skipped, failed_dates: List[date]):
        logger.info("="*30)
        logger.info(" Backfill Summary")
        logger.info(f"Total Date Range: {total} days")
        logger.info(f"Executed Days: {success + fail}")
        logger.info(f"  - Success: {success}")
        logger.info(f"  - Failed: {fail}")

        if failed_dates:
            logger.info("  -> Failed Dates List (Copy to retry):")
            date_str_list = [str(d) for d in failed_dates]
            chunk_size = 5
            for i in range(0, len(date_str_list), chunk_size):
                chunk = date_str_list[i:i + chunk_size]
                logger.info(f"     {', '.join(chunk)}")

        logger.info(f"Skipped Days (No active jobs or deduplicated): {skipped}")
        logger.info("="*30)