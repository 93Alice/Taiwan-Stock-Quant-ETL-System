import logging
from sqlalchemy.orm import Session

from quant.infrastructure.crawlers.financial_crawler import FinancialCrawler
from quant.infrastructure.transformers.financial_transformer import FinancialTransformer
from quant.infrastructure.loaders.financial_loader import FinancialLoader

from core.account_code_mapper import get_account_mapper
from quant.data_layer.models.market_data import FinancialAccountDef

logger = logging.getLogger(__name__)


class FinancialStatementPipeline:
    """
    財務報表匯入流程協調器（Pipeline / Orchestrator）

    職責：
    1. 串接 crawler -> transformer -> loader
    2. 預先載入 DB 中的會計科目定義到 AccountCodeMapper
    3. 確保 account_code 一致性
    """

    def __init__(self, session: Session):
        self.session = session
        self.crawler = FinancialCrawler()
        self.transformer = FinancialTransformer()
        self.loader = FinancialLoader()
        self.mapper = get_account_mapper()
        
        self._preload_account_definitions()

    # ---------- Public API ----------

    def run(
        self,
        company_code: str,
        year: int,
        season: int,
        report_type: str = "C"
    ) -> bool:
        """
        執行完整財報匯入流程 (單一公司/單一季度)
        Returns:
            bool: 執行成功回傳 True, 失敗回傳 False
        """

        logger.info(
            f"🚀 Start pipeline: {company_code} {year} Q{season} ({report_type})"
        )

        try:
            # 1. Crawl
            soup = self.crawler.fetch_raw_html(company_code, year, season, report_type)
            if not soup:
                logger.warning(f"⚠️  No HTML data found for {company_code}")
                return False

            # 2. Transform
            meta_info = {
                "company_code": company_code,
                "year": year,
                "season": season,
                "report_type": report_type
            }
            records = self.transformer.transform(soup, meta_info)
            
            if not records:
                logger.warning(f"⚠️  No records extracted for {company_code}")
                return False

            # 3. Load
            self.loader.load(records, self.session)

            logger.info("🎉 Pipeline finished successfully")
            return True
            
        except Exception as e:
            logger.error(f"❌ Pipeline failed for {company_code}: {e}", exc_info=True)
            raise e

    # ---------- Internal Methods ----------

    def _preload_account_definitions(self) -> None:
        """
        從資料庫載入既有會計科目定義到 AccountCodeMapper

        目的：
        - DB 已存在 -> 使用既有 account_code
        - DB 不存在 -> transformer 期間自動產生 AUTO code
        """

        logger.info("📥 Preloading account definitions from DB...")

        try:
            rows = self.session.query(
                FinancialAccountDef.account_code,
                FinancialAccountDef.account_name_zh,
                FinancialAccountDef.sheet_type
            ).all()

            if not rows:
                logger.info("ℹ️ No account definitions found in DB")
                return

            records = [
                {
                    "account_code": r.account_code,
                    "account_name": r.account_name_zh,
                    "sheet_type": r.sheet_type
                }
                for r in rows
            ]

            self.mapper.build_from_records(records)
            logger.info(f"✅ Loaded {len(records)} account definitions into mapper")
            
        except Exception as e:
            logger.error(f"⚠️ Failed to preload definitions: {e}")