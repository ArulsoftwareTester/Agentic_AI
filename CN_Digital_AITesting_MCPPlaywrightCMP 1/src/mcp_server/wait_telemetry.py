"""wait_telemetry.py — 等待埋点收集器（P3.1 等待埋点优化）。

设计目标：
    1. 收集 playwright_manager 中的等待操作（wait_for_timeout / asyncio.sleep / wait_for_selector）
       的耗时、成功状态、上下文（run_guid / wait_type）
    2. 异步写入 + 采样率配置，避免影响主流程性能
    3. 内存缓冲批量落库（默认 50 条/批，或 30 秒超时）
    4. 落库目标：结构化日志（logfire/jsonl），后端可离线聚合分析

性能保障：
    - 采样率默认 10%（每 10 次等待采样 1 次），可配置
    - 采集本身 <0.1ms（仅 time.perf_counter + dict append）
    - 异步 flush，不阻塞主流程
    - 缓冲区满或超时才落库，减少 I/O

使用方式（playwright_manager.py）：
    from src.mcp_server.wait_telemetry import wait_telemetry

    # 采样率 10%，仅采集部分等待
    with wait_telemetry.sample("wait_for_timeout", run_guid=runGuid):
        await page.wait_for_timeout(1200)

聚合分析（后端离线）：
    - 按 wait_type 聚合 P50/P95/P99 耗时
    - 高耗时且 success=False 的等待 → 优化候选（缩短超时或增加快速失败）
    - 高频低耗时的等待 → 合并/移除候选
"""
import asyncio
import json
import logging
import os
import random
import threading
import time
from contextlib import contextmanager
from typing import Optional

logger = logging.getLogger(__name__)


class WaitTelemetry:
    """等待埋点收集器（线程安全 + 异步落库）。

    设计要点：
        1. _buffer: list, 加锁 append（<0.1ms）
        2. _flush_lock: 异步 flush 互斥，避免并发 flush
        3. _flush_task: 后台 flush 任务，启动后自动周期 flush
        4. 采样在 sample() 入口判断，未命中直接 no-op
    """

    def __init__(
        self,
        sample_rate: float = 0.1,
        buffer_size: int = 50,
        flush_interval_sec: float = 30.0,
        log_file: Optional[str] = None,
    ):
        """初始化等待埋点收集器。

        Args:
            sample_rate: 采样率 0.0-1.0（默认 0.1 = 10%）
            buffer_size: 缓冲区大小，满则触发 flush（默认 50）
            flush_interval_sec: flush 间隔秒数（默认 30）
            log_file: 落库文件路径（默认 logs/wait_telemetry.jsonl）
        """
        self.sample_rate = max(0.0, min(1.0, sample_rate))
        self.buffer_size = buffer_size
        self.flush_interval_sec = flush_interval_sec
        self.log_file = log_file or os.path.join(
            os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
            "logs",
            "wait_telemetry.jsonl",
        )

        self._buffer: list = []
        self._buffer_lock = threading.Lock()
        self._flush_lock = asyncio.Lock()
        self._flush_task: Optional[asyncio.Task] = None
        self._closed = False

        # 确保日志目录存在
        try:
            os.makedirs(os.path.dirname(self.log_file), exist_ok=True)
        except Exception:
            pass

    @contextmanager
    def sample(self, wait_type: str, run_guid: str = "", **extra):
        """采样上下文管理器：记录等待耗时和成功状态。

        用法：
            with wait_telemetry.sample("wait_for_timeout", run_guid=runGuid):
                await page.wait_for_timeout(1200)

        Args:
            wait_type: 等待类型（如 "wait_for_timeout" / "asyncio_sleep" / "wait_for_selector"）
            run_guid: 批次运行 ID（可空）
            **extra: 额外上下文字段（如 selector="input.foo"）
        """
        # 采样判断：未命中直接 no-op（不记录）
        if self._closed or self.sample_rate <= 0 or random.random() >= self.sample_rate:
            yield
            return

        start = time.perf_counter()
        success = True
        error_msg = ""
        try:
            yield
        except Exception as e:
            success = False
            error_msg = type(e).__name__
            raise
        finally:
            duration_ms = (time.perf_counter() - start) * 1000.0
            record = {
                "ts": time.time(),
                "wait_type": wait_type,
                "duration_ms": round(duration_ms, 2),
                "success": success,
                "error": error_msg,
                "run_guid": run_guid or "",
            }
            if extra:
                record["extra"] = extra
            self._append(record)

    def _append(self, record: dict) -> None:
        """追加记录到缓冲区（线程安全，<0.1ms）。"""
        try:
            with self._buffer_lock:
                self._buffer.append(record)
                need_flush = len(self._buffer) >= self.buffer_size
            if need_flush:
                # 触发异步 flush（不阻塞主流程）
                asyncio.create_task(self._flush_async())
        except Exception as e:
            logger.debug(f"[WaitTelemetry] append failed (non-blocking): {e}")

    async def _flush_async(self) -> None:
        """异步 flush 缓冲区到日志文件。"""
        async with self._flush_lock:
            try:
                with self._buffer_lock:
                    if not self._buffer:
                        return
                    batch = self._buffer[:]
                    self._buffer.clear()
                # 写入 jsonl 文件（追加模式）
                with open(self.log_file, "a", encoding="utf-8") as f:
                    for record in batch:
                        f.write(json.dumps(record, ensure_ascii=False) + "\n")
                logger.debug(f"[WaitTelemetry] flushed {len(batch)} records to {self.log_file}")
            except Exception as e:
                logger.debug(f"[WaitTelemetry] flush failed (non-blocking): {e}")

    async def start_periodic_flush(self) -> None:
        """启动周期性 flush 后台任务。"""
        if self._flush_task and not self._flush_task.done():
            return
        self._flush_task = asyncio.create_task(self._periodic_flush_loop())

    async def _periodic_flush_loop(self) -> None:
        """周期性 flush 循环。"""
        while not self._closed:
            try:
                await asyncio.sleep(self.flush_interval_sec)
                await self._flush_async()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.debug(f"[WaitTelemetry] periodic flush error: {e}")
                await asyncio.sleep(self.flush_interval_sec)

    async def close(self) -> None:
        """关闭收集器，flush 残留缓冲区。"""
        self._closed = True
        if self._flush_task and not self._flush_task.done():
            self._flush_task.cancel()
            try:
                await self._flush_task
            except asyncio.CancelledError:
                pass
        await self._flush_async()


# 模块级单例（默认采样率 10%，可通过环境变量 WAIT_TELEMETRY_SAMPLE_RATE 覆盖）
_default_sample_rate = float(os.environ.get("WAIT_TELEMETRY_SAMPLE_RATE", "0.1"))
wait_telemetry = WaitTelemetry(sample_rate=_default_sample_rate)
