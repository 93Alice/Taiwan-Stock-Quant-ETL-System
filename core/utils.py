import re
from datetime import date
from typing import Optional, Union

def roc_to_ad_year(roc_year: Union[str, int]) -> int:
    """將民國年 (e.g. 113) 轉換為西元年 (2024)"""
    try:
        y = int(roc_year)
        return y + 1911
    except ValueError:
        return 0

def clean_number(text: Union[str, int, float]) -> Optional[float]:
    """
    清理數值字串:
    - 支援輸入 int/float 直接回傳 (解決 run_foreign_holding_etl.py 問題)
    - 去除逗號
    - 處理括號負數 (e.g. "(1,234)" -> -1234.0)
    - 處理空值或非數值
    """
    if text is None:
        return None
        
    if isinstance(text, (int, float)):
        return float(text)
    
    # 強制轉字串後處理 (避免少數奇怪的物件)
    t = str(text).strip()
    
    if not t or t == "--":
        return None
        
    # 處理括號負數
    is_negative = False
    if t.startswith("(") and t.endswith(")"):
        is_negative = True
        t = t[1:-1]
    elif t.startswith("-"):
        is_negative = True
        t = t[1:] # 移除負號,統一處理
        
    # 移除非數字字符 (除了小數點)
    t = re.sub(r"[^\d.]", "", t)
    
    try:
        val = float(t)
        return -val if is_negative else val
    except ValueError:
        return None

def clean_account_name(text: str) -> str:
    """
    清理會計科目名稱,只保留中文部分。(解決 run_financial_etl.py 依賴問題)
    1. 移除字串中的所有英文字母 (A-Z, a-z)。
    2. 移除英文移除後留下的空括號 () 或 ()。
    3. 移除前後多餘的標點符號 (逗號, Dash) 與空白。
    
    範例: 
    '現金及約當現金Cash and cash equivalents' -> '現金及約當現金'
    """
    if not text:
        return ""
        
    # 1. 移除所有英文字母
    cleaned = re.sub(r'[A-Za-z]', '', text)
    
    # 2. 移除空括號 (包含半形 () 與全形 ())，以及括號內可能殘留的空白
    cleaned = re.sub(r'\(\s*\)|（\s*）', '', cleaned)
    
    # 3. 去除前後空白,以及常見的殘留符號 (逗號, 連字號, 底線)
    cleaned = cleaned.strip(" ,-_　") # 包含全形空白 '　'
    
    # 4. 將中間連續的多餘空白縮減為一個
    cleaned = re.sub(r'\s+', ' ', cleaned)
    
    return cleaned.strip()

def normalize_name(name: str) -> str:
    """
    標準化名稱 (移除空白、全形轉半形等)
    保留此函式以相容其他可能使用此名稱的模組
    """
    if not name:
        return ""
        
    # 1. 全形轉半形 (針對括號與空白)
    cleaned = name.replace("（", "(").replace("）", ")").replace("　", " ")
    
    # 2. 移除空括號
    cleaned = re.sub(r'\(\s*\)', '', cleaned)
    
    # 3. 去除前後空白
    cleaned = cleaned.strip(" ,-_")
    
    # 4. 縮減空白
    cleaned = re.sub(r'\s+', ' ', cleaned)
    
    return cleaned.strip()

def extract_account_code(text: str) -> str:
    """從混合字串中提取會計科目代號 (e.g., '1100 現金' -> '1100')"""
    match = re.match(r"^([A-Z0-9]+)", text.strip())
    if match:
        return match.group(1)
    return ""

def get_report_date(year: int, season: int) -> date:
    """
    根據年份和季度計算財報基準日期
    
    Args:
        year: 西元年 (e.g., 2023)
        season: 季度 (1, 2, 3, 4)
    """
    season_to_month = {
        1: (3, 31),   # Q1 結束於 3月31日
        2: (6, 30),   # Q2 結束於 6月30日
        3: (9, 30),   # Q3 結束於 9月30日
        4: (12, 31)   # Q4 結束於 12月31日
    }
    
    if season not in season_to_month:
        raise ValueError(f"Invalid season: {season}. Must be 1, 2, 3, or 4.")
    
    month, day = season_to_month[season]
    return date(year, month, day)