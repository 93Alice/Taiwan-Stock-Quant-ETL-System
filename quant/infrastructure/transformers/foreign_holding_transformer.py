import logging
from typing import Dict, List, Any, Optional
from datetime import datetime, date
from core.domain_keys import StockField
from core.schema_manager import SchemaRegistry
from core.utils import clean_number

logger = logging.getLogger(__name__)

class ForeignHoldingTransformer:
    """
    資料轉換器：將 TWSE 原始 JSON 轉換為標準化的 Dict 列表
    
    Principles:
    1. Dynamic Field Mapping: 不寫死 index，依據 API fields 回傳順序解析
    2. Data Cleaning: 移除逗號、處理空值、轉換型別
    """
    
    TARGET_KEYS = [
        StockField.COMPANY_CODE,
        StockField.ISSUED_SHARES,
        StockField.FOREIGN_AVAILABLE_SHARES,
        StockField.FOREIGN_HELD_SHARES,
        StockField.FOREIGN_AVAILABLE_RATIO,
        StockField.FOREIGN_HOLDING_RATIO,
        StockField.FOREIGN_LIMIT_RATIO,
        StockField.MAINLAND_LIMIT_RATIO
    ]

    def transform(self, raw_data: Dict[str, Any], target_date: date) -> List[Dict[str, Any]]:
        """
        Args:
            raw_data: Crawler 回傳的 JSON (包含 'fields' 和 'data')
            target_date: 資料日期
        """
        if not raw_data or "fields" not in raw_data or "data" not in raw_data:
            return []

        api_fields = raw_data["fields"]
        rows = raw_data["data"]
        
        field_index_map = self._build_field_map(api_fields)
        
        transformed_data = []
        
        for row in rows:
            try:
                record = self._process_row(row, field_index_map, target_date)
                if record:
                    transformed_data.append(record)
            except Exception as e:
                company = row[0] if len(row) > 0 else "Unknown"
                logger.warning(f"Failed to parse row for {company}: {e}")
                continue
                
        return transformed_data

    def _build_field_map(self, api_fields: List[str]) -> Dict[StockField, int]:
        """
        掃描 API 回傳的欄位名稱，對照 SchemaRegistry 找出對應的 Index
        """
        mapping = {}
        
        api_field_lookup = {name.strip(): idx for idx, name in enumerate(api_fields)}
        
        for key in self.TARGET_KEYS:
            meta = SchemaRegistry.get(key)
            if not meta:
                continue
            
            found_idx = -1
            for zh_name in meta.zh_names:
                if zh_name in api_field_lookup:
                    found_idx = api_field_lookup[zh_name]
                    break
            
            if found_idx != -1:
                mapping[key] = found_idx
            else:
                logger.debug(f" API response missing field for key: {key} (Expected: {meta.zh_names})")
        
        return mapping

    def _process_row(self, row: List[str], mapping: Dict[StockField, int], target_date: date) -> Optional[Dict[str, Any]]:
        """處理單列資料"""
        
        if StockField.COMPANY_CODE not in mapping:
            return None
            
        code_idx = mapping[StockField.COMPANY_CODE]
        company_code = row[code_idx].strip()
        
        if len(company_code) > 6: 
            return None

        result = {
            "company_code": company_code,
            "date": target_date
        }
        
        for key, idx in mapping.items():
            if key == StockField.COMPANY_CODE:
                continue
                
            raw_val = row[idx]
            meta = SchemaRegistry.get(key)
            
            clean_val = clean_number(raw_val)
            
            result[meta.db_column] = clean_val
            
        return result