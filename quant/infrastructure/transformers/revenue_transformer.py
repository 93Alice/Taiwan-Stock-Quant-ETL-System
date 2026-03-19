import os
import logging
import pandas as pd
from io import StringIO
from typing import Dict

from core.domain_keys import StockField
from core.utils import clean_number

logger = logging.getLogger(__name__)


class MOPSRevenueTransformer:
    """
    MOPS 月營收數據轉換器
    
    職責:
    1. 讀取原始 CSV 檔案
    2. 清理與標準化數據
    3. 返回標準化的 DataFrame
    
    設計原則: Single Responsibility - 只負責數據轉換
    """

    COL_MAPPING = {
        "公司代號": StockField.COMPANY_CODE.value,
        "公司名稱": StockField.COMPANY_NAME.value,
        "產業別": StockField.INDUSTRY_CATEGORY.value,
        "營業收入-當月營收": StockField.REVENUE_CURRENT.value,
        "營業收入-上月營收": StockField.REVENUE_LAST_MONTH.value,
        "營業收入-去年當月營收": StockField.REVENUE_LAST_YEAR_MONTH.value,
        "營業收入-上月比較增減(%)": StockField.MOM_GROWTH.value,
        "營業收入-去年同月增減(%)": StockField.YOY_GROWTH.value,
        "累計營業收入-當月累計營收": StockField.CUMULATIVE_REVENUE_CURRENT.value,
        "累計營業收入-去年累計營收": StockField.CUMULATIVE_REVENUE_LAST.value,
        "累計營業收入-前期比較增減(%)": StockField.CUMULATIVE_YOY_GROWTH.value,
        "備註": StockField.NOTES.value
    }

    def transform(self, file_path: str, year: int, month: int) -> pd.DataFrame:
        """
        轉換原始 CSV 為標準化 DataFrame
        
        Args:
            file_path: 原始 CSV 檔案路徑
            year: 西元年
            month: 月份
            
        Returns:
            pd.DataFrame: 清理後的數據
            
        Raises:
            FileNotFoundError: 檔案不存在
            ValueError: 數據格式錯誤
        """
        if not file_path or not os.path.exists(file_path):
            raise FileNotFoundError(f"File not found: {file_path}")

        logger.info(f"🧹 Transforming data from: {file_path}")

        df = self._load_csv(file_path)
        
        df = self._normalize_columns(df)
        df = self._filter_valid_rows(df)
        df = self._add_time_dimensions(df, year, month)
        df = self._clean_numeric_columns(df)
        df = self._handle_null_values(df)

        logger.info(f" Transformed {len(df)} records")
        return df

    def _load_csv(self, file_path: str) -> pd.DataFrame:
        """讀取 CSV 檔案並解碼"""
        with open(file_path, 'rb') as f:
            raw_content = f.read()

        decoded_text = self._decode_content(raw_content)
        df = pd.read_csv(StringIO(decoded_text))
        
        logger.debug(f" Original columns: {list(df.columns)}")
        logger.debug(f" Raw data sample:\n{df.head(3)}")
        
        return df

    def _normalize_columns(self, df: pd.DataFrame) -> pd.DataFrame:
        """標準化欄位名稱 (移除空白、換行)"""
        normalized_mapping = {
            key.replace(" ", "").replace("\n", ""): value 
            for key, value in self.COL_MAPPING.items()
        }
        
        new_columns = {}
        for col in df.columns:
            col_clean = str(col).replace(" ", "").replace("\n", "")
            if col_clean in normalized_mapping:
                new_columns[col] = normalized_mapping[col_clean]
        
        df = df.rename(columns=new_columns)
        logger.debug(f"📝 Renamed columns: {new_columns}")
        
        return df

    def _filter_valid_rows(self, df: pd.DataFrame) -> pd.DataFrame:
        """過濾無效資料列"""
        if StockField.COMPANY_CODE.value not in df.columns:
            raise ValueError("Missing required column: company_code")
        
        original_count = len(df)
        
        df = df[df[StockField.COMPANY_CODE.value].astype(str).str.match(r'^\d{4}$')]
        
        filtered_count = original_count - len(df)
        if filtered_count > 0:
            logger.info(f"🗑️ Filtered out {filtered_count} invalid rows")
        
        return df

    def _add_time_dimensions(self, df: pd.DataFrame, year: int, month: int) -> pd.DataFrame:
        """注入時間維度"""
        df[StockField.YEAR.value] = year
        df[StockField.MONTH.value] = month
        return df

    def _clean_numeric_columns(self, df: pd.DataFrame) -> pd.DataFrame:
        """清理數值欄位 (移除逗號、處理負數)"""
        numeric_cols = [
            StockField.REVENUE_CURRENT.value,
            StockField.REVENUE_LAST_MONTH.value,
            StockField.REVENUE_LAST_YEAR_MONTH.value,
            StockField.MOM_GROWTH.value,
            StockField.YOY_GROWTH.value,
            StockField.CUMULATIVE_REVENUE_CURRENT.value,
            StockField.CUMULATIVE_REVENUE_LAST.value,
            StockField.CUMULATIVE_YOY_GROWTH.value
        ]

        for col in numeric_cols:
            if col in df.columns:
                df[col] = df[col].astype(str).apply(clean_number)
        
        return df

    def _handle_null_values(self, df: pd.DataFrame) -> pd.DataFrame:
        """處理 NaN 值 (轉為 None,SQLAlchemy friendly)"""
        return df.where(pd.notnull(df), None)

    def _decode_content(self, raw_content: bytes) -> str:
        """解碼 (同爬蟲邏輯)"""
        try:
            decoded_text = raw_content.decode('utf-8')
            if decoded_text.count('�') > 10:
                raise UnicodeDecodeError("utf-8", raw_content, 0, 1, "Too many replacement chars")
            return decoded_text
        except UnicodeDecodeError:
            pass

        try:
            return raw_content.decode('big5')
        except UnicodeDecodeError:
            pass

        return raw_content.decode('big5', errors='ignore')