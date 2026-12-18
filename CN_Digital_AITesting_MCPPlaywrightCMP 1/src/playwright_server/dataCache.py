import time
import threading
from typing import Dict, Any, Optional
from dataclasses import dataclass
import json
from datetime import datetime

@dataclass
class CacheItem:
    """缓存项数据结构"""
    data: Any
    timestamp: float
    expire_seconds: int = 1800  # 30分钟 = 1800秒

class DataCache:
    """带过期时间的全局数据缓存"""
    
    def __init__(self):
        self._cache: Dict[str, CacheItem] = {}
        self._lock = threading.RLock()
        self._cleanup_interval = 300  # 每5分钟清理一次过期数据
        self._last_cleanup = time.time()
    
    def set(self, key: str, data: Any, expire_seconds: int = 1800) -> None:
        """保存数据到缓存
        
        Args:
            key: 缓存键
            data: 要缓存的数据
            expire_seconds: 过期时间（秒），默认30分钟
        """
        with self._lock:
            self._cache[key] = CacheItem(
                data=data,
                timestamp=time.time(),
                expire_seconds=expire_seconds
            )
            self._auto_cleanup()
    
    def get(self, key: str) -> Optional[Any]:
        """获取缓存数据
        
        Args:
            key: 缓存键
            
        Returns:
            缓存的数据，如果不存在或已过期则返回None
        """
        with self._lock:
            if key not in self._cache:
                return None
            
            item = self._cache[key]
            if self._is_expired(item):
                del self._cache[key]
                return None
            
            return item.data
    
    def get_with_metadata(self, key: str) -> Optional[Dict]:
        """获取缓存数据及元信息
        
        Args:
            key: 缓存键
            
        Returns:
            包含数据和元信息的字典，如果不存在或已过期则返回None
        """
        with self._lock:
            if key not in self._cache:
                return None
            
            item = self._cache[key]
            if self._is_expired(item):
                del self._cache[key]
                return None
            
            return {
                'data': item.data,
                'timestamp': item.timestamp,
                'expire_time': item.timestamp + item.expire_seconds,
                'expire_seconds': item.expire_seconds,
                'remaining_seconds': self._get_remaining_seconds(item)
            }
    
    def delete(self, key: str) -> bool:
        """删除缓存项
        
        Args:
            key: 缓存键
            
        Returns:
            是否成功删除
        """
        with self._lock:
            if key in self._cache:
                del self._cache[key]
                return True
            return False
    
    def exists(self, key: str) -> bool:
        """检查缓存项是否存在且未过期
        
        Args:
            key: 缓存键
            
        Returns:
            是否存在且有效
        """
        with self._lock:
            if key not in self._cache:
                return False
            
            item = self._cache[key]
            if self._is_expired(item):
                del self._cache[key]
                return False
            
            return True
    
    def clear(self) -> None:
        """清空所有缓存"""
        with self._lock:
            self._cache.clear()
    
    def clear_expired(self) -> int:
        """清理过期缓存项
        
        Returns:
            清理的缓存项数量
        """
        with self._lock:
            expired_keys = [
                key for key, item in self._cache.items()
                if self._is_expired(item)
            ]
            
            for key in expired_keys:
                del self._cache[key]
            
            self._last_cleanup = time.time()
            return len(expired_keys)
    
    def get_all_keys(self) -> list:
        """获取所有未过期的缓存键"""
        with self._lock:
            self._auto_cleanup()
            return list(self._cache.keys())
    
    def get_stats(self) -> Dict:
        """获取缓存统计信息"""
        with self._lock:
            self._auto_cleanup()
            return {
                'total_items': len(self._cache),
                'memory_usage': self._estimate_memory_usage(),
                'last_cleanup': self._last_cleanup
            }
    
    def _is_expired(self, item: CacheItem) -> bool:
        """检查缓存项是否过期"""
        return time.time() - item.timestamp > item.expire_seconds
    
    def _get_remaining_seconds(self, item: CacheItem) -> float:
        """获取剩余有效时间（秒）"""
        elapsed = time.time() - item.timestamp
        remaining = item.expire_seconds - elapsed
        return max(0, remaining)
    
    def _auto_cleanup(self) -> None:
        """自动清理过期数据"""
        current_time = time.time()
        if current_time - self._last_cleanup > self._cleanup_interval:
            self.clear_expired()
    
    def _estimate_memory_usage(self) -> int:
        """估算内存使用量（字节）"""
        try:
            return sum(
                len(json.dumps(item.data).encode('utf-8'))
                for item in self._cache.values()
            )
        except:
            return 0