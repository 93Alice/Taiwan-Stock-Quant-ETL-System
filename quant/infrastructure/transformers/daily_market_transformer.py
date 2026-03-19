import re
import logging
from typing import List, Dict, Any, Tuple
from datetime import date
from core.utils import clean_number
from quant.data_layer.models.market_data import (
    DailyQuote, MarketIndex, DailyMarketStat, DailyMarketBreadth
)

logger = logging.getLogger(__name__)

class DailyMarketTransformer:
    """
    負責解析 TWSE MI_INDEX JSON 資料，並轉換為 ORM Models
    """
    
    def transform(self, raw_data: Dict[str, Any], target_date: date) -> Dict[str, List[Any]]:
        """
        主轉換入口
        Returns:
            Dict containing lists of 'quotes', 'indices', 'stats', 'breadth'
        """
        if not raw_data or "tables" not in raw_data:
            return {}

        tables = raw_data["tables"]
        result = {
            "quotes": [],
            "indices": [],
            "stats": [],
            "breadth": []
        }

        for table in tables:
            title = table.get("title", "")
            
            if "每日收盤行情" in title:
                result["quotes"].extend(self._parse_quotes(table, target_date))
            
            elif "指數" in title and "fields" in table:
                 result["indices"].extend(self._parse_indices(table, target_date))

            elif "大盤統計資訊" in title:
                stat = self._parse_market_stats(table, target_date)
                if stat:
                    result["stats"].append(stat)
            elif "漲跌證券數合計" in title:
                result["breadth"].extend(self._parse_breadth(table, target_date))
        
        return result

    def _parse_quotes(self, table: Dict, target_date: date) -> List[DailyQuote]:
        data = table.get("data", [])
        quotes = []
        
        # 欄位索引 mapping (基於 API 順序)
        # 0: 代號, 1: 名稱, 2: 成交股數, 3: 成交筆數, 4: 成交金額, 
        # 5: 開盤, 6: 最高, 7: 最低, 8: 收盤
        # 9: 漲跌(+/-), 10: 漲跌價差
        # 11: 最後揭示買價, 12: 最後揭示買量, 13: 最後揭示賣價, 14: 最後揭示賣量
        # 15: 本益比
        
        for row in data:
            if len(row) < 16:
                continue
            try:
                # 處理漲跌
                sign_html = row[9]
                change_val_str = row[10]
                price_change = self._parse_price_change(sign_html, change_val_str)
                
                # 計算漲跌百分比
                close_price = clean_number(row[8])
                percent = 0.0
                if close_price and price_change is not None:
                     # 前一日收盤 = close - change
                     # percent = change / prev_close * 100
                     prev_close = close_price - price_change
                     if prev_close != 0:
                         percent = round((price_change / prev_close) * 100, 2)

                quotes.append(DailyQuote(
                    company_code=row[0],
                    date=target_date,
                    trade_volume=clean_number(row[2]),
                    transaction_count=clean_number(row[3]), 
                    trade_value=clean_number(row[4]),
                    open_price=clean_number(row[5]),
                    high_price=clean_number(row[6]),
                    low_price=clean_number(row[7]),
                    close_price=close_price,
                    price_change=price_change,
                    change_percent=percent, # 存入計算後的百分比
                    
                    # BBO
                    best_bid_price=clean_number(row[11]),
                    best_bid_vol=clean_number(row[12]),
                    best_ask_price=clean_number(row[13]),
                    best_ask_vol=clean_number(row[14]),
                    
                    pe_ratio=clean_number(row[15])
                ))
            except Exception as e:
                logger.debug(f"Error parsing quote row {row[0]}: {e}")
                continue
        return quotes

    def _parse_indices(self, table: Dict, target_date: date) -> List[MarketIndex]:       
        data = table.get("data", [])
        indices = []
        for row in data:
            try:
                # row[0]: 指數名稱
                # row[1]: 收盤指數
                # row[2]: 漲跌符號
                # row[3]: 漲跌點數
                # row[4]: 漲跌百分比(%)

                name = row[0]
                value = clean_number(row[1])
                change = self._parse_price_change(row[2], row[3])
                percent = clean_number(row[4])
                
                indices.append(MarketIndex(
                    index_name=name,
                    date=target_date,
                    index_value=value,
                    index_change=change,
                    change_percent=percent
                ))
            except Exception:
                continue
        return indices

    def _parse_market_stats(self, table: Dict, target_date: date) -> DailyMarketStat:
        data = table.get("data", [])
        # 尋找 "總計" 或 "Total" 的行
        # 格式: [類型, 成交金額, 成交股數, 成交筆數]  

        total_row = next((r for r in data if "總計" in r[0]), None)
        if total_row:
            return DailyMarketStat(
                date=target_date,
                total_trade_value=clean_number(total_row[1]),
                total_trade_volume=clean_number(total_row[2]),
                total_transactions=clean_number(total_row[3])
            )
        return None

    def _parse_breadth(self, table: Dict[str, Any], target_date: date) -> List[DailyMarketBreadth]:
        """
        解析「漲跌證券數合計」表
        Data format: ["上漲(漲停)", "7,165(144)", "450(27)"]
                     Index 0: 類型
                     Index 1: 整體市場
                     Index 2: 股票
        """
        data = table.get("data", [])
        breadth_list = []
        
        # 定義欄位名稱對應 (配合 API 回傳順序)
        categories = ["整體市場", "股票"] # index 1, index 2

        for row in data:
            try:
                raw_type = row[0] # e.g., "上漲(漲停)"
                
                # 遍歷 index 1 (整體市場) 和 index 2 (股票)
                for i, category_name in enumerate(categories, start=1):
                    if len(row) <= i:
                        continue
                        
                    raw_val = row[i]  # e.g. "7,165(144)" 或 "450(27)"
                    total = 0
                    limit = 0
                    
                    # Regex 提取: 數字(數字)
                    # 支援格式: "123", "123(45)", "--"
                    match = re.search(r"([\d,]+)(?:\(([\d,]+)\))?", raw_val)
                    
                    if match:
                        total_str = match.group(1)
                        limit_str = match.group(2)
                        
                        total = int(clean_number(total_str) or 0)
                        if limit_str:
                            limit = int(clean_number(limit_str) or 0)
                    
                    breadth_list.append(DailyMarketBreadth(
                        date=target_date,
                        breadth_type=raw_type,
                        category=category_name, # 填入 "整體市場" 或 "股票"
                        total_issues=total,
                        limit_issues=limit
                    ))

            except Exception as e:
                logger.error(f"Error parsing breadth row {row}: {e}")
                continue
        
        return breadth_list

    def _parse_price_change(self, sign_html: str, value_str: str) -> float:
        """解析 HTML 漲跌符號與數值"""        
        val = clean_number(value_str)
        if val is None:
            return 0.0
        
        # 判斷正負        
        if "color:green" in sign_html or "-" in sign_html:
            return -val
        # 紅色或其他情況視為正 (包含 + 或無符號)        
        return val