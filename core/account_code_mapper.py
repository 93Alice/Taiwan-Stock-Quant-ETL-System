import re
import hashlib
from typing import Dict, Tuple
from collections import defaultdict


class AccountCodeMapper:
    """
    AccountCodeMapper
    -----------------
    - 以 account_code 為主鍵
    - 同一 code 出現多個名稱時，選擇最長（最完整）的名稱
    - 不使用任何 fuzzy / similarity 比對
    - 官方代號（2019+）具有最高優先權
    """

    def __init__(self):
        # code -> list of {name, sheet_type}
        self._code_to_records = defaultdict(list)

        # (normalized_name, sheet_type) -> code
        self._name_to_code: Dict[Tuple[str, str], str] = {}

        # code -> (best_name, sheet_type)
        self._code_to_name: Dict[str, Tuple[str, str]] = {}

    # ---------- Public Interfaces ----------

    def build_from_records(self, records: list) -> Dict[str, Dict]:
        """
        使用 records 建立 account 定義表
        （行為等同 extract_account_definitions）
        """
        for record in records:
            self.register_record(record)

        self._build_definitions()

        return {
            code: {
                "account_code": code,
                "account_name_zh": name,
                "sheet_type": sheet_type,
            }
            for code, (name, sheet_type) in self._code_to_name.items()
        }

    def get_standard_code(self, account_name: str, sheet_type: str) -> str:
        """
        根據名稱取得標準代號
        - 找得到 → 回傳對應 code
        - 找不到 → 產生 AUTO code
        """
        normalized = self._normalize_name(account_name)
        key = (normalized, sheet_type)

        if key in self._name_to_code:
            return self._name_to_code[key]

        auto_code = self._generate_auto_code(account_name, sheet_type)
        self._name_to_code[key] = auto_code
        self._code_to_name[auto_code] = (account_name, sheet_type)
        return auto_code

    def register_official_code(
        self,
        account_code: str,
        account_name: str,
        sheet_type: str,
    ):
        """
        註冊官方會計科目代號（2019+）
        - 官方代號視為權威
        - 覆寫 AUTO code（若已存在）
        """
        if not account_code or not account_name:
            return

        normalized = self._normalize_name(account_name)
        key = (normalized, sheet_type)

        # name -> code（官方代號為權威）
        self._name_to_code[key] = account_code

        # code -> name
        self._code_to_name[account_code] = (account_name, sheet_type)

    def export_mapping(self) -> Dict:
        """匯出目前 mapping 狀態"""
        return {
            "name_to_code": {
                f"{name}|{stype}": code
                for (name, stype), code in self._name_to_code.items()
            },
            "code_to_name": {
                code: f"{name}|{stype}"
                for code, (name, stype) in self._code_to_name.items()
            },
        }

    # ---------- Internal Methods ----------

    def register_record(self, record: dict):
        """註冊單筆原始資料"""
        code = record.get("account_code")
        name = record.get("account_name")
        sheet_type = record.get("sheet_type")

        if not code or not name:
            return

        self._code_to_records[code].append(
            {"name": name, "sheet_type": sheet_type}
        )

    def _build_definitions(self):
        """為每個 code 選擇最完整的名稱"""
        for code, records in self._code_to_records.items():
            best = max(records, key=lambda x: len(x["name"]))

            self._code_to_name[code] = (best["name"], best["sheet_type"])

            normalized = self._normalize_name(best["name"])
            self._name_to_code[(normalized, best["sheet_type"])] = code

    def _normalize_name(self, name: str) -> str:
        """移除全形 / 半形空白"""
        return re.sub(r"[　\s]+", "", name).strip()

    def _generate_auto_code(self, name: str, sheet_type: str) -> str:
        """產生 AUTO code"""
        unique_str = f"{sheet_type}_{name}"
        hash_part = hashlib.md5(unique_str.encode("utf-8")).hexdigest()[:6].upper()
        return f"AUTO_{sheet_type}_{hash_part}"


# ---------- Global Singleton ----------

_mapper_instance: AccountCodeMapper | None = None


def get_account_mapper() -> AccountCodeMapper:
    """取得全域 AccountCodeMapper 單例"""
    global _mapper_instance
    if _mapper_instance is None:
        _mapper_instance = AccountCodeMapper()
    return _mapper_instance
