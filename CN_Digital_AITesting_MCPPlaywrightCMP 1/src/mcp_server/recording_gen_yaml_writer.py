"""
RecordingGenYamlWriter — 步步沉淀 v2.0 录制 selector 增量写入器

职责：
  录制时把每步操作的 selector 累积写入 {project}.gen.yaml 的 selectors 列表。
  这是 config_loader 三层 deep-merge 的最高优先级源
  （recording.gen.yaml > .gen.yaml > .yaml）。

防线 2（I/O 瓶颈）实现：
  - 内存 buffer + 定时 flush（每 3 秒 或每 5 条，先到先触发），防高频 I/O 卡顿
  - stop_recording 强制 flush（flush_now），防数据丢失
  - flush 失败降级到内存缓存 + logger.warning，不影响录制

YAML 结构：
  selectors:
    - selector: "button:has-text('Submit')"
      intent_hint:
        action: click
        target_type: button
      occurrence_count: 3
      last_seen: "2026-07-08T12:00:00Z"
      confidence: 0.7

merge 策略：
  文件已存在 → 同 selector → occurrence_count++ + last_seen 更新；新 selector → append
  文件不存在 → 新建

Spec: stepwise-sedimentation/spec.md §7.4（I/O buffer 设计）
"""

import asyncio
import logging
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

import yaml

logger = logging.getLogger(__name__)


class RecordingGenYamlWriter:
    """recording.gen.yaml 增量写入器（含 I/O buffer 防卡顿）。

    使用方式：
      writer = RecordingGenYamlWriter()
      # 录制每步：
      await writer.append_selector(features, project)
      # stop_recording 时：
      await writer.flush_now()

    线程安全：
      _lock 保护 _buffer（append 与 flush 并发安全）
      _flush_lock 串行化 flush 操作（防 threshold-flush 与 loop-flush 重叠导致 double-count）
    """

    def __init__(self, config_base: Path = None):
        self._buffer: Dict[str, List[dict]] = {}  # project -> [selector_entry]
        self._lock = asyncio.Lock()
        self._flush_lock = asyncio.Lock()
        self._flush_task: Optional[asyncio.Task] = None
        self._flush_interval = 3.0  # 秒
        self._flush_threshold = 5   # 条
        self._config_base = config_base or self._default_config_base()

    # ============================================================
    # 公开 API
    # ============================================================

    async def append_selector(self, features: dict, project: str) -> None:
        """累积 selector 到内存 buffer（不立即写盘）。

        Args:
            features: 录制特征 dict，需含 selector 字段；
                      可选 intent_hint / action / target_type。
            project: 项目名（oneforma / flow / ups ...）
        """
        entry = self._build_entry(features)
        if entry is None:
            logger.debug(
                f"[RecGenYaml] skip: no selector "
                f"(project={project}, features keys={list(features.keys())})"
            )
            return

        async with self._lock:
            self._buffer.setdefault(project, []).append(entry)
            buffer_size = len(self._buffer[project])

        # 达到阈值 → 触发即时 flush（不阻塞 append）
        if buffer_size >= self._flush_threshold:
            asyncio.ensure_future(self._flush_all())

        # 启动定时 flush（幂等：已运行则不重复创建）
        self._start_flush_timer()

    async def flush_now(self) -> bool:
        """强制 flush 到磁盘（stop_recording 时调用）。

        取消定时 flush task 后立即 flush，确保录制结束时数据落盘。
        flush 失败的 project 保留在内存 buffer（降级），不影响录制。

        Returns:
            True = 全部 project flush 成功（或 buffer 为空）
            False = 至少一个 project flush 失败（已降级到内存缓存）
        """
        # 取消定时 flush task（避免与 flush_now 重叠）
        if self._flush_task is not None and not self._flush_task.done():
            self._flush_task.cancel()
            try:
                await self._flush_task
            except asyncio.CancelledError:
                pass
            except Exception as e:
                logger.debug(f"[RecGenYaml] flush task cleanup: {e}")
            self._flush_task = None

        return await self._flush_all()

    # ============================================================
    # 定时 flush
    # ============================================================

    def _start_flush_timer(self):
        """启动定时 flush task（幂等：已运行则不重复创建）。"""
        if self._flush_task is not None and not self._flush_task.done():
            return
        try:
            self._flush_task = asyncio.create_task(self._flush_loop())
        except RuntimeError:
            # 无 event loop（同步上下文调用）→ 降级，等下次 append 再试
            logger.debug("[RecGenYaml] no event loop, skip flush timer start")

    async def _flush_loop(self):
        """定时 flush 循环：每 _flush_interval 秒 flush 一次。

        异常被吞掉，保证 loop 不死（任何单次 flush 失败不影响后续）。
        """
        while True:
            try:
                await asyncio.sleep(self._flush_interval)
                await self._flush_all()
            except asyncio.CancelledError:
                logger.debug("[RecGenYaml] flush loop cancelled")
                break
            except Exception as e:
                # 吞掉异常，保证 loop 不死
                logger.warning(f"[RecGenYaml] flush loop iteration failed: {e}")
                await asyncio.sleep(self._flush_interval)

    # ============================================================
    # 实际 flush + 写盘
    # ============================================================

    async def _flush_all(self) -> bool:
        """flush 所有 project 的 buffer 到磁盘。

        _flush_lock 串行化：同时只有一个 flush 在跑（防 double-count）。
        快照不清空 buffer，写成功后才清理 → 写失败时数据保留（降级到内存缓存）。

        Returns:
            True = 全部成功（或 buffer 为空）
            False = 至少一个失败（失败 entries 保留在 buffer）
        """
        async with self._flush_lock:
            # 1. 快照 buffer（不清空，写成功后再清理）
            async with self._lock:
                if not self._buffer:
                    return True
                snapshot = {
                    p: list(entries) for p, entries in self._buffer.items()
                }

            # 2. 逐 project 写盘（_lock 外，避免 I/O 阻塞 append）
            all_ok = True
            written_projects: List[str] = []
            for project, entries in snapshot.items():
                ok = await self._write_to_disk(project, entries)
                if ok:
                    written_projects.append(project)
                else:
                    all_ok = False

            # 3. 清理已成功写入的 project 的 buffer
            #    只移除快照中的条目数（flush 期间新 append 的条目保留）
            if written_projects:
                async with self._lock:
                    for project in written_projects:
                        snap_count = len(snapshot[project])
                        current = self._buffer.get(project, [])
                        if len(current) <= snap_count:
                            # 没有新条目，整个 project 清掉
                            self._buffer.pop(project, None)
                        else:
                            # 有新条目 append 进来，只移除前 snap_count 条
                            self._buffer[project] = current[snap_count:]

            if not all_ok:
                logger.warning(
                    "[RecGenYaml] flush degraded: some projects kept in memory buffer"
                )
            else:
                logger.debug(
                    f"[RecGenYaml] flushed {len(written_projects)} projects"
                )
            return all_ok

    async def _write_to_disk(self, project: str, entries: List[dict]) -> bool:
        """实际写盘逻辑（merge 已有 .gen.yaml）。

        Args:
            project: 项目名
            entries: 待写入的 selector 条目列表

        Returns:
            True = 写入成功
            False = 写入失败（异常或 I/O 错误，entries 保留在 buffer 待重试）
        """
        if not entries:
            return True

        file_path = self._config_base / f"{project}.gen.yaml"
        try:
            # 1. 读取现有 selectors
            existing_selectors = self._read_existing_selectors(file_path)

            # 2. merge：同 selector → occurrence_count++ + last_seen 更新；新 → append
            merged = self._merge_selectors(existing_selectors, entries)

            # 3. 写回
            self._write_yaml(file_path, merged)

            logger.info(
                f"[RecGenYaml] wrote {len(entries)} entries → "
                f"{file_path.name} (total={len(merged)})"
            )
            return True
        except Exception as e:
            logger.warning(
                f"[RecGenYaml] write failed for {project}: {e} "
                f"(entries kept in buffer for retry)"
            )
            return False

    # ============================================================
    # YAML 读写 + merge
    # ============================================================

    def _read_existing_selectors(self, file_path: Path) -> List[dict]:
        """读取已有 .gen.yaml 的 selectors 列表。

        Args:
            file_path: .gen.yaml 文件路径

        Returns:
            selectors 列表（空列表 if 文件不存在或格式错误）
        """
        if not file_path.exists():
            return []
        try:
            with open(file_path, "r", encoding="utf-8") as f:
                data = yaml.safe_load(f) or {}
            if isinstance(data, dict):
                selectors = data.get("selectors", [])
                if isinstance(selectors, list):
                    return selectors
            logger.warning(
                f"[RecGenYaml] unexpected yaml structure in "
                f"{file_path.name}, starting fresh"
            )
            return []
        except Exception as e:
            logger.warning(
                f"[RecGenYaml] read failed {file_path.name}: {e}, "
                f"starting fresh"
            )
            return []

    def _merge_selectors(
        self, existing: List[dict], new_entries: List[dict]
    ) -> List[dict]:
        """merge 新条目到已有 selectors 列表。

        - 同 selector → occurrence_count 累加, last_seen 取较新, confidence 取较大
        - 新 selector → append

        Args:
            existing: 已有的 selectors 列表
            new_entries: 待写入的新条目列表

        Returns:
            merge 后的 selectors 列表（不修改 existing 原对象）
        """
        merged: List[dict] = []
        index: Dict[str, int] = {}  # selector -> merged 中的位置
        for item in existing:
            if isinstance(item, dict) and item.get("selector"):
                merged.append(dict(item))
                index[item["selector"]] = len(merged) - 1

        for entry in new_entries:
            selector = entry.get("selector", "")
            if not selector:
                continue
            if selector in index:
                pos = index[selector]
                target = merged[pos]
                # occurrence_count 累加
                target["occurrence_count"] = (
                    target.get("occurrence_count", 1)
                    + entry.get("occurrence_count", 1)
                )
                # last_seen 取较新
                target["last_seen"] = self._max_timestamp(
                    target.get("last_seen", ""),
                    entry.get("last_seen", ""),
                )
                # confidence 取较大（学习置信度不降）
                target["confidence"] = max(
                    float(target.get("confidence", 0.7)),
                    float(entry.get("confidence", 0.7)),
                )
                # intent_hint 用较新的覆盖（新录制更准确）
                if entry.get("intent_hint"):
                    target["intent_hint"] = entry["intent_hint"]
            else:
                merged.append(dict(entry))
                index[selector] = len(merged) - 1

        return merged

    def _write_yaml(self, file_path: Path, selectors: List[dict]) -> None:
        """写 selectors 到 yaml 文件。

        Args:
            file_path: 目标文件路径
            selectors: selectors 列表
        """
        # 确保目录存在
        file_path.parent.mkdir(parents=True, exist_ok=True)

        data = {"selectors": selectors}
        with open(file_path, "w", encoding="utf-8") as f:
            yaml.safe_dump(
                data,
                f,
                allow_unicode=True,
                sort_keys=False,
                default_flow_style=False,
            )

    # ============================================================
    # 辅助
    # ============================================================

    def _build_entry(self, features: dict) -> Optional[dict]:
        """从 features 构造一条 selector entry。

        Args:
            features: 录制特征 dict

        Returns:
            selector entry dict，或 None（无 selector）
        """
        selector = features.get("selector", "")
        if not selector:
            return None

        # intent_hint：优先用 features 里的，否则从 action/target_type 构造
        intent_hint = features.get("intent_hint")
        if not isinstance(intent_hint, dict):
            intent_hint = {
                "action": features.get("action", "click"),
                "target_type": features.get("target_type", ""),
            }

        return {
            "selector": selector,
            "intent_hint": intent_hint,
            "occurrence_count": 1,
            "last_seen": self._now_iso(),
            "confidence": 0.7,
        }

    @staticmethod
    def _now_iso() -> str:
        """当前 UTC 时间 ISO 8601 字符串（带 Z 后缀）。"""
        return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    @staticmethod
    def _max_timestamp(a: str, b: str) -> str:
        """取两个 ISO 8601 时间戳中较新的一个。

        字符串比较即可（ISO 8601 格式保证字典序 = 时间序）。
        任意一个为空则返回另一个。
        """
        if not a:
            return b
        if not b:
            return a
        return a if a >= b else b

    def _default_config_base(self) -> Path:
        """默认 config_base 路径（与 config_loader.get_semantic_snapshot 读取路径对齐）。

        config_loader 从 config/scan_profiles/{project}.gen.yaml 读取，
        因此 writer 必须写到同一目录，确保录制沉淀的 selector 能被下次执行复用。

        src/mcp_server/recording_gen_yaml_writer.py → ../../config/scan_profiles/
        """
        return Path(__file__).parent.parent.parent / "config" / "scan_profiles"
