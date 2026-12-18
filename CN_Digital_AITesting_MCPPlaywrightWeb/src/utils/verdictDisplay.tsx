/**
 * Verdict display helpers (spec: add-journey-e2e-cases-project-overview-
 * verdict-taxonomy, Task 1 P1).
 *
 * Shared by the Site result list (Run result column tags) and the TopHead
 * verdict pass-rate card. Colors follow the existing antd tag palette used
 * across the app (amber = drift/recovery badge, purple = tag editor, green =
 * pass badges).
 *
 * Semantics reminder: wall_held = "write got 403 AND the expected marker did
 * NOT appear" = the permission wall holds = an RBAC verification conclusion,
 * NOT a functional pass. environment_blocked = the environment has no write
 * permission (write path never executed). vacuous = the negative verify
 * lacked its precondition, so the pass is hollow. None of them count as a
 * functional pass in the headline rate.
 */
import type { ReactNode } from 'react';
import { Tag, Tooltip } from 'antd';
import type { CaseVerdictAnnotation, VerdictAnnotationsResponse } from '@/api/harnessService';

export interface VerdictTagMeta {
  /** Bilingual short label shown on the tag. */
  label: string;
  /** Bilingual explanation shown in the tooltip. */
  tooltip: string;
  /** antd Tag color token. */
  color: string;
}

/** Verdicts that get an explicit tag in the result list (minimal UI noise:
 * ok_pass relies on the pass-rate card breakdown instead of a tag). */
export const VERDICT_TAG_META: Record<string, VerdictTagMeta> = {
  wall_held: {
    label: 'wall_held · 权限墙成立',
    tooltip:
      '权限墙成立（非功能通过）· 写 403 + 负向预期成立 / ' +
      'Permission wall held (not a functional pass) · write 403 + negative expectation held',
    color: 'gold', // amber
  },
  environment_blocked: {
    label: 'environment_blocked · 环境无写权限',
    tooltip:
      '环境无写权限，写路径未执行 / Environment has no write permission',
    color: 'geekblue', // gray-blue
  },
  vacuous: {
    label: 'vacuous · 空洞通过',
    tooltip:
      '负向验证缺少前置事实，验证空洞 / Negative verify lacked precondition',
    color: 'purple',
  },
};

/** Functional-pass tag (subtle; used where a project wants it explicit). */
export const FUNCTIONAL_PASS_META: VerdictTagMeta = {
  label: '功能通过 / functional pass',
  tooltip: '真实功能通过 / Genuine functional pass',
  color: 'green',
};

/** Tag node for one case annotation. Returns null when the annotation is
 * absent, not annotated, or its verdict has no tag mapping (ok_pass and
 * unknown verdicts render nothing in the list — no fabricated UI). */
export const getVerdictTagNode = (
  annotation: CaseVerdictAnnotation | undefined | null
): ReactNode => {
  if (!annotation || !annotation.annotated || !annotation.verdict) return null;
  const meta = VERDICT_TAG_META[annotation.verdict];
  if (!meta) return null; // ok_pass → rely on the pass-rate card breakdown
  return (
    <Tooltip title={meta.tooltip}>
      <Tag color={meta.color} style={{ marginInlineEnd: 0, fontSize: 11, lineHeight: '18px', padding: '0 6px' }}>
        {meta.label}
      </Tag>
    </Tooltip>
  );
};

/** Aggregated verdict pass-rate breakdown for one project (TopHead card). */
export interface VerdictSummary {
  reportFound: boolean;
  /** True when at least one case carries an annotation. */
  hasAnnotations: boolean;
  /** Genuine functional passes (verdict ok_pass). */
  functionalPass: number;
  wallHeld: number;
  environmentBlocked: number;
  vacuous: number;
  /** Other annotated verdicts (wall_neutral, fail_*, …) — kept for a
   *  reconcilable denominator, shown only when > 0. */
  other: number;
  /** Annotated total = denominator of the headline rate. */
  annotatedTotal: number;
  /** Headline percentage — EXCLUDES wall_held / environment_blocked /
   *  vacuous (and other non-functional verdicts) from "functional pass". */
  functionalPassRate: string;
}

const EMPTY_SUMMARY: VerdictSummary = {
  reportFound: false,
  hasAnnotations: false,
  functionalPass: 0,
  wallHeld: 0,
  environmentBlocked: 0,
  vacuous: 0,
  other: 0,
  annotatedTotal: 0,
  functionalPassRate: '—',
};

/** Build the card summary from the endpoint response. When the report is
 * missing (report_found=false) or nothing is annotated, returns the
 * "无注记 / no annotation" shape — never fabricated numbers. */
export const summarizeVerdictAnnotations = (
  response: VerdictAnnotationsResponse | null | undefined
): VerdictSummary => {
  if (!response || !response.report_found) return { ...EMPTY_SUMMARY };
  let functionalPass = 0;
  let wallHeld = 0;
  let environmentBlocked = 0;
  let vacuous = 0;
  let other = 0;
  const verdicts = response.verdicts ?? {};
  for (const key of Object.keys(verdicts)) {
    const a = verdicts[key];
    if (!a || !a.annotated || !a.verdict) continue;
    switch (a.verdict) {
      case 'ok_pass':
        functionalPass += 1;
        break;
      case 'wall_held':
        wallHeld += 1;
        break;
      case 'environment_blocked':
        environmentBlocked += 1;
        break;
      case 'vacuous':
        vacuous += 1;
        break;
      default:
        other += 1;
    }
  }
  const annotatedTotal = functionalPass + wallHeld + environmentBlocked + vacuous + other;
  if (annotatedTotal === 0) return { ...EMPTY_SUMMARY, reportFound: true };
  const pct = ((functionalPass / annotatedTotal) * 100).toFixed(1);
  return {
    reportFound: true,
    hasAnnotations: true,
    functionalPass,
    wallHeld,
    environmentBlocked,
    vacuous,
    other,
    annotatedTotal,
    functionalPassRate: `${pct}%`,
  };
};
