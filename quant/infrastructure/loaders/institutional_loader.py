import logging
from typing import List, Dict, Any
from sqlalchemy.orm import Session
from sqlalchemy.dialects.postgresql import insert

from quant.data_layer.models.market_data import InstitutionalDaily

logger = logging.getLogger(__name__)


class InstitutionalLoader:
    """
    三大法人數據載入器
    
    職責:
    1. 將清理後的記錄寫入資料庫
    2. 處理 Upsert 邏輯 (Insert or Update)
    3. 批次處理優化
    
    設計原則: Single Responsibility - 只負責資料庫操作
    """

    def load(self, records: List[Dict[str, Any]], session: Session) -> None:
        """
        批次載入數據到資料庫
        
        Args:
            records: 清理後的記錄列表 (key 為 DB column name)
            session: SQLAlchemy Session
            
        Raises:
            Exception: 資料庫操作失敗
        """
        if not records:
            logger.warning(" No records to load")
            return
        
        logger.info(f"💾 Loading {len(records)} records to database...")
        
        try:
            self._upsert_records(records, session)
            session.commit()
            logger.info(f" Successfully loaded {len(records)} records")
            
        except Exception as e:
            session.rollback()
            logger.error(f" Load failed: {e}", exc_info=True)
            raise

    def _upsert_records(self, records: List[Dict[str, Any]], session: Session) -> None:
        """
        執行 Upsert 操作 (PostgreSQL INSERT ... ON CONFLICT DO UPDATE)
        
        Args:
            records: 待寫入的記錄
            session: SQLAlchemy Session
        """
        stmt = insert(InstitutionalDaily).values(records)
        
        update_dict = {
            c.name: c 
            for c in stmt.excluded 
            if c.name not in ['company_code', 'date']
        }
        
        if update_dict:
            stmt = stmt.on_conflict_do_update(
                index_elements=['company_code', 'date'],
                set_=update_dict
            )
        else:
            stmt = stmt.on_conflict_do_nothing(
                index_elements=['company_code', 'date']
            )
        
        session.execute(stmt)
        logger.debug(f"   Upserted {len(records)} records")

    def delete_by_date(self, target_date, session: Session) -> int:
        """
        刪除指定日期的所有記錄 (用於重新匯入)
        
        Args:
            target_date: 目標日期
            session: SQLAlchemy Session
            
        Returns:
            int: 刪除的記錄數量
        """
        try:
            result = session.query(InstitutionalDaily).filter(
                InstitutionalDaily.date == target_date
            ).delete()
            
            session.commit()
            logger.info(f"🗑️ Deleted {result} records for date {target_date}")
            return result
            
        except Exception as e:
            session.rollback()
            logger.error(f" Delete failed: {e}")
            raise