import logging
from typing import List
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session
from quant.infrastructure.database.postgres_client import db_client
from quant.data_layer.models.market_data import (
    DailyQuote, MarketIndex, DailyMarketStat, DailyMarketBreadth
)

logger = logging.getLogger(__name__)

class DailyMarketLoader:
    """
    負責將轉換後的每日盤後資料載入資料庫
    使用 Upsert (Insert on Conflict Update) 確保資料冪等性
    """

    def load(self, data: dict):
        session = db_client.get_session()
        try:
            if data.get("stats"):
                self._upsert_stats(session, data["stats"])
            
            if data.get("indices"):
                self._upsert_indices(session, data["indices"])
                
            if data.get("quotes"):
                self._upsert_quotes(session, data["quotes"])

            if data.get("breadth"):
                self._upsert_breadth(session, data["breadth"])
                
            session.commit()
            logger.info("Successfully loaded daily market data.")
        except Exception as e:
            session.rollback()
            logger.error(f"Failed to load data: {e}")
            raise
        finally:
            session.close()

    def _upsert_stats(self, session: Session, stats: List[DailyMarketStat]):
        for stat in stats:
            stmt = insert(DailyMarketStat).values(
                date=stat.date,
                total_trade_value=stat.total_trade_value,
                total_trade_volume=stat.total_trade_volume,
                total_transactions=stat.total_transactions
            )
            do_update_stmt = stmt.on_conflict_do_update(
                index_elements=['date'],
                set_={
                    'total_trade_value': stmt.excluded.total_trade_value,
                    'total_trade_volume': stmt.excluded.total_trade_volume,
                    'total_transactions': stmt.excluded.total_transactions
                }
            )
            session.execute(do_update_stmt)

    def _upsert_indices(self, session: Session, indices: List[MarketIndex]):
        if not indices: 
            return
        
        values = [{
            "index_name": idx.index_name, 
            "date": idx.date,
            "index_value": idx.index_value, 
            "index_change": idx.index_change,
            "change_percent": idx.change_percent
        } 
        for idx in indices
        ]
        
        stmt = insert(MarketIndex).values(values)
        do_update_stmt = stmt.on_conflict_do_update(
            index_elements=['index_name', 'date'],
            set_={
                'index_value': stmt.excluded.index_value, 
                'index_change': stmt.excluded.index_change,
                'change_percent': stmt.excluded.change_percent
                }
        )
        session.execute(do_update_stmt)

    def _upsert_quotes(self, session: Session, quotes: List[DailyQuote]):
        if not quotes: 
            return
        
        values = [{
            "company_code": q.company_code, 
            "date": q.date,
            "open_price": q.open_price, 
            "high_price": q.high_price, 
            "low_price": q.low_price, 
            "close_price": q.close_price,
            "price_change": q.price_change, 
            "change_percent": q.change_percent,
            "trade_volume": q.trade_volume, 
            "trade_value": q.trade_value, 
            "transaction_count": q.transaction_count,
            "pe_ratio": q.pe_ratio,
            "best_bid_price": q.best_bid_price, 
            "best_bid_vol": q.best_bid_vol,
            "best_ask_price": q.best_ask_price, 
            "best_ask_vol": q.best_ask_vol
            } 
            for q in quotes
        ]
        
        stmt = insert(DailyQuote).values(values)
        do_update_stmt = stmt.on_conflict_do_update(
            index_elements=['company_code', 'date'],
            set_={
                'open_price': stmt.excluded.open_price, 
                'close_price': stmt.excluded.close_price,
                'high_price': stmt.excluded.high_price, 
                'low_price': stmt.excluded.low_price,
                'price_change': stmt.excluded.price_change, 
                'change_percent': stmt.excluded.change_percent,
                'trade_volume': stmt.excluded.trade_volume, 
                'trade_value': stmt.excluded.trade_value,
                'best_bid_price': stmt.excluded.best_bid_price, 
                'best_bid_vol': stmt.excluded.best_bid_vol,
                'best_ask_price': stmt.excluded.best_ask_price, 
                'best_ask_vol': stmt.excluded.best_ask_vol
            }
        )
        session.execute(do_update_stmt)

    def _upsert_breadth(self, session: Session, breadth_list: List[DailyMarketBreadth]):
        if not breadth_list: return
        
        values = [{
            "date": b.date, 
            "breadth_type": b.breadth_type,
            "category": b.category,
            "total_issues": b.total_issues, 
            "limit_issues": b.limit_issues
        } for b in breadth_list]
        
        stmt = insert(DailyMarketBreadth).values(values)
        
        do_update_stmt = stmt.on_conflict_do_update(
            index_elements=['date', 'breadth_type', 'category'], 
            set_={
                'total_issues': stmt.excluded.total_issues,
                'limit_issues': stmt.excluded.limit_issues
            }
        )
        session.execute(do_update_stmt)    