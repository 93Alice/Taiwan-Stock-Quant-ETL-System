import logging
from typing import List, Dict, Any
from sqlalchemy.orm import Session
from sqlalchemy.dialects.postgresql import insert

from quant.data_layer.models.market_data import MarketHoliday
from quant.infrastructure.database.postgres_client import db_client

logger = logging.getLogger(__name__)

class HolidayLoader:
    """
    休市資料載入器
    
    職責:
    1. 將清洗後的資料寫入 trading_calendar 資料表
    2. 使用 Upsert 避免重複
    
    策略: Upsert (Insert on Conflict Do Update)
    """
    
    def load(self, data: List[Dict[str, Any]]):
        """
        載入休市資料到資料庫
        
        Args:
            data: 轉換後的休市資料列表
        """
        if not data:
            logger.info("No holiday data to load.")
            return

        session = db_client.get_session()
        try:
            self._bulk_upsert(session, data)
            session.commit()
            logger.info(f"✅ Successfully loaded {len(data)} days of holiday data to DB.")
        except Exception as e:
            session.rollback()
            logger.error(f"❌ Database load error: {e}")
            raise
        finally:
            session.close()

    def _bulk_upsert(self, session: Session, data: List[Dict[str, Any]]):
        """
        使用 PostgreSQL 的 insert().on_conflict_do_update()
        批次寫入並處理衝突
        
        Args:
            session: SQLAlchemy Session
            data: 要寫入的資料列表
        """
        stmt = insert(MarketHoliday).values(data)
        
        update_cols = {
            col.name: col 
            for col in stmt.excluded 
            if col.name not in ['date']
        }
        
        if not update_cols:
            logger.warning("No columns to update in upsert operation.")
            return

        on_conflict_stmt = stmt.on_conflict_do_update(
            index_elements=['date'],
            set_=update_cols
        )
        
        session.execute(on_conflict_stmt)