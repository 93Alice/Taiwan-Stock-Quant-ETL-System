"""
維運 CLI 統一入口
================

提供維運相關命令列介面。

使用方式:
    python -m scripts.cli.ops_commands init-db
    python -m scripts.cli.ops_commands scheduler
    python -m scripts.cli.ops_commands backfill --interactive
    python -m scripts.cli.ops_commands backfill --year 2024 --month 1
"""

import sys
import argparse

from scripts.ops import init_db, scheduler, backfill


def main():
    """主入口函數"""
    parser = argparse.ArgumentParser(
        description="Operations Command Line Interface",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # 初始化資料庫
  python -m scripts.cli.ops_commands init-db
  
  # 啟動排程器
  python -m scripts.cli.ops_commands scheduler
  
  # 互動式回補
  python -m scripts.cli.ops_commands backfill --interactive
  
  # CLI 回補
  python -m scripts.cli.ops_commands backfill --year 2024 --month 1
  python -m scripts.cli.ops_commands backfill --start-date 2024-01-01 --end-date 2024-01-31
        """
    )
    
    subparsers = parser.add_subparsers(dest='command', help='Operation Task')
    subparsers.required = True
    
    # ============ Init DB ============
    init_parser = subparsers.add_parser('init-db', help='Initialize Database')
    init_parser.set_defaults(func=init_db.main)
    
    # ============ Scheduler ============
    scheduler_parser = subparsers.add_parser('scheduler', help='Start Scheduler')
    scheduler_parser.set_defaults(func=scheduler.main)
    
    # ============ Backfill ============
    backfill_parser = subparsers.add_parser(
        'backfill', 
        help='Data Backfill',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Backfill Examples:
  # Interactive mode (recommended for manual use)
  python -m scripts.cli.ops_commands backfill --interactive
  
  # CLI mode (for automation)
  python -m scripts.cli.ops_commands backfill --year 2024
  python -m scripts.cli.ops_commands backfill --year 2024 --month 1
  python -m scripts.cli.ops_commands backfill --start-date 2024-01-01 --end-date 2024-01-31
  python -m scripts.cli.ops_commands backfill --year 2024 --jobs daily institutional
        """
    )
    
    # 互動模式選項
    backfill_parser.add_argument(
        '--interactive', '-i', 
        action='store_true', 
        help='Use interactive menu interface (recommended for manual operations)'
    )
    
    # CLI 模式選項
    backfill_parser.add_argument(
        '--year', 
        type=int, 
        help='Target year for backfill'
    )
    backfill_parser.add_argument(
        '--month', 
        type=int, 
        help='Target month (1-12) for monthly backfill'
    )
    backfill_parser.add_argument(
        '--start-date', 
        type=str, 
        help='Start date for custom range (YYYY-MM-DD)'
    )
    backfill_parser.add_argument(
        '--end-date', 
        type=str, 
        help='End date for custom range (YYYY-MM-DD)'
    )
    backfill_parser.add_argument(
        '--jobs', 
        type=str, 
        nargs='+', 
        choices=['daily', 'institutional', 'foreign', 'revenue', 'financial', 'holiday'],
        help='Specific jobs to run (default: all jobs)'
    )
    
    backfill_parser.set_defaults(func=backfill.main)
    
    args = parser.parse_args()
    
    args_dict = vars(args)
    func = args_dict.pop('func')
    args_dict.pop('command')
    
    try:
        sys.exit(func(**args_dict))
    except TypeError as e:
        print(f"Error: {e}")
        print(f"Arguments passed: {args_dict}")
        sys.exit(1)


def ops_cli():
    """供外部呼叫的入口"""
    main()


if __name__ == '__main__':
    main()