"""
Research Equity Repository - 研究資料存取層
===========================================

職責：
- 封裝所有與 research_equity_daily 表的查詢邏輯
"""

from datetime import date, timedelta
import logging
from typing import List, Optional, Dict, Any
from sqlalchemy import text, select, and_, func
from sqlalchemy.orm import Session
import polars as pl

from core.config.db_config  import settings
from quant.data_layer.repositories.base_repository import BaseRepository
from quant.data_layer.models.market_data import ResearchEquityDaily

logger = logging.getLogger(__name__)

class ResearchTableRepository(BaseRepository[ResearchEquityDaily]):
    """
    ResearchEquityDaily 專屬的資料存取層
    職責：封裝所有針對 research_equity_daily 表格的查詢邏輯
    """
    
    def __init__(self, session: Session):
        super().__init__(session, ResearchEquityDaily)
        
    # 利用 self.session.bind 取得 engine，不需額外傳入
    def refresh_research_table(self, start_date=None, end_date=None):
        """
        刷新 Research Table - 整合所有市場資料 (Upsert 邏輯)
        :param start_date: 起始日期 (str 或 date 物件, e.g., '2023-01-01')，預設為 3 天前
        :param end_date:   結束日期 (str 或 date 物件, e.g., '2023-06-30')，預設為今天
        """
        # 如果沒傳日期，預設為最近 3 天
        if not start_date:
            start_date = date.today() - timedelta(days=3)
        if not end_date:
            end_date = date.today()

        logger.info(f"🔄 [DB] Refreshing Research Summary from {start_date} to {end_date}...")

        engine = self.session.bind

        with engine.connect() as conn:
            try:        
                query = (text("""
                    INSERT INTO research_equity_daily (
                        date, company_code,
                        open_price, high_price, low_price, close_price,
                        price_change, change_percent,
                        trade_volume, trade_value, transaction_count, pe_ratio,
                        best_bid_price, best_bid_vol, best_ask_price, best_ask_vol,
                        foreign_buy_vol, foreign_sell_vol, foreign_net_buy,
                        foreign_dealer_buy_vol, foreign_dealer_sell_vol, foreign_dealer_net_buy,
                        trust_buy_vol, trust_sell_vol, trust_net_buy,
                        dealer_net_buy,
                        dealer_prop_buy_vol, dealer_prop_sell_vol, dealer_prop_net_buy,
                        dealer_hedge_buy_vol, dealer_hedge_sell_vol, dealer_hedge_net_buy,
                        total_inst_net_buy,
                        issued_shares, foreign_avail_shares, foreign_held_shares,
                        foreign_avail_ratio, foreign_holding_ratio,
                        foreign_limit_ratio, mainland_limit_ratio,
                        revenue_current, revenue_last_month, revenue_last_year_month,
                        mom_growth, yoy_growth,
                        cum_revenue_curr, cum_revenue_last, cum_yoy_growth,
                        revenue_notes,
                        fs_accounts
                    )
                    SELECT
                        dq.date,
                        dq.company_code,
                        dq.open_price, dq.high_price, dq.low_price, dq.close_price,
                        dq.price_change, dq.change_percent,
                        dq.trade_volume, dq.trade_value, dq.transaction_count, dq.pe_ratio,
                        dq.best_bid_price, dq.best_bid_vol, dq.best_ask_price, dq.best_ask_vol,
                        inst.foreign_buy_vol, inst.foreign_sell_vol, inst.foreign_net_buy,
                        inst.foreign_dealer_buy_vol, inst.foreign_dealer_sell_vol, inst.foreign_dealer_net_buy,
                        inst.trust_buy_vol, inst.trust_sell_vol, inst.trust_net_buy,
                        inst.dealer_net_buy,
                        inst.dealer_prop_buy_vol, inst.dealer_prop_sell_vol, inst.dealer_prop_net_buy,
                        inst.dealer_hedge_buy_vol, inst.dealer_hedge_sell_vol, inst.dealer_hedge_net_buy,
                        inst.total_inst_net_buy,
                        fh.issued_shares, fh.foreign_avail_shares, fh.foreign_held_shares,
                        fh.foreign_avail_ratio, fh.foreign_holding_ratio,
                        fh.foreign_limit_ratio, fh.mainland_limit_ratio,
                        mr.revenue_current, mr.revenue_last_month, mr.revenue_last_year_month,
                        mr.mom_growth, mr.yoy_growth,
                        mr.cum_revenue_curr, mr.cum_revenue_last, mr.cum_yoy_growth,
                        mr.notes AS revenue_notes,
                        fs.fs_accounts
                    FROM daily_quotes dq
                    LEFT JOIN institutional_daily inst
                        ON dq.date = inst.date AND dq.company_code = inst.company_code
                    LEFT JOIN foreign_holdings fh
                        ON dq.date = fh.date AND dq.company_code = fh.company_code
                    LEFT JOIN LATERAL (
                        SELECT mr.*
                        FROM monthly_revenues mr
                        WHERE mr.company_code = dq.company_code
                        AND (mr.year*12 + mr.month) = (
                            CASE 
                                WHEN EXTRACT(DAY FROM dq.date) <= 10 
                                THEN (EXTRACT(YEAR FROM dq.date)*12 + EXTRACT(MONTH FROM dq.date) - 2)
                                ELSE (EXTRACT(YEAR FROM dq.date)*12 + EXTRACT(MONTH FROM dq.date) - 1)
                            END
                        )
                    ) mr ON TRUE
                    -- 根據法定最晚公告日 (Q1:5/15, Q2:8/14, Q3:11/14, Q4:隔年3/31)
                    LEFT JOIN LATERAL (
                        SELECT jsonb_object_agg(sub_fs.account_name, sub_fs.amount) AS fs_accounts
                        FROM financial_statements sub_fs
                        WHERE sub_fs.company_code = dq.company_code
                        AND (
                            CASE 
                                WHEN sub_fs.season = 1 THEN make_date(sub_fs.year, 5, 16)
                                WHEN sub_fs.season = 2 THEN make_date(sub_fs.year, 8, 15)
                                WHEN sub_fs.season = 3 THEN make_date(sub_fs.year, 11, 15)
                                WHEN sub_fs.season = 4 THEN make_date(sub_fs.year + 1, 4, 1)
                            END
                        ) <= dq.date
                        GROUP BY sub_fs.year, sub_fs.season
                        ORDER BY sub_fs.year DESC, sub_fs.season DESC
                        LIMIT 1
                    ) fs ON TRUE
                    
                    
                    WHERE dq.date >= :start_date
                    AND dq.date <= :end_date
            
                    
                    
                    ON CONFLICT (date, company_code) DO UPDATE
                    SET
                        open_price = EXCLUDED.open_price,
                        high_price = EXCLUDED.high_price,
                        low_price = EXCLUDED.low_price,
                        close_price = EXCLUDED.close_price,
                        price_change = EXCLUDED.price_change,
                        change_percent = EXCLUDED.change_percent,
                        trade_volume = EXCLUDED.trade_volume,
                        trade_value = EXCLUDED.trade_value,
                        transaction_count = EXCLUDED.transaction_count,
                        pe_ratio = EXCLUDED.pe_ratio,
                        best_bid_price = EXCLUDED.best_bid_price,
                        best_bid_vol = EXCLUDED.best_bid_vol,
                        best_ask_price = EXCLUDED.best_ask_price,
                        best_ask_vol = EXCLUDED.best_ask_vol,
                        foreign_buy_vol = EXCLUDED.foreign_buy_vol,
                        foreign_sell_vol = EXCLUDED.foreign_sell_vol,
                        foreign_net_buy = EXCLUDED.foreign_net_buy,
                        foreign_dealer_buy_vol = EXCLUDED.foreign_dealer_buy_vol,
                        foreign_dealer_sell_vol = EXCLUDED.foreign_dealer_sell_vol,
                        foreign_dealer_net_buy = EXCLUDED.foreign_dealer_net_buy,
                        trust_buy_vol = EXCLUDED.trust_buy_vol,
                        trust_sell_vol = EXCLUDED.trust_sell_vol,
                        trust_net_buy = EXCLUDED.trust_net_buy,
                        dealer_net_buy = EXCLUDED.dealer_net_buy,
                        dealer_prop_buy_vol = EXCLUDED.dealer_prop_buy_vol,
                        dealer_prop_sell_vol = EXCLUDED.dealer_prop_sell_vol,
                        dealer_prop_net_buy = EXCLUDED.dealer_prop_net_buy,
                        dealer_hedge_buy_vol = EXCLUDED.dealer_hedge_buy_vol,
                        dealer_hedge_sell_vol = EXCLUDED.dealer_hedge_sell_vol,
                        dealer_hedge_net_buy = EXCLUDED.dealer_hedge_net_buy,
                        total_inst_net_buy = EXCLUDED.total_inst_net_buy,
                        issued_shares = EXCLUDED.issued_shares,
                        foreign_avail_shares = EXCLUDED.foreign_avail_shares,
                        foreign_held_shares = EXCLUDED.foreign_held_shares,
                        foreign_avail_ratio = EXCLUDED.foreign_avail_ratio,
                        foreign_holding_ratio = EXCLUDED.foreign_holding_ratio,
                        foreign_limit_ratio = EXCLUDED.foreign_limit_ratio,
                        mainland_limit_ratio = EXCLUDED.mainland_limit_ratio,
                        revenue_current = EXCLUDED.revenue_current,
                        revenue_last_month = EXCLUDED.revenue_last_month,
                        revenue_last_year_month = EXCLUDED.revenue_last_year_month,
                        mom_growth = EXCLUDED.mom_growth,
                        yoy_growth = EXCLUDED.yoy_growth,
                        cum_revenue_curr = EXCLUDED.cum_revenue_curr,
                        cum_revenue_last = EXCLUDED.cum_revenue_last,
                        cum_yoy_growth = EXCLUDED.cum_yoy_growth,
                        revenue_notes = EXCLUDED.revenue_notes,
                        fs_accounts = EXCLUDED.fs_accounts
                """))

                conn.execute(query, {"start_date": start_date, "end_date": end_date})            
                conn.commit()
                logger.info("✨ [DB] Research tables refreshed.")
            except Exception as e:
                conn.rollback()
                logger.error(f"🔥 [DB] Failed to refresh research tables: {e}")
                raise
    def load_research_table(
        self,
        start_date: date,
        end_date: date,
    ) -> pl.DataFrame:
        """
        載入統整資料集 (Research Table Loader)

        Args:
            start_date: 起始日期
            end_date: 結束日期

        Returns:
            pd.DataFrame: MultiIndex (date, company_code)
        """
        stmt = (
            select(ResearchEquityDaily)
            .where(
                and_(
                    ResearchEquityDaily.date >= start_date,
                    ResearchEquityDaily.date <= end_date
                )
            )
            .order_by(ResearchEquityDaily.date.asc(), ResearchEquityDaily.company_code.asc())
        )

        try:
            print(f"🚀 正在讀取資料：{start_date} 到 {end_date}...")

            # 將 SQLAlchemy 轉為具備完整參數的純 SQL 字串
            # Polars 的 read_database 在使用 connectorx 時不接受 SQLAlchemy 物件
            raw_sql = str(
                stmt.compile(
                    dialect=self.session.bind.dialect, 
                    compile_kwargs={"literal_binds": True}
                )
            )

            # 使用 connectorx 讀取（記憶體效率最高）
            df = pl.read_database_uri(
                query=raw_sql,
                uri=settings.database_url,
                engine="connectorx",
            )

            if df.is_empty():
                print("⚠️ 該日期範圍內沒有資料。")
                return df

            # 下修資料精度（Downcasting）
            # 預設的 Float64 非常耗空間，金融數據通常 Float32 綽綽有餘
            df = df.with_columns([
                pl.col(pl.Float64).cast(pl.Float32),  # 空間減半
                pl.col("company_code").cast(pl.Utf8),
            ])

            df = df.sort(["date", "company_code"])
            print(f"✅ 讀取成功！共 {df.height} 筆資料。")
            print(f"📊 預估記憶體佔用: {df.estimated_size('mb'):.2f} MB")
            print(df)
            return df

        except Exception as e:
            print(f"❌ 讀取失敗: {e}")
            return None
        