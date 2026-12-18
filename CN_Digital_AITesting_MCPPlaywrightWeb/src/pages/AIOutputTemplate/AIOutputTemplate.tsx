import { Card, Typography, Table, Space, Tag, Divider, Collapse } from 'antd';
import styles from './index.module.less';

const { Title, Paragraph, Text } = Typography;

/* ============================================================
 * AIOutputTemplate.tsx -- AI Output JSON schema documentation
 *
 * Explains the AI Output JSON schema (spec Section 4) consumed by
 * the AI Native Project Host "Paste AI Output" dialog. Includes
 * per-wave examples and common validation errors.
 *
 * Design: Microsoft Fluent style -- clean cards, subtle shadows,
 * blue accent (#0078d4), dark code blocks. Mirrors Tips.tsx layout.
 * ============================================================ */

// ─── Section 1: Required schema fields ──────────────────────
interface SchemaRow {
  field: string;
  type: string;
  required: boolean;
  description: string;
  example: string;
}

const SCHEMA_FIELDS: SchemaRow[] = [
  {
    field: 'project',
    type: 'string',
    required: true,
    description: 'Project name (e.g., oneforma, flow, ups, centrifuge_pricing, intune).',
    example: '"oneforma"',
  },
  {
    field: 'wave',
    type: 'string Literal',
    required: true,
    description: 'Wave identifier. Must be one of: wave_1, wave_2, wave_3, wave_4, wave_5, post_wave.',
    example: '"wave_1"',
  },
  {
    field: 'step',
    type: 'string',
    required: true,
    description: 'Specific step name (CLI tool name or pipeline stage identifier).',
    example: '"scan_c_source_component_extraction"',
  },
  {
    field: 'responsibility',
    type: 'string Literal',
    required: true,
    description: 'Who is responsible for this step. Must be one of: ai, tc, po, human.',
    example: '"ai"',
  },
  {
    field: 'completed_at',
    type: 'string (ISO 8601)',
    required: true,
    description: 'Completion timestamp in ISO 8601 format with timezone (UTC recommended).',
    example: '"2026-07-25T10:00:00Z"',
  },
  {
    field: 'inputs_used',
    type: 'array of strings',
    required: true,
    description: 'List of inputs consumed by the step (source paths, DB queries, prior artifacts).',
    example: '["D:/path/to/source", "DB cases (project=oneforma)"]',
  },
  {
    field: 'outputs',
    type: 'array of objects',
    required: true,
    description: 'Array of output artifacts. Each item must have file_name, file_path, and optional summary object.',
    example: '[{"file_name":"semantic_layer_draft.yaml","file_path":".tmp/semantic_layer_draft.yaml","summary":{"files_scanned":81}}]',
  },
  {
    field: 'outputs[].file_name',
    type: 'string',
    required: true,
    description: 'Name of the output file (basename only).',
    example: '"semantic_layer_draft.yaml"',
  },
  {
    field: 'outputs[].file_path',
    type: 'string',
    required: true,
    description: 'Relative path to the output file (typically under .tmp/).',
    example: '".tmp/semantic_layer_draft.yaml"',
  },
  {
    field: 'outputs[].summary',
    type: 'object (optional)',
    required: false,
    description: 'Arbitrary key-value metrics describing the output (counts, ratios, verdicts).',
    example: '{"files_scanned":81,"pages_detected":32}',
  },
  {
    field: 'quality_metrics',
    type: 'object',
    required: true,
    description: 'Quality assessment of the step output. Must contain completeness and confidence.',
    example: '{"completeness":0.85,"confidence":0.90,"notes":"Source scan covered 81 files."}',
  },
  {
    field: 'quality_metrics.completeness',
    type: 'number (0-1)',
    required: true,
    description: 'Coverage ratio. 0 = nothing covered, 1 = fully covered. Must be a float in [0, 1].',
    example: '0.85',
  },
  {
    field: 'quality_metrics.confidence',
    type: 'number (0-1)',
    required: true,
    description: 'Confidence in output quality. 0 = low confidence, 1 = high confidence. Must be a float in [0, 1].',
    example: '0.90',
  },
  {
    field: 'quality_metrics.notes',
    type: 'string (optional)',
    required: false,
    description: 'Free-text notes explaining the metrics, anomalies, or caveats.',
    example: '"Coverage: 87% (5046/5800). Verdict: PASS."',
  },
  {
    field: 'next_step_recommendation',
    type: 'string',
    required: true,
    description: 'What should happen next in the pipeline (guidance for the human or next wave).',
    example: '"Proceed to Wave 2 probe scan."',
  },
  {
    field: 'blockers',
    type: 'array of strings',
    required: true,
    description: 'List of blockers preventing progress. Empty array if none.',
    example: '[]',
  },
];

// ─── Section 2: Per-wave examples ───────────────────────────
interface WaveExample {
  key: string;
  title: string;
  badge: string;
  badgeColor: string;
  description: string;
  json: string;
}

const WAVE_EXAMPLES: WaveExample[] = [
  {
    key: 'wave_1',
    title: 'Wave 1 -- Source Component Extraction',
    badge: 'wave_1',
    badgeColor: 'blue',
    description:
      'Wave 1 emits one ai_output.json per CLI tool (static gap scan, NL pattern analyzer, source component extractor). The example below is for source component extraction.',
    json: `{
  "project": "oneforma",
  "wave": "wave_1",
  "step": "scan_c_source_component_extraction",
  "responsibility": "ai",
  "completed_at": "2026-07-25T10:00:00Z",
  "inputs_used": [
    "D:/path/to/oneforma/source",
    "DB cases (project=oneforma)"
  ],
  "outputs": [
    {
      "file_name": "semantic_layer_draft.yaml",
      "file_path": ".tmp/semantic_layer_draft.yaml",
      "summary": {
        "files_scanned": 81,
        "pages_detected": 32,
        "forms_detected": 1,
        "tables_detected": 14
      }
    }
  ],
  "quality_metrics": {
    "completeness": 0.85,
    "confidence": 0.90,
    "notes": "Source code scan covered 81 files. 32 pages detected."
  },
  "next_step_recommendation": "Proceed to Wave 2 probe scan. Need OneForma page access credentials.",
  "blockers": []
}`,
  },
  {
    key: 'wave_3',
    title: 'Wave 3 -- Merger',
    badge: 'wave_3',
    badgeColor: 'geekblue',
    description:
      'Wave 3 merges the semantic layer (Wave 1) with probe selectors (Wave 2) into a single semantic snapshot. The next_step_recommendation should point to Wave 4 case generation.',
    json: `{
  "project": "oneforma",
  "wave": "wave_3",
  "step": "wave3_merger",
  "responsibility": "ai",
  "completed_at": "2026-07-25T11:30:00Z",
  "inputs_used": [
    "semantic_layer_draft.yaml",
    "probe_selectors.json",
    "diff_report.json"
  ],
  "outputs": [
    {
      "file_name": "oneforma_semantic_snapshot.yaml",
      "file_path": ".tmp/oneforma_semantic_snapshot.yaml",
      "summary": { "merge_status": "complete" }
    },
    {
      "file_name": "intent_hint_patterns.json",
      "file_path": ".tmp/intent_hint_patterns.json",
      "summary": { "patterns_count": 42 }
    }
  ],
  "quality_metrics": {
    "completeness": 1.0,
    "confidence": 0.95,
    "notes": "Wave 1 + Wave 2 merged successfully. Selector layer complete."
  },
  "next_step_recommendation": "Proceed to Wave 4 case generation. Foundation is ready.",
  "blockers": []
}`,
  },
  {
    key: 'wave_4',
    title: 'Wave 4 -- New Case Generator (with coverage_audit)',
    badge: 'wave_4',
    badgeColor: 'purple',
    description:
      'Wave 4 generates new test cases from the semantic snapshot. The outputs array MUST include a coverage_audit.json artifact, and quality_metrics.notes should summarize the coverage rate and verdict.',
    json: `{
  "project": "oneforma",
  "wave": "wave_4",
  "step": "wave4_new_case_generator",
  "responsibility": "ai",
  "completed_at": "2026-07-25T14:00:00Z",
  "inputs_used": [
    "oneforma_semantic_snapshot.yaml",
    "intent_hint_patterns.json",
    "old_cases (5800)"
  ],
  "outputs": [
    {
      "file_name": "new_cases.json",
      "file_path": ".tmp/new_cases.json",
      "summary": { "cases_generated": 5800 }
    },
    {
      "file_name": "generation_report.json",
      "file_path": ".tmp/generation_report.json",
      "summary": { "avg_confidence": 0.78 }
    },
    {
      "file_name": "coverage_audit.json",
      "file_path": ".tmp/coverage_audit.json",
      "summary": { "coverage_rate": 0.87, "verdict": "PASS" }
    }
  ],
  "quality_metrics": {
    "completeness": 0.87,
    "confidence": 0.78,
    "notes": "Coverage: 87% (5046/5800). Verdict: PASS. Low-confidence steps: 412. Errors: 0."
  },
  "next_step_recommendation": "Proceed to Wave 5 execution. Pass rate target: 70%+.",
  "blockers": []
}`,
  },
];

// ─── Section 4: Common validation errors ────────────────────
interface ValidationErrorRow {
  error: string;
  cause: string;
  fix: string;
}

const VALIDATION_ERRORS: ValidationErrorRow[] = [
  {
    error: 'Missing required field: "project"',
    cause: 'The "project" field is absent from the JSON root.',
    fix: 'Add "project": "<project_name>" to the root object (e.g., "oneforma").',
  },
  {
    error: 'Field "wave" must be one of: wave_1, wave_2, wave_3, wave_4, wave_5, post_wave',
    cause: 'wave value is misspelled or outside the allowed Literal set (e.g., "wave_6").',
    fix: 'Use one of the six allowed values: wave_1, wave_2, wave_3, wave_4, wave_5, post_wave.',
  },
  {
    error: 'Field "responsibility" must be one of: ai, tc, po, human',
    cause: 'responsibility value is not in the allowed Literal set (e.g., "Trae" or "AI" with capital letters).',
    fix: 'Use lowercase literal: ai, tc, po, or human.',
  },
  {
    error: 'Field "quality_metrics.completeness" must be a number between 0 and 1',
    cause: 'completeness is greater than 1 (e.g., 87 instead of 0.87) or below 0.',
    fix: 'Express completeness as a ratio in [0, 1]. For 87%, use 0.87.',
  },
  {
    error: 'Field "quality_metrics.confidence" must be a number between 0 and 1',
    cause: 'confidence is greater than 1 or below 0.',
    fix: 'Express confidence as a ratio in [0, 1]. For 90%, use 0.90.',
  },
  {
    error: 'Field "outputs" must be an array',
    cause: 'outputs is a single object instead of an array, or it is missing entirely.',
    fix: 'Wrap outputs in square brackets: "outputs": [ { ... } ].',
  },
  {
    error: 'Field "outputs[0].file_name" must be a non-empty string',
    cause: 'An output object is missing file_name, or file_name is an empty string.',
    fix: 'Add "file_name": "<basename>" to every output object.',
  },
  {
    error: 'Field "inputs_used" must be an array',
    cause: 'inputs_used is a string instead of an array, or missing.',
    fix: 'Use "inputs_used": ["input1", "input2"]. Empty array [] is allowed.',
  },
  {
    error: 'Field "blockers" must be an array',
    cause: 'blockers is a string or missing.',
    fix: 'Use "blockers": [] when there are no blockers, or "blockers": ["reason"].',
  },
  {
    error: 'Invalid JSON syntax: Unexpected token...',
    cause: 'Missing commas, unescaped quotes, trailing commas, or unbalanced brackets.',
    fix: 'Validate with a JSON linter. Common fixes: remove trailing commas, escape inner quotes, balance { } and [ ].',
  },
  {
    error: 'Root must be a JSON object',
    cause: 'Pasted content is a JSON array, number, or string instead of an object.',
    fix: 'Wrap the content in a top-level object: { ... }.',
  },
];

// ─── Section 3: paste workflow steps ────────────────────────
const PASTE_STEPS: string[] = [
  'Run the AI CLI tool for your wave (e.g., python run_static_gap_scan.py --project oneforma for Wave 1, or python run_wave3_merger.py for Wave 3).',
  'Open the generated .tmp/ai_output.json file in your editor.',
  'Copy the entire file content to your clipboard (Ctrl+A, Ctrl+C).',
  'In Testing Coworker, navigate to your AI Native project\'s host detail page (route /project-host/:projectId).',
  'On the relevant step card (matching the wave and step name), click the "Paste AI Output" button.',
  'Paste the JSON into the textarea in the dialog (Ctrl+V).',
  'Wait for the validation indicator. A green "Valid" badge confirms the schema is satisfied; a red "Invalid: ..." message tells you what to fix.',
  'Click Submit. On success, the step is marked COMPLETED and the next wave step is auto-advanced.',
];

const AIOutputTemplate: React.FC = () => {
  return (
    <div className={styles.container}>
      {/* ===================== Hero ===================== */}
      <div className={styles.hero}>
        <div className={styles.heroInner}>
          <div className={styles.heroBadge}>
            <i className="fas fa-file-code" /> Docs &middot; AI Output Template
          </div>
          <h1 className={styles.heroTitle}>AI Output Template</h1>
          <div className={styles.heroSubtitle}>
            JSON schema for AI CLI outputs consumed by the AI Native Project Host
          </div>
          <p className={styles.heroDesc}>
            Every AI CLI tool (Wave 1 scanners, Wave 3 merger, Wave 4 case generator) emits a
            single <code>ai_output.json</code> file. Paste that JSON into the{' '}
            <strong>Paste AI Output</strong> dialog on the project host detail page to mark the
            step COMPLETED and advance the pipeline. This page documents the schema, per-wave
            examples, and the most common validation errors.
          </p>
          <div className={styles.heroMetaRow}>
            <span className={`${styles.tag} ${styles.tagBlue}`}>
              <i className="fas fa-project-diagram" /> 10 Required Fields
            </span>
            <span className={`${styles.tag} ${styles.tagGreen}`}>
              <i className="fas fa-check-circle" /> 3 Wave Examples
            </span>
            <span className={`${styles.tag} ${styles.tagPurple}`}>
              <i className="fas fa-exclamation-triangle" /> 11 Common Errors
            </span>
          </div>
        </div>
      </div>

      <Space direction="vertical" size="large" style={{ width: '100%' }}>
        {/* ===================== Section 1: Schema ===================== */}
        <Card className={styles.sectionCard} id="schema">
          <div className={styles.sectionHeader}>
            <span className={styles.sectionIcon}>
              <i className="fas fa-table" />
            </span>
            <Title level={4} className={styles.sectionTitle}>
              1. JSON Schema (Required Fields)
            </Title>
          </div>
          <Divider className={styles.sectionDivider} />
          <Paragraph>
            The AI output is a single JSON object. The schema uses{' '}
            <code>extra=&quot;forbid&quot;</code> semantics in the Pydantic validator -- unknown
            fields are rejected. All fields listed below are <Text strong>required</Text> unless
            explicitly marked optional.
          </Paragraph>
          <Table
            className={styles.stripedTable}
            size="small"
            pagination={false}
            dataSource={SCHEMA_FIELDS}
            rowKey="field"
            columns={[
              {
                title: 'Field',
                dataIndex: 'field',
                key: 'field',
                width: 220,
                render: (v: string) => <Text code style={{ color: '#0078d4' }}>{v}</Text>,
              },
              {
                title: 'Type',
                dataIndex: 'type',
                key: 'type',
                width: 160,
                render: (v: string) => <Tag color="geekblue">{v}</Tag>,
              },
              {
                title: 'Req',
                dataIndex: 'required',
                key: 'required',
                width: 60,
                render: (v: boolean) =>
                  v ? <Tag color="green">yes</Tag> : <Tag color="default">no</Tag>,
              },
              {
                title: 'Description',
                dataIndex: 'description',
                key: 'description',
                render: (v: string) => <Text>{v}</Text>,
              },
              {
                title: 'Example',
                dataIndex: 'example',
                key: 'example',
                render: (v: string) => (
                  <Text code style={{ fontSize: 12, color: '#595959' }}>{v}</Text>
                ),
              },
            ]}
          />
        </Card>

        {/* ===================== Section 2: Per-Wave Examples ===================== */}
        <Card className={styles.sectionCard} id="examples">
          <div className={styles.sectionHeader}>
            <span className={styles.sectionIcon}>
              <i className="fas fa-layer-group" />
            </span>
            <Title level={4} className={styles.sectionTitle}>
              2. Example Output for Each Wave
            </Title>
          </div>
          <Divider className={styles.sectionDivider} />
          <Paragraph>
            Expand a panel below to see a complete, valid <code>ai_output.json</code> for that
            wave. Wave 4 examples include the <code>coverage_audit.json</code> artifact in the
            outputs array, which is required for Wave 4 submissions.
          </Paragraph>
          <Collapse
            accordion
            className={styles.stripedTable}
            defaultActiveKey={['wave_1']}
            items={WAVE_EXAMPLES.map((w) => ({
              key: w.key,
              label: (
                <Space>
                  <Tag color={w.badgeColor}>{w.badge}</Tag>
                  <Text strong>{w.title}</Text>
                </Space>
              ),
              children: (
                <Space direction="vertical" size="small" style={{ width: '100%' }}>
                  <Paragraph style={{ marginBottom: 4 }}>{w.description}</Paragraph>
                  <pre className={styles.codeBlockDark}>
                    <code>{w.json}</code>
                  </pre>
                </Space>
              ),
            }))}
          />
        </Card>

        {/* ===================== Section 3: Paste Workflow ===================== */}
        <Card className={styles.sectionCard} id="paste-workflow">
          <div className={styles.sectionHeader}>
            <span className={styles.sectionIcon}>
              <i className="fas fa-clipboard-list" />
            </span>
            <Title level={4} className={styles.sectionTitle}>
              3. How to Paste into the Project Host Dialog
            </Title>
          </div>
          <Divider className={styles.sectionDivider} />
          <Paragraph>
            Follow these steps to submit an AI CLI output to a project host step. The dialog
            validates the JSON in real time (300ms debounce) and shows either a green{' '}
            <Text type="success">Valid</Text> badge or a red{' '}
            <Text type="danger">Invalid: ...</Text> message before you can submit.
          </Paragraph>
          <Space direction="vertical" size="small" style={{ width: '100%' }}>
            {PASTE_STEPS.map((step, i) => (
              <div key={i} className={styles.stepItem}>
                <span className={styles.stepNumber}>{i + 1}</span>
                <Text>{step}</Text>
              </div>
            ))}
          </Space>
        </Card>

        {/* ===================== Section 4: Validation Errors ===================== */}
        <Card className={styles.sectionCard} id="validation-errors">
          <div className={styles.sectionHeader}>
            <span className={styles.sectionIcon}>
              <i className="fas fa-exclamation-triangle" />
            </span>
            <Title level={4} className={styles.sectionTitle}>
              4. Common Validation Errors and Fixes
            </Title>
          </div>
          <Divider className={styles.sectionDivider} />
          <Paragraph>
            The dialog runs the same validation as the Pydantic schema in{' '}
            <code>src/mcp_server/ai_output_schema.py</code>. Below are the most frequent errors
            and how to resolve them.
          </Paragraph>
          <Table
            className={styles.stripedTable}
            size="small"
            pagination={false}
            dataSource={VALIDATION_ERRORS}
            rowKey="error"
            columns={[
              {
                title: 'Error message',
                dataIndex: 'error',
                key: 'error',
                width: 320,
                render: (v: string) => (
                  <Text code style={{ color: '#b91c1c', fontSize: 12 }}>
                    {v}
                  </Text>
                ),
              },
              {
                title: 'Cause',
                dataIndex: 'cause',
                key: 'cause',
                render: (v: string) => <Text>{v}</Text>,
              },
              {
                title: 'Fix',
                dataIndex: 'fix',
                key: 'fix',
                render: (v: string) => (
                  <Text>
                    <Tag color="green" style={{ minWidth: 0, padding: '0 6px' }}>
                      <i className="fas fa-wrench" />
                    </Tag>{' '}
                    {v}
                  </Text>
                ),
              },
            ]}
          />
        </Card>
      </Space>
    </div>
  );
};

export default AIOutputTemplate;
