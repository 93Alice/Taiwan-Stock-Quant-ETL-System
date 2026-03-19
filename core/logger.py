import logging
import os
import sys
from logging.handlers import TimedRotatingFileHandler

def configure_logging(script_name: str, log_dir: str = "logs", level=logging.INFO):
    """
    統一的日誌配置函數
    
    功能：
    1. 自動建立 logs 目錄
    2. 設定 TimedRotatingFileHandler (每日午夜輪替，保留 30 天)
    3. 設定 StreamHandler (輸出至終端機)
    4. 統一 Log 格式
    5. 抑制第三方套件過多的 Log
    
    Args:
        script_name: 用於 Log 檔名的標識 (如 'scheduler', 'backfill')
        log_dir: Log 檔案存放目錄
        level: Log 等級
    """
    if not os.path.exists(log_dir):
        os.makedirs(log_dir)

    log_filename = os.path.join(log_dir, f"{script_name}.log")

    logger = logging.getLogger()
    logger.setLevel(level)
    
    if logger.hasHandlers():
        logger.handlers.clear()

    formatter = logging.Formatter(
        '%(asctime)s - %(name)s - %(levelname)s - %(message)s'
    )

    # 檔案輪替 (每天午夜切換，保留 30 天)
    file_handler = TimedRotatingFileHandler(
        filename=log_filename,
        when="midnight",
        interval=1,
        backupCount=30,
        encoding='utf-8'
    )
    file_handler.setFormatter(formatter)
    file_handler.setLevel(level)

    stream_handler = logging.StreamHandler(sys.stdout)
    stream_handler.setFormatter(formatter)
    stream_handler.setLevel(level)

    logger.addHandler(file_handler)
    logger.addHandler(stream_handler)

    logging.getLogger('apscheduler').setLevel(logging.WARNING)
    logging.getLogger('urllib3').setLevel(logging.WARNING)

    return logger