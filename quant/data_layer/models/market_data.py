from sqlalchemy import Column, String, Integer, Float, Date, BigInteger, Text, PrimaryKeyConstraint, Index, ForeignKey, Boolean
from sqlalchemy.orm import declarative_base, relationship
from sqlalchemy.sql import text
from sqlalchemy.dialects.postgresql import JSONB

Base = declarative_base()

class InstitutionalDaily(Base):
    """
    三大法人買賣超日報 (Fact Table)
    對應 TWSE T86 報表
    """
    __tablename__ = 'institutional_daily'
    
    __table_args__ = (
        PrimaryKeyConstraint('company_code', 'date'),
        {"postgresql_partition_by": "RANGE (date)"}
    )
        
    company_code = Column(String(10), primary_key=True)
    date = Column(Date, primary_key=True)
    
    # --- 外資 ---
    # 外陸資買賣超股數(不含外資自營商)
    foreign_buy_vol = Column(BigInteger)
    foreign_sell_vol = Column(BigInteger)
    foreign_net_buy = Column(BigInteger) 
    
    # 外資自營商
    foreign_dealer_buy_vol = Column(BigInteger)
    foreign_dealer_sell_vol = Column(BigInteger)
    foreign_dealer_net_buy = Column(BigInteger)
    
    # --- 投信 ---
    trust_buy_vol = Column(BigInteger)
    trust_sell_vol = Column(BigInteger)
    trust_net_buy = Column(BigInteger)
    
    # --- 自營商 (合計) ---
    dealer_net_buy = Column(BigInteger) # 自營商買賣超股數
    
    # 自營商 (自行買賣)
    dealer_prop_buy_vol = Column(BigInteger)
    dealer_prop_sell_vol = Column(BigInteger)
    dealer_prop_net_buy = Column(BigInteger)
    
    # 自營商 (避險)
    dealer_hedge_buy_vol = Column(BigInteger)
    dealer_hedge_sell_vol = Column(BigInteger)
    dealer_hedge_net_buy = Column(BigInteger)
    
    # --- 三大法人合計 ---
    total_inst_net_buy = Column(BigInteger)

class ForeignHolding(Base):
    """
    外資及陸資投資持股統計 (Foreign & Mainland Area Investors' Holding)
    來源: TWSE MI_QFIIS
    分區策略: 按日期 Range Partition
    """
    __tablename__ = 'foreign_holdings'
    
    __table_args__ = (
        PrimaryKeyConstraint('company_code', 'date'),
        {"postgresql_partition_by": "RANGE (date)"}
    )

    company_code = Column(String(10), nullable=False)
    date = Column(Date, nullable=False)
    
    issued_shares = Column(BigInteger)          # 發行股數
    foreign_avail_shares = Column(BigInteger)   # 尚可投資股數
    foreign_held_shares = Column(BigInteger)    # 持有股數
    foreign_avail_ratio = Column(Float)         # 尚可投資比率
    foreign_holding_ratio = Column(Float)       # 持股比率
    foreign_limit_ratio = Column(Float)         # 法令上限比率
    mainland_limit_ratio = Column(Float)        # 陸資上限比率

    __mapper_args__ = {
        "primary_key": [company_code, date]
    }

# --- 公司基本資料維度表 (Dimension Table) ---
class CompanyBasicInfo(Base):
    """
    公司基本資料表 (Dimension)
    用於減少 Fact Table 的冗餘資料 (如重複的公司名稱、產業別)
    """
    __tablename__ = 'company_basic_info'

    company_code = Column(String(10), primary_key=True)
    company_name = Column(String(200), nullable=False)
    industry_category = Column(String(100))


# --- 月營收事實表 (Fact Table) ---
class MonthlyRevenue(Base):
    """
    月營收彙總表 (Fact Table)
    
    Design Choices:
    1. Partitioning: 使用 RANGE Partition (By Year) 以提升長期查詢效能。
    2. Normalization: 移除 company_name/industry，透過 company_code 關聯 company_basic_info。
    """
    __tablename__ = 'monthly_revenues'
    
    __table_args__ = (
        PrimaryKeyConstraint('company_code', 'year', 'month'),
        {"postgresql_partition_by": "RANGE (year)"}
    )

    company_code = Column(String(10), nullable=False)
    year = Column(Integer, nullable=False)  # 西元年
    month = Column(Integer, nullable=False) # 月份
    
    # 營收數據 (單位: 千元)
    revenue_current = Column(BigInteger)
    revenue_last_month = Column(BigInteger)
    revenue_last_year_month = Column(BigInteger)
    
    mom_growth = Column(Float) # 上月比較增減(%)
    yoy_growth = Column(Float) # 去年同月增減(%)
    
    cum_revenue_curr = Column(BigInteger) # 當月累計營收
    cum_revenue_last = Column(BigInteger) # 去年累計營收
    cum_yoy_growth = Column(Float)        # 前期比較增減(%)
    
    notes = Column(Text)

class FinancialAccountDef(Base):
    """會計科目定義表 (Reference Table)"""
    __tablename__ = 'financial_account_defs'
    
    account_code = Column(String(20), primary_key=True)
    account_name_zh = Column(String(200))
    sheet_type = Column(String(10))  # BS, IS, CF

class FinancialStatement(Base):
    """
    財務報表 (Fact Table) - 使用 PostgreSQL Partitioning (按年份)
    """
    __tablename__ = 'financial_statements'
    
    __table_args__ = (
        PrimaryKeyConstraint('company_code', 'year', 'season', 'report_type', 'account_code'),
        {"postgresql_partition_by": "RANGE (year)"}
    )

    company_code = Column(String(10), nullable=False)
    year = Column(Integer, nullable=False)   # 西元年
    season = Column(Integer, nullable=False) # 1, 2, 3, 4
    report_type = Column(String(2), nullable=False) # 'C'=Consolidated(合併), 'A'=Individual(個別)
    
    sheet_type = Column(String(10), nullable=False) # 'BS', 'IS', 'CF'
    account_code = Column(String(20), nullable=False)
    account_name = Column(String(200))
    amount = Column(Float)
    
    report_date = Column(Date) # 實際財報日期 e.g., 2024-03-31
    update_time = Column(Date) # 爬取/更新日期
    
# --- 每日個股收盤行情 (Daily Quotes) ---
class DailyQuote(Base):
    """
    每日個股收盤行情 (Fact Table)
    含 BBO (Best Bid/Offer) 與漲跌幅    
    來源: TWSE MI_INDEX (每日收盤行情)
    分區策略: 按日期 Range Partition (Yearly)
    """
    __tablename__ = 'daily_quotes'
    
    __table_args__ = (
        PrimaryKeyConstraint('company_code', 'date'),
        {"postgresql_partition_by": "RANGE (date)"}
    )

    company_code = Column(String(10), nullable=False)
    date = Column(Date, nullable=False)
    
    # OHLCV
    open_price = Column(Float)
    high_price = Column(Float)
    low_price = Column(Float)
    close_price = Column(Float)
    
    # 漲跌資訊
    price_change = Column(Float)    # 漲跌價差
    change_percent = Column(Float)  # 漲跌百分比 (%)
    
    # 量能與交易
    trade_volume = Column(BigInteger)      # 成交股數
    trade_value = Column(BigInteger)       # 成交金額
    transaction_count = Column(Integer)    # 成交筆數
    pe_ratio = Column(Float)               # 本益比

    # BBO (Best Bid/Offer) - 流動性分析用
    best_bid_price = Column(Float)
    best_bid_vol = Column(BigInteger)
    best_ask_price = Column(Float)
    best_ask_vol = Column(BigInteger)

    __mapper_args__ = {"primary_key": [company_code, date]}

# --- 大盤指數 (Market Indices) ---
class MarketIndex(Base):
    """
    大盤指數 (Fact Table)
    來源: TWSE MI_INDEX (價格指數、報酬指數)
    分區策略: 按日期 Range Partition (Yearly)
    """
    __tablename__ = 'market_indices'
    
    __table_args__ = (
        PrimaryKeyConstraint('index_name', 'date'),
        {"postgresql_partition_by": "RANGE (date)"}
    )

    index_name = Column(String(50), nullable=False) # e.g., 發行量加權股價指數
    date = Column(Date, nullable=False)
    
    index_value = Column(Float)   # 收盤指數
    index_change = Column(Float)  # 漲跌點數
    change_percent = Column(Float) # 漲跌百分比 (%)

    __mapper_args__ = {
        "primary_key": [index_name, date]
    }

# --- 大盤成交統計 (Daily Market Stats) ---
class DailyMarketStat(Base):
    """
    大盤成交統計 (Fact Table)
    來源: TWSE MI_INDEX (大盤統計資訊)
    分區策略: 按日期 Range Partition (Yearly)
    """
    __tablename__ = 'daily_market_stats'
    
    __table_args__ = (
        PrimaryKeyConstraint('date'),
        {"postgresql_partition_by": "RANGE (date)"}
    )

    date = Column(Date, nullable=False)
    
    # 分別記錄不同類型的成交值 (JSON中 title: "成交金額(元)")
    total_trade_value = Column(BigInteger)   # 總成交金額
    total_trade_volume = Column(BigInteger)  # 總成交股數
    total_transactions = Column(Integer)     # 總成交筆數

    __mapper_args__ = {
        "primary_key": [date]
    }      

# --- 市場廣度 (Market Breadth) ---
class DailyMarketBreadth(Base):
    """
    市場廣度統計 (Fact Table)
    來源: 漲跌證券數合計 (上漲/下跌/持平/漲停/跌停 家數)
    """
    __tablename__ = 'daily_market_breadth'

    __table_args__ = (
        PrimaryKeyConstraint('date', 'breadth_type', 'category'),
        {"postgresql_partition_by": "RANGE (date)"}
    )    
    
    # 複合 Primary Key: 日期 + 類型 (e.g. "上漲(漲停)") + 範疇 (e.g. "整體市場", "股票")
    date = Column(Date, nullable=False)
    breadth_type = Column(String(20), nullable=False) # e.g. "上漲(漲停)", "下跌(跌停)", "持平"
    category = Column(String(20), nullable=False)  # "整體市場" 或 "股票"

    total_issues = Column(Integer)  # 該類別總家數
    limit_issues = Column(Integer)  # 漲停/跌停家數 (括號內的數字)

    __mapper_args__ = {
        "primary_key": [date, breadth_type, category]
    }
    
# --- 市場開休市日期 (Holiday Schedule) ---
class MarketHoliday(Base):
    """
    市場開休市日期 (Fact Table)
    記錄交易日與休市日，支援判斷邏輯回填。
    分區策略: 按日期 Range Partition (Yearly)
    """
    __tablename__ = 'trading_calendar'
    
    # 定義 Partition 策略
    __table_args__ = (
        PrimaryKeyConstraint('date'),
        {"postgresql_partition_by": "RANGE (date)"}
    )

    date = Column(Date, primary_key=True)
    is_trading_day = Column(Boolean, nullable=False, default=True)
    holiday_reason = Column(String(200)) # 週末, 農曆春節, 颱風假...
    holiday_category = Column(String(50)) # Weekend, Official, NaturalDisaster...
    
    created_at = Column(Date, default=text('CURRENT_DATE'))
    
    __mapper_args__ = {
        "primary_key": [date]
    } 
    
class ResearchEquityDaily(Base):
    """
    Research Table: 整合每日個股完整市場資料
    包含: 價量、三大法人、外資持股、月營收、大盤統計、市場廣度
    可透過 refresh function 更新
    """
    __tablename__ = "research_equity_daily"

    # ==================== Primary Keys ====================
    date = Column(Date, nullable=False)
    company_code = Column(String(10), nullable=False)

    # ==================== DailyQuote 欄位 ====================
    # OHLCV
    open_price = Column(Float)
    high_price = Column(Float)
    low_price = Column(Float)
    close_price = Column(Float)
    
    # 漲跌資訊
    price_change = Column(Float)
    change_percent = Column(Float)
    
    # 量能與交易
    trade_volume = Column(BigInteger)
    trade_value = Column(BigInteger)
    transaction_count = Column(Integer)
    pe_ratio = Column(Float)
    
    # BBO (Best Bid/Offer)
    best_bid_price = Column(Float)
    best_bid_vol = Column(BigInteger)
    best_ask_price = Column(Float)
    best_ask_vol = Column(BigInteger)

    # ==================== InstitutionalDaily 欄位 ====================
    # 外資 (不含外資自營商)
    foreign_buy_vol = Column(BigInteger)
    foreign_sell_vol = Column(BigInteger)
    foreign_net_buy = Column(BigInteger)
    
    # 外資自營商
    foreign_dealer_buy_vol = Column(BigInteger)
    foreign_dealer_sell_vol = Column(BigInteger)
    foreign_dealer_net_buy = Column(BigInteger)
    
    # 投信
    trust_buy_vol = Column(BigInteger)
    trust_sell_vol = Column(BigInteger)
    trust_net_buy = Column(BigInteger)
    
    # 自營商 (合計)
    dealer_net_buy = Column(BigInteger)
    
    # 自營商 (自行買賣)
    dealer_prop_buy_vol = Column(BigInteger)
    dealer_prop_sell_vol = Column(BigInteger)
    dealer_prop_net_buy = Column(BigInteger)
    
    # 自營商 (避險)
    dealer_hedge_buy_vol = Column(BigInteger)
    dealer_hedge_sell_vol = Column(BigInteger)
    dealer_hedge_net_buy = Column(BigInteger)
    
    # 三大法人合計
    total_inst_net_buy = Column(BigInteger)

    # ==================== ForeignHolding 欄位 ====================
    issued_shares = Column(BigInteger)
    foreign_avail_shares = Column(BigInteger)
    foreign_held_shares = Column(BigInteger)
    foreign_avail_ratio = Column(Float)
    foreign_holding_ratio = Column(Float)
    foreign_limit_ratio = Column(Float)
    mainland_limit_ratio = Column(Float)


    # ==================== MonthlyRevenue 欄位 ====================
    # 月營收數據 (關聯到當月)
    revenue_current = Column(BigInteger)
    revenue_last_month = Column(BigInteger)
    revenue_last_year_month = Column(BigInteger)
    mom_growth = Column(Float)
    yoy_growth = Column(Float)
    cum_revenue_curr = Column(BigInteger)
    cum_revenue_last = Column(BigInteger)
    cum_yoy_growth = Column(Float)
    revenue_notes = Column(Text)

    # ==================== FinancialStatement 欄位 ====================

    fs_accounts = Column(JSONB)


    __table_args__ = (
        PrimaryKeyConstraint("date", "company_code"),
        Index("idx_research_date", "date"),
        Index("idx_research_company", "company_code"),
        {"postgresql_partition_by": "RANGE (date)"}
    )