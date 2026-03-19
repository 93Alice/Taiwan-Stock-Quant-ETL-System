"""
Job 組件配置檔案
===============

定義所有 ETL Job 的組件配置，支持依賴注入和靈活替換。
遵循 Open-Closed Principle: 對擴展開放，對修改封閉。

配置結構:
{
    "job_key": {
        "name": "顯示名稱",
        "components": {
            "crawler": "完整類別路徑",
            "transformer": "完整類別路徑", 
            "loader": "完整類別路徑"
        },
        "description": "描述"
    }
}
"""

from typing import Dict, Any

# ============================================================================
# Job 名稱常數 (多語系支持)
# ============================================================================

JOB_NAMES = {
    "daily_market": "每日盤後資料 (Daily Market Data)",
    "institutional": "三大法人買賣超 (Institutional Investors)",
    "foreign_holding": "外資持股統計 (Foreign Holding)",
    "revenue": "月營收資料 (Monthly Revenue)",
    "financial": "財務報表 (Financial Statement)",
    "holiday": "市場開休市日期 (Holiday Schedule)",
    "research": "整合所有市場資料表更新 (Research Table Refresh)",
}


# ============================================================================
# Job 組件配置 (Component Configuration)
# ============================================================================

JOB_COMPONENTS_CONFIG = {
    "daily_market": {
        "name": JOB_NAMES["daily_market"],
        "components": {
            "crawler": "quant.infrastructure.crawlers.daily_market_crawler.DailyMarketCrawler",
            "transformer": "quant.infrastructure.transformers.daily_market_transformer.DailyMarketTransformer",
            "loader": "quant.infrastructure.loaders.daily_market_loader.DailyMarketLoader"
        },
        "description": "包含每日收盤行情(全部(不含權證、牛熊證))、大盤指數、大盤統計資訊、漲跌證券數合計"
    },
    
    "institutional": {
        "name": JOB_NAMES["institutional"],
        "components": {
            "crawler": "quant.infrastructure.crawlers.institutional_crawler.InstitutionalCrawler",
            "transformer": "quant.infrastructure.transformers.institutional_transformer.InstitutionalTransformer",
            "loader": "quant.infrastructure.loaders.institutional_loader.InstitutionalLoader"
        },
        "description": "外資、投信、自營商每日買賣超統計"
    },
    
    "foreign_holding": {
        "name": JOB_NAMES["foreign_holding"],
        "components": {
            "crawler": "quant.infrastructure.crawlers.foreign_holding_crawler.ForeignHoldingCrawler",
            "transformer": "quant.infrastructure.transformers.foreign_holding_transformer.ForeignHoldingTransformer",
            "loader": "quant.infrastructure.loaders.foreign_holding_loader.ForeignHoldingLoader"
        },
        "description": "外資及陸資投資持股統計"
    },
    
    "revenue": {
        "name": JOB_NAMES["revenue"],
        "components": {
            "crawler": "quant.infrastructure.crawlers.revenue_crawler.MOPSRevenueCrawler",
            "transformer": "quant.infrastructure.transformers.revenue_transformer.MOPSRevenueTransformer",
            "loader": "quant.infrastructure.loaders.revenue_loader.MOPSRevenueLoader"
        },
        "description": "上市櫃公司每月營收公告資料"
    },
    
    "financial": {
        "name": JOB_NAMES["financial"],
        "components": {
            "crawler": "quant.infrastructure.crawlers.financial_crawler.FinancialCrawler",
            "transformer": "quant.infrastructure.transformers.financial_transformer.FinancialTransformer",
            "loader": "quant.infrastructure.loaders.financial_loader.FinancialLoader"
        },
        "description": "季度財務報表（資產負債表、損益表、現金流量表）"
    },

    "holiday": {
        "name": JOB_NAMES["holiday"],
        "components": {
            "crawler": "quant.infrastructure.crawlers.holiday_crawler.HolidayCrawler",
            "transformer": "quant.infrastructure.transformers.holiday_transformer.HolidayTransformer",
            "loader": "quant.infrastructure.loaders.holiday_loader.HolidayLoader"
        },
        "description": "年度開休市行事曆 (含週末、國定假日、補班補假判定)"
    },
    "research": {
        "name": JOB_NAMES["research"],
        "components": {
            "crawler": None,
            "transformer": None,
            "loader": "quant.application_layer.jobs.research_job.ResearchETLJob"
        },
        "description": "每日排程結束後，更新研究用寬表數據"
    }
}


# ============================================================================
# Helper Functions
# ============================================================================

def get_job_config(job_key: str) -> Dict[str, Any]:
    """
    取得 Job 的完整配置
    
    Args:
        job_key: Job 識別碼
        
    Returns:
        Dict: Job 配置字典
        
    Raises:
        ValueError: 如果 job_key 不存在
    """
    if job_key not in JOB_COMPONENTS_CONFIG:
        raise ValueError(f"Unknown job key: {job_key}")
    
    return JOB_COMPONENTS_CONFIG[job_key]


def get_job_name(job_key: str) -> str:
    """
    取得 Job 的顯示名稱
    
    Args:
        job_key: Job 識別碼
        
    Returns:
        str: 顯示名稱
    """
    return JOB_NAMES.get(job_key, job_key)


def get_component_path(job_key: str, component_type: str) -> str:
    """
    取得指定組件的類別路徑
    
    Args:
        job_key: Job 識別碼
        component_type: 組件類型 ('crawler', 'transformer', 'loader')
        
    Returns:
        str: 完整類別路徑
        
    Raises:
        ValueError: 如果 job_key 或 component_type 不存在
    """
    config = get_job_config(job_key)
    
    if component_type not in config["components"]:
        raise ValueError(f"Unknown component type: {component_type} for job: {job_key}")
    
    return config["components"][component_type]