"""Control Inspector — targeted control probe for failure diagnosis.

P7: Smart control locator that finds the target element for a failed step's label,
walks up the DOM tree to identify its wrapping container (popconfirm / modal / form /
table / drawer), and suggests a concrete Playwright locator.

Used by CapabilityGap DebugInfo to give users DOM context tied to the actual control
that failed, instead of global page-level selector counts.
"""
import json
from typing import Any, Dict

from .playwright_tools import playwright_mcp, playwright_controller
from ..log import logger

# ─── JS probe (executed via page.evaluate, args passed in to avoid escaping) ───
_PROBE_JS = """(args) => {
  const label = args.label || '';
  const action = args.action || '';
  const labelLower = label.toLowerCase();

  function isVisible(el) {
    if (!el) return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0 && getComputedStyle(el).visibility !== 'hidden' && getComputedStyle(el).display !== 'none';
  }

  let target = null;
  let strategy = '';

  // Strategy A: input/textarea/select with placeholder or aria-label match (fill/select)
  if (action === 'fill' || action === 'select') {
    const inputs = document.querySelectorAll('input, textarea, select');
    for (const inp of inputs) {
      if (!isVisible(inp)) continue;
      const ph = (inp.placeholder || '').toLowerCase();
      const al = (inp.getAttribute('aria-label') || '').toLowerCase();
      if (ph && ph.includes(labelLower)) { target = inp; strategy = 'placeholder_match'; break; }
      if (al && al.includes(labelLower)) { target = inp; strategy = 'aria_label_match'; break; }
    }
  }

  // Strategy B: label[for] -> input, or label > input
  if (!target) {
    const labels = document.querySelectorAll('label');
    for (const lab of labels) {
      if (!isVisible(lab)) continue;
      const txt = (lab.innerText || '').trim().toLowerCase();
      if (!txt || !txt.includes(labelLower)) continue;
      const forId = lab.getAttribute('for');
      if (forId) {
        const inp = document.getElementById(forId);
        if (inp && isVisible(inp)) { target = inp; strategy = 'label_for_match'; break; }
      }
      const inner = lab.querySelector('input, textarea, select');
      if (inner && isVisible(inner)) { target = inner; strategy = 'label_nested_match'; break; }
    }
  }

  // Strategy C: text match on small leaf elements
  if (!target) {
    const candidates = document.querySelectorAll('div, span, label, p, button, a, input, td, th, h1, h2, h3, h4, h5, h6');
    let bestMatch = null;
    let bestLen = Infinity;
    for (const el of candidates) {
      if (!isVisible(el)) continue;
      if (el.children.length > 3) continue;  // skip large containers
      const txt = (el.innerText || '').trim();
      if (!txt) continue;
      if (txt.toLowerCase().includes(labelLower) && txt.length < 100 && txt.length < bestLen) {
        bestMatch = el; bestLen = txt.length;
      }
    }
    if (bestMatch) {
      target = bestMatch;
      strategy = 'text_match';
      // for fill/select: if text target is not an input, find nearest input in parent
      if ((action === 'fill' || action === 'select') && !['INPUT','TEXTAREA','SELECT'].includes(target.tagName)) {
        const sib = target.parentElement && target.parentElement.querySelector('input, textarea, select');
        if (sib && isVisible(sib)) { target = sib; strategy = 'text_match_sibling_input'; }
      }
    }
  }

  if (!target) {
    return { found: false, label: label, action: action,
             strategies_tried: ['placeholder','aria_label','label_for','label_nested','text'] };
  }

  function describe(el) {
    const r = el.getBoundingClientRect();
    return {
      tag: el.tagName.toLowerCase(),
      id: el.id || '',
      className: (el.className || '').toString().substring(0, 120),
      type: el.getAttribute('type') || '',
      role: el.getAttribute('role') || '',
      name: el.getAttribute('name') || '',
      placeholder: el.getAttribute('placeholder') || '',
      ariaLabel: el.getAttribute('aria-label') || '',
      visible: isVisible(el),
      rect: { x: Math.round(r.x), y: Math.round(r.y), w: Math.round(r.width), h: Math.round(r.height) }
    };
  }

  // Walk up ancestors (max 5 levels), detect container type
  const ancestors = [];
  let cur = target.parentElement;
  let depth = 0;
  let containerType = 'unknown';
  const CONTAINER_MAP = [
    ['popconfirm', 'POBCONFIRM'],
    ['popover', 'POPOVER'],
    ['ant-modal', 'MODAL'],
    ['modal', 'MODAL'],
    ['drawer', 'DRAWER'],
    ['form-item', 'FORM_ITEM'],
    ['ant-form', 'FORM'],
    ['<form', 'FORM'],
    ['ant-table', 'TABLE'],
    ['<table', 'TABLE'],
    ['ant-select-dropdown', 'DROPDOWN'],
    ['dropdown', 'DROPDOWN']
  ];
  while (cur && depth < 5) {
    const cls = (cur.className || '').toString().toLowerCase();
    const tag = cur.tagName.toLowerCase();
    const role = cur.getAttribute('role') || '';
    const sig = cls + ' <' + tag + ' role=' + role;
    if (containerType === 'unknown') {
      for (const [key, val] of CONTAINER_MAP) {
        if (sig.includes(key)) { containerType = val; break; }
      }
    }
    ancestors.push({
      depth: depth + 1,
      tag: tag,
      className: (cur.className || '').toString().substring(0, 120),
      role: role,
      inputs: cur.querySelectorAll('input, textarea, select').length,
      buttons: cur.querySelectorAll('button').length,
      selects: cur.querySelectorAll('select, .ant-select, .el-select').length,
      checkboxes: cur.querySelectorAll('input[type=checkbox], .ant-checkbox').length
    });
    cur = cur.parentElement;
    depth++;
  }

  // Build suggested locator
  const tInfo = describe(target);
  const tClassFirst = tInfo.className ? tInfo.className.split(' ').filter(Boolean)[0] : '';
  let suggestedLocator = '';
  if (containerType === 'POBCONFIRM') {
    suggestedLocator = '.ant-popconfirm:visible input' + (tClassFirst ? '.' + tClassFirst : '');
  } else if (containerType === 'POPOVER') {
    suggestedLocator = '.ant-popover-content:visible input' + (tClassFirst ? '.' + tClassFirst : '');
  } else if (containerType === 'MODAL') {
    suggestedLocator = '.ant-modal-body:visible input' + (tClassFirst ? '.' + tClassFirst : '');
  } else if (containerType === 'DRAWER') {
    suggestedLocator = '.ant-drawer-body:visible input' + (tClassFirst ? '.' + tClassFirst : '');
  } else if (containerType === 'FORM_ITEM' || containerType === 'FORM') {
    suggestedLocator = '.ant-form-item:visible input' + (tClassFirst ? '.' + tClassFirst : '');
  } else if (containerType === 'TABLE') {
    suggestedLocator = '.ant-table:visible ' + tInfo.tag + (tClassFirst ? '.' + tClassFirst : '');
  } else {
    if (tInfo.id) suggestedLocator = '#' + tInfo.id;
    else if (tClassFirst) suggestedLocator = tInfo.tag + '.' + tClassFirst;
    else suggestedLocator = tInfo.tag;
  }

  return {
    found: true,
    label: label,
    action: action,
    strategy: strategy,
    target: tInfo,
    container_type: containerType,
    ancestors: ancestors,
    suggested_locator: suggestedLocator
  };
}"""


@playwright_mcp.tool()
async def inspect_control(browser_id: str, runGuid: str = None,
                          label: str = "", action: str = "") -> Dict[str, Any]:
    """Inspect a control by label to diagnose failures.

    Locates the target element matching `label` using multiple strategies
    (placeholder / aria-label / label[for] / label>input / text match),
    then walks up the DOM tree (max 5 levels) to identify its wrapping
    container (popconfirm / modal / drawer / form / table / dropdown),
    and suggests a concrete Playwright locator.

    Use this after a step fails to capture DOM context tied to the actual
    control that failed — far more actionable than global selector counts.

    Args:
        browser_id: 浏览器ID（即 runGuid）
        runGuid: 运行唯一标识
        label: 目标控件标签文本（来自 step.IntentHint.Label，如 "Add Configure Template"）
        action: 步骤动作（fill / select / click / verify）

    Returns:
        { status, found, label, action, strategy, target, container_type,
          ancestors[], suggested_locator }
    """
    logger.info(f'进入 inspect_control 方法, runGuid={runGuid}, label={label}, action={action}')
    if not browser_id:
        return {'status': 'error', 'error': 'browser_id 不能为空', 'found': False}
    if not label:
        return {'status': 'error', 'error': 'label 不能为空', 'found': False}

    # Get page from session pool (same pattern as audit_dom)
    session = playwright_controller.session_pool.get(runGuid) if runGuid else None
    page = session.page if session and session.page and not session.page.is_closed() else None
    if page is None:
        return {'status': 'error', 'error': 'page not available (session closed)',
                'found': False, 'label': label, 'action': action}

    try:
        result = await page.evaluate(_PROBE_JS, {"label": label, "action": action})
        logger.info(f'inspect_control 完成, runGuid={runGuid}, found={result.get("found")}, '
                    f'container={result.get("container_type", "N/A")}')
        return {'status': 'passed', 'runGuid': runGuid, **result}
    except Exception as e:
        logger.error(f'inspect_control 出错: {e}')
        return {'status': 'error', 'error': str(e), 'found': False,
                'label': label, 'action': action}
