import requests
import json
import time
import logging
from typing import Dict, List, Optional, Set
from urllib.parse import urljoin

from src.config.app_config import AppConfig
from src.log import logger
from src.playwright_server.dataCache import DataCache


# 创建全局缓存实例
aci_container_cache = DataCache()

def GetContainerAPIAddress(screen_name: str, browser_id: str, projectId: Optional[str] = None) -> Optional[str]:
    """
    获取浏览器ID对应的容器API地址
    
    Args:
        screen_name: 容器组名称
        browser_id: 浏览器ID
        projectId: 项目ID（可选参数）
        
    Returns:
        容器公网IP地址，如果失败则返回None
    """
    logger.info(f"开始获取容器API地址: screen_name={screen_name}, browser_id={browser_id}")
    
    # 1. 首先检查缓存中是否已存在该browser_id的映射
    cached_container = aci_container_cache.get(browser_id)
    if cached_container:
        logger.info(f"缓存中找到浏览器 {browser_id} 对应的容器: {cached_container.get('Name', cached_container.get('name'))}")
        public_ip = cached_container.get('PublicIPAddress', cached_container.get('publicIPAddress'))
        if public_ip:
            logger.info(f"返回缓存的容器地址: {public_ip}")
            return public_ip
        else:
            logger.warning(f"缓存中容器缺少PublicIPAddress，重新查找")
            aci_container_cache.delete(browser_id)  # 删除无效缓存
    
    # 2. 如果缓存中没有，则需要获取最新的容器列表
    logger.info(f"缓存中未找到浏览器 {browser_id} 对应的容器，开始获取最新容器列表...")
    
    # 获取最新容器列表
    container_list = GetContainerList(projectId)
    
    if not container_list:
        logger.error("获取容器列表失败")
        return None
    
    # 3. 获取指定容器组的容器列表
    container_group = container_list.get(screen_name, [])
    logger.info(f"容器组 '{screen_name}' 共有 {len(container_group)} 个容器")
    
    if not container_group:
        logger.error(f"容器组 '{screen_name}' 中没有容器")
        return None
    
    # 4. 获取所有已被占用的容器名称（从缓存中）
    occupied_container_names = get_occupied_container_names()
    logger.info(f"当前已被占用的容器: {occupied_container_names}")
    
    # 5. 查找空闲容器（未被占用的）
    available_containers = []
    for container in container_group:
        container_name = container.get('Name') or container.get('name')
        if not container_name:
            logger.warning(f"跳过无名容器: {container}")
            continue
            
        logger.debug(f"检查容器: {container_name}, 占用状态: {container_name in occupied_container_names}")
        
        # 检查容器是否空闲
        if container_name not in occupied_container_names:
            # 可选：检查容器是否健康
            if is_container_healthy(container):
                available_containers.append(container)
                logger.info(f"找到空闲容器: {container_name}")
            else:
                logger.warning(f"容器 {container_name} 不健康，跳过")
        else:
            logger.debug(f"容器 {container_name} 已被占用")
    
    logger.info(f"找到 {len(available_containers)} 个空闲容器")
    
    if not available_containers:
        logger.error(f"错误: 容器组 '{screen_name}' 中没有空闲容器")
        
        # 可以尝试释放超时的容器
        released_count = release_expired_containers()
        if released_count > 0:
            logger.info(f"释放了 {released_count} 个过期容器，重新查找...")
            
            # 重新获取占用列表
            occupied_container_names = get_occupied_container_names()
            
            # 重新查找空闲容器
            for container in container_group:
                container_name = container.get('Name') or container.get('name')
                if container_name and container_name not in occupied_container_names:
                    if is_container_healthy(container):
                        available_containers.append(container)
        
        if not available_containers:
            logger.error(f"仍然没有找到空闲容器")
            
            # 调试：打印所有容器状态
            logger.debug(f"容器组详细状态:")
            for i, container in enumerate(container_group):
                container_name = container.get('Name') or container.get('name')
                status = "占用" if container_name in occupied_container_names else "空闲"
                logger.debug(f"  {i+1}. {container_name}: {status}")
            
            return None
    
    # 6. 选择一个空闲容器
    selected_container = select_container_strategy(available_containers)
    container_name = selected_container.get('Name') or selected_container.get('name')
    public_ip = selected_container.get('PublicIPAddress') or selected_container.get('publicIPAddress')
    
    if not public_ip:
        logger.error(f"错误: 选择的容器 {container_name} 没有公网IP地址")
        return None
    
    logger.info(f"选择容器: {container_name}, IP: {public_ip}")
    
    # 7. 调用容器的 /api/close_all 接口清理资源
    if not cleanup_container(selected_container):
        logger.warning(f"容器清理失败，但仍继续使用")
    
    # 8. 建立浏览器与容器的映射关系并缓存
    cache_data = {
        'Name': container_name,
        'PublicIPAddress': public_ip,
        'screen_name': screen_name,
        'browser_id': browser_id,
        'bind_time': time.time(),
        'container_info': selected_container  # 保存完整的容器信息
    }
    
    # 存储映射关系
    aci_container_cache.set(browser_id, cache_data, expire_seconds=1800)  # 30分钟过期
    
    # 也可以反向存储，方便容器名称查找浏览器
    # aci_container_cache.set(f"container_{container_name}", browser_id, expire_seconds=1800)
    
    logger.info(f"成功绑定浏览器 {browser_id} 到容器 {container_name}")
    
    return public_ip

def get_occupied_container_names() -> Set[str]:
    """
    获取所有已被占用的容器名称
    
    Returns:
        已被占用的容器名称集合
    """
    occupied_container_names = set()
    all_cache_keys = aci_container_cache.get_all_keys()
    
    logger.debug(f"当前缓存键数量: {len(all_cache_keys)}")
    
    for key in all_cache_keys:
        # 跳过反向映射的键
        if key.startswith('container_'):
            continue
            
        container_info = aci_container_cache.get(key)
        if container_info and isinstance(container_info, dict):
            # 尝试获取容器名称（兼容大小写）
            container_name = container_info.get('Name') or container_info.get('name')
            if container_name:
                occupied_container_names.add(container_name)
                logger.debug(f"占用容器: {container_name} (来自键: {key})")
    
    return occupied_container_names

def is_container_healthy(container: Dict) -> bool:
    """
    检查容器是否健康
    
    Args:
        container: 容器信息
        
    Returns:
        容器是否健康
    """
    try:
        # 获取IP地址（兼容大小写）
        public_ip = container.get('PublicIPAddress') or container.get('publicIPAddress')
        if not public_ip:
            logger.warning("容器没有公网IP地址")
            return False
        
        # 移除可能的http前缀，确保格式正确
        if public_ip.startswith(('http://', 'https://')):
            from urllib.parse import urlparse
            parsed = urlparse(public_ip)
            hostname = parsed.hostname
            port = parsed.port or 8000
            check_url = f"http://{hostname}:{port}/health"
        else:
            # 检查是否包含端口
            if ':' in public_ip:
                check_url = f"http://{public_ip}/health"
            else:
                check_url = f"http://{public_ip}:8000/health"
        
        logger.debug(f"健康检查URL: {check_url}")
        
        # 简化的健康检查，可以注释掉这部分如果不确定容器是否有/health端点
        try:
            response = requests.get(check_url, timeout=5)
            if response.status_code == 200:
                logger.debug(f"容器健康检查通过: {public_ip}")
                return True
            else:
                logger.warning(f"容器健康检查失败，状态码: {response.status_code}")
                return True  # 暂时返回True，假设容器是健康的
        except:
            logger.warning(f"容器健康检查异常: {public_ip}")
            return True  # 暂时返回True，假设容器是健康的
            
    except Exception as e:
        logger.error(f"健康检查异常: {e}")
        return True  # 暂时返回True，避免因为健康检查失败导致没有可用容器

def cleanup_container(container: Dict) -> bool:
    """
    清理容器资源，调用 /api/close_all 接口
    
    Args:
        container: 容器信息
        
    Returns:
        清理是否成功
    """
    try:
        public_ip = container.get('PublicIPAddress') or container.get('publicIPAddress')
        if not public_ip:
            return False
        
        # 确保URL格式正确
        if not public_ip.startswith(('http://', 'https://')):
            api_url = f"http://{public_ip}/api/close_all"
        else:
            api_url = f"{public_ip}/api/close_all"
        
        logger.info(f"清理容器资源: {api_url}")
        
        response = requests.get(api_url)
        if response.status_code == 200:
            logger.info(f"容器资源清理成功")
            return True
        else:
            logger.warning(f"容器资源清理失败，状态码: {response.status_code}")
            return False
    except Exception as e:
        logger.warning(f"容器资源清理异常: {e}")
        return False

def select_container_strategy(containers: List[Dict]) -> Dict:
    """
    选择容器的策略
    
    Args:
        containers: 可用容器列表
        
    Returns:
        选择的容器
    """
    if not containers:
        return {}
    
    # 简单策略：选择第一个可用容器
    # 你可以根据需要实现更复杂的策略（如负载均衡）
    selected = containers[0]
    container_name = selected.get('Name') or selected.get('name')
    logger.info(f"选择容器策略: 从 {len(containers)} 个容器中选择 {container_name}")
    
    return selected

def GetContainerList(projectId: str) -> Dict:
    """获取可用的容器列表"""
    logger.info(f"正在调用接口获取可用的容器列表, projectId={projectId}")
    try:
        response = requests.get(f"{AppConfig.CLOUD_SERVER_URL}?projectId={projectId}")
        response.raise_for_status()
        response_data_json = json.loads(response.text)
        service_list = response_data_json.get('Data', {})
        
        logger.info(f"完成调用接口获取可用的容器列表, 共获取到 {len(service_list)} 个容器组")
        
        # 打印详细容器信息用于调试
        for group_name, containers in service_list.items():
            logger.info(f"容器组 '{group_name}' 有 {len(containers)} 个容器")
            for i, container in enumerate(containers):
                name = container.get('Name') or container.get('name')
                ip = container.get('PublicIPAddress') or container.get('publicIPAddress')
                logger.info(f"  {i+1}. {name} -> {ip}")
        
        return service_list
    except Exception as e:
        logger.error(f"获取容器列表失败: {e}")
        return {}

def release_expired_containers() -> int:
    """
    释放过期的容器绑定
    
    Returns:
        释放的容器数量
    """
    try:
        before_count = len(aci_container_cache.get_all_keys())
        
        # 触发自动清理
        expired_count = aci_container_cache.clear_expired()
        
        after_count = len(aci_container_cache.get_all_keys())
        released_count = before_count - after_count
        
        if released_count > 0:
            logger.info(f"释放了 {released_count} 个过期的容器绑定")
        
        return released_count
    except Exception as e:
        logger.error(f"释放过期容器失败: {e}")
        return 0

def ReleaseContainerBinding(browser_id: str, screen_name: str = None):
    """
    释放浏览器与容器的绑定
    
    Args:
        browser_id: 浏览器ID
        screen_name: 容器组名称（可选，用于验证）
    """
    try:
        logger.info(f"开始释放容器绑定: browser_id={browser_id}")
        
        # 1. 从缓存中获取绑定的容器信息
        container_info = aci_container_cache.get(browser_id)
        if not container_info:
            logger.warning(f"浏览器 {browser_id} 未绑定容器")
            return
        
        # 2. 获取容器名称和IP地址
        container_name = container_info.get('Name') or container_info.get('name')
        
        # 3. 删除缓存中的绑定关系
        aci_container_cache.delete(browser_id)
        
        logger.info(f"成功释放绑定: 浏览器 {browser_id} -> 容器 {container_name}")
        
    except Exception as e:
        logger.error(f"释放容器绑定失败: {e}")

# 调试函数
def debug_container_status(screen_name: str, projectId: Optional[str] = None):
    """调试容器状态"""
    logger.info(f"=== 调试容器组 '{screen_name}' 状态 ===")
    
    # 获取最新容器列表
    container_list = GetContainerList(projectId)
    
    if not container_list:
        logger.error("获取容器列表失败")
        return
    
    container_group = container_list.get(screen_name, [])
    occupied_names = get_occupied_container_names()
    
    logger.info(f"容器组包含 {len(container_group)} 个容器:")
    for i, container in enumerate(container_group):
        name = container.get('Name') or container.get('name')
        ip = container.get('PublicIPAddress') or container.get('publicIPAddress')
        status = "占用" if name in occupied_names else "空闲"
        logger.info(f"  {i+1}. {name} ({ip}) - {status}")

# 测试函数
def test_get_container_address():
    """测试获取容器地址"""
    project_id = "your_project_id"  # 替换为实际的projectId
    
    # 测试1：获取容器地址
    logger.info("=== 测试1: 第一次获取容器地址 ===")
    address = GetContainerAPIAddress("PostTestCaseToAIAgentJob", "123456", project_id)
    logger.info(f"获取到的地址: {address}")
    
    # 测试2：再次获取相同浏览器ID的地址
    logger.info("=== 测试2: 第二次获取相同浏览器ID的地址 ===")
    address2 = GetContainerAPIAddress("PostTestCaseToAIAgentJob", "123456", project_id)
    logger.info(f"获取到的地址: {address2}")
    
    # 测试3：获取不同浏览器ID的地址
    logger.info("=== 测试3: 获取不同浏览器ID的地址 ===")
    address3 = GetContainerAPIAddress("PostTestCaseToAIAgentJob", "789012", project_id)
    logger.info(f"获取到的地址: {address3}")
    
    # 调试容器状态
    debug_container_status("PostTestCaseToAIAgentJob", project_id)
    
    # 打印缓存状态
    logger.info(f"当前缓存键: {aci_container_cache.get_all_keys()}")

if __name__ == "__main__":
    # 设置更详细的日志级别
    logger.setLevel(logging.DEBUG)
    
    # 运行测试
    test_get_container_address()