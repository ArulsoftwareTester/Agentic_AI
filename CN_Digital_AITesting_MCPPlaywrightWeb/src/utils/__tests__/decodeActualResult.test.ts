import { describe, it, expect } from 'vitest';
import { decodeActualResult, formatL1Verify } from '../decodeActualResult';

describe('decodeActualResult', () => {
  it('returns empty for null/undefined input', () => {
    expect(decodeActualResult(null)).toMatchObject({
      errorMessage: null,
      l1Verify: null,
      l1RootCause: null,
    });
    expect(decodeActualResult(undefined)).toMatchObject({
      errorMessage: null,
      l1Verify: null,
      l1RootCause: null,
    });
  });

  it('decodes base64-encoded JSON with L1 verify signals', () => {
    // {"status":"passed","_l1_verify":{"url_changed":true,"url_after":"https://app.oneforma.com/jobs"}}
    const payload = JSON.stringify({
      status: 'passed',
      _l1_verify: {
        url_changed: true,
        url_after: 'https://app.oneforma.com/jobs',
        dom_changed: false,
        page_count_changed: false,
        error_toast: false,
        page_alive: true,
        wait_navigation: true,
      },
    });
    const encoded = btoa(payload);
    const decoded = decodeActualResult(encoded);
    expect(decoded.status).toBe('passed');
    expect(decoded.l1Verify).not.toBeNull();
    expect(decoded.l1Verify?.url_changed).toBe(true);
    expect(decoded.l1Verify?.url_after).toBe('https://app.oneforma.com/jobs');
  });

  it('extracts error message from non-base64 short string', () => {
    const decoded = decodeActualResult('Button not found');
    expect(decoded.errorMessage).toBe('Button not found');
  });

  it('extracts _l1_root_cause when present', () => {
    const payload = JSON.stringify({
      status: 'passed',
      _l1_root_cause: 'NAV_NOT_TRIGGERED',
      _l1_verify: {
        url_changed: false,
        dom_changed: false,
        page_count_changed: false,
        error_toast: false,
        page_alive: true,
        wait_navigation: true,
      },
    });
    const decoded = decodeActualResult(btoa(payload));
    expect(decoded.l1RootCause).toBe('NAV_NOT_TRIGGERED');
  });
});

describe('formatL1Verify', () => {
  const baseVerify = {
    url_changed: false,
    dom_changed: false,
    page_count_changed: false,
    error_toast: false,
    page_alive: true,
    wait_navigation: false,
  };

  it('returns [L1:CODE] when l1RootCause is present', () => {
    const result = formatL1Verify(null, 'NAV_NOT_TRIGGERED', "Click 'Jobs'");
    expect(result).toBe('[L1:NAV_NOT_TRIGGERED]');
  });

  it('returns null when no signals and no stepAction', () => {
    const result = formatL1Verify(null, null, undefined);
    expect(result).toBeNull();
  });

  it('P3-Fix: returns stepAction fact when l1Verify is null but stepAction is present', () => {
    // 关键：之前 l1Verify 为 null 时直接返回 null，导致 fallback 到 'action completed'
    // 现在应该用 stepAction 生成过去式事实
    const result = formatL1Verify(null, null, "Click 'Jobs' in the menu");
    expect(result).toBe("clicked 'Jobs' in the menu");
  });

  it('generates URL change fact when url_changed is true', () => {
    const result = formatL1Verify(
      { ...baseVerify, url_changed: true, url_after: 'https://app.oneforma.com/jobs' },
      null,
      "Click 'Jobs'"
    );
    expect(result).toContain("clicked 'Jobs'");
    expect(result).toContain('URL → /jobs');
  });

  it('generates DOM updated fact when dom_changed is true', () => {
    const result = formatL1Verify(
      { ...baseVerify, dom_changed: true },
      null,
      'Click Submit'
    );
    expect(result).toContain('clicked Submit');
    expect(result).toContain('DOM updated');
  });

  it('generates new tab fact when page_count_changed is true', () => {
    const result = formatL1Verify(
      { ...baseVerify, page_count_changed: true },
      null,
      'Click Open'
    );
    expect(result).toContain('new tab opened');
  });

  it('generates page crashed fact when page_alive is false', () => {
    const result = formatL1Verify(
      { ...baseVerify, page_alive: false },
      null,
      'Click Crash'
    );
    expect(result).toContain('page crashed');
  });

  it('generates error toast fact when error_toast is true', () => {
    const result = formatL1Verify(
      { ...baseVerify, error_toast: true },
      null,
      'Click Save'
    );
    expect(result).toContain('error toast detected');
  });

  it('combines multiple facts with comma separator', () => {
    const result = formatL1Verify(
      {
        ...baseVerify,
        url_changed: true,
        url_after: 'https://app.oneforma.com/dashboard',
        dom_changed: true,
      },
      null,
      "Click 'Login'"
    );
    expect(result).toBe("clicked 'Login', URL → /dashboard, DOM updated");
  });

  it('converts various verbs to past tense', () => {
    expect(formatL1Verify(null, null, 'Enter the job title')).toBe('entered the job title');
    expect(formatL1Verify(null, null, 'Verify the page loads')).toBe('verified the page loads');
    expect(formatL1Verify(null, null, 'Check the button')).toBe('checked the button');
    expect(formatL1Verify(null, null, 'Select option A')).toBe('selected option A');
    expect(formatL1Verify(null, null, 'Search for jobs')).toBe('searched for jobs');
    expect(formatL1Verify(null, null, 'Edit the profile')).toBe('edited the profile');
    expect(formatL1Verify(null, null, 'Navigate to dashboard')).toBe('navigated to dashboard');
  });

  it('preserves action text for unknown verbs', () => {
    expect(formatL1Verify(null, null, 'Toggle the switch')).toBe('Toggle the switch');
  });

  it('extracts path from full URL', () => {
    const result = formatL1Verify(
      {
        ...baseVerify,
        url_changed: true,
        url_after: 'https://app.oneforma.com/tms/document?id=123',
      },
      null,
      'Click Document'
    );
    expect(result).toContain('URL → /tms/document?id=123');
  });

  it('truncates long URL paths', () => {
    const longPath = '/very/long/path/that/exceeds/fifty/characters/limit/and/should/be/truncated';
    const result = formatL1Verify(
      {
        ...baseVerify,
        url_changed: true,
        url_after: `https://app.oneforma.com${longPath}`,
      },
      null,
      'Click Long'
    );
    expect(result).toContain('...');
  });

  // ============================================================
  // P1-ActualResultIntelligence: 新增 7 种场景测试
  // 验证 formatL1Verify 优先消费 actualResult 中的执行情况字段
  // ============================================================

  describe('P1-ActualResultIntelligence: 执行情况字段消费', () => {
    it('fill 场景: 生成 "filled input \'<label>\' with \'<value>\'"', () => {
      // MCP 返回: {"status":"passed","filled":{"label":"Search By Project Name","value":"'HQ Job'-1783293641"}}
      const decoded = {
        status: 'passed' as const,
        errorMessage: null,
        traceback: null,
        l1Verify: null,
        l1RootCause: null,
        warning: null,
        filled: { label: 'Search By Project Name', value: "'HQ Job'-1783293641" },
      };
      const result = formatL1Verify(null, null, "Fill 'Search By Project Name' input", decoded);
      expect(result).toBe("filled input 'Search By Project Name' with ''HQ Job'-1783293641'");
    });

    it('click button 场景: 生成 "clicked button \'<button>\'"', () => {
      const decoded = {
        status: 'passed' as const,
        errorMessage: null,
        traceback: null,
        l1Verify: null,
        l1RootCause: null,
        warning: null,
        clicked: { button: 'Search' },
      };
      const result = formatL1Verify(null, null, "Click 'Search' button", decoded);
      expect(result).toBe("clicked button 'Search'");
    });

    it('click link + nav_transition 场景: 生成 "clicked link \'<text>\', URL → <path>"', () => {
      const decoded = {
        status: 'passed' as const,
        errorMessage: null,
        traceback: null,
        l1Verify: null,
        l1RootCause: null,
        warning: null,
        clicked: { text: 'Jobs' },
        navTransition: { url_before: 'https://app.oneforma.com/', url_after: 'https://app.oneforma.com/jobs', changed: true },
      };
      const result = formatL1Verify(null, null, "Click 'Jobs' link", decoded);
      expect(result).toBe("clicked link 'Jobs', URL → /jobs");
    });

    it('click link 无 nav_transition 场景: 生成 "clicked \'<text>\'"', () => {
      const decoded = {
        status: 'passed' as const,
        errorMessage: null,
        traceback: null,
        l1Verify: null,
        l1RootCause: null,
        warning: null,
        clicked: { text: 'Some Button' },
        navTransition: null,
      };
      const result = formatL1Verify(null, null, "Click 'Some Button'", decoded);
      expect(result).toBe("clicked 'Some Button'");
    });

    it('checkbox 场景: 生成 "checked checkbox in row <row>"', () => {
      const decoded = {
        status: 'passed' as const,
        errorMessage: null,
        traceback: null,
        l1Verify: null,
        l1RootCause: null,
        warning: null,
        clicked: { type: 'checkbox', row: '3' },
      };
      const result = formatL1Verify(null, null, 'Check checkbox in row 3', decoded);
      expect(result).toBe('checked checkbox in row 3');
    });

    it('select 场景: 生成 "selected \'<value>\' from dropdown"', () => {
      const decoded = {
        status: 'passed' as const,
        errorMessage: null,
        traceback: null,
        l1Verify: null,
        l1RootCause: null,
        warning: null,
        selected: { value: 'Active' },
      };
      const result = formatL1Verify(null, null, "Select status 'Active'", decoded);
      expect(result).toBe("selected 'Active' from dropdown");
    });

    it('warning 场景: l1Label 为 null 时由调用方显示 decoded.warning', () => {
      // warning 不在 formatL1Verify 中处理，由调用方（RunResultsPanel）显示
      // formatL1Verify 只处理执行情况字段，warning 走 l1Label || decoded.warning fallback
      const decoded = {
        status: 'warning' as const,
        errorMessage: null,
        traceback: null,
        l1Verify: null,
        l1RootCause: null,
        warning: 'Click succeeded but URL did not change',
      };
      const result = formatL1Verify(null, null, "Click 'Jobs' link", decoded);
      // 没有 filled/clicked/selected，fallback 到 stepAction
      expect(result).toBe("clicked 'Jobs' link");
      // 调用方: l1Label || decoded.warning → 'Click succeeded but URL did not change'
      expect(decoded.warning).toBe('Click succeeded but URL did not change');
    });

    it('decoded 优先级高于 stepAction: 即使有 stepAction 也用 decoded', () => {
      const decoded = {
        status: 'passed' as const,
        errorMessage: null,
        traceback: null,
        l1Verify: null,
        l1RootCause: null,
        warning: null,
        filled: { label: 'Project Name', value: 'HQ Job' },
      };
      // stepAction 是 "Click 'Search'"，但 decoded.filled 优先
      const result = formatL1Verify(null, null, "Click 'Search'", decoded);
      expect(result).toBe("filled input 'Project Name' with 'HQ Job'");
    });

    it('decoded 为空时 fallback 到 stepAction + l1Verify 补充事实', () => {
      const decoded = {
        status: 'passed' as const,
        errorMessage: null,
        traceback: null,
        l1Verify: null,
        l1RootCause: null,
        warning: null,
      };
      const result = formatL1Verify(
        { ...baseVerify, url_changed: true, url_after: 'https://app.oneforma.com/jobs' },
        null,
        "Click 'Jobs'",
        decoded
      );
      // decoded 没有 filled/clicked/selected → fallback 到 stepAction
      // + l1Verify URL 补充
      expect(result).toBe("clicked 'Jobs', URL → /jobs");
    });

    it('decoded.clicked.text + nav_transition 时不重复添加 l1Verify URL 事实', () => {
      const decoded = {
        status: 'passed' as const,
        errorMessage: null,
        traceback: null,
        l1Verify: { ...baseVerify, url_changed: true, url_after: 'https://app.oneforma.com/jobs' },
        l1RootCause: null,
        warning: null,
        clicked: { text: 'Jobs' },
        navTransition: { url_before: 'https://app.oneforma.com/', url_after: 'https://app.oneforma.com/jobs', changed: true },
      };
      const result = formatL1Verify(decoded.l1Verify, null, "Click 'Jobs' link", decoded);
      // 应该只有一个 URL → /jobs，不重复
      expect(result).toBe("clicked link 'Jobs', URL → /jobs");
      expect(result?.match(/URL → \/jobs/g)?.length).toBe(1);
    });
  });

  describe('P1-ActualResultIntelligence: decodeActualResult 提取新字段', () => {
    it('提取 filled 字段', () => {
      const payload = JSON.stringify({
        status: 'passed',
        filled: { label: 'Project Name', value: 'HQ Job' },
      });
      const decoded = decodeActualResult(btoa(payload));
      expect(decoded.filled).toEqual({ label: 'Project Name', value: 'HQ Job' });
    });

    it('提取 clicked 字段', () => {
      const payload = JSON.stringify({
        status: 'passed',
        clicked: { button: 'Search' },
      });
      const decoded = decodeActualResult(btoa(payload));
      expect(decoded.clicked).toEqual({ button: 'Search' });
    });

    it('提取 nav_transition 字段', () => {
      const payload = JSON.stringify({
        status: 'passed',
        clicked: { text: 'Jobs' },
        nav_transition: { url_before: 'https://a.com/', url_after: 'https://a.com/jobs', changed: true },
      });
      const decoded = decodeActualResult(btoa(payload));
      expect(decoded.navTransition).toEqual({
        url_before: 'https://a.com/',
        url_after: 'https://a.com/jobs',
        changed: true,
      });
    });

    it('提取 selected 字段', () => {
      const payload = JSON.stringify({
        status: 'passed',
        selected: { value: 'Active' },
      });
      const decoded = decodeActualResult(btoa(payload));
      expect(decoded.selected).toEqual({ value: 'Active' });
    });

    it('提取 via 字段', () => {
      const payload = JSON.stringify({
        status: 'passed',
        filled: { label: 'Date', value: '2026-07-06' },
        via: 'today_btn+ok_btn',
      });
      const decoded = decodeActualResult(btoa(payload));
      expect(decoded.via).toBe('today_btn+ok_btn');
    });

    it('提取 warning 字段', () => {
      const payload = JSON.stringify({
        status: 'warning',
        warning: 'Click succeeded but URL did not change',
      });
      const decoded = decodeActualResult(btoa(payload));
      expect(decoded.warning).toBe('Click succeeded but URL did not change');
    });

    it('无执行情况字段时返回 undefined/null', () => {
      const payload = JSON.stringify({ status: 'passed' });
      const decoded = decodeActualResult(btoa(payload));
      expect(decoded.clicked).toBeUndefined();
      expect(decoded.filled).toBeUndefined();
      expect(decoded.selected).toBeUndefined();
      expect(decoded.navigated).toBeUndefined();
      expect(decoded.navTransition).toBeNull();
      expect(decoded.via).toBeUndefined();
    });

    it('提取 navigated 字段', () => {
      const payload = JSON.stringify({
        status: 'passed',
        navigated: { menu_path: 'RECRUITMENT->Jobs' },
      });
      const decoded = decodeActualResult(btoa(payload));
      expect(decoded.navigated).toEqual({ menu_path: 'RECRUITMENT->Jobs' });
    });
  });

  describe('P-Fix-ActualResultGap: 提取 capability_gap 字段', () => {
    it('提取完整的 capability_gap 对象', () => {
      const payload = JSON.stringify({
        status: 'failed',
        error: 'Button not found',
        capability_gap: {
          context: 'table',
          action: 'click',
          target_type: 'button',
          error_pattern: 'Button "Edit Multiplier" not found',
          root_cause_code: 'INPUT_REJECTED',
        },
      });
      const decoded = decodeActualResult(btoa(payload));
      expect(decoded.capability_gap).toEqual({
        context: 'table',
        action: 'click',
        target_type: 'button',
        error_pattern: 'Button "Edit Multiplier" not found',
        root_cause_code: 'INPUT_REJECTED',
      });
    });

    it('capability_gap 字段缺失时返回 null', () => {
      const payload = JSON.stringify({
        status: 'failed',
        error: 'Button not found',
      });
      const decoded = decodeActualResult(btoa(payload));
      expect(decoded.capability_gap).toBeNull();
    });

    it('提取部分 capability_gap 字段（仅 context 和 action）', () => {
      const payload = JSON.stringify({
        status: 'failed',
        error: 'timeout',
        capability_gap: { context: 'form', action: 'fill' },
      });
      const decoded = decodeActualResult(btoa(payload));
      expect(decoded.capability_gap).toEqual({
        context: 'form',
        action: 'fill',
      });
    });

    it('null ActualResult 时 capability_gap 返回 null', () => {
      const decoded = decodeActualResult(null);
      expect(decoded.capability_gap).toBeNull();
    });
  });

  describe('P1-ActualResultIntelligence: navigated 场景', () => {
    it('navigated menu_path 场景: 生成 "navigated to \'<menu_path>\'"', () => {
      const decoded = {
        status: 'passed' as const,
        errorMessage: null,
        traceback: null,
        l1Verify: null,
        l1RootCause: null,
        warning: null,
        navigated: { menu_path: 'RECRUITMENT->Jobs' },
      };
      const result = formatL1Verify(null, null, "Navigate to 'Jobs' in menu", decoded);
      expect(result).toBe("navigated to 'RECRUITMENT->Jobs'");
    });

    it('navigated text 场景: 生成 "navigated via \'<text>\'"', () => {
      const decoded = {
        status: 'passed' as const,
        errorMessage: null,
        traceback: null,
        l1Verify: null,
        l1RootCause: null,
        warning: null,
        navigated: { text: 'Jobs' },
      };
      const result = formatL1Verify(null, null, "Click 'Jobs' menu item", decoded);
      expect(result).toBe("navigated via 'Jobs'");
    });

    it('navigated url 场景: 生成 "navigated to \'<url>\'"', () => {
      const decoded = {
        status: 'passed' as const,
        errorMessage: null,
        traceback: null,
        l1Verify: null,
        l1RootCause: null,
        warning: null,
        navigated: { url: 'https://app.oneforma.com/jobs' },
      };
      const result = formatL1Verify(null, null, "Navigate to jobs page", decoded);
      expect(result).toBe("navigated to 'https://app.oneforma.com/jobs'");
    });

    it('filled placeholder 场景: label 缺失时用 placeholder', () => {
      const decoded = {
        status: 'passed' as const,
        errorMessage: null,
        traceback: null,
        l1Verify: null,
        l1RootCause: null,
        warning: null,
        filled: { placeholder: 'Search by name', value: 'HQ Job' },
      };
      const result = formatL1Verify(null, null, "Fill search input", decoded);
      expect(result).toBe("filled input 'Search by name' with 'HQ Job'");
    });

    it('clicked tab 场景: 生成 "clicked tab \'<tab>\'"', () => {
      const decoded = {
        status: 'passed' as const,
        errorMessage: null,
        traceback: null,
        l1Verify: null,
        l1RootCause: null,
        warning: null,
        clicked: { tab: 'Draft' },
      };
      const result = formatL1Verify(null, null, "Click 'Draft' tab", decoded);
      expect(result).toBe("clicked tab 'Draft'");
    });
  });
});
