import sys
import os
import logging
from loguru import logger


class InterceptHandler(logging.Handler):
    """把标准 logging 模块的日志转发到 loguru.

    项目中部分模块（locator_engine / auto_healer / scan_engine 等 15 个文件）
    使用 `import logging` 而非 loguru。没有这个拦截器，它们的日志会全部丢失
    （典型表现：AutoHealer 被调用但日志不可见，给人"EAD 没生效"的错觉）。
    """

    def emit(self, record: logging.LogRecord) -> None:
        # 映射 logging level → loguru level
        try:
            level: str | int = logger.level(record.levelname).name
        except ValueError:
            level = record.levelno

        # 找到真正的调用栈深度（跳过 logging 内部帧）
        frame, depth = logging.currentframe(), 2
        while frame and frame.f_code.co_filename == logging.__file__:
            frame = frame.f_back
            depth += 1

        logger.opt(depth=depth, exception=record.exc_info).log(level, record.getMessage())


def setup_logger(log_level="INFO", log_dir="logs"):
    """设置 Loguru 日志配置

    Args:
        log_level: 日志级别，默认为 INFO
        log_dir: 日志文件存储目录，默认为 logs

    Returns:
        已配置的日志器
    """
    # 创建日志目录
    os.makedirs(log_dir, exist_ok=True)

    # 移除默认处理器
    logger.remove()

    # 添加控制台处理器
    logger.add(
        sys.stderr,
        level=log_level,
        format="<green>{time:YYYY-MM-DD HH:mm:ss.SSS}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{line}</cyan> - <level>{message}</level>"
    )

    # 添加文件处理器
    # 单个 handler 同时按大小轮转，避免多 handler 写同一文件导致 PermissionError
    logger.add(
        os.path.join(log_dir, "mcp-{time:YYYY-MM-DD}.log"),
        rotation="20 MB",  # 超过 20MB 轮转
        retention="7 days",  # 保留7天
        level=log_level,
        compression="zip",
        format="{time:YYYY-MM-DD HH:mm:ss.SSS} | {level: <8} | {name}:{line} - {message}",
        enqueue=True,
    )

    # 拦截标准 logging 模块的日志，转发到 loguru
    # 这样 locator_engine / auto_healer / scan_engine 等模块的日志也能输出
    logging.basicConfig(handlers=[InterceptHandler()], level=log_level, force=True)

    return logger

# 创建一个全局日志器实例
logger = setup_logger()