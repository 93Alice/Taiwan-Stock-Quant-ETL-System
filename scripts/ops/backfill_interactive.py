"""
互動式資料回補介面
==================

提供選單式操作介面，方便使用者進行資料回補。

執行方式:
    python -m scripts.ops.backfill_interactive
    python -m scripts.cli.ops_commands backfill --interactive
"""

import logging
from datetime import datetime, date, timedelta
from typing import List

from core.date_utils import DateRangeGenerator
from core.config.backfill_config  import (
    BACKFILL_JOBS,
    BACKFILL_DEFAULTS,
    BACKFILL_UI_CONFIG,
    get_interactive_job_mapping,
)
from quant.application_layer.backfill_manager import BackfillManager

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class BackfillInteractive:
    """互動式回補介面"""
    
    def __init__(self):
        self.all_jobs = get_interactive_job_mapping()
        
        self.ui_config = BACKFILL_UI_CONFIG
        self.banner_config = self.ui_config["banner"]
        self.steps = self.ui_config["steps"]
        self.date_options = self.ui_config["date_options"]
        self.messages = self.ui_config["messages"]
        self.thresholds = self.ui_config["display_threshold"]
    
    def show_banner(self):
        """顯示歡迎訊息"""
        width = self.banner_config["width"]
        sep = self.banner_config["separator"]
        title = self.banner_config["title"]
        
        print("\n" + sep * width)
        print(" " * ((width - len(title)) // 2) + title)
        print(sep * width)
        print()
    
    def select_jobs(self) -> List:
        """選擇要執行的 Job"""
        print(self.steps["select_jobs"])
        print("-" * self.banner_config["width"])
        
        sorted_jobs = sorted(
            self.all_jobs.items(),
            key=lambda x: BACKFILL_JOBS[self._get_job_key_by_interactive_key(x[0])]["order"]
        )
        
        for key, (name, _) in sorted_jobs:
            job_key = self._get_job_key_by_interactive_key(key)
            description = BACKFILL_JOBS[job_key].get("description", "")
            if description:
                print(f"  [{key}] {name} - {description}")
            else:
                print(f"  [{key}] {name}")
        
        print("  [0] 全選")
        print()
        
        while True:
            choice = input("請選擇（多選用逗號分隔，如: 1,2,3）: ").strip()
            
            if choice == '0':
                return list(job for _, job in self.all_jobs.values())
            
            choices = [c.strip() for c in choice.split(',')]
            
            if all(c in self.all_jobs for c in choices):
                return [self.all_jobs[c][1] for c in choices]
            else:
                print(self.messages["invalid_input"])
    
    def select_date_range(self) -> List[date]:
        """選擇日期範圍"""
        print(f"\n{self.steps['select_dates']}")
        print("-" * self.banner_config["width"])
        
        for key, option in self.date_options.items():
            print(f"  [{key}] {option['name']}")
        print()
        
        while True:
            choice = input("請選擇: ").strip()
            
            try:
                if choice == '1':
                    return [date.today()]
                
                elif choice == '2':
                    days = int(input("請輸入天數: "))
                    if days <= 0:
                        raise ValueError("天數必須大於 0")
                    
                    today = date.today()
                    return [today - timedelta(days=i) for i in range(days)]
                
                elif choice == '3':
                    year_month = input("請輸入年月 (YYYY-MM): ").strip()
                    year, month = map(int, year_month.split('-'))
                    
                    min_year = BACKFILL_DEFAULTS["min_year"]
                    max_year = BACKFILL_DEFAULTS["max_year"]
                    if not (min_year <= year <= max_year):
                        raise ValueError(f"年份必須在 {min_year} ~ {max_year} 之間")
                    
                    return DateRangeGenerator.get_month_range(year, month)
                
                elif choice == '4':
                    year = int(input("請輸入年度 (YYYY): "))
                    
                    min_year = BACKFILL_DEFAULTS["min_year"]
                    max_year = BACKFILL_DEFAULTS["max_year"]
                    if not (min_year <= year <= max_year):
                        raise ValueError(f"年份必須在 {min_year} ~ {max_year} 之間")
                    
                    return DateRangeGenerator.get_year_range(year)
                
                elif choice == '5':
                    start_str = input("請輸入起始日期 (YYYY-MM-DD): ").strip()
                    end_str = input("請輸入結束日期 (YYYY-MM-DD): ").strip()
                    
                    start = datetime.strptime(start_str, "%Y-%m-%d").date()
                    end = datetime.strptime(end_str, "%Y-%m-%d").date()
                    
                    return DateRangeGenerator.get_custom_range(start, end)
                
                else:
                    print(self.messages["invalid_option"])
            
            except ValueError as e:
                print(f"❌ 輸入錯誤: {e}\n")
            except Exception as e:
                print(f"❌ 發生錯誤: {e}\n")
    
    def confirm_execution(self, jobs: List, date_list: List[date]) -> bool:
        """確認執行"""
        print(f"\n{self.steps['confirm']}")
        print("-" * self.banner_config["width"])
        
        print(f"📋 執行任務:")
        if len(jobs) <= self.thresholds["job_list_full"]:
            for job in jobs:
                print(f"   - {job.job_name}")
        else:
            for job in jobs[:3]:
                print(f"   - {job.job_name}")
            print(f"   ... 及其他 {len(jobs) - 3} 個任務")
        
        print(f"\n📅 日期範圍:")
        if len(date_list) <= self.thresholds["date_list_full"]:
            for d in date_list:
                print(f"   - {d}")
        else:
            print(f"   - {date_list[0]} ~ {date_list[-1]} ({len(date_list)} 天)")

        print()
        
        while True:
            confirm = input(self.messages["confirm_prompt"]).strip().lower()
            if confirm in ['y', 'yes', '是']:
                return True
            elif confirm in ['n', 'no', '否']:
                return False
            else:
                print("❌ 請輸入 y 或 n\n")
    
    def execute(self, jobs: List, date_list: List[date]):
        """執行回補"""
        width = self.banner_config["width"]
        sep = self.banner_config["separator"]
        
        print("\n" + sep * width)
        print("🚀 開始執行資料回補")
        print(sep * width)
        
        delay_range = (
            BACKFILL_DEFAULTS["delay_min"],
            BACKFILL_DEFAULTS["delay_max"]
        )
        
        manager = BackfillManager(jobs)
        manager.execute(date_list, delay_range=delay_range)
        
        print("\n" + sep * width)
        print("✅ 回補完成！")
        print(sep * width)
    
    def run(self):
        """主執行流程"""
        self.show_banner()
        
        try:
            # 步驟 1: 選擇 Job
            jobs = self.select_jobs()
            
            # 步驟 2: 選擇日期範圍
            date_list = self.select_date_range()
            
            # 步驟 3: 確認執行
            if not self.confirm_execution(jobs, date_list):
                print(self.messages["cancelled"])
                return 0
            
            # 執行回補
            self.execute(jobs, date_list)
            return 0
            
        except KeyboardInterrupt:
            print(self.messages["interrupted"])
            return 1
        except Exception as e:
            logger.error(f"❌ 執行失敗: {e}", exc_info=True)
            return 1
    
    def _get_job_key_by_interactive_key(self, interactive_key: str) -> str:
        """
        根據互動式 key 反查 job_key
        
        Args:
            interactive_key: 互動式介面的 key (如 '1', '2')
            
        Returns:
            str: job_key (如 'daily', 'institutional')
        """
        for job_key, config in BACKFILL_JOBS.items():
            if config["interactive_key"] == interactive_key:
                return job_key
        return ""


def main():
    """主入口函數"""
    app = BackfillInteractive()
    return app.run()


if __name__ == "__main__":
    import sys
    sys.exit(main())