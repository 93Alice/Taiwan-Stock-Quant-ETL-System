import logging
import time
from datetime import datetime, date, timedelta
from typing import List

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.executors.pool import ProcessPoolExecutor, ThreadPoolExecutor
from apscheduler.events import EVENT_JOB_ERROR, EVENT_JOB_MISSED

from quant.application_layer.jobs.daily_market_job import DailyMarketETLJob
from quant.application_layer.jobs.revenue_job import RevenueETLJob
from quant.application_layer.jobs.institutional_job import InstitutionalETLJob
from quant.application_layer.jobs.foreign_holding_job import ForeignHoldingETLJob
from quant.application_layer.jobs.financial_job import FinancialETLJob
from quant.application_layer.jobs.holiday_job import HolidayETLJob 
from quant.application_layer.jobs.research_job import ResearchETLJob

from core.config import scheduler_config as cfg

logger = logging.getLogger(__name__)

# ----------------------------------------------------------------
#  Job Registry (任務註冊表)
#  用於將字串名稱映射回類別，方便多進程 pickle 傳遞
# ----------------------------------------------------------------
JOB_REGISTRY = {
    "DailyMarketETLJob": DailyMarketETLJob,
    "InstitutionalETLJob": InstitutionalETLJob,
    "ForeignHoldingETLJob": ForeignHoldingETLJob,
    "RevenueETLJob": RevenueETLJob,
    "FinancialETLJob": FinancialETLJob,
    "HolidayETLJob": HolidayETLJob,
    "ResearchETLJob": ResearchETLJob,
}

# ----------------------------------------------------------------
#  Worker Function (獨立進程執行入口)
# ----------------------------------------------------------------
def execute_job_process(job_class_name: str, job_type: str, target_date_str: str = None):
    """
    工作進程入口點 (Entry Point for Worker Process)。
    每個任務都會在獨立的 OS Process 中執行，擁有獨立的記憶體與 DB 連線。
    
    :param job_class_name: Job 類別名稱 (字串)
    :param job_type: 任務類型 (用於 logging 或邏輯區分)
    :param target_date_str: 指定執行日期 (ISO format string)，若為 None 則取當下
    """

    logging.basicConfig(
        level=logging.INFO, 
        format='%(asctime)s - [Worker] %(name)s - %(levelname)s - %(message)s'
    )
    worker_logger = logging.getLogger(f"Worker-{job_class_name}")

    try:
        if target_date_str:
            target_date = date.fromisoformat(target_date_str)
        else:
            target_date = datetime.now(cfg.TIMEZONE).date()

        worker_logger.info(f"🚀 [Process Start] Job: {job_class_name} | Target: {target_date}")

        job_class = JOB_REGISTRY.get(job_class_name)
        if not job_class:
            raise ValueError(f"Unknown job class: {job_class_name}")
        
        job_instance = job_class()
        
        max_retries = cfg.MAX_RETRIES
        retry_delay = cfg.RETRY_DELAY_SECONDS

        for attempt in range(1, max_retries + 1):
            try:
                if attempt > 1:
                    worker_logger.info(f"🔄 Retry Attempt {attempt}/{max_retries}...")
                
                result = job_instance.run(target_date)
                
                if result:
                    worker_logger.info(f"✅ [Process Complete] Job {job_class_name} finished successfully.")
                else:
                    worker_logger.warning(f"⚠️ [Process Complete] Job {job_class_name} finished but reported no data/action.")
                
                return 0
            
            except Exception as e:
                worker_logger.error(f"🔥 Error in {job_class_name} (Attempt {attempt}): {e}", exc_info=True)
                
                if attempt < max_retries:
                    worker_logger.info(f"⏳ Waiting {retry_delay} seconds before retry...")
                    time.sleep(retry_delay)
                else:
                    worker_logger.critical(f"❌ Job {job_class_name} failed definitively after {max_retries} attempts.")
                    raise e

    except Exception as critical_e:
        worker_logger.critical(f"💀 Worker Process Crashed: {critical_e}", exc_info=True)
        raise critical_e


class SchedulerManager:
    """
    排程管理器 (Scheduler Manager)

    - 使用 ProcessPoolExecutor 替代 ThreadPoolExecutor
    - 任務提交傳遞 Class Name 字串
    - 讀取 Config 進行策略排程
    """

    def __init__(self):
        self.timezone = cfg.TIMEZONE
        
        job_defaults = {
            'coalesce': True,    
            'max_instances': 3,
            'misfire_grace_time': 3600    # 寬限期 1 小時
        }

        executors = {
            'default': ProcessPoolExecutor(max_workers=cfg.MAX_WORKERS),
            'threadpool': ThreadPoolExecutor(max_workers=1)
        }
        
        self.scheduler = BlockingScheduler(
            job_defaults=job_defaults,
            executors=executors,
            timezone=self.timezone
        )

    def start(self):
        """啟動排程系統"""
        logger.info(f"🚀 Initializing Scheduler Manager (Mode: Multi-Processing, Workers: {cfg.MAX_WORKERS})...")
        
        self.scheduler.add_listener(self._job_listener, EVENT_JOB_ERROR | EVENT_JOB_MISSED)

        self._add_daily_market_jobs()
        self._add_institutional_jobs()
        self._add_foreign_holding_jobs()
        self._add_revenue_jobs()
        self._add_financial_jobs()
        self._add_holiday_jobs() 
        self._add_research_jobs() 

        self.scheduler.print_jobs()
        
        logger.info("✅ Scheduler started. Sub-processes will handle ETL tasks.")
        try:
            self.scheduler.start()
        except (KeyboardInterrupt, SystemExit):
            logger.info("🛑 Scheduler stopped by user.")

    def _job_listener(self, event):
        """監控子進程狀態"""
        if event.exception:
            logger.error(f"⚠️ [Alert] Job {event.job_id} crashed in worker process.")
        else:
            logger.warning(f"⚠️ [Alert] Job {event.job_id} missed execution window!")

    # ----------------------------------------------------------------
    #  Scheduling Helpers
    # ----------------------------------------------------------------

    def _add_job_process(self, time_list: List[str], class_name: str, prefix: str):
        """
        輔助方法：批量添加多進程任務
        """
        for t in time_list:
            h, m = t.split(":")
            # args 傳遞的是字串 (Class Name)，不是物件
            self.scheduler.add_job(
                execute_job_process,
                trigger=CronTrigger(hour=h, minute=m, timezone=self.timezone),
                args=[class_name, "daily", None], 
                name=f"{class_name}_{t}",
                id=f"{prefix}_{h}{m}"
            )

    # ----------------------------------------------------------------
    #  Job Definitions (Reading from Config)
    # ----------------------------------------------------------------

    def _add_daily_market_jobs(self):
        self._add_job_process(
            cfg.SCHEDULE_DAILY_MARKET, 
            "DailyMarketETLJob", 
            cfg.JOB_ID_PREFIXES["daily_market"]
        )

    def _add_institutional_jobs(self):
        self._add_job_process(
            cfg.SCHEDULE_INSTITUTIONAL, 
            "InstitutionalETLJob", 
            cfg.JOB_ID_PREFIXES["institutional"]
        )

    def _add_foreign_holding_jobs(self):
        self._add_job_process(
            cfg.SCHEDULE_FOREIGN_HOLDING, 
            "ForeignHoldingETLJob", 
            cfg.JOB_ID_PREFIXES["foreign_holding"]
        )

    def _add_revenue_jobs(self):
        prefix = cfg.JOB_ID_PREFIXES["revenue"]
        class_name = "RevenueETLJob"
        
        for t in cfg.SCHEDULE_REVENUE_EARLY:
            h, m = t.split(":")
            self.scheduler.add_job(
                execute_job_process,
                trigger=CronTrigger(day='1-15', hour=h, minute=m, timezone=self.timezone),
                args=[class_name, "revenue", None],
                name=f"Revenue_Early_{t}",
                id=f"{prefix}_early_{h}{m}"
            )

        for t in cfg.SCHEDULE_REVENUE_LATE:
            h, m = t.split(":")
            self.scheduler.add_job(
                execute_job_process,
                trigger=CronTrigger(day='16-20', hour=h, minute=m, timezone=self.timezone),
                args=[class_name, "revenue", None],
                name=f"Revenue_Late_{t}",
                id=f"{prefix}_late_{h}{m}"
            )

    def _add_financial_jobs(self):
        prefix = cfg.JOB_ID_PREFIXES["financial"]
        class_name = "FinancialETLJob"
        fin_hour, fin_min = cfg.SCHEDULE_FINANCIAL_TIME.split(":")

        # 1. 常態排程 (Process Pool)
        self.scheduler.add_job(
            execute_job_process,
            trigger=CronTrigger(
                day_of_week=cfg.SCHEDULE_FINANCIAL_REGULAR_DAYS, 
                hour=fin_hour, 
                minute=fin_min, 
                timezone=self.timezone
            ),
            args=[class_name, "financial", None],
            name="Financial_Regular",
            id=f"{prefix}_regular"
        )

        # 2. 密集期檢查 (Main Process Check -> Fork Worker)
        self.scheduler.add_job(
            self._check_and_dispatch_financial_intensive,
            trigger=CronTrigger(hour=fin_hour, minute=fin_min, timezone=self.timezone),
            name="Financial_Intensive_Check",
            id=f"{prefix}_intensive_check",
            executor='threadpool'
        )

    def _add_holiday_jobs(self):
        """
        年度休市行事曆排程
        每年固定月份、日期、時間執行一次 (從 Config 讀取)
        """
        prefix = cfg.JOB_ID_PREFIXES["holiday"]
        class_name = "HolidayETLJob"
        h, m = cfg.SCHEDULE_YEARLY_HOLIDAY_TIME.split(":")

        self.scheduler.add_job(
            execute_job_process,
            trigger=CronTrigger(
                month=cfg.SCHEDULE_YEARLY_HOLIDAY_MONTH,
                day=cfg.SCHEDULE_YEARLY_HOLIDAY_DAY,
                hour=h,
                minute=m,
                timezone=self.timezone
            ),
            args=[class_name, "holiday", None],
            name="Holiday_Yearly",
            id=f"{prefix}_yearly"
        )

    def _add_research_jobs(self):
        self._add_job_process(
            cfg.SCHEDULE_RESEARCH,
            "ResearchETLJob",
            cfg.JOB_ID_PREFIXES["research"]
        )


    def _check_and_dispatch_financial_intensive(self):
        """
        主進程執行：日期檢查
        若為密集期，則 Dispatch 任務給 Worker Queue
        """
        today = date.today()
        year = today.year
        
        deadlines = [date(year, m, d) for m, d in cfg.FINANCIAL_CONFIG["deadlines"]]
        lookback_days = cfg.FINANCIAL_CONFIG["intensive_lookback_days"]
        
        is_intensive = False
        target_deadline = None
        
        for d in deadlines:
            start_window = d - timedelta(days=lookback_days)
            if start_window <= today <= d:
                is_intensive = True
                target_deadline = d
                break
        
        if is_intensive:
            logger.info(f"🔥 [Dispatcher] Intensive period detected (Target: {target_deadline}). Dispatching Financial Job to Process Pool.")
            
            run_time = datetime.now(self.timezone) + timedelta(seconds=2)
            
            self.scheduler.add_job(
                execute_job_process,
                trigger='date',
                run_date=run_time,
                args=["FinancialETLJob", "financial", None],
                name=f"Financial_Intensive_Run_{today}",
                id=f"fin_intensive_run_{today}_{int(time.time())}"
            )
        else:
            logger.info(f"💤 [Dispatcher] No intensive financial job needed today.")