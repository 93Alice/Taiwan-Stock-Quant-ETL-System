"""
ETL CLI 統一入口
===============

提供所有 ETL 任務的命令列介面。

使用方式:
    python -m scripts.cli.etl_commands daily-market --date 2024-01-01
    python -m scripts.cli.etl_commands financial --code 2330 --year 2023 --season 2
    python -m scripts.cli.etl_commands revenue --year 2024 --month 1
"""

import sys
import argparse
from datetime import datetime, date

from scripts.etl import daily_market, financial, foreign_holding, institutional, revenue, holiday


def parse_date(date_str: str) -> date:
    """解析日期字串"""
    try:
        return datetime.strptime(date_str, "%Y-%m-%d").date()
    except ValueError:
        raise argparse.ArgumentTypeError(f"Invalid date format: {date_str}. Use YYYY-MM-DD")


def main():
    """主入口函數"""
    parser = argparse.ArgumentParser(
        description="ETL Command Line Interface",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # 執行每日盤後資料
  python -m scripts.cli.etl_commands daily-market --date 2024-01-01
  
  # 執行財報資料
  python -m scripts.cli.etl_commands financial --code 2330 --year 2023 --season 2
  
  # 執行月營收
  python -m scripts.cli.etl_commands revenue --year 2024 --month 1
  
  # 執行三大法人
  python -m scripts.cli.etl_commands institutional --today
  
  # 執行外資持股
  python -m scripts.cli.etl_commands foreign-holding --days 5
  
# 執行市場開休市日期
  python -m scripts.cli.etl_commands holiday --year 2024  
        """
    )
    
    subparsers = parser.add_subparsers(dest='command', help='ETL Task')
    subparsers.required = True
    
    # ============ Daily Market ============
    daily_parser = subparsers.add_parser('daily-market', help='Daily Market Data ETL')
    daily_parser.add_argument('--date', type=parse_date, help='Target date (YYYY-MM-DD)')
    daily_parser.add_argument('--days', type=int, default=1, help='Run for last N days')
    daily_parser.set_defaults(func=daily_market.main)
    
    # ============ Financial ============
    financial_parser = subparsers.add_parser('financial', help='Financial Statement ETL')
    financial_parser.add_argument('--code', type=str, required=True, help='Company Code (e.g., 2330)')
    financial_parser.add_argument('--year', type=int, default=datetime.now().year, help='Target Year')
    financial_parser.add_argument('--season', type=int, required=True, choices=[1, 2, 3, 4], help='Season (1-4)')
    financial_parser.add_argument('--type', type=str, choices=['A', 'C'], default='C', help='Report Type')
    financial_parser.set_defaults(func=financial.main)
    
    # ============ Foreign Holding ============
    foreign_parser = subparsers.add_parser('foreign-holding', help='Foreign Holding ETL')
    foreign_parser.add_argument('--date', type=parse_date, help='Target date (YYYY-MM-DD)')
    foreign_parser.add_argument('--days', type=int, default=1, help='Run for last N days')
    foreign_parser.set_defaults(func=foreign_holding.main)
    
    # ============ Institutional ============
    inst_parser = subparsers.add_parser('institutional', help='Institutional Trading ETL')
    inst_parser.add_argument('--start-date', type=parse_date, help='Start date (YYYY-MM-DD)')
    inst_parser.add_argument('--end-date', type=parse_date, help='End date (YYYY-MM-DD)')
    inst_parser.add_argument('--days', type=int, default=1, help='Number of days to backfill')
    inst_parser.add_argument('--today', action='store_true', help='Run for today only')
    inst_parser.set_defaults(func=institutional.main)
    
    # ============ Revenue ============
    revenue_parser = subparsers.add_parser('revenue', help='Monthly Revenue ETL')
    revenue_parser.add_argument('--year', type=int, default=datetime.now().year, help='Target year')
    revenue_parser.add_argument('--month', type=int, default=datetime.now().month - 1, help='Target month')
    revenue_parser.add_argument('--backfill', action='store_true', help='Run batch for entire year')
    revenue_parser.add_argument('--start-month', type=int, default=1, help='Start month for batch')
    revenue_parser.add_argument('--end-month', type=int, default=12, help='End month for batch')
    revenue_parser.add_argument('--force', action='store_true', help='Force re-download')
    revenue_parser.set_defaults(func=revenue.main)
    
    # ============ Holiday ============
    holiday_parser = subparsers.add_parser('holiday', help='Holiday Schedule Calendar ETL')
    holiday_parser.add_argument('--year', type=int, default=datetime.now().year, help='Target year')
    holiday_parser.set_defaults(func=holiday.main)    
    
    args = parser.parse_args()
    
    args_dict = vars(args)
    func = args_dict.pop('func')
    args_dict.pop('command')
    
    sys.exit(func(**args_dict))


def etl_cli():
    """供外部呼叫的入口"""
    main()


if __name__ == '__main__':
    main()
