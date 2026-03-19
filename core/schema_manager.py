from dataclasses import dataclass
from typing import Dict, Optional, List, Any
from sqlalchemy import Column, String, Float, Integer, Date, Text, Numeric, BigInteger, Boolean
from core.domain_keys import StockField

@dataclass
class FieldMetadata:
    domain_key: StockField
    db_column: str 
    col_type: Any
    zh_names: List[str]
    en_names: List[str]
    description: str = ""

class SchemaRegistry:
    """
    欄位定義註冊表 (Singleton Pattern)
    管理 Domain Key 與 Physical Schema (DB/Source) 的映射
    """
    _registry: Dict[StockField, FieldMetadata] = {}
    _zh_map: Dict[str, StockField] = {}
    _en_map: Dict[str, StockField] = {}
    _db_map: Dict[str, StockField] = {}

    @classmethod
    def register(cls, meta: FieldMetadata):
        cls._registry[meta.domain_key] = meta
        
        # 建立反向索引 for 快速查找
        cls._db_map[meta.db_column] = meta.domain_key
        for name in meta.zh_names:
            cls._zh_map[name] = meta.domain_key
        for name in meta.en_names:
            cls._en_map[name] = meta.domain_key

    @classmethod
    def get_col_name(cls, key: StockField) -> str:
        return cls._registry[key].db_column

    @classmethod
    def get_col_type(cls, key: StockField) -> Any:
        return cls._registry[key].col_type
    
    @classmethod
    def get(cls, key: StockField) -> Optional[FieldMetadata]:
        """
        根據 Domain Key 取得欄位元資料
        """
        return cls._registry.get(key)

    @classmethod
    def get_by_zh(cls, zh_name: str) -> Optional[StockField]:
        """
        根據中文欄位名稱查找 Domain Key
        """
        return cls._zh_map.get(zh_name)

    @classmethod
    def get_by_db_col(cls, col_name: str) -> Optional[StockField]:
        return cls._db_map.get(col_name)    

    @classmethod
    def initialize(cls):
        """初始化所有欄位定義"""
        # --- 識別與時間 ---
        cls.register(FieldMetadata(StockField.COMPANY_CODE, "company_code", String(20), ["證券代號", "代號"], ["Symbol", "Code"]))
        cls.register(FieldMetadata(StockField.COMPANY_NAME, "company_name", String(50), ["證券名稱", "名稱"], ["Name"]))
        cls.register(FieldMetadata(StockField.DATE, "date", Date, ["日期", "資料日期"], ["Date"]))
        

        # -- MOPS 時間維度 ---
        cls.register(FieldMetadata(StockField.YEAR, "year", Integer, ["年度"], ["Year"]))
        cls.register(FieldMetadata(StockField.MONTH, "month", Integer, ["月"], ["Month"]))
        cls.register(FieldMetadata(StockField.SEASON, "season", Integer, ["季度"], ["Season", "Quarter"]))
        cls.register(FieldMetadata(StockField.REPORT_TYPE, "report_type", String(10), ["報表類型"], ["ReportType"]))

        # --- 每日收盤行情 (Daily Quotes) ---
        cls.register(FieldMetadata(StockField.OPEN_PRICE, "open_price", Float, ["開盤價", "開盤"], ["Open"]))
        cls.register(FieldMetadata(StockField.HIGH_PRICE, "high_price", Float, ["最高價", "最高"], ["High"]))
        cls.register(FieldMetadata(StockField.LOW_PRICE, "low_price", Float, ["最低價", "最低"], ["Low"]))
        cls.register(FieldMetadata(StockField.CLOSE_PRICE, "close_price", Float, ["收盤價", "收盤"], ["Close"]))
        cls.register(FieldMetadata(StockField.PRICE_CHANGE, "price_change", Float, ["漲跌價差", "漲跌"], ["Change"]))
        cls.register(FieldMetadata(StockField.CHANGE_PERCENT, "change_percent", Float, ["漲跌百分比(%)", "漲跌幅"], ["Change Percent"]))
        
        cls.register(FieldMetadata(StockField.TRADE_VOLUME, "trade_volume", BigInteger, ["成交股數", "成交量"], ["Volume"]))
        cls.register(FieldMetadata(StockField.TRADE_VALUE, "trade_value", BigInteger, ["成交金額"], ["Value"]))
        cls.register(FieldMetadata(StockField.TRANSACTION_COUNT, "transaction_count", Integer, ["成交筆數"], ["Transactions"]))
        cls.register(FieldMetadata(StockField.PE_RATIO, "pe_ratio", Float, ["本益比"], ["PE Ratio"]))
        
        # --- BBO / Order Book ---
        cls.register(FieldMetadata(StockField.BEST_BID_PRICE, "best_bid_price", Float, ["最後揭示買價"], ["Bid Price"]))
        cls.register(FieldMetadata(StockField.BEST_BID_VOLUME, "best_bid_vol", BigInteger, ["最後揭示買量"], ["Bid Volume"]))
        cls.register(FieldMetadata(StockField.BEST_ASK_PRICE, "best_ask_price", Float, ["最後揭示賣價"], ["Ask Price"]))
        cls.register(FieldMetadata(StockField.BEST_ASK_VOLUME, "best_ask_vol", BigInteger, ["最後揭示賣量"], ["Ask Volume"]))

        # --- 大盤指數 ---
        cls.register(FieldMetadata(StockField.INDEX_NAME, "index_name", String(50), ["指數名稱"], ["Index Name"]))
        cls.register(FieldMetadata(StockField.INDEX_VALUE, "index_value", Float, ["指數收盤", "收盤指數"], ["Index Value"]))
        cls.register(FieldMetadata(StockField.INDEX_CHANGE, "index_change", Float, ["漲跌點數"], ["Index Change"]))
        
        # --- 市場廣度 ---
        cls.register(FieldMetadata(StockField.BREADTH_TYPE, "breadth_type", String(20), ["類型"], ["Type"]))
        cls.register(FieldMetadata(StockField.TOTAL_ISSUES, "total_issues", Integer, ["整體市場"], ["Total Issues"]))
        cls.register(FieldMetadata(StockField.LIMIT_ISSUES, "limit_issues", Integer, ["漲跌停數"], ["Limit Issues"]))


        # --- 三大法人買賣超日報 ---
        cls.register(FieldMetadata(StockField.FOREIGN_BUY_VOL, "foreign_buy_vol", Float, ["外陸資買進股數(不含外資自營商)", "外資買進股數"], ["Foreign Investors(Excl. Dealers)-Total Buy"]))
        cls.register(FieldMetadata(StockField.FOREIGN_SELL_VOL, "foreign_sell_vol", Float, ["外陸資賣出股數(不含外資自營商)", "外資賣出股數"], ["Foreign Investors(Excl. Dealers)-Total Sell"]))
        cls.register(FieldMetadata(StockField.FOREIGN_DIFF_BUY, "foreign_net_buy", Float, ["外陸資買賣超股數(不含外資自營商)", "外資買賣超股數"], ["Foreign Investors(Excl. Dealers)-Difference"]))
        cls.register(FieldMetadata(StockField.FOREIGN_DEALER_BUY_VOL, "foreign_dealer_buy_vol", Float, ["外資自營商買進股數"], ["Foreign Dealers-Total Buy"]))
        cls.register(FieldMetadata(StockField.FOREIGN_DEALER_SELL_VOL, "foreign_dealer_sell_vol", Float, ["外資自營商賣出股數"], ["Foreign Dealers-Total Sell"]))
        cls.register(FieldMetadata(StockField.FOREIGN_DEALER_DIFF_VOL, "foreign_dealer_net_buy", Float, ["外資自營商買賣超股數"], ["Foreign Dealers-Difference"]))
        cls.register(FieldMetadata(StockField.TRUST_BUY_VOL, "trust_buy_vol", Float, ["投信買進股數"], ["Investment Trust-Total Buy"]))
        cls.register(FieldMetadata(StockField.TRUST_SELL_VOL, "trust_sell_vol", Float, ["投信賣出股數"], ["Investment Trust-Total Sell"]))
        cls.register(FieldMetadata(StockField.TRUST_NET_BUY, "trust_net_buy", Float, ["投信買賣超股數"], ["Investment Trust-Difference"]))
        cls.register(FieldMetadata(StockField.DEALER_NET_BUY, "dealer_net_buy", Float, ["自營商買賣超股數"], ["Dealers-Difference"]))
        cls.register(FieldMetadata(StockField.DEALER_PROP_BUY_VOL, "dealer_prop_buy_vol", Float, ["自營商買進股數(自行買賣)"], ["Dealers(Proprietary)-Total Buy"]))
        cls.register(FieldMetadata(StockField.DEALER_PROP_SELL_VOL, "dealer_prop_sell_vol", Float, ["自營商賣出股數(自行買賣)"], ["Dealers(Proprietary)-Total Sell"]))
        cls.register(FieldMetadata(StockField.DEALER_PROP_NET_BUY, "dealer_prop_net_buy", Float, ["自營商買賣超股數(自行買賣)"], ["Dealers(Proprietary)-Difference"]))
        cls.register(FieldMetadata(StockField.DEALER_HEDGE_BUY_VOL, "dealer_hedge_buy_vol", Float, ["自營商買進股數(避險)"], ["Dealers(Hedge)-Total Buy"]))
        cls.register(FieldMetadata(StockField.DEALER_HEDGE_SELL_VOL, "dealer_hedge_sell_vol", Float, ["自營商賣出股數(避險)"], ["Dealers(Hedge)-Total Sell"]))
        cls.register(FieldMetadata(StockField.DEALER_HEDGE_NET_BUY, "dealer_hedge_net_buy", Float, ["自營商買賣超股數(避險)"], ["Dealers(Hedge)-Difference"]))
        cls.register(FieldMetadata(StockField.TOTAL_INST_NET_BUY, "total_inst_net_buy", Float, ["三大法人買賣超股數"], ["Total Difference"]))

        # 外資持股統計 (Foreign Holding) - 這裡對應 API 的 fields
        SchemaRegistry.register(FieldMetadata(StockField.ISSUED_SHARES, "issued_shares", BigInteger, ["發行股數"], ["Issued_Shares"]))
        SchemaRegistry.register(FieldMetadata(StockField.FOREIGN_AVAILABLE_SHARES, "foreign_avail_shares", BigInteger, ["外資及陸資尚可投資股數"], ["Foreign_Available_Shares"]))
        SchemaRegistry.register(FieldMetadata(StockField.FOREIGN_HELD_SHARES, "foreign_held_shares", BigInteger, ["全體外資及陸資持有股數"], ["Foreign_Held_Shares"]))
        SchemaRegistry.register(FieldMetadata(StockField.FOREIGN_AVAILABLE_RATIO, "foreign_avail_ratio", Float, ["外資及陸資尚可投資比率"], ["Foreign_Available_Ratio"]))
        SchemaRegistry.register(FieldMetadata(StockField.FOREIGN_HOLDING_RATIO, "foreign_holding_ratio", Float, ["全體外資及陸資持股比率"], ["Foreign_Holding_Ratio"]))
        SchemaRegistry.register(FieldMetadata(StockField.FOREIGN_LIMIT_RATIO, "foreign_limit_ratio", Float, ["外資及陸資共用法令投資上限比率"], ["Foreign_Limit_Ratio"]))
        SchemaRegistry.register(FieldMetadata(StockField.MAINLAND_LIMIT_RATIO, "mainland_limit_ratio", Float, ["陸資法令投資上限比率"], ["Mainland_Limit_Ratio"]))


        # === 月營收 ===
        cls.register(FieldMetadata(StockField.INDUSTRY_CATEGORY, "industry_category", String(50), ["產業別"], ["Industry_Category"]))
        cls.register(FieldMetadata(StockField.REVENUE_CURRENT, "revenue_current", BigInteger, ["當月營收", "營業收入-當月營收"], ["Revenue_Current"]))
        cls.register(FieldMetadata(StockField.REVENUE_LAST_MONTH, "revenue_last_month", BigInteger, ["上月營收", "營業收入-上月營收"], ["Revenue_Last_Month"]))
        cls.register(FieldMetadata(StockField.REVENUE_LAST_YEAR_MONTH, "revenue_last_year_month", BigInteger, ["去年當月營收", "營業收入-去年當月營收"], ["Revenue_Last_Year_Month"]))
        cls.register(FieldMetadata(StockField.MOM_GROWTH, "mom_growth", Float, ["上月比較增減(%)", "MoM"], ["MoM_Growth"]))
        cls.register(FieldMetadata(StockField.YOY_GROWTH, "yoy_growth", Float, ["去年同月增減(%)", "YoY"], ["YoY_Growth"]))
        cls.register(FieldMetadata(StockField.CUMULATIVE_REVENUE_CURRENT, "cum_revenue_curr", BigInteger, ["當月累計營收"], ["Cumulative_Revenue_Current"]))
        cls.register(FieldMetadata(StockField.CUMULATIVE_REVENUE_LAST, "cum_revenue_last", BigInteger, ["去年累計營收"], ["Cumulative_Revenue_Last"]))
        cls.register(FieldMetadata(StockField.CUMULATIVE_YOY_GROWTH, "cum_yoy_growth", Float, ["前期比較增減(%)"], ["Cumulative_YoY_Growth"]))
        cls.register(FieldMetadata(StockField.NOTES, "notes", Text, ["備註"], ["Notes"]))        

        # --- 財務報表 (正規化) ---
        cls.register(FieldMetadata(StockField.ACCOUNT_CODE, "account_code", String(20), ["會計代號"], ["AccountCode"]))
        cls.register(FieldMetadata(StockField.ACCOUNT_NAME, "account_name", String(255), ["會計科目名稱"], ["AccountName"]))

        # --- 市場開休市日期 (Holiday Schedule) ---
        cls.register(FieldMetadata(StockField.IS_TRADING_DAY, "is_trading_day", Boolean, ["是否休市"], ["Is Holiday"]))
        cls.register(FieldMetadata(StockField.HOLIDAY_REASON, "holiday_reason", String(200), ["休市原因"], ["Holiday Reason"]))
        cls.register(FieldMetadata(StockField.HOLIDAY_CATEGORY, "holiday_category", String(50), ["休市類別"], ["Holiday Category"]))
        

SchemaRegistry.initialize()