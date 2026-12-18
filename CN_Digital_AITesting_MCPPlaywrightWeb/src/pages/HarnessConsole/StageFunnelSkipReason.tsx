import React from 'react';
import { Tooltip, Tag } from 'antd';
import { InfoCircleOutlined, WarningOutlined } from '@ant-design/icons';

/**
 * Renders a tooltip next to a "skipped" status tag in the stage funnel table,
 * explaining WHY the stage was skipped in plain English.
 *
 * Spec: harness-console-ux-fixes/spec.md Task 7.
 *
 * The tooltip text is determined by the `skipReason` field from the backend
 * (pipeline_run_report.stages[].skipped_reason), NOT by the stage name alone.
 * Different skip reasons map to different user-facing explanations:
 *   - credentials_missing → login credentials not provided / not bound
 *   - --skip-runtime-probe → user opted out via Advanced Options
 *   - --skip-precheck → user opted out via Advanced Options
 *   - N item(s) missing/unreachable → prerun_check failed (see Health Check)
 *   - cases-driven mode → source_probe + runtime_census intentionally skipped
 */

interface StageSkipInfo {
  stageName: string;
  skipReason?: string;
}

/** Map backend skipReason values to user-friendly explanations.
 * Keyed by substring match (case-insensitive) against the skipReason field. */
const SKIP_REASON_PATTERNS: Array<{ match: string; text: string; isError?: boolean }> = [
  {
    match: 'credentials_missing',
    text:
      'Runtime census was skipped because login credentials are missing. ' +
      'Fill in "Login Username" + "Login Password" in Step 2, then re-run. ' +
      'The backend passes these to the subprocess as HARNESS_LOGIN_USER / ' +
      'HARNESS_LOGIN_PASSWORD env vars.',
    isError: true,
  },
  {
    match: '--skip-runtime-probe',
    text:
      'Runtime probe was skipped because you selected "Skip runtime probe" ' +
      'in Step 2 advanced options.',
  },
  {
    match: '--skip-precheck',
    text:
      'Pre-check was skipped because you selected "Skip precheck" ' +
      'in Step 2 advanced options.',
  },
  {
    match: '--skip-self-verify',
    text:
      'Self-verify was skipped because you selected "Skip self-verify" ' +
      'in Step 2 advanced options.',
  },
  {
    match: 'cases-driven',
    text:
      'This stage is intentionally skipped in cases-driven mode — the ' +
      'pipeline reads test cases from the DB Library instead of scanning ' +
      'source code. Switch to source-driven mode to run this stage.',
  },
  {
    match: 'cases_only',
    text:
      'This stage is intentionally skipped in cases-driven mode — the ' +
      'pipeline reads test cases from the DB Library instead of scanning ' +
      'source code. Switch to source-driven mode to run this stage.',
  },
  {
    match: 'missing/unreachable',
    text:
      'Pre-flight check failed — required items missing/unreachable. ' +
      'Check the Health Check panel for details.',
    isError: true,
  },
  {
    match: 'item(s) missing',
    text:
      'Pre-flight check failed — required items missing/unreachable. ' +
      'Check the Health Check panel for details.',
    isError: true,
  },
];

/** Fallback per-stage hints when skipReason is empty but stage name is known. */
const STAGE_FALLBACK: Record<string, string> = {
  prerun_check:
    'Pre-flight check was skipped. Check the Health Check panel for details.',
  runtime_census:
    'Runtime census was skipped. Hover to see the reason.',
  precheck:
    'Pre-check was skipped. Hover to see the reason.',
};

export const StageFunnelSkipReason: React.FC<StageSkipInfo> = ({
  stageName,
  skipReason,
}) => {
  // Determine the tooltip text by matching skipReason against known patterns.
  // Falls back to the raw skipReason, then to a per-stage default.
  let tooltipText = skipReason || STAGE_FALLBACK[stageName] || 'Stage was skipped.';
  let isError = false;

  if (skipReason) {
    const lower = skipReason.toLowerCase();
    for (const pattern of SKIP_REASON_PATTERNS) {
      if (lower.includes(pattern.match.toLowerCase())) {
        tooltipText = pattern.text;
        isError = pattern.isError ?? false;
        break;
      }
    }
  }

  return (
    <Tooltip title={tooltipText}>
      <Tag
        color={isError ? 'error' : 'default'}
        style={{ cursor: 'help' }}
      >
        {isError ? <WarningOutlined /> : null}
        skipped
        <InfoCircleOutlined style={{ marginLeft: 4, fontSize: 11 }} />
      </Tag>
    </Tooltip>
  );
};
