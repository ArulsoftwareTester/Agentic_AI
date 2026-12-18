"""BaseExecutor — 通用工具方法 + ActionCodegen 裁剪基础设施。

设计目标
========
提供 5 个 executor（page / form / table / intune_page / intune_form / intune_table）
共用的 P3.3 裁剪工具，避免每个 executor 重复实现：

  - build_safe_intent           — 转义 intent_json
  - find_template_line         — 查找 action 起始行
  - normalize_block_first_line — elif → if 归一化
  - find_helper_block          — 提取 helper 函数代码块
  - build_header_base          — 剔除 helper，保留 HEADER 主体
  - compose_action_sample_code_v2 — HEADER_BASE + 必要 helpers + ACTION_BLOCK + FALLBACK

无状态设计
========
所有方法都是 staticmethod，接受 template_lines 作为参数（依赖注入），
不依赖任何 executor 的 _SAMPLE_CODE_TEMPLATE 常量，避免循环导入。

新项目接入步骤
============
1. 在项目 executor 文件中定义 _SAMPLE_CODE_TEMPLATE（项目特有模板）
2. 调用 BaseExecutor.find_template_line 定位 6 个 action 起始行
3. 调用 BaseExecutor.find_helper_block 提取项目特有的 helper 列表
4. 调用 BaseExecutor.build_header_base 构建 HEADER_BASE
5. 调用 BaseExecutor.compose_action_sample_code_v2 构建 6 个 v2 builder
6. 调用 register_action_builder 注册到 action_codegen

参考实现：page_executor.py（已完成 P3.3 改造，155 测试通过）
"""

import io
import logging
import tokenize
from typing import List, Optional

_logger = logging.getLogger(__name__)


class BaseExecutor:
    """Executor 基类 — 提供 sample_code 裁剪的通用工具方法。

    所有方法均为 staticmethod，无状态，可独立测试。
    """

    # ============================================================
    # 1. intent_json 转义
    # ============================================================

    @staticmethod
    def build_safe_intent(intent_json: str) -> str:
        """转义 intent_json 中的单引号和反斜杠。

        模板中 _json.loads('__INTENT_JSON__') 已用单引号包裹，
        需将 intent_json 中的单引号转义为 \\x27，反斜杠转义为 \\\\。
        不能用 repr() — repr() 会再加一层单引号包裹，导致 ''..'' 双引号语法错误。

        Args:
            intent_json: 原始 intent JSON 字符串

        Returns:
            转义后的字符串，可直接嵌入 Python 单引号字符串
        """
        return intent_json.replace("\\", "\\\\").replace("'", "\\'")

    # ============================================================
    # 2. 模板行查找
    # ============================================================

    @staticmethod
    def find_template_line(template_lines: List[str], marker: str) -> int:
        """查找模板中包含 marker 的行号（0-based）。

        Args:
            template_lines: _SAMPLE_CODE_TEMPLATE.split('\\n') 的结果
            marker: 行内容包含的标记（如 'if _action == "click":'）

        Returns:
            行号（0-based）

        Raises:
            ValueError: marker 未找到
        """
        for i, line in enumerate(template_lines):
            if marker in line:
                return i
        raise ValueError(f"Template marker not found: {marker}")

    # ============================================================
    # 3. ACTION_BLOCK 首行归一化
    # ============================================================

    @staticmethod
    def normalize_block_first_line(block: str) -> str:
        """将 ACTION_BLOCK 的第一行从 'elif _action ==' 归一化为 'if _action =='。

        P3.2 裁剪后，每个 action 单独成块，第一行必须是 if 而不是 elif。

        Args:
            block: ACTION_BLOCK 字符串

        Returns:
            归一化后的字符串（第一行 elif → if）
        """
        lines = block.split('\n')
        if lines and lines[0].lstrip().startswith('elif '):
            indent = lines[0][:len(lines[0]) - len(lines[0].lstrip())]
            lines[0] = indent + 'if ' + lines[0].lstrip()[len('elif '):]
        return '\n'.join(lines)

    # ============================================================
    # 4. helper 函数代码块提取
    # ============================================================

    @staticmethod
    def find_helper_block(
        template_lines: List[str],
        helper_name: str,
        header_end: int,
    ) -> str:
        """从模板中提取 helper 函数定义（含 async def 行到下一个 top-level statement）。

        Args:
            template_lines: _SAMPLE_CODE_TEMPLATE.split('\\n') 的结果
            helper_name: helper 函数名（如 '_wait_for_content_ready'）
            header_end: HEADER 区域的结束行号（如 _CLICK_START）

        Returns:
            helper 代码块字符串（含末尾空行）

        Raises:
            ValueError: helper 未找到
        """
        # P-Fix-OverriddenWins: scan backwards so project-local OVERRIDDEN
        # definitions (which appear after the shared_ui_helpers prefix in
        # _SAMPLE_CODE_TEMPLATE) win over the shared-layer fallback.
        # Python semantics: later definitions override earlier ones, so the
        # last matching definition is the effective one. The previous
        # forward-scan + break returned the FIRST match (shared layer),
        # silently shadowing project overrides and causing signature/type
        # mismatches at runtime (e.g., shared _click_with_spa_wait(locator)
        # vs project _click_with_spa_wait(el, wait_navigation) returning dict).
        start = None
        for i in range(header_end - 1, -1, -1):
            line = template_lines[i]
            if line.startswith(f'async def {helper_name}(') or line.startswith(f'def {helper_name}('):
                start = i
                break
        if start is None:
            raise ValueError(f"Helper not found: {helper_name}")

        end = start + 1
        while end < header_end:
            line = template_lines[end]
            # Stop at next top-level statement (no indentation)
            if line and not line.startswith(' ') and not line.startswith('\t'):
                break
            end += 1

        return '\n'.join(template_lines[start:end])

    # ============================================================
    # 5. HEADER_BASE 构建（剔除 helper 定义）
    # ============================================================

    @staticmethod
    def build_header_base(
        template_lines: List[str],
        helper_names: List[str],
        header_end: int,
        strip_all_helpers: bool = False,
        strip_comments: bool = False,
        strip_constants: Optional[List[str]] = None,
    ) -> str:
        """构建 HEADER_BASE：HEADER 区域减去所有 helper 定义。

        HEADER_BASE 包含：
          - import 语句
          - intent 解析逻辑
          - 等待逻辑
          - _ICON_SEMANTIC_MAP 等常量（除非 strip_constants 指定）

        HEADER_BASE 不包含：
          - 任何 helper 函数定义（async def / def）

        Args:
            template_lines: _SAMPLE_CODE_TEMPLATE.split('\\n') 的结果
            helper_names: 需要剔除的 helper 函数名列表
            header_end: HEADER 区域的结束行号
            strip_all_helpers: P2-HelperBundle 模式下为 True，
                剔除 ALL helper 定义（不只 helper_names 中的），
                因为所有 helper 已通过 helper_bundle 注入到 exec() globals。
            strip_comments: P3-HeaderExternalization 模式下为 True，
                剥离所有 # 注释和空白行（保留 shebang/coding/字符串内的 #）。
                使用 tokenize 模块识别真注释，避免误删字符串。
            strip_constants: P3-PhaseB 模式下传入常量名列表，
                剔除这些常量定义（已外置到 helper_bundle namespace）。

        Returns:
            HEADER_BASE 字符串
        """
        helper_line_indices = set()

        # P2-HelperBundle: strip ALL helper definitions (async def / def _xxx)
        # so they can be externalized via helper_bundle.inject_helpers_to_exec_env.
        # Only imports, constants, and intent-parsing logic remain in HEADER_BASE.
        #
        # P3-PhaseE (snapshot externalization): also strip the _semantic_snapshot
        # JSON literal (7.6 KB for testing_coworker), _CSS_PREFIX computation,
        # _SEL computation, and the [CSS-Prefix] log line. These are injected
        # at runtime by inject_helpers_to_exec_env from config_loader, so the
        # script doesn't need to carry the full snapshot JSON.
        # Savings: ~7.6 KB per script (68% of typical 11 KB page-click-button).
        _SNAPSHOT_STRIP_PATTERNS = (
            '_semantic_snapshot = _json.loads(',
            '_CSS_PREFIX = _css_prefix_from_snapshot(',
            '_SEL = _resolve_selectors(',
            'logger.info(f"[CSS-Prefix] From snapshot:',
            "logger.info(f'[CSS-Prefix] From snapshot:",
        )
        if strip_all_helpers:
            i = 0
            while i < header_end:
                line = template_lines[i]
                stripped = line.lstrip()
                # Strip snapshot/CSS_PREFIX/SEL lines (P3-PhaseE)
                if any(stripped.startswith(p) for p in _SNAPSHOT_STRIP_PATTERNS):
                    helper_line_indices.add(i)
                    i += 1
                    continue
                if (stripped.startswith('async def _')
                        or stripped.startswith('def _')):
                    # Found a helper function — find its end
                    start = i
                    end = start + 1
                    while end < header_end:
                        next_line = template_lines[end]
                        # Stop at a non-blank line with same/lower indent
                        if next_line and not next_line.startswith(' ') and not next_line.startswith('\t'):
                            break
                        end += 1
                    for j in range(start, end):
                        helper_line_indices.add(j)
                    i = end
                    continue
                i += 1
        else:
            # Legacy: strip only helpers in helper_names
            for name in helper_names:
                start = None
                for i, line in enumerate(template_lines[:header_end]):
                    if line.startswith(f'async def {name}(') or line.startswith(f'def {name}('):
                        start = i
                        break
                if start is None:
                    continue
                end = start + 1
                while end < header_end:
                    line = template_lines[end]
                    if line and not line.startswith(' ') and not line.startswith('\t'):
                        break
                    end += 1
                for i in range(start, end):
                    helper_line_indices.add(i)

        # P3-PhaseB: strip externalized constant definitions.
        # Constants (e.g., _ICON_ALIASES = { ... }) span multiple lines and
        # end when the opening bracket ({, (, [) is matched. We use a bracket-
        # depth scanner (state machine) to find the end line.
        #
        # P-Fix-StripConstTripleQuoteV2 (2026-08-23): The original scanner
        # only handled bracket-style constants ({...}/(...)/[...]). For
        # triple-quoted string constants (_LOCATE_INPUT_DOM_PROBE_JS = """..."""),
        # the opening-bracket detection picked up the { inside the JS string
        # body (e.g. `_LOCATE_INPUT_DOM_PROBE_JS = """(args) => {`), but the
        # string-state machine skipped that {, leaving depth=0. The scanner
        # exited after line 1 (only the assignment was stripped), and the JS
        # body leaked into HEADER_BASE as bare code → TrimSafety P1
        # "unexpected indent" → 251/256 cases Blocked at precheck.
        #
        # Fix: detect triple-quote on the assignment line and use a dedicated
        # triple-quote scanner (search for closing triple-quote) instead of
        # bracket depth. The bracket scanner remains for dict/list/tuple.
        # This matters for ALL n projects: shared_ui_helpers.py.tpl is shared
        # by every project, so the same _LOCATE_INPUT_DOM_PROBE_JS constant
        # would otherwise leak for every new project's generated cases.
        if strip_constants:
            const_names_set = set(strip_constants)
            i = 0
            while i < header_end:
                if i in helper_line_indices:
                    i += 1
                    continue
                line = template_lines[i]
                stripped = line.lstrip()
                # Match: NAME = ...
                matched_const = None
                for cname in const_names_set:
                    if stripped.startswith(f"{cname} =") or stripped.startswith(f"{cname}="):
                        matched_const = cname
                        break
                if not matched_const:
                    i += 1
                    continue

                start = i

                # Detect triple-quoted string constant on the assignment line.
                # Order matters: check triple-quote BEFORE bracket — a string
                # body may contain {/(/[, which would falsely trigger the
                # bracket branch.
                triple_delim = None
                for q in ('"""', "'''"):
                    if q in line:
                        triple_delim = q
                        break

                if triple_delim:
                    # Triple-quoted string constant: scan for closing triple-
                    # quote. The opening triple-quote is on this line; the
                    # closing one may be on the same line (rare) or many
                    # lines later (typical for _LOCATE_INPUT_DOM_PROBE_JS).
                    end = start + 1  # default: same line
                    opening_idx = line.find(triple_delim)
                    after_opening = line[opening_idx + 3:]
                    if triple_delim in after_opening:
                        # Same-line closing (e.g. _FOO = """bar""")
                        end = start + 1
                    else:
                        # Scan subsequent lines for the closing triple-quote.
                        # This mirrors helper_bundle._extract_constant_source
                        # (proven correct across all 5 projects).
                        found_close = False
                        for j in range(start + 1, header_end):
                            if triple_delim in template_lines[j]:
                                end = j + 1
                                found_close = True
                                break
                        if not found_close:
                            # Defensive: no closing found — strip to end of
                            # header. The P-Fix-HeaderCompileGuard below will
                            # catch any resulting syntax error and fall back.
                            end = header_end
                    for j in range(start, end):
                        helper_line_indices.add(j)
                    i = end
                    continue

                # Bracket-style constant ({...}/(...)/[...]): use bracket-
                # depth scanner with multi-line string state tracking.
                open_br = None
                for br in ("{", "(", "["):
                    if br in line:
                        open_br = br
                        break
                if not open_br:
                    # Simple single-line assignment — strip just this line
                    helper_line_indices.add(i)
                    i += 1
                    continue

                close_br = {"{": "}", "(": ")", "[": "]"}[open_br]
                end = start + 1
                depth = 0
                # in_str/str_delim MUST persist across lines — triple-quoted
                # strings inside the constant body (e.g. {"key": """value"""})
                # span multiple lines and would otherwise confuse depth counting.
                in_str = False
                str_delim = None
                for j in range(start, header_end):
                    scan_line = template_lines[j]
                    # in_cmt is per-line (# comments end at newline)
                    in_cmt = False
                    k = 0
                    while k < len(scan_line):
                        c = scan_line[k]
                        if in_cmt:
                            break
                        if in_str:
                            if c == "\\" and k + 1 < len(scan_line):
                                k += 2
                                continue
                            if c == str_delim:
                                in_str = False
                                str_delim = None
                            k += 1
                            continue
                        if c == "#":
                            in_cmt = True
                            break
                        if c in ('"', "'"):
                            if scan_line[k:k+3] in ('"""', "'''"):
                                in_str = True
                                str_delim = scan_line[k:k+3]
                                k += 3
                                continue
                            in_str = True
                            str_delim = c
                            k += 1
                            continue
                        if c == open_br:
                            depth += 1
                        elif c == close_br:
                            depth -= 1
                            if depth == 0:
                                end = j + 1
                                break
                        k += 1
                    if depth == 0:
                        break
                for j in range(start, end):
                    helper_line_indices.add(j)
                i = end
                continue

        # Build HEADER_BASE: lines before header_end, excluding helper definitions
        kept_lines = [
            line for i, line in enumerate(template_lines[:header_end])
            if i not in helper_line_indices
        ]

        # P3-PhaseF (import dedup): when strip_all_helpers=True, deduplicate
        # import statements. Root cause: _SAMPLE_CODE_TEMPLATE is built by
        # concatenating shared_ui_helpers.py.tpl + project template, so both
        # files' imports appear (e.g., `from loguru import logger as _logger`
        # appears in both). In P2 mode, helpers are externalized, so the
        # script only needs one copy of each import.
        if strip_all_helpers and kept_lines:
            seen_imports: set = set()
            deduped: list = []
            for line in kept_lines:
                stripped = line.lstrip()
                if stripped.startswith(("import ", "from ")) and stripped not in seen_imports:
                    seen_imports.add(stripped)
                    deduped.append(line)
                elif stripped.startswith(("import ", "from ")):
                    # Duplicate import — skip
                    continue
                else:
                    deduped.append(line)
            kept_lines = deduped

        # P3-HeaderExternalization (Phase A'): strip comments + blank lines.
        # Use tokenize module to identify REAL comments (lines whose first
        # non-whitespace token is COMMENT), avoiding false positives from
        # strings containing '#' (e.g., _ICON_ALIASES = {"edit": "pen#cil"}).
        # Inline comments (after code) are also stripped. Blank lines are removed.
        # Shebang (#!) and coding declarations (# -*- coding: utf-8 -*-) are preserved.
        if strip_comments and kept_lines:
            kept_lines = BaseExecutor._strip_comments_and_blanks(kept_lines)

        # P-Fix-HeaderCompileGuard (2026-08-23): defense-in-depth — verify
        # the stripped HEADER_BASE compiles. If any strip step corrupts the
        # code (e.g., triple-quote string content leaking as bare code),
        # fall back to the un-stripped version so the pipeline doesn't
        # produce 251 Blocked cases. Log a WARNING so the root cause is
        # visible but execution continues.
        #
        # P-Fix-HeaderCompileGuardV2 (2026-08-23): HEADER_BASE is the BODY
        # of `async def __exec__():` — it ALWAYS contains `await` expressions
        # (e.g., `await page.wait_for_load_state(...)`) that are only valid
        # inside an async function. Compiling HEADER_BASE as module-level
        # code (mode="exec") raises 'await outside function' for EVERY
        # executor on EVERY project — the fallback fires unconditionally,
        # and the WARNING becomes noise that hides real strip bugs.
        # Fix: wrap HEADER_BASE in `async def __exec__():` before compile,
        # mirroring how compose_action_sample_code_v2 uses it at runtime.
        # This is critical for n-project scalability: without this fix,
        # every new project's first run would spam 18+ warnings and silently
        # disable comment-stripping (size regression).
        import textwrap as _tw_cg
        result = '\n'.join(kept_lines)
        if strip_all_helpers or strip_constants or strip_comments:
            wrapped = "async def __exec__():\n" + _tw_cg.indent(result, "    ")
            try:
                compile(wrapped, "<header_base>", "exec")
            except SyntaxError as e:
                _logger.warning(
                    "[P-Fix-HeaderCompileGuard] HEADER_BASE syntax error "
                    "after stripping (line %s: %s) — falling back to "
                    "un-stripped header. This indicates a strip bug that "
                    "needs investigation.",
                    e.lineno, e.msg,
                )
                # Rebuild without comment-stripping (helpers + constants
                # already excluded via helper_line_indices — keep those).
                # The fallback preserves functional correctness while
                # skipping the optional comment-stripping optimization.
                fallback_lines = [
                    line for i, line in enumerate(template_lines[:header_end])
                    if i not in helper_line_indices
                ]
                return '\n'.join(fallback_lines)

        return result

    @staticmethod
    def _strip_comments_and_blanks(lines: List[str]) -> List[str]:
        """Strip pure-comment lines and inline comments; remove blank lines.

        Uses tokenize to distinguish real comments from strings containing '#'.
        Preserves shebang and coding declaration lines.

        Args:
            lines: list of source lines (without trailing newlines)

        Returns:
            list of lines with comments stripped; may be empty
        """
        if not lines:
            return []

        # Join into source string for tokenize
        source = '\n'.join(lines)
        # tokenize requires a readline-compatible input
        tokens = []
        try:
            tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
        except (tokenize.TokenError, IndentationError):
            # If tokenization fails (e.g., partial code), fall back to regex
            # stripping — better than losing the whole HEADER_BASE
            _logger.warning(
                "[P3-StripComments] tokenization failed — using regex fallback"
            )
            return BaseExecutor._strip_comments_regex_fallback(lines)

        # Collect (start_row, end_col) of each COMMENT token
        comment_spans = []  # list of (row_idx, col_idx) where comment starts
        for tok in tokens:
            if tok.type == tokenize.COMMENT:
                # tokenize rows are 1-based; convert to 0-based
                row_0 = tok.start[0] - 1
                comment_spans.append((row_0, tok.start[1]))

        result = []
        for i, line in enumerate(lines):
            # Find comment in this line (if any)
            line_comment_starts = [c for (r, c) in comment_spans if r == i]
            if line_comment_starts:
                # Has a comment — check if it's the first non-whitespace token
                stripped = line.lstrip()
                leading_ws = len(line) - len(stripped)
                # If line starts with # (pure comment) and is NOT shebang/coding
                if stripped.startswith('#'):
                    # Preserve shebang (#!) and coding declaration (# -*- coding)
                    if stripped.startswith('#!') or 'coding:' in stripped or 'coding=' in stripped:
                        result.append(line)
                    # Skip pure comment line (drop entirely)
                    continue
                else:
                    # Inline comment after code — strip just the comment part
                    col = line_comment_starts[0]
                    new_line = line[:col].rstrip()
                    if new_line:
                        result.append(new_line)
                    # If new_line is empty (was just whitespace + comment), skip
            else:
                # No comment in this line — keep if non-blank
                if line.strip():
                    result.append(line)
        return result

    @staticmethod
    def _strip_comments_regex_fallback(lines: List[str]) -> List[str]:
        """Regex fallback for comment stripping when tokenize fails.

        Conservative: only strips lines that start (after whitespace) with '#'
        and are not shebang/coding declarations. Does NOT strip inline comments.
        """
        result = []
        for line in lines:
            stripped = line.lstrip()
            if not stripped:
                # Blank line — skip
                continue
            if stripped.startswith('#'):
                # Pure comment line
                if stripped.startswith('#!') or 'coding:' in stripped or 'coding=' in stripped:
                    result.append(line)
                # Skip comment
                continue
            result.append(line)
        return result

    # ============================================================
    # 6. P3.3 v2 sample_code 拼接
    # ============================================================

    @staticmethod
    def compose_action_sample_code_v2(
        header_base: str,
        action_helpers: List[str],
        action_block: str,
        fallback_block: str,
        intent_json: str,
        semantic_snapshot_json: str = "{}",
    ) -> str:
        """P3.3 拼接：HEADER_BASE + action 专用 helpers + ACTION_BLOCK + FALLBACK。

        与 P3.2 compose_action_sample_code 的差异：
          - 不使用包含全部 helper 的 _PAGE_HEADER
          - 用 HEADER_BASE + action 实际需要的 helpers
          - 自动剔除 dead code helper

        拼接顺序说明
        ============
        当 sample_code 被 wrap 在 `async def __exec__()` 中时，
        helper 定义（`async def _xxx()`）会让对应名称成为 `__exec__`
        的 local 变量。若 HEADER_BASE 的 Main execution 在 helper
        定义之前调用 helper，会触发 `UnboundLocalError`。

        因此 helpers 必须放在 HEADER_BASE 之前，确保 Main execution
        调用时 helper 已绑定。HEADER_BASE 的 import 和 intent 解析
        不依赖 helpers，前置 helpers 不影响这些逻辑。

        Args:
            header_base: HEADER_BASE 字符串（不含 helper 定义，含 Main execution）
            action_helpers: 该 action 实际依赖的 helper 代码块列表
            action_block: 该 action 的 ACTION_BLOCK 字符串（首行已归一化为 if）
            fallback_block: else fallback 字符串
            intent_json: 原始 intent JSON 字符串

        Returns:
            完整的 sample_code 字符串（已替换 __INTENT_JSON__ 占位符）
        """
        safe_intent = BaseExecutor.build_safe_intent(intent_json)
        # P-Fix-SnapshotInjection: use provided semantic_snapshot_json (from
        # ExecutorBase.build) instead of hardcoded "{}". This fixes the systemic
        # bug where _css_prefix_from_snapshot({}) returned ".ant-" default for
        # ALL projects using ExecutorBase.register() builders (page/table/form/modal).
        safe_snapshot = semantic_snapshot_json.replace("\\", "\\\\").replace("'", "\\'")
        # helpers 放在 HEADER_BASE 之前：避免 Main execution 调用未绑定的 helper
        # P3-PhaseA-Extend: also strip comments + blank lines from helper_blocks
        # (the skip-list inlined helpers, e.g., _click_with_spa_wait). Phase A'
        # originally only stripped HEADER_BASE, leaving inline helper definitions
        # with their full comments (~1.3 KB in _click_with_spa_wait's 17 comment
        # lines). Extending strip_comments to helper_blocks reclaims that space.
        # tokenize-based stripping preserves strings containing '#' and shebang.
        import os as _os_strip_check
        _strip_helpers = _os_strip_check.environ.get("INLINE_HELPERS", "") != "1"
        parts = []
        for h in action_helpers:
            if _strip_helpers and h:
                stripped_lines = BaseExecutor._strip_comments_and_blanks(h.split('\n'))
                parts.append('\n'.join(stripped_lines))
            else:
                parts.append(h)
        parts.append(header_base)
        parts.append(action_block)
        parts.append(fallback_block)
        # P-Fix-TimeoutPlaceholder (2026-09-03): replace timeout-constant
        # placeholders in ALL composed sample_code paths. Previously only
        # nl_tools_registry's fallback path replaced {FAST_TIMEOUT}/
        # {LOAD_TIMEOUT}/{NAV_TIMEOUT}; scripts composed via
        # ExecutorBase.register() builders shipped raw placeholders and failed
        # at runtime with NameError (e.g., dealforce step=2 LOAD_TIMEOUT).
        # Literals mirror template_base TrimSafety P2 and helper_bundle's
        # helper-source replacement (single source of truth for both).
        result = (
            '\n'.join(parts)
            .replace("__INTENT_JSON__", safe_intent)
            .replace("__SEMANTIC_SNAPSHOT_JSON__", safe_snapshot)
            .replace("{FAST_TIMEOUT}", "5000")
            .replace("{LOAD_TIMEOUT}", "10000")
            .replace("{NAV_TIMEOUT}", "15000")
        )
        # P-Fix-InjectTrace (Task 2): log whether __SEMANTIC_SNAPSHOT_JSON__
        # was actually replaced, and what snapshot keys were injected. This is
        # the LAST step of the injection chain — if the snapshot is empty here,
        # the runtime template will fall back to .ant- prefix.
        _has_snapshot = semantic_snapshot_json and semantic_snapshot_json != "{}"
        try:
            import json as _trace_json
            _trace_keys = list(_trace_json.loads(semantic_snapshot_json or "{}").keys()) if _has_snapshot else []
        except Exception:
            _trace_keys = ["<unparseable>"]
        _placeholder_remaining = "__SEMANTIC_SNAPSHOT_JSON__" in result
        _logger.info(
            f"[InjectTrace] step=compose_v2, snapshot_provided={_has_snapshot}, "
            f"snapshot_keys={_trace_keys}, placeholder_remaining={_placeholder_remaining}"
        )
        return result

    # ============================================================
    # 7. 辅助：批量提取 helper 常量
    # ============================================================

    @staticmethod
    def extract_helpers(
        template_lines: List[str],
        helper_names: List[str],
        header_end: int,
    ) -> dict:
        """批量提取 helper 代码块，返回 {name: code} 字典。

        用于在 executor 模块加载时一次性提取所有 helper 为模块级常量。

        Args:
            template_lines: _SAMPLE_CODE_TEMPLATE.split('\\n') 的结果
            helper_names: helper 函数名列表
            header_end: HEADER 区域的结束行号

        Returns:
            {helper_name: code_block} 字典
        """
        return {
            name: BaseExecutor.find_helper_block(template_lines, name, header_end)
            for name in helper_names
        }
