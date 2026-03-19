"""
FeaturePipeline - 技術特徵計算器
==================================

職責（單一職責原則）：
  1. 接受外部傳入的原始行情 DataFrame（Polars 或 Pandas）
  2. 統一轉換為 Pandas MultiIndex (date, company_code)
  3. 批次計算技術指標（SMA / EMA / HV 等）
  4. 提供型別安全的截面查詢介面

設計原則：
  - 不依賴 DB：原始資料由上層（Orchestrator / Repository）負責載入
  - 不感知策略邏輯：只計算特徵，由策略決定如何使用
  - 型別安全：內外介面統一使用 pd.Timestamp，避免 date/Timestamp 混用
  - 冪等性：相同輸入永遠產生相同輸出
  - 可在 Live Trading / Research 場景複用

支援的特徵（依 required_features 按需計算）：
  SMA_N    : N 日簡單移動平均（基準欄位：close_price 或 adj_close）
  EMA_N    : N 日指數移動平均
  HV_N     : N 日歷史波動率（對數收益率標準差 × sqrt(252)）
  ATR_N    : N 日平均真實振幅
  VOLUME_Z : 成交量 Z-score（相對 20 日均量）

架構位置：
  data_layer/pipelines/feature_pipeline.py
  ↑ 被 application_layer/orchestrators/backtest_orchestrator.py 使用
  ↑ 未來可被 live_trading_layer 使用
"""

import logging
import re
from typing import List, Optional

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)


# ──────────────────────────────────────────────────────────────────────────────
# Helper
# ──────────────────────────────────────────────────────────────────────────────

def _is_polars(obj) -> bool:
    """判斷物件是否為 Polars DataFrame。"""
    try:
        import polars as pl
        return isinstance(obj, pl.DataFrame)
    except ImportError:
        return False


# ──────────────────────────────────────────────────────────────────────────────
# 常數
# ──────────────────────────────────────────────────────────────────────────────

# 各特徵族的基準欄位（依優先順序嘗試）
_CLOSE_CANDIDATES  = ["close_price", "adj_close", "close"]
_HIGH_CANDIDATES   = ["high_price", "high"]
_LOW_CANDIDATES    = ["low_price", "low"]
_VOLUME_CANDIDATES = ["trade_volume", "volume"]

# 支援的特徵 prefix（正則匹配）
_FEATURE_PATTERNS = {
    "SMA":      re.compile(r"^SMA_(\d+)$", re.IGNORECASE),
    "EMA":      re.compile(r"^EMA_(\d+)$", re.IGNORECASE),
    "HV":       re.compile(r"^HV_(\d+)$",  re.IGNORECASE),
    "ATR":      re.compile(r"^ATR_(\d+)$", re.IGNORECASE),
    "VOLUME_Z": re.compile(r"^VOLUME_Z$",  re.IGNORECASE),
}


# ──────────────────────────────────────────────────────────────────────────────
# FeaturePipeline
# ──────────────────────────────────────────────────────────────────────────────

class FeaturePipeline:
    """
    技術特徵計算器。

    使用方式（Orchestrator 視角）：

        pipeline = FeaturePipeline(required_features=["SMA_5", "SMA_20", "EMA_5"])
        features_df = pipeline.transform(raw_data)          # 批次計算，一次性
        cross = pipeline.get_daily_cross_section(           # 逐日取截面
            features_df=features_df,
            target_date=last_trade_date                     # pd.Timestamp 或 date
        )
    """

    def __init__(self, required_features: Optional[List[str]] = None):
        """
        Args:
            required_features: 需要計算的特徵名稱列表，例如 ["SMA_5", "EMA_20"]。
                               None 或空列表時不計算任何額外指標（僅做格式轉換）。
        """
        self.required_features: List[str] = required_features or []
        # 解析各族需要哪些週期
        self._parsed = self._parse_required_features(self.required_features)

    # ──────────────────────────────────────────────────────────────────────
    # 公開介面
    # ──────────────────────────────────────────────────────────────────────

    def transform(self, raw_data) -> pd.DataFrame:
        """
        將原始行情資料轉換為帶技術指標的 MultiIndex DataFrame。

        Args:
            raw_data: Polars DataFrame 或 Pandas DataFrame。
                      必要欄位：date, company_code, close_price（或其別名）。

        Returns:
            pd.DataFrame
            - MultiIndex : (date[pd.Timestamp], company_code[str])
            - columns    : 原始欄位 + 所有 required_features

        Raises:
            ValueError: 原始資料為空或缺少必要欄位。
        """
        logger.info("[FeaturePipeline] 開始 transform...")

        # 1. 統一轉為 Pandas，確保 MultiIndex 格式
        df = self._to_pandas_multiindex(raw_data)

        if df.empty:
            raise ValueError("[FeaturePipeline] 原始資料為空")

        # 2. 找到基準欄位（close / high / low / volume）
        base_cols = self._resolve_base_columns(df)

        # 3. 按需計算各族特徵
        df = self._compute_features(df, base_cols)

        df.index.names = ["date", "company_code"]

        logger.info(
            f"[FeaturePipeline] 完成，共 {len(df)} 筆，"
            f"特徵欄位：{list(df.columns)}"
        )
        return df

    def get_daily_cross_section(
        self,
        features_df: pd.DataFrame,
        target_date,
    ) -> pd.DataFrame:
        """
        從 features_df 中取出指定日期的截面。

        型別安全設計：target_date 無論傳入 datetime.date、str、pd.Timestamp，
        內部都統一轉換為 pd.Timestamp 再查詢，避免型別不匹配。

        Args:
            features_df : transform() 的輸出，MultiIndex (date, company_code)。
            target_date : 目標日期（pd.Timestamp / datetime.date / str）。

        Returns:
            pd.DataFrame
            - index   : company_code
            - columns : 與 features_df 相同
            - 若該日期不存在，回傳空 DataFrame（不拋例外）。
        """
        # ── 型別安全：強制轉為 pd.Timestamp
        try:
            ts = pd.Timestamp(target_date)
        except Exception:
            logger.warning(f"[FeaturePipeline] 無法轉換日期：{target_date!r}")
            return pd.DataFrame()

        # ── 取截面
        try:
            cross = features_df.xs(ts, level="date")
        except KeyError:
            # xs 找不到時直接回 warning，不拋例外（讓 orchestrator 決定如何處理）
            logger.warning(f"[FeaturePipeline] 日期 {ts.date()} 不存在於資料中")
            return pd.DataFrame()

        return cross

    # ──────────────────────────────────────────────────────────────────────
    # 私有：格式轉換
    # ──────────────────────────────────────────────────────────────────────

    def _to_pandas_multiindex(self, raw_data) -> pd.DataFrame:
        """
        將 Polars 或 Pandas DataFrame 統一轉換為 Pandas MultiIndex。

        支援兩種輸入格式：
          A. Polars DataFrame  → 先 .to_pandas() 再建 MultiIndex
          B. Pandas DataFrame  → 直接處理（可能已有 MultiIndex 或是 flat）
        """
        # ── A. Polars → Pandas
        if _is_polars(raw_data):
            df = raw_data.to_pandas()
        else:
            df = raw_data.copy()

        # ── 若已是 MultiIndex，直接確保 Timestamp 型別後回傳
        if isinstance(df.index, pd.MultiIndex):
            df = self._ensure_timestamp_index(df)
            return df

        # ── Flat DataFrame：需要 date + company_code 欄位
        required = {"date", "company_code"}
        missing  = required - set(df.columns)
        if missing:
            raise ValueError(f"[FeaturePipeline] 缺少必要欄位：{missing}")

        # 轉換 date 欄位型別
        df["date"] = pd.to_datetime(df["date"])

        # 建立 MultiIndex
        df = df.set_index(["date", "company_code"]).sort_index()

        return df

    @staticmethod
    def _ensure_timestamp_index(df: pd.DataFrame) -> pd.DataFrame:
        """
        確保 MultiIndex 的 date level 是 pd.Timestamp（而非 datetime.date 或 str）。
        """
        idx = df.index
        date_level = idx.get_level_values(0)

        # 若已是 Timestamp，直接回傳
        if isinstance(date_level, pd.DatetimeIndex):
            return df

        # 轉換
        new_dates = pd.to_datetime(date_level)
        code_level = idx.get_level_values(1)
        new_idx = pd.MultiIndex.from_arrays(
            [new_dates, code_level],
            names=idx.names or ["date", "company_code"]
        )
        df = df.copy()
        df.index = new_idx
        return df.sort_index()

    # ──────────────────────────────────────────────────────────────────────
    # 私有：欄位解析
    # ──────────────────────────────────────────────────────────────────────

    @staticmethod
    def _resolve_base_columns(df: pd.DataFrame) -> dict:
        """
        從 DataFrame 的欄位中找到各類基準欄位。

        Returns:
            dict: {
                "close":  欄位名稱（str）或 None,
                "high":   欄位名稱（str）或 None,
                "low":    欄位名稱（str）或 None,
                "volume": 欄位名稱（str）或 None,
            }
        """
        def first_match(candidates):
            for c in candidates:
                if c in df.columns:
                    return c
            return None

        return {
            "close":  first_match(_CLOSE_CANDIDATES),
            "high":   first_match(_HIGH_CANDIDATES),
            "low":    first_match(_LOW_CANDIDATES),
            "volume": first_match(_VOLUME_CANDIDATES),
        }

    # ──────────────────────────────────────────────────────────────────────
    # 私有：特徵計算調度
    # ──────────────────────────────────────────────────────────────────────

    @staticmethod
    def _parse_required_features(required_features: List[str]) -> dict:
        """
        解析 required_features 列表，提取各族需要的週期。

        Example:
            ["SMA_5", "SMA_20", "EMA_5", "HV_20"] →
            {
                "SMA": [5, 20],
                "EMA": [5],
                "HV":  [20],
                "ATR": [],
                "VOLUME_Z": False,
            }
        """
        parsed = {k: [] for k in _FEATURE_PATTERNS}
        parsed["VOLUME_Z"] = False

        for feat in required_features:
            feat_upper = feat.upper()
            for family, pattern in _FEATURE_PATTERNS.items():
                m = pattern.match(feat_upper)
                if m:
                    if family == "VOLUME_Z":
                        parsed["VOLUME_Z"] = True
                    else:
                        window = int(m.group(1))
                        if window not in parsed[family]:
                            parsed[family].append(window)
                    break

        return parsed

    def _compute_features(self, df: pd.DataFrame, base_cols: dict) -> pd.DataFrame:
        """
        根據 _parsed 分派各族指標計算。
        每族獨立計算，計算前先驗證基準欄位是否存在。
        """
        close_col  = base_cols["close"]
        high_col   = base_cols["high"]
        low_col    = base_cols["low"]
        volume_col = base_cols["volume"]

        # SMA
        for w in sorted(self._parsed.get("SMA", [])):
            col = f"SMA_{w}"
            if col in df.columns:
                continue
            if close_col is None:
                logger.warning(f"[FeaturePipeline] 計算 {col} 需要 close 欄位，但找不到，跳過")
                continue
            df[col] = (
                df.groupby(level="company_code", sort=False)[close_col]
                .transform(lambda x: x.rolling(w, min_periods=1).mean())
            )

        # EMA
        for w in sorted(self._parsed.get("EMA", [])):
            col = f"EMA_{w}"
            if col in df.columns:
                continue
            if close_col is None:
                logger.warning(f"[FeaturePipeline] 計算 {col} 需要 close 欄位，但找不到，跳過")
                continue
            df[col] = (
                df.groupby(level="company_code", sort=False)[close_col]
                .transform(lambda x: x.ewm(span=w, adjust=False, min_periods=1).mean())
            )

        # HV (歷史波動率，年化)
        for w in sorted(self._parsed.get("HV", [])):
            col = f"HV_{w}"
            if col in df.columns:
                continue
            if close_col is None:
                logger.warning(f"[FeaturePipeline] 計算 {col} 需要 close 欄位，但找不到，跳過")
                continue
            df[col] = (
                df.groupby(level="company_code", sort=False)[close_col]
                .transform(
                    lambda x: (
                        np.log(x / x.shift(1))
                        .rolling(w, min_periods=2)
                        .std() * np.sqrt(252)
                    )
                )
            )

        # ATR
        for w in sorted(self._parsed.get("ATR", [])):
            col = f"ATR_{w}"
            if col in df.columns:
                continue
            if high_col is None or low_col is None or close_col is None:
                logger.warning(f"[FeaturePipeline] 計算 {col} 需要 high/low/close 欄位，但找不到，跳過")
                continue
            # True Range per stock
            grp = df.groupby(level="company_code", sort=False)
            prev_close = grp[close_col].transform(lambda x: x.shift(1))
            tr = pd.concat([
                df[high_col] - df[low_col],
                (df[high_col] - prev_close).abs(),
                (df[low_col]  - prev_close).abs(),
            ], axis=1).max(axis=1)
            df[col] = (
                tr.groupby(level="company_code")
                .transform(lambda x: x.rolling(w, min_periods=1).mean())
            )

        # VOLUME_Z
        if self._parsed.get("VOLUME_Z"):
            col = "VOLUME_Z"
            if col not in df.columns:
                if volume_col is None:
                    logger.warning("[FeaturePipeline] 計算 VOLUME_Z 需要 volume 欄位，但找不到，跳過")
                else:
                    grp = df.groupby(level="company_code", sort=False)[volume_col]
                    vol_mean = grp.transform(lambda x: x.rolling(20, min_periods=1).mean())
                    vol_std  = grp.transform(lambda x: x.rolling(20, min_periods=2).std())
                    df[col]  = (df[volume_col] - vol_mean) / vol_std.replace(0, np.nan)

        return df