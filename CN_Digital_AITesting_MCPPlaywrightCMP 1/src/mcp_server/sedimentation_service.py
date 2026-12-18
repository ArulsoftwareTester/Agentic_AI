"""
RecordingSedimentationService — recording sedimentation coordinator (v2.1).

Design principle:
  Recording is an EXPLORATION process — user operates the UI, system learns
  selectors, capabilities, and intent. This learning feeds:
    - recording.gen.yaml → faithful selector capture (config_loader deep-merge top priority)
    - CapabilityLearned table → fast-path source (OrchestratorStepExecutor hits
      confidence >= 0.5 → skips LLM, 1.5s vs 9s)
    - CapabilityGap table → "what system cannot do" (GapType=3 RecordingDiscovered)

  Why exploration matters (user guidance 2026-07-10):
    - Without auto-write, fast-path NEVER hits → every step goes to LLM → 9s/step
    - This is the "debug hell" that v2.0 was designed to solve
    - Recording MUST learn, or the semantic layer is empty and useless

  Quality gate (v2.1 fix 2026-07-10):
    Previous v2.0 had NO quality gate — it wrote dynamic IDs (#rc-tabs-0-tab-resources),
    hash classes (.css-1a2b3c), container selectors (div.ant-modal-header), and bare
    tags (svg). 24/25 records were unstable. v2.1 adds a selector quality assessment
    in CapabilityLearnedWriter._assess_selector_quality() — unstable selectors are
    skipped, stable ones are written. This preserves exploration while filtering noise.

Flow (on_step_recorded → async queue → 4 things):
    1. NLConverter convert features → intent_hint (rule → template → LLM fallback)
    2. CapabilityProbeService actively probe gap (record to Gap table if found)
    3. If no FULL gap → CapabilityLearnedWriter write (WITH quality gate)
    4. RecordingGenYamlWriter accumulate selector to recording.gen.yaml buffer

Defense line 1 (deadlock guard) — strictly enforced:
  # on_step_recorded only queue.put(), returns immediately
  # NO page.evaluate() / I/O / DB / heavy await
  # _queue_worker is an independent task handling all heavy work
"""

import asyncio
import logging
from typing import Optional

logger = logging.getLogger(__name__)


class RecordingSedimentationService:
    """Recording sedimentation coordinator (v2.1 with quality gate).

    Recording each step triggers on_step_recorded → async queue → 4 things.
    Defense line 1 (deadlock guard): on_step_recorded only queue.put(), returns immediately.

    4 things (v2.1 — auto-write KEPT, quality gate ADDED):
        NLConverter → Probe(gap? → Gap table) → [no full gap] LearnedWriter(quality gate) → YamlWriter
    """

    def __init__(self):
        # Dependency injection (lazy import to avoid circular deps)
        from src.playwright_server.recorder.nl_converter import NLConverter
        from .capability_probe_service import CapabilityProbeService
        from .capability_learned_writer import CapabilityLearnedWriter
        from .recording_gen_yaml_writer import RecordingGenYamlWriter

        self._nl_converter = NLConverter()
        self._gap_probe = CapabilityProbeService()
        # v2.1: KEPT auto-write, but write_learned now has a quality gate that
        # filters out dynamic IDs, hash classes, container selectors, and bare tags.
        # Only stable selectors pass through → fast-path hits clean records.
        self._learned_writer = CapabilityLearnedWriter()
        self._yaml_writer = RecordingGenYamlWriter()

        # 异步队列（防线 1）
        # NOTE: asyncio.Queue() lazily binds to the running loop on first
        # put/get. Creating it in __init__ (module import time, no running
        # loop) then using it from a different loop (FastAPI request handler)
        # silently drops messages. Deferred to start() which runs inside the
        # active event loop. See "queue worker started but 0 step_processed"
        # bug (2026-07-09 recording sessions after MCP restart).
        self._step_queue: "Optional[asyncio.Queue[Optional[dict]]]" = None
        self._worker_task: Optional[asyncio.Task] = None
        self._is_running = False

    # ============================================================
    # 生命周期
    # ============================================================

    async def start(self) -> None:
        """启动 queue worker（录制开始时调用）。

        幂等：已运行则直接返回。
        asyncio.Queue 在此创建（而非 __init__），确保绑定到当前 running loop。
        """
        if self._is_running:
            return
        # Create queue here (inside running loop) — NOT in __init__.
        # __init__ runs at module import time with no running loop, causing
        # the queue to bind to the wrong loop and silently drop messages.
        if self._step_queue is None:
            self._step_queue = asyncio.Queue()
        self._is_running = True
        self._worker_task = asyncio.create_task(self._queue_worker())
        logger.info("[Sediment] queue worker started")

    async def stop(self) -> None:
        """停止 queue worker + 强制 flush yaml（录制结束时调用）。

        步骤：
          1. 标记 _is_running = False
          2. 发送哨兵 None 停止 worker
          3. 等待 worker 处理完剩余队列（timeout=5s，超时则 cancel）
          4. 强制 flush yaml buffer（防数据丢失）

        幂等：未运行则直接返回。
        """
        if not self._is_running:
            return
        self._is_running = False
        # 发送哨兵值停止 worker
        if self._step_queue is not None:
            await self._step_queue.put(None)
        if self._worker_task:
            try:
                await asyncio.wait_for(self._worker_task, timeout=5.0)
            except asyncio.TimeoutError:
                self._worker_task.cancel()
                logger.warning("[Sediment] queue worker timed out, cancelled")
            except asyncio.CancelledError:
                pass
            except Exception as e:
                logger.warning(f"[Sediment] queue worker stop error (non-blocking): {e}")
        # 强制 flush yaml buffer
        try:
            await self._yaml_writer.flush_now()
        except Exception as e:
            logger.warning(f"[Sediment] yaml flush on stop failed (non-blocking): {e}")
        logger.info("[Sediment] queue worker stopped + yaml flushed")

    # ============================================================
    # 防线 1：JS 回调入口（仅入队，立即返回）
    # ============================================================

    async def on_step_recorded(self, features: dict) -> None:
        """JS 回调入口：仅入队，立即返回（防线 1 - 死锁防护）。

        禁止在此方法内做任何 I/O / page.evaluate / DB 操作。
        所有重活由 _queue_worker 处理。

        任何异常都被吞掉，不影响录制主流程。
        """
        try:
            if self._step_queue is None:
                # Defensive: start() not called yet (should not happen in
                # normal flow since start_recording calls start() first).
                logger.warning("[Sediment] on_step_recorded before start() — dropping step")
                return
            await self._step_queue.put(features)
            logger.debug(
                f"[Sediment] step enqueued (queue_size={self._step_queue.qsize()})"
            )
        except Exception as e:
            logger.warning(f"[Sediment] enqueue failed (non-blocking): {e}")

    # ============================================================
    # 异步 worker（处理所有重活）
    # ============================================================

    async def _queue_worker(self) -> None:
        """独立 task，处理所有重活。

        循环从队列取 features，交给 _process_step 处理。
        收到哨兵 None 时退出循环。
        任何异常都被吞掉，保证 worker 不死。
        """
        if self._step_queue is None:
            logger.warning("[Sediment] _queue_worker: queue is None, exiting")
            return
        while self._is_running:
            try:
                features = await self._step_queue.get()
                if features is None:  # 哨兵值
                    break
                await self._process_step(features)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.warning(f"[Sediment] worker error (non-blocking): {e}")

    async def _process_step(self, features: dict) -> None:
        """Process a single step: 4 things in sequence (v2.1 with quality gate).

        Sequence:
          1. NLConverter converts features → intent_hint (sync, 3-layer fallback)
          2. CapabilityProbeService actively probes gap (records to Gap table if found)
          3. If no FULL gap → CapabilityLearnedWriter writes (WITH quality gate)
          4. RecordingGenYamlWriter accumulates selector to recording.gen.yaml

        v2.1 quality gate (2026-07-10):
          write_learned now calls _assess_selector_quality() before writing.
          Unstable selectors (dynamic IDs, hash classes, containers, bare tags)
          are skipped. This preserves exploration while filtering noise.

        All exceptions are swallowed to not affect recording.
        """
        try:
            # Thing 1: NLConverter convert (sync method, no await)
            intent_hint = self._nl_converter.convert_single_step(features)
            logger.info(
                f"[Sediment] step processed: action={intent_hint.get('action')}, "
                f"source={intent_hint.get('source')}"
            )

            # Extract project (from features or infer)
            project = features.get("project", "") or self._detect_project(features)

            # Thing 2: active Gap probe
            # probe_and_record returns True ONLY for FULL gap (no builder).
            # PARTIAL gap (snapshot missing) returns False — builder exists,
            # code can be generated, so we proceed to write_learned.
            gap_found = await self._gap_probe.probe_and_record(
                intent_hint, features, project
            )

            # Thing 3: if no FULL gap (builder exists) → sediment capability
            # v2.1: write_learned internally checks selector quality before writing.
            # Unstable selectors (dynamic IDs, hash classes, etc.) are skipped.
            if not gap_found:
                await self._learned_writer.write_learned(
                    intent_hint, features, project
                )

            # Thing 4: accumulate selector to yaml buffer (always, regardless of gap)
            # This is the faithful capture — recording.gen.yaml is the highest-priority
            # source in config_loader deep-merge.
            # P-Fix-OptionClickSemantics: merge intent_hint into features so
            # the yaml writer picks up the correct action/target_type.
            # Without this, _build_entry falls back to features.get("action", "click")
            # which defaults to "click" (RAW features don't have "action" key),
            # causing select actions to be written as "click" in gen.yaml.
            # Evidence: role=option click → intent_hint.action="select" was
            # computed by NLConverter but not passed to yaml writer →
            # gen.yaml stored action="click" → downstream execution wrong.
            features_with_intent = dict(features)
            features_with_intent["intent_hint"] = intent_hint
            await self._yaml_writer.append_selector(features_with_intent, project)
        except Exception as e:
            logger.warning(f"[Sediment] process_step failed (non-blocking): {e}")

    # ============================================================
    # 辅助
    # ============================================================

    def _detect_project(self, features: dict) -> str:
        """从 features 推断 project（参考 config_loader.detect_project）。

        优先用 features.page_url 调 detect_project；
        无 url 或探查失败则返回 "default"。
        """
        url = features.get("page_url", "")
        if not url:
            return "default"
        try:
            from .config_loader import detect_project
            return detect_project(url=url)
        except Exception:
            return "default"


# ============================================================
# 单例访问点
# ============================================================

_singleton: Optional[RecordingSedimentationService] = None


def get_sedimentation_service() -> RecordingSedimentationService:
    """全局单例访问点（懒加载）。

    录制器通过此函数获取共享的 RecordingSedimentationService 实例，
    确保 queue worker 生命周期与录制会话绑定。
    """
    global _singleton
    if _singleton is None:
        _singleton = RecordingSedimentationService()
    return _singleton
