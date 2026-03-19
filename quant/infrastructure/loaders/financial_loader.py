import logging
from typing import List, Dict, Any
from collections import defaultdict
from sqlalchemy.orm import Session
from sqlalchemy.dialects.postgresql import insert

from core.domain_keys import StockField
from core.schema_manager import SchemaRegistry
from quant.data_layer.models.market_data import (
    FinancialStatement, 
    FinancialAccountDef
)

logger = logging.getLogger(__name__)


class FinancialLoader:
    """
    財務報表數據載入器
    
    職責:
    1. 將 Domain Key 數據轉換為 DB Column 格式
    2. 維護會計科目定義表
    3. 寫入財報事實表
    4. 處理 Upsert 邏輯
    
    設計原則: Single Responsibility - 只負責資料庫操作
    """

    def load(
        self, 
        records: List[Dict[StockField, Any]], 
        session: Session
    ) -> None:
        """
        批次載入數據到資料庫
        
        Args:
            records: 標準化的記錄列表 (key 為 StockField)
            session: SQLAlchemy Session
            
        Raises:
            Exception: 資料庫操作失敗
        """
        if not records:
            logger.warning(" No records to load")
            return
        
        logger.info(f"💾 Loading {len(records)} records to database...")
        
        try:
            # Step 1: 轉換為 DB 格式
            db_records = self._convert_to_db_format(records)
            
            # Step 2: 去重 (避免同一批次內的重複)
            db_records = self._deduplicate_records(db_records)
            
            # Step 3: 維護會計科目定義表
            self._maintain_account_definitions(db_records, session)
            
            # Step 4: 寫入財報事實表
            self._upsert_financial_statements(db_records, session)
            
            session.commit()
            logger.info(" Data loaded successfully")
            
        except Exception as e:
            session.rollback()
            logger.error(f" Load failed: {e}", exc_info=True)
            raise

    def _convert_to_db_format(
        self, 
        records: List[Dict[StockField, Any]]
    ) -> List[Dict[str, Any]]:
        """
        將 Domain Key 格式轉換為 DB Column 格式
        
        Args:
            records: Domain Key 格式的記錄
            
        Returns:
            List[Dict[str, Any]]: DB Column 格式的記錄
        """
        db_records = []
        
        for record in records:
            db_record = {}
            
            # 映射 StockField -> DB Column
            for field, value in record.items():
                if isinstance(field, StockField):
                    if field in SchemaRegistry._registry:
                        col_name = SchemaRegistry.get_col_name(field)
                        db_record[col_name] = value
                    else:
                        db_record[field.value] = value
                else:
                    db_record[field] = value
            
            db_records.append(db_record)
        
        return db_records

    def _deduplicate_records(
        self, 
        records: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """
        去除重複記錄 (基於 Primary Key)
        
        Args:
            records: 待去重的記錄
            
        Returns:
            List[Dict[str, Any]]: 去重後的記錄
        """
        pk_fields = ('company_code', 'year', 'season', 'report_type', 'account_code')
        
        seen = set()
        deduped = []
        duplicate_count = 0
        
        for record in records:
            pk = tuple(record.get(field) for field in pk_fields)
            
            if pk not in seen:
                seen.add(pk)
                deduped.append(record)
            else:
                duplicate_count += 1
        
        if duplicate_count > 0:
            logger.warning(f" Removed {duplicate_count} duplicate records")
        
        return deduped

    def _maintain_account_definitions(
        self, 
        records: List[Dict[str, Any]], 
        session: Session
    ) -> None:
        """
        維護會計科目定義表 (Reference Table)
        
        從財報數據中提取會計科目定義並更新到 financial_account_defs
        
        Args:
            records: 財報記錄
            session: SQLAlchemy Session
        """
        code_to_names = defaultdict(list)
        
        for record in records:
            code = record.get('account_code')
            name_zh = record.get('account_name')
            sheet_type = record.get('sheet_type')
            
            if code and name_zh:
                code_to_names[code].append({
                    'name': name_zh,
                    'sheet_type': sheet_type
                })
        
        account_defs = []
        for code, names in code_to_names.items():
            best = max(names, key=lambda x: len(x['name']))
            account_defs.append({
                'account_code': code,
                'account_name_zh': best['name'],
                'sheet_type': best['sheet_type']
            })
        
        if not account_defs:
            return
        
        # Upsert 到會計科目定義表
        stmt = insert(FinancialAccountDef).values(account_defs)
        
        # 如果科目代號已存在,更新名稱和類型
        upsert_stmt = stmt.on_conflict_do_update(
            index_elements=['account_code'],
            set_={
                'account_name_zh': stmt.excluded.account_name_zh,
                'sheet_type': stmt.excluded.sheet_type
            }
        )
        
        session.execute(upsert_stmt)
        logger.info(f"    Updated {len(account_defs)} account definitions")

    def _upsert_financial_statements(
        self, 
        records: List[Dict[str, Any]], 
        session: Session
    ) -> None:
        """
        批次寫入財報事實表
        
        Args:
            records: 待寫入的記錄
            session: SQLAlchemy Session
        """
        if not records:
            logger.warning(" No financial statement records to insert")
            return
        
        logger.info(f"   💾 Upserting {len(records)} financial statements...")
        
        stmt = insert(FinancialStatement).values(records)
        
        update_dict = {
            "amount": stmt.excluded.amount,
            "account_name": stmt.excluded.account_name,
            "update_time": stmt.excluded.update_time
        }
        
        upsert_stmt = stmt.on_conflict_do_update(
            index_elements=[
                'company_code', 
                'year', 
                'season', 
                'report_type', 
                'account_code'
            ],
            set_=update_dict
        )
        
        session.execute(upsert_stmt)
        logger.info(f"    Upserted {len(records)} records")

    def delete_by_period(
        self, 
        company_code: str,
        year: int,
        season: int,
        report_type: str,
        session: Session
    ) -> int:
        """
        刪除指定期間的所有記錄 (用於重新匯入)
        
        Args:
            company_code: 公司代號
            year: 西元年
            season: 季度
            report_type: 報表類型
            session: SQLAlchemy Session
            
        Returns:
            int: 刪除的記錄數量
        """
        try:
            result = session.query(FinancialStatement).filter(
                FinancialStatement.company_code == company_code,
                FinancialStatement.year == year,
                FinancialStatement.season == season,
                FinancialStatement.report_type == report_type
            ).delete()
            
            session.commit()
            logger.info(
                f"🗑️ Deleted {result} records for "
                f"{company_code} Y{year}Q{season} ({report_type})"
            )
            return result
            
        except Exception as e:
            session.rollback()
            logger.error(f" Delete failed: {e}")
            raise