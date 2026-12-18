/**
 * Spec: visualize-complex-scenario-process ADD 3 — Journey Detail Modal.
 *
 * Step timeline for one selected case from generated_cases_v2_resolved.json.
 * Each step shows: step_no, action text, intent_hint key fields
 * (action / target_type / assertion operator+expected), expected text and the
 * llm_fallback_eligible badge.
 *
 * Semantic grouping (heuristic, see groupJourneySteps in lib.ts):
 *   - NJ-*  : narrative phases — split at verify steps
 *   - P70   : entry-nav → field fills → create submit → cross-page verify
 *   - other >12-step cases: verify separators
 */
import { useMemo, type FC } from 'react';
import { Empty, Modal, Space, Spin, Tag, Timeline, Typography } from 'antd';
import { useHarnessArtifact } from './useHarnessArtifact';
import { asObject, groupJourneySteps } from './lib';
import type { GeneratedCasesResolved, IntentHint, ResolvedStep } from './types';

const { Text } = Typography;

interface Props {
  open: boolean;
  onClose: () => void;
  project: string | null | undefined;
  /** The selected case's case_name (key into generated_cases_v2_resolved). */
  caseName: string | null;
}

const fmtAssertion = (v: unknown): string => {
  if (typeof v === 'string') return v;
  try {
    return JSON.stringify(v);
  } catch {
    return String(v);
  }
};

/** One timeline entry: step_no + action + expected + intent_hint chips. */
const StepEntry: FC<{ step: ResolvedStep }> = ({ step }) => {
  const hint: IntentHint | undefined = step.intent_hint;
  return (
    <div style={{ fontSize: 12 }}>
      <div style={{ color: '#1f1f1f' }}>
        <Text strong>#{step.step_no}</Text> {step.action}
      </div>
      {(step.expected || step.expectation) && (
        <div style={{ color: '#595959' }}>预期 Expected: {step.expected || step.expectation}</div>
      )}
      {hint && (
        <Space size={4} wrap style={{ marginTop: 2 }}>
          {hint.action && <Tag>{hint.action}</Tag>}
          {hint.target_type && (
            <Tag color="blue">
              {hint.target_type}
              {hint.label ? `: ${hint.label}` : ''}
            </Tag>
          )}
          {hint.value && <Tag color="cyan">value: {hint.value}</Tag>}
          {hint.expected !== undefined && (
            <Tag color="purple">assert expected: {fmtAssertion(hint.expected)}</Tag>
          )}
          {hint.target?.label && (
            <Tag color="geekblue">
              target: {hint.target.type || 'text'} "{hint.target.label}"
            </Tag>
          )}
          {hint.llm_fallback_eligible ? (
            <Tag color="orange">LLM fallback LLM 兜底</Tag>
          ) : (
            <Tag>Fixed intent 固定意图</Tag>
          )}
        </Space>
      )}
    </div>
  );
};

const JourneyDetailModal: FC<Props> = ({ open, onClose, project, caseName }) => {
  const resolved = useHarnessArtifact<GeneratedCasesResolved>(
    project,
    'generated_cases_v2_resolved.json',
    open && !!project,
    { full: true },
  );
  const resolvedData = asObject<GeneratedCasesResolved>(resolved.data);

  const caseItem = useMemo(
    () => resolvedData?.cases?.find((c) => c.case_name === caseName) ?? null,
    [resolvedData, caseName],
  );

  const groups = useMemo(() => (caseItem ? groupJourneySteps(caseItem) : []), [caseItem]);

  return (
    <Modal
      open={open}
      onCancel={onClose}
      footer={null}
      width={720}
      style={{ top: 40 }}
      title={<span>Journey Detail 旅程详情{caseName ? ` — ${caseName}` : ''}</span>}
    >
      {resolved.status === 'loading' ? (
        <div style={{ textAlign: 'center', padding: 32 }}>
          <Spin />
        </div>
      ) : resolved.status === 'error' ? (
        <Empty
          image={Empty.PRESENTED_IMAGE_SIMPLE}
          description="Failed to read generated_cases_v2_resolved 用例工件读取失败"
        />
      ) : !caseItem ? (
        <Empty
          image={Empty.PRESENTED_IMAGE_SIMPLE}
          description="Case not found in generated_cases_v2_resolved 该用例不在 resolved 工件中"
        />
      ) : (
        <div style={{ maxHeight: '62vh', overflowY: 'auto' }}>
          <Space size={4} wrap style={{ marginBottom: 12 }}>
            {caseItem.scenario_id && <Tag color="purple">{caseItem.scenario_id}</Tag>}
            {caseItem.scenario_name && <Tag>{caseItem.scenario_name}</Tag>}
            {caseItem.template_type && <Tag color="blue">{caseItem.template_type}</Tag>}
            <Tag color="geekblue">{caseItem.steps?.length ?? 0} steps 步</Tag>
          </Space>

          {groups.map((g, gi) => (
            <div key={gi} style={{ marginBottom: 16 }}>
              <div
                style={{
                  marginBottom: 8,
                  borderBottom: '1px solid #f0f0f0',
                  paddingBottom: 4,
                  display: 'flex',
                  alignItems: 'center',
                  gap: 8,
                }}
              >
                <Tag color="purple">{g.title}</Tag>
                <Text type="secondary">{g.steps.length} steps 步</Text>
              </div>
              <Timeline
                items={g.steps.map((s, si) => ({
                  key: si,
                  children: <StepEntry step={s} />,
                }))}
              />
            </div>
          ))}
        </div>
      )}
    </Modal>
  );
};

export default JourneyDetailModal;
