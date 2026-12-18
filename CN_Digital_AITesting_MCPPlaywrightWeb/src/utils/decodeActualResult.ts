interface L1Verify {
  url_changed: boolean;
  dom_changed: boolean;
  page_count_changed: boolean;
  error_toast: boolean;
  page_alive: boolean;
  wait_navigation: boolean;
  url_before?: string;
  url_after?: string;
  /* Task 9: Appium execution signals (mobile testing). Optional payload
     objects; absent on Playwright-only runs. */
  activity_changed?: { from?: string; to?: string } | null;
  context_switched?: { to?: string; from?: string } | null;
  element_found?: { by?: string; value?: string } | null;
  scroll_completed?: { direction?: string } | null;
  app_crashed?: { reason?: string } | null;
}

interface NavTransition {
  url_before?: string;
  url_after?: string;
  changed?: boolean;
  retried?: boolean;
}

/* P-Fix-VerifyDisplay: verify step result fields.
 * The VerifyEngine returns cross_step_matches (per-value match status),
 * cross_step_summary (human-readable summary), and a verified object with
 * assertion details. These were previously discarded by decodeActualResult,
 * causing verify steps to show only "verified the new combination appears..."
 * (from actionToPastTense fallback) instead of the actual match results. */
interface CrossStepMatch {
  value: string;
  matched: boolean;
}

interface VerifiedResult {
  filter_tokens?: string[];
  filter_scope?: string;
  matched_count?: number;
  highlighted_cells?: number;
  verified?: string;
  cross_step_matches?: CrossStepMatch[];
  cross_step_summary?: string;
  toast_text?: string;
  expected?: string | number | boolean;
  assertion?: string;
  via?: string;
  label?: string;
}

interface DecodedResult {
  status: string | null;
  errorMessage: string | null;
  traceback: string | null;
  l1Verify: L1Verify | null;
  l1RootCause: string | null;
  warning: string | null;
  /* P1-ActualResultIntelligence: 执行情况字段（MCP 已返回，之前被丢弃） */
  clicked?: any;
  filled?: any;
  selected?: any;
  navigated?: any;
  navTransition?: NavTransition | null;
  via?: string;
  /* P-Fix-VerifyDisplay: verify step result fields */
  crossStepMatches?: CrossStepMatch[] | null;
  crossStepSummary?: string | null;
  verified?: VerifiedResult | string | null;
  /* P-VerifiedValuesDisplay: user wanted to see expected values surfaced as
   * verified results in the ActualResult display. These fields are emitted by
   * verify_runtime.py.tpl (both success and FILTER_MISMATCH failure paths):
   * - expectedValues: all expected values for this verify step (from CrossStepAutoLink)
   * - verifiedValues: per-value match status [{value, matched}]
   * - verifiedRow: actual matched row text (truncated to 300 chars; empty if no row matching)
   */
  expectedValues?: string[] | null;
  verifiedValues?: { value: string; matched: boolean }[] | null;
  verifiedRow?: string | null;
  /* P-Fix-ActualResultRich: failed 步骤诊断字段（用户反馈："每一个失败的步骤，都要把
   * intenthint 展示在 actual result 里面"，"gap 也要放在报错信息里面"）
   * - intent_hint: LLM Router 使用的 intent（含 action, target_type, label, container_anchor）
   * - execution_source: 脚本生成路径（llm/fastpath/locked/verification）
   * - page_url: 失败时页面 URL
   * - failed_script: 失败的脚本片段（前 2000 字符）
   * - capability_gap: 能力缺口信息（context/action/target_type/error_pattern/root_cause_code）
   *   用户反馈："发现gap了没，gap也要放在报错信息里面" — 让 View AI Analysis 能展示
   *   能力缺口，判断是 LLM 误判、模板缺失还是执行问题。
   * 让 View AI Analysis 能展示完整诊断上下文，判断是 LLM 误判还是 MCP 执行问题 */
  intent_hint?: any;
  execution_source?: string;
  page_url?: string;
  failed_script?: string;
  capability_gap?: {
    context?: string;
    action?: string;
    target_type?: string;
    error_pattern?: string;
    root_cause_code?: string;
  } | null;
}

export const decodeActualResult = (actualResult: string | undefined | null): DecodedResult => {
  const empty: DecodedResult = {
    status: null,
    errorMessage: null,
    traceback: null,
    l1Verify: null,
    l1RootCause: null,
    warning: null,
    clicked: undefined,
    filled: undefined,
    selected: undefined,
    navigated: undefined,
    navTransition: null,
    via: undefined,
    crossStepMatches: null,
  crossStepSummary: null,
  verified: null,
  expectedValues: null,
  verifiedValues: null,
  verifiedRow: null,
  intent_hint: undefined,
    execution_source: undefined,
    page_url: undefined,
    failed_script: undefined,
    capability_gap: null,
  };
  if (!actualResult) return empty;

  // P2-L1Verify: 优先尝试 base64 解码
  try {
    const decoded = atob(actualResult);
    const parsed = JSON.parse(decoded);
    return {
      status: parsed.status || null,
      errorMessage: parsed.error || parsed.errorMessage || parsed.Error || parsed.ErrorMessage || null,
      traceback: parsed.traceback || parsed.Traceback || parsed.stackTrace || null,
      l1Verify: parsed._l1_verify || null,
      l1RootCause: parsed._l1_root_cause || null,
      warning: parsed.warning || null,
      /* P1-ActualResultIntelligence: 提取执行情况字段 */
      clicked: parsed.clicked || undefined,
      filled: parsed.filled || undefined,
      selected: parsed.selected || undefined,
      navigated: parsed.navigated || undefined,
      navTransition: parsed.nav_transition || null,
      via: parsed.via || undefined,
      /* P-Fix-VerifyDisplay: 提取 verify step 结果字段 */
      crossStepMatches: parsed.cross_step_matches || parsed.verified?.cross_step_matches || null,
      crossStepSummary: parsed.cross_step_summary || parsed.verified?.cross_step_summary || null,
      verified: parsed.verified || null,
      /* P-VerifiedValuesDisplay: 提取 expected_values / verified_values / verified_row
       * (emitted by verify_runtime.py.tpl on both success and FILTER_MISMATCH failure paths) */
      expectedValues: parsed.expected_values || null,
      verifiedValues: parsed.verified_values || null,
      verifiedRow: parsed.verified_row || null,
      /* P-Fix-ActualResultRich: 提取 failed 步骤诊断字段 */
      intent_hint: parsed.intent_hint || undefined,
      execution_source: parsed.execution_source || undefined,
      page_url: parsed.page_url || undefined,
      failed_script: parsed.failed_script || undefined,
      /* P-Fix-ActualResultGap: 提取 capability_gap 字段（用户反馈："gap 也要放在报错信息里面"） */
      capability_gap: parsed.capability_gap || null,
    };
  } catch {
    // 非 base64，可能是原始字符串
    if (actualResult.length > 0 && actualResult.length < 500) {
      return { ...empty, errorMessage: actualResult };
    }
    return empty;
  }
};

/**
 * P1-ActualResultIntelligence: 格式化 actualResult 为人类可读的事实描述
 *
 * 核心原则：面向用户，不展示 JSON
 * - ✅ 展示：人类可读的事实描述（如 "filled input 'Project Name' with 'HQ Job'"）
 * - ❌ 不展示：原始 JSON、字段名、技术内部信息
 *
 * 优先级（Pass 场景）：
 * 1. filled 存在 → "filled input '<label>' with '<value>'"
 * 2. clicked.button 存在 → "clicked button '<button>'"
 * 3. clicked.text + nav_transition.changed → "clicked link '<text>', URL → <path>"
 * 4. clicked.text 无 nav_transition → "clicked '<text>'"
 * 5. clicked.type=checkbox → "checked checkbox in row <row>"
 * 6. clicked.tab → "clicked tab '<tab>'"
 * 7. clicked.link → "clicked link '<link>'"
 * 8. selected 存在 → "selected '<value>' from dropdown"
 * 9. navigated 存在 → "navigated to '<menu_path>'" / "navigated via '<text>'"
 * 10. warning 存在 → "<warning 内容>"
 * 11. fallback: stepAction 过去式
 * 12. fallback: 无任何信号 → null（由调用方决定显示 "action completed"）
 *
 * @param l1Verify L1 验证信号（仅用于补充 URL/DOM 变化信息）
 * @param l1RootCause L1 根因码（Pass 时显示红色标签）
 * @param stepAction 步骤动作描述（仅作 fallback）
 * @param decoded 完整解码结果（P1 新增，包含 clicked/filled/selected/navTransition）
 */
export const formatL1Verify = (
  l1Verify: L1Verify | null,
  l1RootCause: string | null,
  stepAction?: string,
  decoded?: DecodedResult | null
): string | null => {
  // 有根因问题时，显示问题码（红色标签用）
  if (l1RootCause) {
    return `[L1:${l1RootCause}]`;
  }

  const facts: string[] = [];
  let decodedProvidedUrl = false;

  // P-Fix-VerifyDisplay: verify step results take priority over action fallback.
  // VerifyEngine returns rich assertion data:
  //   - verified.verified: assertion result (e.g., "exists row matching all cross-step values")
  //   - cross_step_summary: human-readable per-value match summary ("Row matches: AD1 ✓, ...")
  //   - cross_step_matches: per-value match array (value + matched flag)
  //   - matched_count: number of rows matching all values (table assertions)
  //   - highlighted_cells: number of cells highlighted by the filter
  //   - toast_text: notification content (for toast verifications)
  //   - assertion: simple label (e.g., "hidden" for dialog-close verify)
  //
  // Previous impl used `else if` chain → Priority 0a (crossStepSummary) hit
  // dropped the other fields, yielding "verified: Row matches: AD1 ✓, test ✓, 100 ✓"
  // but hiding assertion description, matched_count, highlighted_cells.
  //
  // New impl merges ALL available verify fields with " | " separator so the
  // user sees the full picture: assertion + matches + count + highlights.
  if (decoded) {
    const verifiedValue = decoded.verified;
    const v = typeof verifiedValue === 'string' ? null : verifiedValue;
    const verifiedText = typeof verifiedValue === 'string' ? verifiedValue : v?.verified;
    const hasVerifyData = decoded.crossStepSummary
      || verifiedText
      || v?.toast_text
      || v?.assertion;

    if (hasVerifyData) {
      const parts: string[] = [];

      // 0a: assertion result description (most important — what was verified)
      if (verifiedText) {
        parts.push(verifiedText);
      }

      // 0b: cross_step_summary (per-value match status, human-readable)
      if (decoded.crossStepSummary) {
        parts.push(decoded.crossStepSummary);
      }
      // 0b-fallback: if no summary but matches exist, build inline match details
      else if (v?.cross_step_matches && v.cross_step_matches.length > 0) {
        const matchDetails = v.cross_step_matches
          .map(m => `${m.value} ${m.matched ? '✓' : '✗'}`)
          .join(', ');
        parts.push(matchDetails);
      }

      // 0c: matched_count + highlighted_cells (table assertions enrichment)
      if (v?.matched_count !== undefined && v.matched_count > 0) {
        parts.push(`${v.matched_count} row${v.matched_count > 1 ? 's' : ''} matched`);
      }
      if (v?.highlighted_cells !== undefined && v.highlighted_cells > 0) {
        parts.push(`${v.highlighted_cells} cells highlighted`);
      }

      // 0d: toast_text for notification verifications (e.g., Step 9)
      if (v?.toast_text && parts.length === 0) {
        parts.push(v.toast_text);
      }

      // 0e: simple assertion label (e.g., "hidden" for dialog-close verify)
      if (v?.assertion && parts.length === 0) {
        parts.push(v.assertion);
      }

      if (parts.length > 0) {
        facts.push(`verified: ${parts.join(' | ')}`);
      }
    }
  }

  // P1-ActualResultIntelligence: 优先消费 actualResult 中的执行情况字段
  if (decoded && facts.length === 0) {
    // 1. fill 场景
    if (decoded.filled) {
      const label = decoded.filled.label || decoded.filled.placeholder || decoded.filled.field || '';
      const value = decoded.filled.value ?? '';
      facts.push(`filled input '${label}' with '${value}'`);
    }
    // 2. click 场景（button / text / checkbox / link / tab / card）
    else if (decoded.clicked) {
      const clicked = decoded.clicked;

      // 2a. checkbox
      if (clicked.type === 'checkbox') {
        const row = clicked.row ?? '';
        facts.push(`checked checkbox in row ${row}`);
      }
      // 2b. button
      else if (clicked.button) {
        facts.push(`clicked button '${clicked.button}'`);
      }
      // 2c. link (text)
      else if (clicked.text) {
        // 有 nav_transition 时附加 URL 跳转信息
        if (decoded.navTransition?.changed && decoded.navTransition.url_after) {
          const path = extractUrlPath(decoded.navTransition.url_after);
          facts.push(`clicked link '${clicked.text}', URL → ${path}`);
          decodedProvidedUrl = true;
        }
        // 无 nav_transition 或未变化
        else {
          facts.push(`clicked '${clicked.text}'`);
        }
      }
      // 2d. tab
      else if (clicked.tab) {
        facts.push(`clicked tab '${clicked.tab}'`);
      }
      // 2e. link (named)
      else if (clicked.link) {
        facts.push(`clicked link '${clicked.link}'`);
      }
    }
    // 3. select 场景
    else if (decoded.selected) {
      const value = decoded.selected.value ?? '';
      facts.push(`selected '${value}' from dropdown`);
    }
    // 4. navigated 场景（菜单导航 / URL 跳转）
    else if (decoded.navigated) {
      const nav = decoded.navigated;
      if (nav.menu_path) {
        facts.push(`navigated to '${nav.menu_path}'`);
      } else if (nav.text) {
        facts.push(`navigated via '${nav.text}'`);
      } else if (nav.url) {
        facts.push(`navigated to '${nav.url}'`);
      }
    }
  }

  // 2. fallback: stepAction 过去式（仅当未从 decoded 提取到事实时）
  if (facts.length === 0 && stepAction) {
    facts.push(actionToPastTense(stepAction));
  }

  // 3. l1Verify 补充事实（URL/DOM 变化等）
  //    - 当 decoded 已提供 URL 跳转信息时，跳过 l1Verify 的 URL 事实（避免重复）
  //    - 其他补充事实（DOM 变化、新标签页、page crashed、error toast）始终添加
  if (l1Verify) {
    if (l1Verify.url_changed && !decodedProvidedUrl) {
      const urlAfter = l1Verify.url_after || '';
      const path = extractUrlPath(urlAfter);
      facts.push(path ? `URL → ${path}` : 'URL changed');
    }

    if (l1Verify.dom_changed) {
      facts.push('DOM updated');
    }

    if (l1Verify.page_count_changed) {
      facts.push('new tab opened');
    }

    if (!l1Verify.page_alive) {
      facts.push('page crashed');
    } else if (l1Verify.error_toast) {
      facts.push('error toast detected');
    }

    // Task 9: Appium execution signals (mobile). Each payload is optional;
    // when present, decode to a human-readable Chinese fact string. Existing
    // Playwright signals above are unchanged.
    if (l1Verify.activity_changed) {
      facts.push(decodeActivityChanged(l1Verify.activity_changed));
    }
    if (l1Verify.context_switched) {
      facts.push(decodeContextSwitched(l1Verify.context_switched));
    }
    if (l1Verify.element_found) {
      facts.push(decodeElementFound(l1Verify.element_found));
    }
    if (l1Verify.scroll_completed) {
      facts.push(decodeScrollCompleted(l1Verify.scroll_completed));
    }
    if (l1Verify.app_crashed) {
      facts.push(decodeAppCrashed(l1Verify.app_crashed));
    }
  }

  // 如果没有任何信号，返回 null（由调用方决定显示 "action completed"）
  if (facts.length === 0) {
    return null;
  }

  return facts.join(', ');
};

/**
 * 把动作描述转为过去式事实描述
 * 例如: "Click 'RECRUITMENT' in the top menu" → "clicked 'RECRUITMENT' in the top menu"
 *      "Enter the job title" → "entered the job title"
 *      "Verify that you enter the 'New Job Setup' page" → "verified that you enter the 'New Job Setup' page"
 *      "Check if the 'UPLOAD FILE' button is displayed" → "checked if the 'UPLOAD FILE' button is displayed"
 */
const actionToPastTense = (action: string): string => {
  if (!action) return '';
  const trimmed = action.trim();

  // 匹配常见动词前缀并转过去式
  const verbMap: Array<[RegExp, string]> = [
    [/^Click\b/i, 'clicked'],
    [/^Enter\b/i, 'entered'],
    [/^Verify\b/i, 'verified'],
    [/^Check\b/i, 'checked'],
    [/^Select\b/i, 'selected'],
    [/^Search\b/i, 'searched'],
    [/^Edit\b/i, 'edited'],
    [/^Navigate\b/i, 'navigated'],
  ];

  for (const [regex, pastTense] of verbMap) {
    if (regex.test(trimmed)) {
      return trimmed.replace(regex, pastTense);
    }
  }

  // 其他动词：直接加 ed（简单处理）
  return trimmed;
};

/**
 * 从完整 URL 提取 path 部分（用于简洁展示）
 * 例如: https://app.oneforma.com/dashboard → /dashboard
 */
const extractUrlPath = (url: string): string => {
  if (!url) return '';
  try {
    const u = new URL(url);
    const path = u.pathname + (u.search || '');
    return path.length > 50 ? path.substring(0, 50) + '...' : path;
  } catch {
    // 非 URL，返回原值（截断）
    return url.length > 50 ? url.substring(0, 50) + '...' : url;
  }
};

// ─────────────────────────────────────────────────────────────────────────────
// Task 9: Appium signal decoders (parallel to Playwright l1Verify decoders
// above). Each takes a signal payload and returns a Chinese-display string.
// These are wired into formatL1Verify via the activity_changed /
// context_switched / element_found / scroll_completed / app_crashed fields
// on L1Verify. Existing Playwright signal decoding is unchanged.
// ─────────────────────────────────────────────────────────────────────────────

function decodeActivityChanged(payload: { from?: string; to?: string }): string {
  const from = payload?.from ?? '(unknown)';
  const to = payload?.to ?? '(unknown)';
  return `Activity 已切换：${from} → ${to}`;
}

function decodeContextSwitched(payload: { to?: string; from?: string }): string {
  const to = payload?.to ?? 'NATIVE_APP';
  const from = payload?.from ?? 'NATIVE_APP';
  return `上下文已切换：${from} → ${to}`;
}

function decodeElementFound(payload: { by?: string; value?: string }): string {
  const by = payload?.by ?? 'accessibility_id';
  const value = payload?.value ?? '';
  return `元素已定位：${by}="${value}"`;
}

function decodeScrollCompleted(payload: { direction?: string }): string {
  const direction = payload?.direction ?? 'down';
  return `滚动完成：${direction}`;
}

function decodeAppCrashed(payload: { reason?: string }): string {
  const reason = payload?.reason ?? '(no reason)';
  return `应用崩溃：${reason}`;
}
