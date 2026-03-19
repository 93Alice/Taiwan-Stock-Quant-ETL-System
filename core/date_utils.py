import calendar
from datetime import date, timedelta, datetime
from typing import List

class DateRangeGenerator:
    """
    負責生成不同策略下的日期範圍列表
    遵循 SRP: 只負責日期計算，並確保不回傳未來日期
    """

    @staticmethod
    def get_year_range(year: int) -> List[date]:
        """產生指定年份的所有日期"""
        start_date = date(year, 1, 1)
        end_date = date(year, 12, 31)
        return DateRangeGenerator._generate_range(start_date, end_date)

    @staticmethod
    def get_month_range(year: int, month: int) -> List[date]:
        """產生指定年月的單月所有日期"""
        _, last_day = calendar.monthrange(year, month)
        start_date = date(year, month, 1)
        end_date = date(year, month, last_day)
        return DateRangeGenerator._generate_range(start_date, end_date)

    @staticmethod
    def get_day_range(target_date: date) -> List[date]:
        """產生單一日期"""
        return DateRangeGenerator._generate_range(target_date, target_date)

    @staticmethod
    def get_custom_range(start_date: date, end_date: date) -> List[date]:
        """產生自訂範圍日期"""
        if start_date > end_date:
            raise ValueError("Start date must be before or equal to end date")
        return DateRangeGenerator._generate_range(start_date, end_date)

    @staticmethod
    def _generate_range(start: date, end: date) -> List[date]:
        """
        內部 helper: 生成連續日期
        強制過濾：不回傳大於今日(執行當下)的日期
        """
        today = date.today()

        if start > today:
            return []

        effective_end = min(end, today)
        
        delta = (effective_end - start).days
        return [start + timedelta(days=i) for i in range(delta + 1)]

    @staticmethod
    def get_last_month_first_day(current_date: date = None) -> date:
        """
        取得「上個月」的 1 號 (用於月營收資料定位)
        例如: 2023-10-15 -> 2023-09-01
        """
        if current_date is None:
            current_date = date.today()
        
        this_month_first = current_date.replace(day=1)
        last_month_last_day = this_month_first - timedelta(days=1)
        return last_month_last_day.replace(day=1)

    @staticmethod
    def is_weekend(target_date: date) -> bool:
        """判斷是否為週末 (週六=5, 週日=6)"""
        return target_date.weekday() >= 5