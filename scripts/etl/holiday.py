import logging
from datetime import date
from quant.application_layer.jobs.holiday_job import HolidayETLJob
from core.logger import configure_logging

def main(year: int = None, **kwargs):
    """
    執行市場開休市日期 ETL
    
    Args:
        year: 指定年份
    """
    logger = configure_logging("etl_holiday")
    
    if year is None:
        year = date.today().year
        
    logger.info(f"Starting Holiday ETL for Year: {year}")
    
    try:
        job = HolidayETLJob()
        job.run(year=year)
        logger.info("Holiday ETL completed.")
        return 0
    except Exception as e:
        logger.error(f"Holiday ETL failed: {e}", exc_info=True)
        return 1

if __name__ == "__main__":
    main()