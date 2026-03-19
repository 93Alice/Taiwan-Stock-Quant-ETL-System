import re
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker, Session
from sqlalchemy.exc import SQLAlchemyError
from core.config.db_config  import settings
import logging

logger = logging.getLogger(__name__)


class PostgresClient:
    def __init__(self):
        self._engine = create_engine(
            settings.database_url,
            echo=False,
            pool_pre_ping=True,
            hide_parameters=True
        )
        
        self._session_factory = sessionmaker(bind=self._engine)

    def get_session(self) -> Session:
        """取得新的 Session，使用 context manager 自動管理生命週期"""
        return self._session_factory()

    def check_connection(self):
        """檢查資料庫連線"""
        try:
            with self._engine.connect() as connection:
                connection.execute(text("SELECT 1"))
                logger.info("Successfully connected to PostgreSQL")
                return True
        except SQLAlchemyError as e:
            error_type = type(e).__name__
            
            #  清理錯誤訊息，移除敏感資訊
            error_msg = str(e)
            sanitized_msg = re.sub(
                r'postgresql://[^@]+@',  # 移除 user:password
                'postgresql://***:***@',
                error_msg
            )
            
            logger.error(f" Database connection failed: {error_type}")
            logger.debug(f"Connection error (sanitized): {sanitized_msg}")
            return False



db_client = PostgresClient()