from enum import Enum, auto

class StockField(str, Enum):
    """
    金融市場資料領域鍵值 (Domain Keys)
    所有程式碼操作欄位時，必須使用此 Enum，嚴禁使用字串。
    """
    # --- 識別欄位 ---
    COMPANY_CODE = "company_code"      # 證券代號
    COMPANY_NAME = "company_name"      # 證券名稱
    DATE = "date"                    # 日期 (通用)

    # --- 時間週期維度 (for MOPS) ---
    YEAR = "year"                    # 年度 (西元)
    MONTH = "month"                  # 月
    SEASON = "season"                # 季度 (1, 2, 3, 4)
    REPORT_TYPE = "report_type"      # 報表類型 (A:個別, C:合併)
    REPORT_DATE = "report_date"      # 財報基準日 (e.g. 2024-03-31)

    # --- 每日收盤行情 (Daily Quotes) ---
    OPEN_PRICE = "open_price"        # 開盤價
    HIGH_PRICE = "high_price"        # 最高價
    LOW_PRICE = "low_price"          # 最低價
    CLOSE_PRICE = "close_price"      # 收盤價
    PRICE_CHANGE = "price_change"    # 漲跌價差 (已含正負號)
    CHANGE_PERCENT = "change_percent" # 漲跌幅 (%)
    TRADE_VOLUME = "trade_volume"    # 成交股數
    TRADE_VALUE = "trade_value"      # 成交金額
    TRANSACTION_COUNT = "transaction_count" # 成交筆數
    PE_RATIO = "pe_ratio"            # 本益比
    
    # --- Order Book / BBO  ---
    BEST_BID_PRICE = "best_bid_price" # 最後揭示買價
    BEST_BID_VOLUME = "best_bid_vol"  # 最後揭示買量
    BEST_ASK_PRICE = "best_ask_price" # 最後揭示賣價
    BEST_ASK_VOLUME = "best_ask_vol"  # 最後揭示賣量

    # --- 大盤指數 (Indices) ---
    INDEX_NAME = "index_name"        # 指數名稱
    INDEX_VALUE = "index_value"      # 指數收盤值
    INDEX_CHANGE = "index_change"    # 指數漲跌

    # --- 市場廣度 (Market Breadth)  ---
    # 漲跌類型: 上漲, 下跌, 持平, 未成交, 無比價
    BREADTH_TYPE = "breadth_type"  # 漲跌類型: 上漲, 下跌, 持平, 未成交, 無比價
    TOTAL_ISSUES = "total_issues"     # 總家數 (如: 7165)
    LIMIT_ISSUES = "limit_issues"     # 漲停/跌停家數 (如: 144)

    # --- 三大法人買賣超日報 ---
    FOREIGN_BUY_VOL = "foreign_buy_vol"
    FOREIGN_SELL_VOL = "foreign_sell_vol"
    FOREIGN_DIFF_BUY = "foreign_net_buy"
    FOREIGN_DEALER_BUY_VOL = "foreign_dealer_buy_vol"
    FOREIGN_DEALER_SELL_VOL = "foreign_dealer_sell_vol"
    FOREIGN_DEALER_DIFF_VOL = "foreign_dealer_net_buy"
    TRUST_BUY_VOL = "trust_buy_vol"
    TRUST_SELL_VOL = "trust_sell_vol"
    TRUST_NET_BUY = "trust_net_buy"
    DEALER_NET_BUY = "dealer_net_buy"
    DEALER_PROP_BUY_VOL = "dealer_prop_buy_vol"
    DEALER_PROP_SELL_VOL = "dealer_prop_sell_vol"
    DEALER_PROP_NET_BUY = "dealer_prop_net_buy"
    DEALER_HEDGE_BUY_VOL = "dealer_hedge_buy_vol"
    DEALER_HEDGE_SELL_VOL = "dealer_hedge_sell_vol"
    DEALER_HEDGE_NET_BUY = "dealer_hedge_net_buy"
    TOTAL_INST_NET_BUY = "total_inst_net_buy"


# --- 外資及陸資投資持股統計 (Foreign Holding) --- 
    ISSUED_SHARES = "issued_shares"                  # 發行股數
    FOREIGN_AVAILABLE_SHARES = "foreign_avail_shares" # 外資及陸資尚可投資股數
    FOREIGN_HELD_SHARES = "foreign_held_shares"       # 全體外資及陸資持有股數
    FOREIGN_AVAILABLE_RATIO = "foreign_avail_ratio"   # 外資及陸資尚可投資比率
    FOREIGN_HOLDING_RATIO = "foreign_holding_ratio"   # 全體外資及陸資持股比率
    FOREIGN_LIMIT_RATIO = "foreign_limit_ratio"       # 外資及陸資共用法令投資上限比率
    MAINLAND_LIMIT_RATIO = "mainland_limit_ratio"     # 陸資法令投資上限比率


    # --- 月營收 (Monthly Revenue) ---
    DATA_PERIOD = "data_period"
    INDUSTRY_CATEGORY = "industry_category"
    REVENUE_CURRENT = "revenue_current"
    REVENUE_LAST_MONTH = "revenue_last_month"
    REVENUE_LAST_YEAR_MONTH = "revenue_last_year_month"
    MOM_GROWTH = "mom_growth"
    YOY_GROWTH = "yoy_growth"
    CUMULATIVE_REVENUE_CURRENT = "cum_revenue_curr"
    CUMULATIVE_REVENUE_LAST = "cum_revenue_last"
    CUMULATIVE_YOY_GROWTH = "cum_yoy_growth"
    NOTES = "notes"  # 備註

    # --- 財務報表 (Financial Statements) ---
    # 採用 Long-Format 儲存，因此主要欄位為 "科目代號", "科目名稱", "數值"
    ACCOUNT_CODE = "account_code"    # 會計科目代號 (e.g., 1100)
    ACCOUNT_NAME = "account_name"    # 會計科目名稱 (e.g., 現金及約當現金)
    AMOUNT = "amount"                # 數值
    CURRENCY = "currency"            # 幣別
    SHEET_TYPE = "sheet_type"        # 表格類型 (BS:資產負債, IS:損益, CF:現金流量)
    
    # --- 開休市行事曆 (Holiday Schedule)  ---
    IS_TRADING_DAY = "is_trading_day"        # 是否為休市日
    HOLIDAY_REASON = "holiday_reason" # 休市原因
    HOLIDAY_CATEGORY = "holiday_category" # 休市類別 (週末/國定假日/天災...)    