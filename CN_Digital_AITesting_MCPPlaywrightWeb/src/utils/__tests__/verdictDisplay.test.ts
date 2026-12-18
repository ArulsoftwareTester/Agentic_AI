/**
 * Unit tests for summarizeVerdictAnnotations (Task 1 P1, spec
 * add-journey-e2e-cases-project-overview-verdict-taxonomy).
 *
 * Core invariant under test: the headline functional-pass rate EXCLUDES
 * wall_held / environment_blocked / vacuous (and any other non-functional
 * verdict) — only ok_pass counts as a functional pass.
 */
import { describe, it, expect } from 'vitest';
import { summarizeVerdictAnnotations } from '../verdictDisplay';
import type { VerdictAnnotationsResponse } from '@/api/harnessService';

const makeResponse = (
  verdicts: Record<string, { verdict: string | null; is_functional_pass: boolean | null; annotated: boolean }>
): VerdictAnnotationsResponse =>
  ({
    status: 'ok',
    project_id: 1,
    project: 'demo',
    report_found: true,
    join_summary: { matched: Object.keys(verdicts).length, mismatched: 0, missing: 0 },
    verdicts,
  }) as unknown as VerdictAnnotationsResponse;

describe('summarizeVerdictAnnotations', () => {
  it('returns the no-annotation shape for null/undefined response', () => {
    for (const input of [null, undefined]) {
      const s = summarizeVerdictAnnotations(input);
      expect(s.reportFound).toBe(false);
      expect(s.hasAnnotations).toBe(false);
      expect(s.annotatedTotal).toBe(0);
      expect(s.functionalPassRate).toBe('—');
    }
  });

  it('returns the no-annotation shape when the report is missing', () => {
    const s = summarizeVerdictAnnotations({ report_found: false } as unknown as VerdictAnnotationsResponse);
    expect(s.reportFound).toBe(false);
    expect(s.hasAnnotations).toBe(false);
    expect(s.functionalPassRate).toBe('—');
  });

  it('counts only ok_pass as functional pass in the headline rate', () => {
    const s = summarizeVerdictAnnotations(
      makeResponse({
        '101': { verdict: 'ok_pass', is_functional_pass: true, annotated: true },
        '102': { verdict: 'ok_pass', is_functional_pass: true, annotated: true },
        '103': { verdict: 'ok_pass', is_functional_pass: true, annotated: true },
        '104': { verdict: 'wall_held', is_functional_pass: false, annotated: true },
        '105': { verdict: 'environment_blocked', is_functional_pass: false, annotated: true },
        '106': { verdict: 'vacuous', is_functional_pass: false, annotated: true },
      })
    );
    expect(s.hasAnnotations).toBe(true);
    expect(s.functionalPass).toBe(3);
    expect(s.wallHeld).toBe(1);
    expect(s.environmentBlocked).toBe(1);
    expect(s.vacuous).toBe(1);
    expect(s.other).toBe(0);
    expect(s.annotatedTotal).toBe(6);
    // 3/6 = 50% — wall_held etc. are NOT in the numerator.
    expect(s.functionalPassRate).toBe('50.0%');
  });

  it('routes unknown verdicts into the "other" bucket', () => {
    const s = summarizeVerdictAnnotations(
      makeResponse({
        '201': { verdict: 'ok_pass', is_functional_pass: true, annotated: true },
        '202': { verdict: 'wall_neutral', is_functional_pass: false, annotated: true },
        '203': { verdict: 'fail_assert', is_functional_pass: false, annotated: true },
      })
    );
    expect(s.functionalPass).toBe(1);
    expect(s.other).toBe(2);
    expect(s.annotatedTotal).toBe(3);
    expect(s.functionalPassRate).toBe('33.3%');
  });

  it('ignores unannotated entries and null verdicts', () => {
    const s = summarizeVerdictAnnotations(
      makeResponse({
        '301': { verdict: 'ok_pass', is_functional_pass: true, annotated: true },
        '302': { verdict: null, is_functional_pass: null, annotated: false },
        '303': { verdict: 'ok_pass', is_functional_pass: true, annotated: false },
      })
    );
    expect(s.functionalPass).toBe(1);
    expect(s.annotatedTotal).toBe(1);
    expect(s.functionalPassRate).toBe('100.0%');
  });

  it('returns reportFound=true with empty counts when nothing is annotated', () => {
    const s = summarizeVerdictAnnotations(
      makeResponse({
        '401': { verdict: null, is_functional_pass: null, annotated: false },
      })
    );
    expect(s.reportFound).toBe(true);
    expect(s.hasAnnotations).toBe(false);
    expect(s.functionalPassRate).toBe('—');
  });
});
