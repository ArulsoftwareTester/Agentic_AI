// ProjectHostConstants — Wave metadata: What / How / Done / Output artifacts
// Spec: rebuild-home-and-add-ai-native-project-host/spec.md §2.2 (6-step Wave flow)
//
// Each Wave step card displays 4 explicit sections so users know:
//   - What is this step (one-line summary)
//   - How to do it (concrete commands / actions)
//   - Done criteria (when is this step considered complete)
//   - Output artifacts (the concrete files / records produced)
//
// The metadata is keyed by Wave label ("Wave 1".."Wave 5" + "Post-Wave") which matches
// the backend's ProjectHostStepEntity.Wave field. The fallback is used when the label
// is missing or unknown.

export interface WaveMetadata {
  /** Short one-line summary of what this step does. */
  what: string;
  /** Longer description (1-3 sentences) explaining the step's purpose. */
  purpose: string;
  /** Concrete how-to instructions (CLI commands or UI actions). Newlines allowed. */
  howTo: string[];
  /** Completion criteria — bullet list of measurable conditions. */
  doneCriteria: string[];
  /** Concrete output artifacts (file names or record types). */
  outputArtifacts: string[];
  /** Optional callout (warning / tip) shown highlighted. */
  tip?: { tone: 'info' | 'warning' | 'success'; text: string };
}

export const WAVE_METADATA: Record<string, WaveMetadata> = {
  'Wave 1': {
    what: 'Static scan — extract patterns from source code + DB case text without launching a browser or LLM.',
    purpose:
      'Build the first draft of the semantic layer by scanning the project source code and existing test cases. This is the cheapest scan and runs entirely offline.',
    howTo: [
      'Run the quickstart script from the wave-pipeline skill folder:',
      '  .\\quickstart.ps1 -Project <name> -SourcePath <absolute-source-path>',
      'Or run the 3 CLI tools individually (Scan A / B / C) under scripts/oneforma_pipeline/.',
      'After each scan, an ai_output.json file is emitted. Open it, copy the content.',
      'On this step card, click "Paste AI Output" and paste the JSON. Submit.',
    ],
    doneCriteria: [
      '3 ai_output.json submissions pasted (Scan A / B / C)',
      'pages_detected >= 10 in scan_c summary',
      'No blockers reported in any ai_output.json',
    ],
    outputArtifacts: [
      'gap_report.json',
      'step_patterns.json',
      'semantic_layer_draft.yaml',
    ],
    tip: {
      tone: 'info',
      text: 'Wave 1 is AI-responsibility. TC only records the pasted outputs — it does not execute anything in this step.',
    },
  },

  'Wave 2': {
    what: 'Dynamic probe scan — TC launches a browser, walks pages, captures real DOM selectors.',
    purpose:
      'Validate the Wave 1 semantic layer against the live application. Produce probe_selectors.json + diff_report.json by comparing the draft to the actual DOM.',
    howTo: [
      'On this step card, click "Start Execution". TC will:',
      '  1. Launch a browser session for the project.',
      '  2. Walk each page detected in Wave 1.',
      '  3. Probe candidate selectors and record which ones resolve.',
      '  4. Diff against semantic_layer_draft.yaml to produce diff_report.json.',
      'Real-time progress is shown on the progress bar (polls every 3s).',
      'When the step transitions out of IN_PROGRESS, the page auto-refreshes.',
    ],
    doneCriteria: [
      'probe_selectors.json + diff_report.json generated',
      'Selector hit rate >= 70% (probed / drafted)',
      'Step status transitions to COMPLETED (or BLOCKED on failure)',
    ],
    outputArtifacts: [
      'probe_selectors.json',
      'diff_report.json',
    ],
    tip: {
      tone: 'warning',
      text: 'Wave 2 is TC-responsibility. The browser session occupies a concurrency slot — avoid running 4+ Wave 2 steps in parallel.',
    },
  },

  'Wave 3': {
    what: 'Merge — combine Wave 1 static scan + Wave 2 dynamic probe into the "battle-ready foundation".',
    purpose:
      'Produce the semantic snapshot, page template, intent hint patterns, and guide rules that downstream case generation will consume. This is the foundation step.',
    howTo: [
      'AI assistant runs the Wave 3 merger CLI:',
      '  python scripts/oneforma_pipeline/run_wave3_merger.py --project <name>',
      'Inspect the merged semantic_snapshot.yaml for any conflicts flagged in diff_report.json.',
      'Open the emitted ai_output.json, copy the content.',
      'On this step card, click "Paste AI Output" and paste the JSON. Submit.',
    ],
    doneCriteria: [
      'semantic_snapshot.yaml + intent_hint_patterns.json generated',
      'IntentHint coverage >= 90% (computed in the merger report)',
      'No unresolved conflicts from diff_report.json',
    ],
    outputArtifacts: [
      '<project>_semantic_snapshot.yaml',
      'page_template.py.tpl',
      'intent_hint_patterns.json',
      'guide.rule',
      '_ACTION_BUILDERS supplements',
    ],
    tip: {
      tone: 'info',
      text: 'Wave 3 is AI-responsibility. The merged snapshot is the single source of truth for the rest of the pipeline.',
    },
  },

  'Wave 4': {
    what: 'Case generation — bulk-generate executable cases from the Wave 3 foundation + old NL cases.',
    purpose:
      'Turn the semantic snapshot into a full set of executable test cases. Each generated case comes with IntentHint + selector references + expected results. A coverage audit is run against the old case base.',
    howTo: [
      'AI assistant runs the Wave 4 generator CLI:',
      '  python scripts/oneforma_pipeline/run_new_case_generator.py --project <name>',
      'The generator emits 3 files: new_cases.json + generation_report.json + coverage_audit.json.',
      'Open the emitted ai_output.json (it includes coverage_audit summary in quality_metrics), copy the content.',
      'On this step card, click "Paste AI Output" and paste the JSON. Submit.',
    ],
    doneCriteria: [
      'new_cases.json generated with cases count matching project target',
      'Coverage audit verdict = PASS (coverage >= 80%)',
      'Low-confidence cases (< 0.5) < 10% of total',
      'No blockers in ai_output.json',
    ],
    outputArtifacts: [
      'new_cases.json',
      'generation_report.json',
      'coverage_audit.json',
    ],
    tip: {
      tone: 'info',
      text: 'Wave 4 is AI-responsibility. Coverage audit runs automatically as part of the generator — no separate step needed.',
    },
  },

  'Wave 5': {
    what: 'Execution validation — TC runs the generated cases, fixes failures, sediments CapabilityLearned.',
    purpose:
      'Validate that the generated cases actually execute. Failed cases are either auto-healed (HealRouter) or flagged for human recording. Successful cases sediment into CapabilityLearned for FastPath reuse.',
    howTo: [
      'On this step card, click "Start Execution". TC will:',
      '  1. Enqueue all generated cases as a batch run.',
      '  2. Execute each case step-by-step (OrchestratorStepExecutor).',
      '  3. On failure, route through HealRouter (auto-heal / retry / record).',
      '  4. On success, sediment the IntentHint into CapabilityLearned (P-DefSed).',
      'Real-time progress bar shows current case / total cases + pass rate.',
      'When execution finishes, the step transitions to COMPLETED (or BLOCKED).',
    ],
    doneCriteria: [
      'All generated cases executed (pass + fail + skipped)',
      'Pass rate >= 70% (project target)',
      'Failed cases either auto-healed or queued for human recording',
      'CapabilityLearned sedimented for passed FastPath-eligible steps',
    ],
    outputArtifacts: [
      'Execution results (per-case pass/fail)',
      'Healed case variants (if any)',
      'CapabilityLearned sediment records',
      'Failure report for human-recording queue',
    ],
    tip: {
      tone: 'warning',
      text: 'Wave 5 is the longest step. For 5800 cases, expect 6-12 hours. Use Batch Run settings to parallelize (max 3 concurrent).',
    },
  },

  'Post-Wave': {
    what: 'Coverage audit + PO sign-off — final coverage report and project-level decision.',
    purpose:
      'Aggregate Wave 5 execution results into a final coverage report. PO reviews the report and decides: APPROVED (project enters Long-Term Sedimentation), NEEDS_REVISION (return to Wave 4), or REJECTED (return to remediation).',
    howTo: [
      'AI assistant generates the final coverage report (paste the corresponding ai_output.json).',
      'PO reviews: coverage rate, pass rate, failed-case distribution, edge-case queue.',
      'PO clicks one of the 3 sign-off buttons on this step card:',
      '  - Approve: project transitions to LONG_TERM_SEDIMENTATION (completed).',
      '  - Needs Revision: PO enters revision notes, project returns to Wave 4.',
      '  - Reject: PO enters remediation plan, project marked NEEDS_REMEDIATION.',
    ],
    doneCriteria: [
      'Final coverage report pasted via ai_output.json',
      'PO sign-off decision recorded (APPROVED / NEEDS_REVISION / REJECTED)',
      'If APPROVED: project status = LONG_TERM_SEDIMENTATION',
    ],
    outputArtifacts: [
      'Final coverage report',
      'PO sign-off record (decision + notes)',
      'Edge-case human-recording queue (if any)',
    ],
    tip: {
      tone: 'success',
      text: 'Post-Wave is the final step. Once APPROVED, the project is considered "battle-ready" and enters long-term sedimentation.',
    },
  },
};

/** Fallback metadata for unknown Wave labels. */
export const WAVE_METADATA_FALLBACK: WaveMetadata = {
  what: 'Unknown Wave stage. See spec for details.',
  purpose: 'This step has no metadata registered. Contact the platform team.',
  howTo: ['See the spec document for instructions.'],
  doneCriteria: ['Step status transitions to COMPLETED.'],
  outputArtifacts: ['(unknown)'],
};

/** Get Wave metadata by label (case-insensitive partial match). */
export function getWaveMetadata(waveLabel: string | undefined | null): WaveMetadata {
  if (!waveLabel) return WAVE_METADATA_FALLBACK;
  const key = waveLabel.trim();
  if (WAVE_METADATA[key]) return WAVE_METADATA[key];
  // Case-insensitive fallback
  const lower = key.toLowerCase();
  const match = Object.keys(WAVE_METADATA).find((k) => k.toLowerCase() === lower);
  return match ? WAVE_METADATA[match] : WAVE_METADATA_FALLBACK;
}

/** Wave stage display order (for horizontal progress indicators). */
export const WAVE_ORDER: string[] = ['Wave 1', 'Wave 2', 'Wave 3', 'Wave 4', 'Wave 5', 'Post-Wave'];

/** Map a Wave label to its index in WAVE_ORDER (0-based). Returns -1 if unknown. */
export function waveIndex(waveLabel: string | undefined | null): number {
  if (!waveLabel) return -1;
  const idx = WAVE_ORDER.indexOf(waveLabel.trim());
  return idx;
}
