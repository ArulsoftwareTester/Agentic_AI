import { describe, expect, it } from 'vitest';
import { markManualEditedIntentHints, type IntentHintEntry } from '../harnessService';

const entry = (stepNo: number, value: string, source = 'harness_standardize'): IntentHintEntry => ({
  StepNo: stepNo,
  Action: 'click',
  Target: { label: value, value: { strategy: 'accessibility_id', value } },
  LlmFallbackEligible: false,
  Source: source,
});

describe('markManualEditedIntentHints', () => {
  it('keeps Source on unchanged entries', () => {
    const original = [entry(1, 'Outlook'), entry(2, 'Open Navigation Drawer')];
    const result = markManualEditedIntentHints(original, JSON.parse(JSON.stringify(original)));
    expect(result.map((e) => e.Source)).toEqual(['harness_standardize', 'harness_standardize']);
  });

  it('tags changed entries as manual_edit', () => {
    const original = [entry(1, 'Outlook'), entry(7, 'test.pdf more button')];
    const edited = [entry(1, 'Outlook'), entry(7, 'test.pdf')];
    const result = markManualEditedIntentHints(original, edited);
    expect(result[0].Source).toBe('harness_standardize');
    expect(result[1].Source).toBe('manual_edit');
  });

  it('tags entries added in the editor as manual_edit', () => {
    const result = markManualEditedIntentHints([entry(1, 'Outlook')], [entry(1, 'Outlook'), entry(4, '')]);
    expect(result[1].Source).toBe('manual_edit');
  });

  it('ignores a Source-only difference', () => {
    const result = markManualEditedIntentHints([entry(3, 'x')], [entry(3, 'x', 'recording')]);
    expect(result[0].Source).toBe('recording');
  });
});
