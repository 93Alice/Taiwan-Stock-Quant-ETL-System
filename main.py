"""
FastAPI 應用程式入口
===================

提供 API 服務與自動化資料庫初始化。
"""

import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI
import uvicorn

from scripts.ops.init_db import init_database

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    FastAPI 生命週期管理器
    
    1. Startup: 應用程式啟動前執行
       - 檢查資料庫連線
       - 自動建立/修補 Partition Table
    2. Yield: 應用程式運行中
    3. Shutdown: 應用程式關閉時執行
    """
    logger.info("🚀 System Starting Up...")
    
    try:
        logger.info("Running database initialization tasks...")
        init_database()
        logger.info("Database initialization completed.")
        
    except Exception as e:
        logger.critical(f"🔥 Critical Startup Error: {e}")
        raise e
    
    yield
    
    logger.info("🛑 System Shutting Down...")


app = FastAPI(
    title="Quant Data Service",
    description="Quantitative Financial Data API with Auto-Partitioning",
    version="1.0.0",
    lifespan=lifespan
)


@app.get("/health")
async def health_check():
    """簡單的健康檢查 API"""
    return {"status": "ok", "service": "quant-data-layer"}


if __name__ == "__main__":
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)