"""
Backtest Orchestrator - 回測流程編排器
========================================

完整回測流程（5 層架構）：
┌──────────────────────────────────────────────────────────────┐
│  0. Data Loading         (Repository)  原始 OHLCV + 多資料源 │
│  1. Feature Pipeline     (data_layer)  原始資料 → 技術指標   │
│  2. Signal Pipeline      (backtest_layer) 特徵截面 → 訊號    │
│  3. Risk Pipeline        (backtest_layer) 風控過濾           │
│  4. Portfolio Construction(backtest_layer) 決定目標權重      │
│  5. Execution Engine     (backtest_layer) 訂單撮合 + 持倉更新│
└──────────────────────────────────────────────────────────────┘

架構職責分離原則：
  Repository        → 取原始資料（不計算指標）
  FeaturePipeline   → 計算指標（不做策略判斷）
  Strategy          → 產生 TradeProposal（不查 DB、不計算指標）
  SignalPipeline    → 將 TradeProposal 轉換為 combined_signal DataFrame
  RiskPipeline      → 過濾訊號（不產生新訊號）
  PC Manager        → 決定權重（不感知 DB）
  Engine            → 執行成交（不做決策）
"""

import logging
from typing import Dict, Any, List, Optional
from datetime import date
import pandas as pd

from quant.backtest_layer.config import BacktestConfig
from quant.backtest_layer.signal_pipeline import SignalPipeline
from quant.backtest_layer.risk_pipeline import RiskPipeline
from quant.backtest_layer.engine import BacktestEngine
from quant.backtest_layer.portfolio import Portfolio
from quant.backtest_layer.performance import PerformanceAnalyzer
from quant.backtest_layer.portfolio_construction import (
    PortfolioConstructionManager,
    PortfolioConstructionConfig,
    SizingMethod
)
from quant.backtest_layer.execution_models import ExecutionModel
from quant.risk_layer.risk_manager import RiskManager, RiskLimits
from quant.domain_layer.universe.trading_calendar_manager import get_last_trading
from quant.domain_layer.trading.trade_proposal import TradeProposal, ProposalAction
from quant.data_layer.loaders.trading_calendar_data_loader import TradingCalendarDataLoader
from quant.data_layer.loaders.research_table_data_loader import ResearchTableDataLoader
from quant.infrastructure.database.postgres_client import db_client
from quant.data_layer.pipelines.feature_pipeline import FeaturePipeline

logger = logging.getLogger(__name__)


# ══════════════════════════════════════════════════════════════════════════════
# 內部輔助函數
# ══════════════════════════════════════════════════════════════════════════════

def _collect_required_features(strategies: List["StrategyConfig"]) -> List[str]:
    """
    從所有策略收集不重複的特徵需求清單。

    遍歷 config.strategies（List[StrategyConfig]），呼叫每個策略的
    get_required_features()，合併去重後回傳。

    Args:
        strategies: BacktestConfig.strategies，型別為 List[StrategyConfig]
                    StrategyConfig.strategy_instance 為實際策略物件

    Returns:
        List[str]: 去重後的特徵名稱清單
                   例如 ['EMA_5', 'EMA_20', 'SMA_5', 'SMA_20', 'SMA_5_prev']
    """
    all_features: List[str] = []

    for strat_cfg in strategies:
        strategy = strat_cfg.strategy_instance
        if strategy is None:
            continue

        if hasattr(strategy, "get_required_features"):
            features = strategy.get_required_features()
            all_features.extend(features)
            logger.debug(
                f"[FeatureCollect] {strat_cfg.strategy_type}: {features}"
            )
        else:
            logger.warning(
                f"[FeatureCollect] 策略 {type(strategy).__name__} "
            )

    return sorted(set(all_features))


def _build_proposals_from_strategies(
    strategies: List["StrategyConfig"],
    daily_cross_section: pd.DataFrame,
    current_positions: Dict
) -> List[TradeProposal]:
    """
    呼叫各策略的 generate_proposals()，彙整所有 TradeProposal。

    Args:
        strategies:           BacktestConfig.strategies
        daily_cross_section:  當日截面特徵 DataFrame
                              index=company_code, columns=特徵欄位
        current_positions:    當前持倉 dict {symbol: qty}

    Returns:
        List[TradeProposal]: 所有策略彙整後的提議清單
    """
    all_proposals: List[TradeProposal] = []

    for strat_cfg in strategies:
        strategy   = strat_cfg.strategy_instance
        strat_type = strat_cfg.strategy_type

        if strategy is None:
            continue

        if hasattr(strategy, "generate_proposals"):
            try:
                proposals = strategy.generate_proposals(
                    daily_data=daily_cross_section,
                    current_positions=current_positions
                )
                all_proposals.extend(proposals)
                logger.debug(
                    f"[SignalGen] {strat_type}: {len(proposals)} proposals"
                )
            except Exception as exc:
                logger.error(
                    f"[SignalGen] 策略 {strat_type} 執行失敗，跳過本日。"
                    f"錯誤：{exc}",
                    exc_info=True
                )
        else:
            logger.warning(
                f"[SignalGen] 策略 {type(strategy).__name__} "
                f"未實作 generate_proposals()，跳過。"
                f"請升級為新式策略介面。"
            )

    return all_proposals


# ══════════════════════════════════════════════════════════════════════════════
# 主類別
# ══════════════════════════════════════════════════════════════════════════════

class BacktestOrchestrator:
    """
    回測流程編排器

    協調以下管線（依序）：
    0. 資料載入              - Repository → raw Polars DataFrame
    1. FeaturePipeline      - raw → 技術指標 MultiIndex pd.DataFrame
    2. SignalPipeline       - TradeProposal → combined_signal DataFrame
    3. RiskPipeline         - 過濾訊號
    4. Portfolio Construction - 決定目標權重
    5. Engine               - 撮合成交

    設計原則：
    - Stateless：每次 run() 獨立執行，不依賴外部狀態
    - FeaturePipeline 在回測開始前一次性計算所有特徵（批次計算）
    - 逐日迴圈只做截面取用（get_daily_cross_section），不重複計算指標
    - TradeProposal → combined_signal 的格式轉換由 SignalPipeline.from_proposals()
      負責，Orchestrator 不持有任何格式橋接邏輯
    """

    def __init__(
        self,
        config: BacktestConfig,
        risk_limits: Optional[RiskLimits] = None,
        pc_config: Optional[PortfolioConstructionConfig] = None,
        execution_model: Optional[ExecutionModel] = None,
    ):
        """
        Args:
            config:                 BacktestConfig（期間、策略、資金）
            risk_limits:            風控限制（None 則使用預設）
            pc_config:              Portfolio Construction 配置（None 則等權重）
            execution_model:        成交模型
        """
        self.config = config
        self.risk_limits = risk_limits or RiskLimits()
        self.pc_config = pc_config or PortfolioConstructionConfig()
        self.execution_model = execution_model

    # ──────────────────────────────────────────────────────────────────────
    # 公開介面
    # ──────────────────────────────────────────────────────────────────────

    def run(self) -> Dict[str, Any]:
        """
        執行完整回測流程。

        Returns:
            Dict 含：
            - success         : bool
            - equity_curve    : pd.DataFrame
            - fills           : pd.DataFrame
            - orders          : pd.DataFrame
            - metrics         : Dict（績效指標）
            - risk_statistics : Dict（風控統計）
            - pc_log          : pd.DataFrame（PC 歷史）
        """
        try:
            return self._run_internal()
        except Exception as exc:
            logger.exception("回測發生未預期錯誤")
            return {"success": False, "error": str(exc)}

    # ──────────────────────────────────────────────────────────────────────
    # 私有：主流程
    # ──────────────────────────────────────────────────────────────────────

    def _run_internal(self) -> Dict[str, Any]:

        # ══════════════════════════════════════════════
        # Step 0：資料載入
        # ══════════════════════════════════════════════
        logger.info("=" * 60)
        logger.info("Step 0: Data Loading")
        logger.info("=" * 60)

        raw_data, trading_calendar = self._load_data()

        if raw_data is None or (hasattr(raw_data, "empty") and raw_data.empty):
            raise ValueError("Market data not provided or empty")
        if trading_calendar is None or trading_calendar.empty:
            raise ValueError("Trading calendar not provided or empty")

        # ══════════════════════════════════════════════
        # Step 1：Feature Pipeline
        #
        # 流程說明：
        #   raw_data： Polars DataFrame  - 來自 load_research_table()
        #
        #   FeaturePipeline.transform()，
        #   內部統一處理後輸出 Pandas MultiIndex (date, company_code)。
        # ══════════════════════════════════════════════
        logger.info("=" * 60)
        logger.info("Step 1: Feature Pipeline (batch compute)")
        logger.info("=" * 60)

        # 1-a. 收集所有策略的特徵需求
        required_features = _collect_required_features(self.config.strategies)
        logger.info(f"Required features ({len(required_features)}): {required_features}")

        # 1-b. 建立並執行 FeaturePipeline
        feature_pipeline = FeaturePipeline(required_features=required_features)
        features_df = feature_pipeline.transform(raw_data)
        #   features_df : pd.DataFrame
        #   MultiIndex  : (date, company_code)
        #   columns     : close_price + 所有計算好的技術指標

        if features_df.empty:
            raise ValueError("FeaturePipeline 輸出為空，請確認原始資料內容")

        feature_dates = (
            features_df.index
            .get_level_values("date")
            .drop_duplicates()
            .sort_values()
        )
        logger.info(
            f"Features computed: {len(features_df)} rows, "
            f"{len(features_df.columns)} cols, "
            f"{len(feature_dates)} trading days"
        )

        # ══════════════════════════════════════════════
        # Step 2：初始化核心組件
        # ══════════════════════════════════════════════
        logger.info("=" * 60)
        logger.info("Step 2: Initializing Core Components")
        logger.info("=" * 60)

        portfolio     = Portfolio(initial_capital=self.config.initial_capital)
        risk_manager  = RiskManager(limits=self.risk_limits, portfolio=portfolio)
        pc_manager    = PortfolioConstructionManager(config=self.pc_config)
        engine        = BacktestEngine(
            initial_capital=self.config.initial_capital,
            risk_manager=risk_manager,
            execution_model=self.execution_model
        )
        risk_pipeline = RiskPipeline(
            risk_manager=risk_manager,
            portfolio=portfolio,
            enable_stock_level=True,
            enable_portfolio_level=True
        )
        analyzer = PerformanceAnalyzer()

        # ══════════════════════════════════════════════
        # Step 3：逐日回測迴圈
        # ══════════════════════════════════════════════
        logger.info("=" * 60)
        logger.info("Step 3: Daily Backtest Loop")
        logger.info("=" * 60)

        # ── 迴圈只跑「回測期間」，warmup 資料只作為指標計算的歷史底料
        #    features_df 包含 (warmup起始 ~ end_date) 的完整資料
        #    但回測迴圈只從 config.data.start_date 開始跑
        backtest_start = pd.Timestamp(self.config.data.start_date)
        backtest_end   = pd.Timestamp(self.config.data.end_date)

        trading_dates = feature_dates[
            (feature_dates >= backtest_start) &
            (feature_dates <= backtest_end)
        ]
        total_days = len(trading_dates)

        logger.info(
            f"Backtest period: {backtest_start.date()} ~ {backtest_end.date()}, "
            f"{total_days} trading days"
        )

        for i, current_date in enumerate(trading_dates):
            logger.info(f"\n{'─' * 60}")
            logger.info(f"Trading Day {i + 1}/{total_days}: {current_date.date()}")
            logger.info(f"{'─' * 60}")

            # ── 模擬實盤：今天盤前決策只能看「前一交易日」的資料
            #    current_date  = 今天（模擬決策時間點，也是撮合日）
            #    last_trade_date = 前一交易日（取特徵截面的日期）
            last_trade_date_raw = get_last_trading(
                trading_calendar=trading_calendar,
                current_date=current_date,
                is_backtest=True
            )
            # ── 強制統一為 pd.Timestamp，確保與 features_df MultiIndex 的
            #    date level 型別一致（get_last_trading 回傳 datetime.date，
            #    而 FeaturePipeline 輸出的 index 是 pd.Timestamp）
            last_trade_date = pd.Timestamp(last_trade_date_raw)

            logger.info(
                f"  Decision: use data from {last_trade_date.date()} "
                f"→ execute on {current_date.date()}"
            )

            # ────────────────────────────────────────────────────────
            # Step 3.1：取出當日特徵截面（供策略使用）
            #
            # daily_cross_section 格式：
            #   index   : company_code
            #   columns : SMA_5, SMA_20, SMA_5_prev, EMA_5, EMA_20, HV_20, ...
            # ────────────────────────────────────────────────────────
            daily_cross_section = feature_pipeline.get_daily_cross_section(
                features_df=features_df,
                target_date=last_trade_date
            )

            if daily_cross_section.empty:
                logger.warning(
                    f"  [3.1] 日期 {last_trade_date} 無特徵截面資料，跳過本日"
                )
                continue

            logger.info(
                f"  [3.1] Cross-section: "
                f"{len(daily_cross_section)} stocks × "
                f"{len(daily_cross_section.columns)} features"
            )

            # ────────────────────────────────────────────────────────
            # Step 3.2：Signal Generation（各策略產生 TradeProposal）
            #           → SignalPipeline 轉換為 combined_signal DataFrame
            #
            # 流程：
            #   strategy.generate_proposals()  → List[TradeProposal]
            #   SignalPipeline.from_proposals() → combined_signal DataFrame
            #                                    （交棒給 RiskPipeline）
            # ────────────────────────────────────────────────────────
            logger.info("  [3.2] Signal Generation (generate_proposals)")

            raw_proposals = _build_proposals_from_strategies(
                strategies=self.config.strategies,
                daily_cross_section=daily_cross_section,
                current_positions=engine.portfolio.positions
            )

            n_buy  = sum(1 for p in raw_proposals if p.is_buy())
            n_sell = sum(1 for p in raw_proposals if p.is_sell())
            logger.info(f"       Proposals: {n_buy} buy, {n_sell} sell")

            combined_signal = SignalPipeline.from_proposals(
                proposals=raw_proposals,
                all_symbols=daily_cross_section.index.tolist()
            )

            # ────────────────────────────────────────────────────────
            # Step 3.3：Risk Pipeline（以 FeaturePipeline 輸出取代原始資料）
            #
            # risk_pipeline.run() 的 market_data 參數
            # 使用 features_df（含收盤價）而非原始 raw_data，
            # 確保 RiskManager 有足夠資訊計算停損/停利。
            # ────────────────────────────────────────────────────────
            logger.info("  [3.3] Risk Pipeline")

            # 截取到「前一交易日」（含歷史）的特徵資料，供 RiskPipeline 評估
            # last_trade_date 是前一交易日，確保不偷看當日資料
            features_upto_today = features_df.loc[:last_trade_date]

            adjusted_signal = risk_pipeline.run(
                signals=combined_signal,
                market_data=features_upto_today,
                current_date=last_trade_date
            )

            rp_stats = risk_pipeline.get_statistics()
            logger.info(
                f"       Risk overrides: "
                f"{rp_stats['stock_level_overrides']} stock, "
                f"{rp_stats['portfolio_level_overrides']} portfolio"
            )

            # ────────────────────────────────────────────────────────
            # Step 3.4：Portfolio Construction
            # ────────────────────────────────────────────────────────
            logger.info("  [3.4] Portfolio Construction")

            step_date = (
                current_date.date()
                if isinstance(current_date, pd.Timestamp)
                else current_date
            )

            pc_result = pc_manager.run(
                signals=adjusted_signal,
                market_data=features_upto_today,
                current_positions=engine.portfolio.positions,
                total_equity=engine.portfolio.get_total_value(),
                current_date=last_trade_date
            )

            logger.info(
                f"       PC: "
                f"{pc_result.metadata.get('buy_proposals', 0)} buy, "
                f"{pc_result.metadata.get('sell_proposals', 0)} sell, "
                f"total_weight={pc_result.metadata.get('total_weight', 0):.3f}"
            )

            # ────────────────────────────────────────────────────────
            # Step 3.5：Execution Engine
            # ────────────────────────────────────────────────────────
            logger.info("  [3.5] Execution Engine")

            # 取次日收盤快照（供 NextOpenExecution 使用）
            next_bar_data = None
            if i + 1 < total_days:
                next_date = trading_dates[i + 1]
                next_cross = feature_pipeline.get_daily_cross_section(
                    features_df=features_df,
                    target_date=next_date
                )
                if not next_cross.empty:
                    next_bar_data = next_cross

            # 撮合用當日市場快照
            # market_data 傳入的是「前一交易日」截面（用於計算撮合參考價）
            # current_date 是「今天」（撮合日），Engine 用此日期記帳
            current_market_snapshot = daily_cross_section

            engine.step(
                current_date=step_date,
                proposals=pc_result.proposals,
                market_data=current_market_snapshot,
                next_bar_data=next_bar_data
            )

            # ── 更新風控狀態
            risk_manager.update_state(engine.portfolio)

            logger.info(
                f"       Day End: "
                f"equity={engine.portfolio.get_total_value():,.2f}, "
                f"cash={engine.portfolio.cash:,.2f}, "
                f"positions={len(engine.portfolio.positions)}"
            )

        # ══════════════════════════════════════════════
        # Step 4：績效計算
        # ══════════════════════════════════════════════
        logger.info("=" * 60)
        logger.info("Step 4: Performance Analytics")
        logger.info("=" * 60)

        results = engine.get_results()

        metrics = analyzer.calculate(
            equity_df=results["equity_curve"],
            fills=engine.fill_history,
            initial_capital=self.config.initial_capital
        )
        results["metrics"] = metrics
        logger.info("\n" + analyzer.format_report(metrics))

        results["risk_statistics"] = {
            "risk_pipeline": risk_pipeline.get_statistics(),
            "risk_manager":  risk_manager.get_statistics()
        }
        results["pc_log"]  = pc_manager.get_log()
        results["success"] = True

        logger.info("Backtest orchestration completed successfully")
        return results

    # ──────────────────────────────────────────────────────────────────────
    # 私有：資料載入
    # ──────────────────────────────────────────────────────────────────────

    def _load_data(self) -> tuple:
        """
        載入原始行情資料與交易日曆。

        資料路徑選擇邏輯：
          1. config.market_data 已預載 → 直接使用

        Warmup 說明：
          回測第一天（start_date）需要使用「前一交易日」的資料來產生訊號，
          且技術指標（SMA_20 等）需要足夠的歷史資料才能計算。
          因此資料載入的實際起始日 = start_date - warmup_days（日曆天）。

          warmup_days 來自 DataConfig（預設 60），乘以 2 是因為需跨越週末/假日，
          確保即使連假也能取到足夠的交易日數。

        Returns:
            tuple: (raw_data, trading_calendar)
                   raw_data 型別：Polars DataFrame 或 Pandas DataFrame
        """
        from datetime import timedelta

        # ── 計算實際資料起始日（含 warmup 緩衝）
        warmup_calendar_days = self.config.data.warmup_days * 2
        data_start = self.config.data.start_date - timedelta(days=warmup_calendar_days)
        data_end   = self.config.data.end_date

        logger.info(
            f"Data range: {data_start} ~ {data_end} "
            f"(warmup={self.config.data.warmup_days} trading days, "
            f"buffer={warmup_calendar_days} calendar days)"
        )

        # ── 行情資料
        if self.config.market_data is not None:
            logger.info("Using pre-loaded market data from config")
            raw_data = self.config.market_data
        else:
            logger.info("Loading data from database...")
            with db_client.get_session() as session:
                data_loader = ResearchTableDataLoader(session)

                raw_data = data_loader.run(
                        start_date=data_start,
                        end_date=data_end,
                )


        # ── 交易日曆
        if self.config.trading_calendar is not None:
            logger.info("Using pre-loaded trading calendar from config")
            trading_calendar = self.config.trading_calendar
        else:
            with db_client.get_session() as session:
                trading_calendar_loader = TradingCalendarDataLoader(session)
                trading_calendar = trading_calendar_loader.run()

        return raw_data, trading_calendar


# ══════════════════════════════════════════════════════════════════════════════
# 便捷函數
# ══════════════════════════════════════════════════════════════════════════════

def run_backtest_from_config(
    config: BacktestConfig,
    risk_limits: Optional[RiskLimits] = None,
    pc_config: Optional[PortfolioConstructionConfig] = None,
    execution_model: Optional[ExecutionModel] = None,
) -> Dict[str, Any]:
    """
    從 BacktestConfig 執行完整回測。

    Args:
        config:                 回測配置
        risk_limits:            風險限制
        pc_config:              投資組合建構配置
        execution_model:        成交模型

    Returns:
        Dict: 完整回測結果

    Example:
        >>> results = run_backtest_from_config(
        ...     config=my_config,
        ...     pc_config=PortfolioConstructionConfig(
        ...         sizing_method=SizingMethod.RISK_PARITY
        ...     )
        ... )
        >>> print(results["metrics"]["sharpe_ratio"])
    """
    orchestrator = BacktestOrchestrator(
        config=config,
        risk_limits=risk_limits,
        pc_config=pc_config,
        execution_model=execution_model,
    )

    return orchestrator.run()