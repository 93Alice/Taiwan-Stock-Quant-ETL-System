import logging
from typing import List, Dict, Any, Optional
from datetime import date

from core.domain_keys import StockField
from core.schema_manager import SchemaRegistry
from core.utils import clean_number

logger = logging.getLogger(__name__)


class InstitutionalTransformer:
    """
    三大法人數據轉換器
    
    職責:
    1. 將 Domain Key Dict 轉換為 DB Column Dict
    2. 清理數值欄位 (去除逗號、處理負數)
    3. 驗證必要欄位
    4. 注入日期維度
    
    設計原則: Single Responsibility - 只負責數據轉換
    """

    def transform(
        self, 
        raw_records: List[Dict[StockField, Any]], 
        data_date: date
    ) -> List[Dict[str, Any]]:
        """
        轉換原始記錄為資料庫格式
        
        Args:
            raw_records: 爬蟲返回的原始數據 (key 為 StockField)
            data_date: 數據所屬日期
            
        Returns:
            List[Dict[str, Any]]: 清理後的記錄 (key 為 DB column name)
        """
        if not raw_records:
            logger.warning(" No records to transform")
            return []
        
        logger.info(f" Transforming {len(raw_records)} records for {data_date}")
        
        cleaned_records = []
        error_count = 0
        
        for raw_row in raw_records:
            try:
                record = self._transform_single_record(raw_row, data_date)
                if record:
                    cleaned_records.append(record)
                else:
                    error_count += 1
            except Exception as e:
                logger.error(
                    f" Error transforming row {raw_row.get(StockField.COMPANY_CODE, 'Unknown')}: {e}"
                )
                error_count += 1
        
        if error_count > 0:
            logger.warning(f" {error_count} records failed transformation")
        
        logger.info(f" Successfully transformed {len(cleaned_records)} records")
        return cleaned_records

    def _transform_single_record(
        self, 
        row: Dict[StockField, Any], 
        data_date: date
    ) -> Optional[Dict[str, Any]]:
        """
        轉換單筆記錄
        
        Args:
            row: 原始記錄 (key 為 StockField)
            data_date: 數據日期
            
        Returns:
            Dict[str, Any]: 轉換後的記錄 (key 為 DB column name)
            若驗證失敗則返回 None
        """
        if StockField.COMPANY_CODE not in row:
            logger.debug(" Missing company_code, skipping record")
            return None
        
        db_col_map = {
            k: SchemaRegistry.get_col_name(k) 
            for k in row.keys() 
            if k in SchemaRegistry._registry
        }
        
        transformed = {}
        
        transformed['company_code'] = str(row[StockField.COMPANY_CODE]).strip()
        transformed['date'] = data_date
        
        for field, value in row.items():
            if field in [StockField.COMPANY_CODE, StockField.COMPANY_NAME]:
                continue
            
            db_col = db_col_map.get(field)
            if not db_col:
                continue
            
            if isinstance(value, str):
                clean_val = clean_number(value)
            else:
                clean_val = value
            
            transformed[db_col] = clean_val
        
        return transformed

    def validate_records(self, records: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        驗證記錄的完整性
        
        Args:
            records: 待驗證的記錄
            
        Returns:
            List[Dict[str, Any]]: 通過驗證的記錄
        """
        valid_records = []
        
        for record in records:
            if not record.get('company_code'):
                logger.debug(" Record missing company_code")
                continue
            
            if not record.get('date'):
                logger.debug(" Record missing date")
                continue
            
            valid_records.append(record)
        
        invalid_count = len(records) - len(valid_records)
        if invalid_count > 0:
            logger.warning(f" Filtered out {invalid_count} invalid records")
        
        return valid_records
    