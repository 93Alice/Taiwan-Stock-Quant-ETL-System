import logging
import pandas as pd
from sqlalchemy.orm import Session
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert

from core.domain_keys import StockField
from core.schema_manager import SchemaRegistry
from quant.data_layer.models.market_data import MonthlyRevenue, CompanyBasicInfo

logger = logging.getLogger(__name__)


class MOPSRevenueLoader:
    """
    MOPS 月營收資料載入器
    
    職責:
    1. 將 DataFrame 寫入資料庫
    2. 處理 Upsert 邏輯 (Insert or Update)
    3. 分離維度表與事實表
    4. 自動維護資料庫分區 (Auto-create Partitions)
    
    設計原則: Single Responsibility - 只負責資料庫操作
    """

    # SECURITY: DDL 操作白名單，防止 SQL Injection
    ALLOWED_TABLES = {"monthly_revenues"}

    def load(self, df: pd.DataFrame, session: Session) -> None:
        """
        批次載入數據到資料庫
        
        Args:
            df: 標準化的 DataFrame
            session: SQLAlchemy Session
            
        Raises:
            Exception: 資料庫操作失敗
        """
        if df.empty:
            logger.warning(" No data to load")
            return

        logger.info(f"💾 Loading {len(df)} records...")

        try:
            # Step 0: 確保分區存在
            self._ensure_partitions(df, session)

            # Step 1: 載入公司基本資料
            self._load_company_info(df, session)
            
            # Step 2: 載入營收資料
            self._load_revenue_data(df, session)
            
            session.commit()
            logger.info(" Data loaded successfully")
            
        except Exception as e:
            session.rollback()
            logger.error(f" Load failed: {e}", exc_info=True)
            raise

    def _ensure_partitions(self, df: pd.DataFrame, session: Session) -> None:
        """
        檢查並建立缺失的年份分區表
        
        SECURITY NOTE: 
        此函式涉及動態 DDL (Dynamic SQL)，嚴禁直接串接未經清洗的外部輸入。
        必須使用白名單 (Allowed Tables) 與嚴格型別檢查 (Strict Type Check)。
        """
        year_col = SchemaRegistry.get_col_name(StockField.YEAR)
        
        if year_col not in df.columns:
            return

        years = df[year_col].unique()
        
        # 定義目標主表並檢查白名單
        table_name = "monthly_revenues"
        if table_name not in self.ALLOWED_TABLES:
            raise ValueError(f"Security Alert: Table '{table_name}' is not in the allowed DDL whitelist.")

        for year in years:
            try:
                safe_year = int(year)
                
                # 檢查: 合理的年份範圍 (避免異常數值建立錯誤分區)
                if not (1980 <= safe_year <= 2100):
                    logger.warning(f"Skipping partition creation for invalid year: {safe_year}")
                    continue

                partition_name = f"{table_name}_{safe_year}"
                
                # 執行原生 SQL 建立分區 (IF NOT EXISTS)
                # 這裡的變數已經過白名單(table_name)與型別強制轉換(safe_year)
                sql = text(f"""
                    CREATE TABLE IF NOT EXISTS {partition_name}
                    PARTITION OF {table_name}
                    FOR VALUES FROM ({safe_year}) TO ({safe_year + 1});
                """)
                session.execute(sql)
                # 這裡不 commit，讓外層統一 commit
            except ValueError:
                 logger.error(f"Invalid year format detected: {year}")
            except Exception as e:
                logger.warning(f" Failed to create partition for year {year}: {e}")

    def _load_company_info(self, df: pd.DataFrame, session: Session) -> None:
        """
        載入公司基本資料 (Dimension Table)
        
        策略: Upsert - 如果公司已存在則更新名稱和產業別
        """
        company_cols = [
            SchemaRegistry.get_col_name(StockField.COMPANY_CODE),
            SchemaRegistry.get_col_name(StockField.COMPANY_NAME),
            SchemaRegistry.get_col_name(StockField.INDUSTRY_CATEGORY)
        ]
        
        # 去重 (同一個檔案中可能有重複的公司)
        company_df = df[company_cols].drop_duplicates(
            subset=[SchemaRegistry.get_col_name(StockField.COMPANY_CODE)]
        )
        
        if company_df.empty:
            logger.warning(" No company data to load")
            return
        
        company_records = company_df.to_dict('records')
        
        stmt = insert(CompanyBasicInfo).values(company_records)
        
        update_cols = {
            col: getattr(stmt.excluded, col) 
            for col in company_cols 
            if col != SchemaRegistry.get_col_name(StockField.COMPANY_CODE)
        }
        
        stmt = stmt.on_conflict_do_update(
            index_elements=[SchemaRegistry.get_col_name(StockField.COMPANY_CODE)],
            set_=update_cols
        )
        
        session.execute(stmt)
        logger.info(f"    Updated {len(company_records)} company records")

    def _load_revenue_data(self, df: pd.DataFrame, session: Session) -> None:
        """
        載入營收資料 (Fact Table)
        
        策略: Upsert - 如果 (公司, 年, 月) 已存在則更新所有營收欄位
        """
        fact_cols = [
            SchemaRegistry.get_col_name(k) for k in [
                StockField.COMPANY_CODE,
                StockField.YEAR,
                StockField.MONTH,
                StockField.REVENUE_CURRENT,
                StockField.REVENUE_LAST_MONTH,
                StockField.REVENUE_LAST_YEAR_MONTH,
                StockField.MOM_GROWTH,
                StockField.YOY_GROWTH,
                StockField.CUMULATIVE_REVENUE_CURRENT,
                StockField.CUMULATIVE_REVENUE_LAST,
                StockField.CUMULATIVE_YOY_GROWTH,
                StockField.NOTES
            ] if SchemaRegistry.get_col_name(k) in df.columns
        ]
        
        fact_records = df[fact_cols].to_dict('records')
        
        if not fact_records:
            logger.warning(" No revenue data to load")
            return
        
        stmt = insert(MonthlyRevenue).values(fact_records)
        
        pk_cols = [
            SchemaRegistry.get_col_name(StockField.COMPANY_CODE),
            SchemaRegistry.get_col_name(StockField.YEAR),
            SchemaRegistry.get_col_name(StockField.MONTH)
        ]
        
        update_cols = {
            col: getattr(stmt.excluded, col) 
            for col in fact_cols 
            if col not in pk_cols
        }
        
        stmt = stmt.on_conflict_do_update(
            index_elements=pk_cols,
            set_=update_cols
        )
        
        session.execute(stmt)
        logger.info(f"    Updated {len(fact_records)} revenue records")