"""Unit tests for wait_telemetry.py (P3.1 等待埋点优化).

Covers:
  - 采样率 1.0 时所有等待都被采集
  - 采样率 0.0 时无采集
  - 上下文管理器正确记录 duration_ms / success / wait_type
  - 异常时 success=False 且 error 字段记录异常类型
  - 缓冲区满触发 flush
  - flush 写入 jsonl 文件
  - 线程安全（并发 append）
  - extra 字段正确附加
"""
import asyncio
import json
import os
import tempfile
import threading
from pathlib import Path

import pytest

from src.mcp_server.wait_telemetry import WaitTelemetry


class TestWaitTelemetrySampling:
    """采样率控制测试。"""

    def test_sample_rate_1_collects_all(self):
        """采样率 1.0 → 所有等待都被采集"""
        wt = WaitTelemetry(sample_rate=1.0, buffer_size=100)
        for _ in range(5):
            with wt.sample("test_wait", run_guid="rg-1"):
                pass
        assert len(wt._buffer) == 5

    def test_sample_rate_0_collects_none(self):
        """采样率 0.0 → 无采集"""
        wt = WaitTelemetry(sample_rate=0.0, buffer_size=100)
        for _ in range(10):
            with wt.sample("test_wait", run_guid="rg-1"):
                pass
        assert len(wt._buffer) == 0


class TestWaitTelemetryRecord:
    """单条记录字段测试。"""

    def test_record_fields_success(self):
        """成功等待：duration_ms / success=True / wait_type 正确"""
        wt = WaitTelemetry(sample_rate=1.0, buffer_size=100)
        with wt.sample("wait_for_timeout", run_guid="rg-1"):
            pass
        record = wt._buffer[0]
        assert record["wait_type"] == "wait_for_timeout"
        assert record["success"] is True
        assert record["error"] == ""
        assert record["run_guid"] == "rg-1"
        assert record["duration_ms"] >= 0.0
        assert "ts" in record

    def test_record_fields_failure(self):
        """异常等待：success=False / error 记录异常类型 + 异常向上抛出"""
        wt = WaitTelemetry(sample_rate=1.0, buffer_size=100)
        with pytest.raises(ValueError, match="simulated"):
            with wt.sample("asyncio_sleep", run_guid="rg-2"):
                raise ValueError("simulated error")
        record = wt._buffer[0]
        assert record["success"] is False
        assert record["error"] == "ValueError"
        assert record["run_guid"] == "rg-2"

    def test_record_extra_fields(self):
        """extra 字段正确附加"""
        wt = WaitTelemetry(sample_rate=1.0, buffer_size=100)
        with wt.sample("wait_for_selector", run_guid="rg-3", selector="input.foo", timeout=5000):
            pass
        record = wt._buffer[0]
        assert record["extra"] == {"selector": "input.foo", "timeout": 5000}

    def test_record_empty_run_guid(self):
        """run_guid 可空"""
        wt = WaitTelemetry(sample_rate=1.0, buffer_size=100)
        with wt.sample("test_wait"):
            pass
        record = wt._buffer[0]
        assert record["run_guid"] == ""


class TestWaitTelemetryFlush:
    """flush 落库测试。"""

    @pytest.mark.asyncio
    async def test_buffer_full_triggers_flush(self):
        """缓冲区满 → 自动 flush 到 jsonl 文件"""
        with tempfile.TemporaryDirectory() as tmpdir:
            log_file = os.path.join(tmpdir, "wait.jsonl")
            wt = WaitTelemetry(sample_rate=1.0, buffer_size=3, log_file=log_file)

            # 触发 3 次（达到 buffer_size）
            for i in range(3):
                with wt.sample("test_wait", run_guid=f"rg-{i}"):
                    pass

            # 等待异步 flush 完成
            await asyncio.sleep(0.2)

            # 文件应包含 3 条记录
            assert os.path.exists(log_file)
            lines = Path(log_file).read_text(encoding="utf-8").strip().split("\n")
            assert len(lines) == 3
            for line in lines:
                record = json.loads(line)
                assert record["wait_type"] == "test_wait"

    @pytest.mark.asyncio
    async def test_manual_flush_clears_buffer(self):
        """手动 flush 清空缓冲区"""
        with tempfile.TemporaryDirectory() as tmpdir:
            log_file = os.path.join(tmpdir, "wait.jsonl")
            wt = WaitTelemetry(sample_rate=1.0, buffer_size=100, log_file=log_file)

            for i in range(5):
                with wt.sample("test_wait", run_guid=f"rg-{i}"):
                    pass

            assert len(wt._buffer) == 5
            await wt._flush_async()
            assert len(wt._buffer) == 0

            lines = Path(log_file).read_text(encoding="utf-8").strip().split("\n")
            assert len(lines) == 5

    @pytest.mark.asyncio
    async def test_close_flushes_remaining(self):
        """close() 触发残留 flush"""
        with tempfile.TemporaryDirectory() as tmpdir:
            log_file = os.path.join(tmpdir, "wait.jsonl")
            wt = WaitTelemetry(sample_rate=1.0, buffer_size=100, log_file=log_file)

            for i in range(10):
                with wt.sample("test_wait", run_guid=f"rg-{i}"):
                    pass

            await wt.close()

            lines = Path(log_file).read_text(encoding="utf-8").strip().split("\n")
            assert len(lines) == 10


class TestWaitTelemetryThreadSafety:
    """线程安全测试。"""

    def test_concurrent_append(self):
        """多线程并发 append 不丢数据"""
        wt = WaitTelemetry(sample_rate=1.0, buffer_size=10000)

        def worker():
            for _ in range(100):
                with wt.sample("test_wait", run_guid="rg"):
                    pass

        threads = [threading.Thread(target=worker) for _ in range(10)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()

        assert len(wt._buffer) == 1000


class TestWaitTelemetryPerformance:
    """性能测试：采集本身 <1ms。"""

    def test_sample_overhead_under_1ms(self):
        """单次 sample 调用（未命中采样）应 <0.1ms"""
        wt = WaitTelemetry(sample_rate=0.0, buffer_size=100)  # 采样率 0，no-op
        import time
        start = time.perf_counter()
        for _ in range(1000):
            with wt.sample("test_wait", run_guid="rg"):
                pass
        elapsed_ms = (time.perf_counter() - start) * 1000
        # 1000 次调用 <100ms（即每次 <0.1ms）
        assert elapsed_ms < 100, f"采样 no-op 开销过大: {elapsed_ms:.2f}ms / 1000 calls"

    def test_sample_overhead_under_1ms_when_collected(self):
        """单次 sample 调用（命中采样，buffer append）应 <0.5ms"""
        wt = WaitTelemetry(sample_rate=1.0, buffer_size=100000)
        import time
        start = time.perf_counter()
        for _ in range(1000):
            with wt.sample("test_wait", run_guid="rg"):
                pass
        elapsed_ms = (time.perf_counter() - start) * 1000
        # 1000 次调用 <500ms（即每次 <0.5ms，含 buffer append）
        assert elapsed_ms < 500, f"采样+append 开销过大: {elapsed_ms:.2f}ms / 1000 calls"
