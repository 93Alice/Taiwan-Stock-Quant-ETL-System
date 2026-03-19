# =============================================================================
# Makefile - Windows Optimized
# =============================================================================

VENV = .venv

# 偵測作業系統並設定路徑與編碼指令
ifeq ($(OS), Windows_NT)
    BIN = $(VENV)\Scripts
    PYTHON = $(BIN)\python.exe
    PIP = $(PYTHON) -m pip
    SET_UTF8 = @chcp 65001 > nul
    INSTALLED_FLAG = $(VENV)\installed.flag
    RM = rd /s /q
	# 建立檔案的指令，使用引號確保內容正確
    CREATE_CHECK_SCRIPT = @echo import urllib.request > check_api.py && \
                          @echo import sys >> check_api.py && \
                          @echo try: >> check_api.py && \
                          @echo     resp = urllib.request.urlopen('http://localhost:8000/health', timeout=5) >> check_api.py && \
                          @echo     code = resp.getcode() >> check_api.py && \
                          @echo     body = resp.read().decode() >> check_api.py && \
                          @echo     print(f"狀態碼: {code}") >> check_api.py && \
                          @echo     print(f"回傳內容: {body}") >> check_api.py && \
                          @echo     if code == 200: print("✅ [成功] API 服務正常運作！") >> check_api.py && \
                          @echo     else: sys.exit(1) >> check_api.py && \
                          @echo except Exception as e: >> check_api.py && \
                          @echo     print(f"❌ [失敗] 無法連線至 API: {e}") >> check_api.py && \
                          @echo     sys.exit(1) >> check_api.py	
else
    BIN = $(VENV)/bin
    PYTHON = $(BIN)/python
    PIP = $(PYTHON) -m pip
    SET_UTF8 = 
    INSTALLED_FLAG = $(VENV)/installed.flag
    RM = rm -rf
	CREATE_CHECK_SCRIPT = @printf "import urllib.request\nimport sys\ntry:\n    resp = urllib.request.urlopen('http://localhost:8000/health', timeout=5)\n    code = resp.getcode()\n    body = resp.read().decode()\n    print(f'狀態碼: {code}')\n    print(f'回傳內容: {body}')\n    if code == 200: print('✅ [成功] API 服務正常運作！')\n    else: sys.exit(1)\nexcept Exception as e:\n    print(f'❌ [失敗] 無法連線至 API: {e}')\n    sys.exit(1)\n" > check_api.py
endif

.PHONY: help api check init-db scheduler etl-daily etl-financial etl-revenue etl-institutional etl-foreign \
        backfill backfill-interactive backtest monte_carlo capacity clean setup-env

# 說明文件
help:
	$(SET_UTF8)
	@echo "--- 專案管理指令 ---"
	@echo "  make api                  - 啟動 FastAPI 服務 (自動執行 init-db)"
	@echo "  make check                - [驗證] 自動測試 API 健康檢查接口"
	@echo "  make init-db              - 初始化資料庫與分區"
	@echo "  make scheduler            - 執行排程"
	@echo "  make backfill-interactive - 執行互動式資料回補"
	@echo "  make backtest             - 執行回測"
	@echo "  make monte_carlo          - 執行蒙地卡羅模擬"
	@echo "  make clean                - 刪除虛擬環境(手動清除舊的環境: rmdir /s /q .venv)"

# --- 環境管理邏輯 ---

# 自動判斷：如果 requirements.txt 變動，更新虛擬環境並執行資料庫初始化
$(INSTALLED_FLAG): requirements.txt
	$(SET_UTF8)
	@if not exist $(VENV) ( \
		echo 正在建立虛擬環境... && \
		python -m venv $(VENV) \
	)
	@echo 偵測到環境變動或尚未初始化，正在更新套件...
	$(PIP) install --upgrade pip
	$(PIP) install -r requirements.txt
	@echo 正在自動偵測並建立資料庫缺失分區 (2015-未來3年)...
	$(PYTHON) -m scripts.ops.init_db
	@echo . > $(INSTALLED_FLAG)

# 確保環境與資料庫分區已就緒的內部指令
setup-env: $(INSTALLED_FLAG)

# --- 執行指令 ---

# 啟動 FastAPI 服務 (對應 python main.py)
api: setup-env
	$(SET_UTF8)
	@echo 🚀 正在啟動 API 服務...
	$(PYTHON) main.py

# 自動化驗證 API 狀態 (使用 Python 的 urllib 避免依賴外部 curl)
check:
	$(SET_UTF8)
	@echo 🔍 正在產生驗證腳本並測試 API 健康狀態...
	$(CREATE_CHECK_SCRIPT)
	@$(PYTHON) check_api.py
	@if exist check_api.py del check_api.py
	@echo 🔍 驗證 Swagger UI 路徑: http://localhost:8000/docs

init-db: setup-env
	$(PYTHON) -m scripts.cli.ops_commands init-db

scheduler: setup-env
	$(PYTHON) -m scripts.cli.ops_commands scheduler

etl-daily: setup-env
	$(PYTHON) -m scripts.cli.etl_commands daily-market --days 1

etl-financial: setup-env
	$(PYTHON) -m scripts.cli.etl_commands financial --code $(CODE) --year $(YEAR) --season $(SEASON)

etl-revenue: setup-env
	$(PYTHON) -m scripts.cli.etl_commands revenue --year $(YEAR) --month $(MONTH)

etl-institutional: setup-env
	$(PYTHON) -m scripts.cli.etl_commands institutional --today

etl-foreign: setup-env
	$(PYTHON) -m scripts.cli.etl_commands foreign-holding --days 1

backfill: setup-env
	$(PYTHON) -m scripts.cli.ops_commands backfill --year $(YEAR) --month $(MONTH)

backfill-interactive: setup-env
	$(PYTHON) -m scripts.cli.ops_commands backfill --interactive

backtest: setup-env
	$(PYTHON) -m quant.application_layer.run_backtest

monte_carlo: setup-env
	$(PYTHON) -m quant.application_layer.run_monte_carlo

capacity: setup-env
	$(PYTHON) -m quant.application_layer.run_capacity

clean:
	$(SET_UTF8)
	@echo 清理虛擬環境中...
	@if exist $(VENV) $(RM) $(VENV)