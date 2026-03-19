import logging
from typing import List, Dict, Any
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from quant.infrastructure.database.postgres_client import db_client
from quant.data_layer.models.market_data import ForeignHolding

logger = logging.getLogger(__name__)

class ForeignHoldingLoader:
    """
    資料載入器：負責將清洗後的資料寫入資料庫
    策略: Upsert (Insert on Conflict Do Update)
    """
    
    def load(self, data: List[Dict[str, Any]]):
        if not data:
            logger.info("No data to load.")
            return

        session = db_client.get_session()
        try:
            self._bulk_upsert(session, data)
            session.commit()
            logger.info(f" Successfully loaded {len(data)} records to DB.")
        except Exception as e:
            session.rollback()
            logger.error(f" Database load error: {e}")
            raise
        finally:
            session.close()

    def _bulk_upsert(self, session: Session, data: List[Dict[str, Any]]):
        """
        使用 PostgreSQL 的 insert().on_conflict_do_update()
        """
        stmt = insert(ForeignHolding).values(data)
        
        update_cols = {
            col.name: col 
            for col in stmt.excluded 
            if col.name not in ['company_code', 'date']
        }
        
        if not update_cols:
            return

        on_conflict_stmt = stmt.on_conflict_do_update(
            index_elements=['company_code', 'date'],
            set_=update_cols
        )
        
        session.execute(on_conflict_stmt)