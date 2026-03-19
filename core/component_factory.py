"""
組件工廠 (Component Factory)
===========================

負責根據配置動態創建 ETL 組件實例。
實現 Factory Pattern 和 Dependency Injection。

職責：
1. 動態導入類別
2. 管理組件實例化
3. 支持組件替換和擴展
4. 提供組件緩存
"""

import logging
from typing import Any, Dict, Optional
from functools import lru_cache

logger = logging.getLogger(__name__)


class ComponentFactory:
    """
    組件工廠類別
    
    使用範例:
        factory = ComponentFactory()
        crawler = factory.create_component(
            "quant.infrastructure.crawlers.daily_market_crawler.DailyMarketCrawler"
        )
    """
    
    def __init__(self, enable_cache: bool = False):
        """
        初始化工廠
        
        Args:
            enable_cache: 是否啟用類別緩存
        """
        self.enable_cache = enable_cache
        self._class_cache: Dict[str, type] = {}
    
    def create_component(
        self, 
        class_path: str, 
        *args, 
        **kwargs
    ) -> Any:
        """
        根據完整類別路徑創建組件實例
        
        Args:
            class_path: 完整類別路徑 (e.g., "module.submodule.ClassName")
            *args: 傳遞給類別建構子的位置參數
            **kwargs: 傳遞給類別建構子的關鍵字參數
            
        Returns:
            組件實例
            
        Raises:
            ImportError: 如果模組導入失敗
            AttributeError: 如果類別不存在
        """
        try:
            component_class = self._get_class(class_path)
            
            instance = component_class(*args, **kwargs)
            
            logger.debug(f"✅ Created component: {class_path}")
            return instance
            
        except Exception as e:
            logger.error(f"❌ Failed to create component {class_path}: {e}")
            raise
    
    def _get_class(self, class_path: str) -> type:
        """
        取得類別物件
        
        Args:
            class_path: 完整類別路徑
            
        Returns:
            type: 類別物件
        """
        if self.enable_cache and class_path in self._class_cache:
            return self._class_cache[class_path]

        module_path, class_name = class_path.rsplit(".", 1)
        module = __import__(module_path, fromlist=[class_name])
        component_class = getattr(module, class_name)

        if self.enable_cache:
            self._class_cache[class_path] = component_class
        
        return component_class
    
    def create_components_from_config(
        self, 
        config: Dict[str, str],
        component_args: Optional[Dict[str, Dict]] = None
    ) -> Dict[str, Any]:
        """
        根據配置字典批量創建組件
        
        Args:
            config: 組件配置 {component_name: class_path}
            component_args: 各組件的初始化參數 {component_name: {args_dict}}
            
        Returns:
            Dict[str, Any]: {component_name: instance}
            
        """
        component_args = component_args or {}
        components = {}
        
        for component_name, class_path in config.items():
            args = component_args.get(component_name, {})
            components[component_name] = self.create_component(class_path, **args)
        
        return components
    
    def clear_cache(self):
        """清除類別緩存"""
        self._class_cache.clear()
        logger.debug("🗑️ Component cache cleared")


# ============================================================================
# 全域工廠實例 (Singleton)
# ============================================================================

_factory_instance: Optional[ComponentFactory] = None


def get_component_factory(enable_cache: bool = False) -> ComponentFactory:
    """
    取得全域組件工廠實例 (Singleton Pattern)
    
    Args:
        enable_cache: 是否啟用緩存（僅在首次創建時有效）
        
    Returns:
        ComponentFactory: 工廠實例
    """
    global _factory_instance
    
    if _factory_instance is None:
        _factory_instance = ComponentFactory(enable_cache=enable_cache)
    
    return _factory_instance