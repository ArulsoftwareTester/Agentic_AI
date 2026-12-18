/**
 * Tips shown in the empty screenshot/media area.
 * Content is derived from project documentation and debugging experience.
 * Randomly picked on each render to provide varied guidance without runtime cost.
 */

export interface TestCaseTip {
  title: string;
  content: string;
  category: 'writing' | 'debugging' | 'variables' | 'recording' | 'locator';
}

export const TEST_CASE_TIPS: TestCaseTip[] = [
  {
    title: 'Write Semantic Actions',
    content: 'Use semantic identifiers (e.g., "Click the Submit button") instead of CSS selectors. The LLM routes semantic actions more reliably than selector-based descriptions.',
    category: 'writing',
  },
  {
    title: 'Separate Find and Do',
    content: 'Split "find the element" from "act on it". Use count() for existence checks — is_visible() is an actionability wait, not a DOM probe, and can misjudge fixed/transform containers.',
    category: 'locator',
  },
  {
    title: 'Expectation Should Be Verifiable',
    content: 'Write expectations as observable facts: "The page shows dashboard" (verifiable) rather than "The user is happy" (unverifiable). L1 verification skips non-observable assertions.',
    category: 'writing',
  },
  {
    title: 'Check Audit-DOM First',
    content: 'When a step fails, check audit-dom JSON: if count>0 but visible=false, it is an is_visible false-negative, not a missing element. Use count()>0 as a fallback in locator priority chains.',
    category: 'debugging',
  },
  {
    title: 'Out Variables Regenerate Per Run',
    content: 'Out variables (e.g., {timestamp}) regenerate new values on each run. Do not rely on a previous run\'s Out value — always read the latest ResolvedValue from the provider case.',
    category: 'variables',
  },
  {
    title: 'In Variables Are Read-Only',
    content: 'A case with only In variables must not modify the provider\'s Out variable value. If you see Out values changing unexpectedly, check TryCascadeResolveAsync for unwanted regeneration.',
    category: 'variables',
  },
  {
    title: 'Recording Reduces Step Count',
    content: 'Recording filters merge consecutive operations on the same control within 2 seconds, keeping only the final value. A time picker that takes 8 clicks manually becomes 1-2 recorded steps.',
    category: 'recording',
  },
  {
    title: 'Use Run with Recording for Debugging',
    content: 'When a step fails, "Run with Recording" pauses at the failed step and lets you record the correct action. Recorded steps are inserted after the failure point with no source field.',
    category: 'recording',
  },
  {
    title: 'Locator Priority Chain',
    content: 'Template locator priority: data-testid > aria-label > tag:text > class. When a selector fails, check if the UI framework upgraded and the selector is stale before modifying the template.',
    category: 'locator',
  },
  {
    title: 'Popup Handling Order',
    content: 'OneForma popup priority: force-dismiss keywords > form element detection > noise keywords > role=log > conservative (do not close). _FORCE_DISMISS_PATTERNS ("on hold") closes even form popups.',
    category: 'debugging',
  },
  {
    title: 'Strict Mode Retries via HealRouter',
    content: 'Step failures trigger HealRouter classification. It prioritizes recorded TemplateScript for ELEMENT_NOT_FOUND failures. Check [HealRouter] strategy=xxx logs to see which strategy was applied.',
    category: 'debugging',
  },
  {
    title: 'Menu Navigation Needs Full Path',
    content: 'Hierarchical menu navigation requires the full path (e.g., "RECRUITMENT,Jobs"). A single-level path (e.g., "Jobs") will fail — the smart fallback iterates all .el-submenu__title as a backup.',
    category: 'writing',
  },
  {
    title: 'Verify vs Click for Checkboxes',
    content: 'When action contains "check" + "checkbox/option", the intent is a click action, not verification. Ensure intentHint.action="click" and target_type="checkbox" to avoid LLM misinterpretation.',
    category: 'writing',
  },
  {
    title: 'CapabilityLearned Fast-Path',
    content: 'Before LLM routing, the executor queries CapabilityLearned. A hit with confidence >= 0.5 skips LLM and uses the learned IntentHint directly, improving execution velocity.',
    category: 'debugging',
  },
  {
    title: 'One Step = One Action',
    content: 'Keep each step focused on one action. Combining "navigate and verify" in one step makes debugging harder. Split into separate steps so failures point to the exact action.',
    category: 'writing',
  },
];

/**
 * Pick a random tip deterministically per session to avoid re-render flicker.
 * Uses a stable index based on the current hour so the tip changes periodically
 * but not on every render.
 */
export function getTipOfTheMoment(): TestCaseTip {
  const hour = new Date().getHours();
  return TEST_CASE_TIPS[hour % TEST_CASE_TIPS.length];
}
