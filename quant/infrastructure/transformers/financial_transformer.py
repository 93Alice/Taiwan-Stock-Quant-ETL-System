import logging
from abc import ABC, abstractmethod
from bs4 import BeautifulSoup
from typing import List, Dict, Any, Optional
from datetime import datetime

from core.domain_keys import StockField
from core.utils import clean_number, clean_account_name, get_report_date
from core.account_code_mapper import get_account_mapper

logger = logging.getLogger(__name__)


class ParsingStrategy(ABC):
    """財報解析策略介面"""
    
    @abstractmethod
    def parse(
        self, 
        soup: BeautifulSoup, 
        meta_info: Dict[str, Any]
    ) -> List[Dict[StockField, Any]]:
        """
        解析 HTML 並返回標準化數據
        
        Args:
            soup: BeautifulSoup 物件
            meta_info: 元數據 (company_code, year, season, report_type)
            
        Returns:
            List[Dict[StockField, Any]]: 解析後的數據列表
        """
        pass


class Post2019Strategy(ParsingStrategy):
    """2019年(含)之後的解析策略 - 有官方代號"""
    
    def parse(
        self, 
        soup: BeautifulSoup, 
        meta_info: Dict[str, Any]
    ) -> List[Dict[StockField, Any]]:
        """解析 2019+ 年報表"""
        results = []
        targets = [
            {"type": "BS", "keywords": ["資產負債表", "Balance Sheet"]},
            {"type": "IS", "keywords": ["綜合損益表", "Statement of Comprehensive Income"]},
            {"type": "CF", "keywords": ["現金流量表", "Statements of Cash Flows"]}
        ]

        mapper = get_account_mapper()

        for target in targets:
            table = self._find_table(soup, target["keywords"])
            if table:
                data = self._parse_table_content(
                    table, 
                    target["type"], 
                    meta_info, 
                    mapper
                )
                results.extend(data)
        
        return results

    def _find_table(
        self, 
        soup: BeautifulSoup, 
        keywords: List[str]
    ) -> Optional[BeautifulSoup]:
        """尋找包含關鍵字的表格"""
        tables = soup.find_all("table")
        for table in tables:
            th = table.find("th")
            if th:
                text = th.get_text(strip=True)
                for kw in keywords:
                    if kw in text:
                        return table
        return None

    def _extract_account_name(self, td_element) -> str:
        """從 td 元素中提取中文會計科目名稱"""
        zh_span = td_element.find("span", class_="zh")
        if zh_span:
            return zh_span.get_text(strip=True)
        return td_element.get_text(strip=True)

    def _parse_table_content(
        self, 
        table: BeautifulSoup, 
        sheet_type: str, 
        meta: Dict[str, Any], 
        mapper
    ) -> List[Dict[StockField, Any]]:
        """解析表格內容"""
        rows = table.find_all("tr")
        parsed_data = []
        
        for row in rows:
            tds = row.find_all("td")
            if len(tds) < 3:
                continue
            
            # 官方代號
            official_code = tds[0].get_text(strip=True)
            
            # 中文名稱
            account_name = self._extract_account_name(tds[1])
            
            # 提取金額 (第3個 td)
            val_text = tds[2].get_text(strip=True)
            amount = clean_number(val_text)
            
            if amount is not None and account_name:
                cleaned_name = clean_account_name(account_name)
                
                # 註冊官方代號到映射器
                if official_code and not official_code.startswith("AUTO_"):
                    mapper.register_official_code(
                        official_code, 
                        cleaned_name, 
                        sheet_type
                    )
                    standard_code = official_code
                else:
                    standard_code = mapper.get_standard_code(
                        cleaned_name, 
                        sheet_type
                    )
                
                item = {
                    StockField.COMPANY_CODE: meta['company_code'],
                    StockField.YEAR: meta['year'],
                    StockField.SEASON: meta['season'],
                    StockField.REPORT_TYPE: meta['report_type'],
                    StockField.SHEET_TYPE: sheet_type,
                    StockField.ACCOUNT_CODE: standard_code,
                    StockField.ACCOUNT_NAME: cleaned_name,
                    StockField.AMOUNT: amount,
                    "report_date": get_report_date(meta['year'], meta['season']),
                    "update_time": datetime.now()
                }
                parsed_data.append(item)
        
        return parsed_data


class Pre2019Strategy(ParsingStrategy):
    """2019年之前的解析策略 - 無官方代號"""
    
    def parse(
        self, 
        soup: BeautifulSoup, 
        meta_info: Dict[str, Any]
    ) -> List[Dict[StockField, Any]]:
        """解析 2019 前報表"""
        results = []
        candidates = soup.select("table.hasBorder")
        
        targets = {
            "資產負債表": "BS",
            "綜合損益表": "IS",
            "現金流量表": "CF"
        }

        mapper = get_account_mapper()

        for table in candidates:
            header_text = ""
            th = table.find("th")
            if th:
                header_text = th.get_text(strip=True)
            
            if not any(k in header_text for k in targets):
                for r in table.find_all("tr"):
                    curr_th = r.find("th")
                    if curr_th and "colspan" in curr_th.attrs:
                        header_text = curr_th.get_text(strip=True)
                        break
            
            sheet_type = next(
                (v for k, v in targets.items() if k in header_text), 
                None
            )
            
            if sheet_type:
                data = self._parse_table_content(
                    table, 
                    sheet_type, 
                    meta_info, 
                    mapper
                )
                results.extend(data)
                
        return results

    def _parse_table_content(
        self, 
        table: BeautifulSoup, 
        sheet_type: str, 
        meta: Dict[str, Any], 
        mapper
    ) -> List[Dict[StockField, Any]]:
        """解析表格內容"""
        results = []
        rows = table.find_all("tr")
        
        for row in rows:
            if "tblHead" in row.get("class", []):
                continue
                
            tds = row.find_all("td")
            if len(tds) < 2:
                continue
                
            name_text = tds[0].get_text(strip=True)
            val_text = tds[1].get_text(strip=True)
            
            amount = clean_number(val_text)
            
            if amount is not None and name_text:
                cleaned_name = clean_account_name(name_text)
                
                standard_code = mapper.get_standard_code(
                    cleaned_name, 
                    sheet_type
                )
                
                item = {
                    StockField.COMPANY_CODE: meta['company_code'],
                    StockField.YEAR: meta['year'],
                    StockField.SEASON: meta['season'],
                    StockField.REPORT_TYPE: meta['report_type'],
                    StockField.SHEET_TYPE: sheet_type,
                    StockField.ACCOUNT_CODE: standard_code,
                    StockField.ACCOUNT_NAME: cleaned_name,
                    StockField.AMOUNT: amount,
                    "report_date": get_report_date(meta['year'], meta['season']),
                    "update_time": datetime.now()
                }
                results.append(item)
        
        return results


class FinancialTransformer:
    """
    財務報表數據轉換器
    
    職責:
    1. 解析 HTML (使用策略模式)
    2. 清理與標準化數據
    3. 映射會計科目代號
    4. 返回標準化的數據列表
    
    設計原則: Single Responsibility - 只負責數據轉換
    """

    def __init__(self):
        self.strategies = {
            "post_2019": Post2019Strategy(),
            "pre_2019": Pre2019Strategy()
        }

    def transform(
        self, 
        soup: BeautifulSoup, 
        meta_info: Dict[str, Any]
    ) -> List[Dict[StockField, Any]]:
        """
        轉換 HTML 為標準數據
        
        Args:
            soup: BeautifulSoup 物件
            meta_info: 包含 company_code, year, season, report_type
        """
        if not soup:
            return []

        try:
            year = meta_info.get("year", 0)
            
            if year >= 2019:
                strategy = self.strategies["post_2019"]
            else:
                if "pre_2019" in self.strategies:
                    strategy = self.strategies["pre_2019"]
                else:
                    logger.warning(
                        f"No pre_2019 parser for year={year}, "
                        "fallback to post_2019"
                    )
                    strategy = self.strategies["post_2019"]

            records = strategy.parse(soup, meta_info)
            
            valid_records = self.validate_records(records)
            return valid_records

        except Exception as e:
            logger.error(f"❌ Transform error for {meta_info.get('company_code')}: {e}", exc_info=True)
            return []

    def validate_records(
        self, 
        records: List[Dict[StockField, Any]]
    ) -> List[Dict[StockField, Any]]:
        """
        驗證記錄的完整性
        
        Args:
            records: 待驗證的記錄
            
        Returns:
            List[Dict[StockField, Any]]: 通過驗證的記錄
        """
        valid_records = []
        
        required_fields = [
            StockField.COMPANY_CODE,
            StockField.YEAR,
            StockField.SEASON,
            StockField.ACCOUNT_CODE,
            StockField.ACCOUNT_NAME
        ]
        
        for record in records:
            if all(field in record for field in required_fields):
                if record.get(StockField.AMOUNT) is not None:
                    valid_records.append(record)
                else:
                    logger.debug(
                        f" Record missing amount: "
                        f"{record.get(StockField.ACCOUNT_NAME)}"
                    )
            else:
                logger.debug(" Record missing required fields")
        
        invalid_count = len(records) - len(valid_records)
        if invalid_count > 0:
            logger.warning(f" Filtered out {invalid_count} invalid records")
        
        return valid_records