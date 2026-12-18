import React, { useEffect, useMemo, useState } from 'react';
import { Modal, Input, Button, message, Space, Typography, Tooltip } from 'antd';
import { QuestionCircleOutlined, CheckCircleOutlined, CloseCircleOutlined } from '@ant-design/icons';
import { submitAIOutput } from '@/api/projectHostApi';
import {
  WaveStage,
  StepResponsibility,
} from './ProjectHostTypes';

const { Text, Link } = Typography;

// ---------------------------------------------------------------------------
// AIOutputDialog — paste AI CLI output JSON, validate against spec Section 4
// schema, then submit to POST /api/projecthost/{projectId}/ai-output.
// ---------------------------------------------------------------------------

export interface AIOutputDialogProps {
  open: boolean;
  projectId: string;
  stepId: string;
  /** Step name (for dialog subtitle). */
  stepName?: string;
  onClose: () => void;
  /** Called after a successful submit (caller should refetch project detail). */
  onSuccess: () => void;
}

const WAVE_VALUES: string[] = [
  WaveStage.Wave_1,
  WaveStage.Wave_2,
  WaveStage.Wave_3,
  WaveStage.Wave_4,
  WaveStage.Wave_5,
  WaveStage.Post_Wave,
];

const RESPONSIBILITY_VALUES: string[] = [
  StepResponsibility.AI,
  StepResponsibility.TC,
  StepResponsibility.PO,
  StepResponsibility.HUMAN,
];

/** Validate the AI Output JSON against the spec Section 4 schema.
 *  Returns null if valid, or the first error message if invalid. */
function validateAIOutputJson(raw: string): string | null {
  if (!raw.trim()) {
    return 'JSON is empty';
  }
  let parsed: unknown;
  try {
    parsed = JSON.parse(raw);
  } catch (e: unknown) {
    const err = e as { message?: string };
    return `Invalid JSON syntax: ${err?.message || 'parse error'}`;
  }
  if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) {
    return 'Root must be a JSON object';
  }
  const obj = parsed as Record<string, unknown>;

  // Required string fields
  const stringFields = ['project', 'wave', 'step', 'responsibility', 'completed_at', 'next_step_recommendation'];
  for (const field of stringFields) {
    const v = obj[field];
    if (v === undefined || v === null) {
      return `Missing required field: "${field}"`;
    }
    if (typeof v !== 'string' || v.length === 0) {
      return `Field "${field}" must be a non-empty string`;
    }
  }

  // wave enum
  if (!WAVE_VALUES.includes(obj.wave as string)) {
    return `Field "wave" must be one of: ${WAVE_VALUES.join(', ')}`;
  }

  // responsibility enum
  if (!RESPONSIBILITY_VALUES.includes(obj.responsibility as string)) {
    return `Field "responsibility" must be one of: ${RESPONSIBILITY_VALUES.join(', ')}`;
  }

  // inputs_used: array of strings
  const inputsUsed = obj.inputs_used;
  if (!Array.isArray(inputsUsed)) {
    return 'Field "inputs_used" must be an array';
  }
  for (let i = 0; i < inputsUsed.length; i++) {
    if (typeof inputsUsed[i] !== 'string') {
      return `Field "inputs_used[${i}]" must be a string`;
    }
  }

  // outputs: array of objects with file_name, file_path, summary
  const outputs = obj.outputs;
  if (!Array.isArray(outputs)) {
    return 'Field "outputs" must be an array';
  }
  for (let i = 0; i < outputs.length; i++) {
    const item = outputs[i];
    if (typeof item !== 'object' || item === null || Array.isArray(item)) {
      return `Field "outputs[${i}]" must be an object`;
    }
    const o = item as Record<string, unknown>;
    if (typeof o.file_name !== 'string' || (o.file_name as string).length === 0) {
      return `Field "outputs[${i}].file_name" must be a non-empty string`;
    }
    if (typeof o.file_path !== 'string' || (o.file_path as string).length === 0) {
      return `Field "outputs[${i}].file_path" must be a non-empty string`;
    }
    if (o.summary !== undefined && o.summary !== null && (typeof o.summary !== 'object' || Array.isArray(o.summary))) {
      return `Field "outputs[${i}].summary" must be an object if present`;
    }
  }

  // quality_metrics: object with completeness 0-1, confidence 0-1, notes string
  const qm = obj.quality_metrics;
  if (typeof qm !== 'object' || qm === null || Array.isArray(qm)) {
    return 'Field "quality_metrics" must be an object';
  }
  const q = qm as Record<string, unknown>;
  if (typeof q.completeness !== 'number' || q.completeness < 0 || q.completeness > 1) {
    return 'Field "quality_metrics.completeness" must be a number between 0 and 1';
  }
  if (typeof q.confidence !== 'number' || q.confidence < 0 || q.confidence > 1) {
    return 'Field "quality_metrics.confidence" must be a number between 0 and 1';
  }
  if (q.notes !== undefined && q.notes !== null && typeof q.notes !== 'string') {
    return 'Field "quality_metrics.notes" must be a string if present';
  }

  // blockers: array of strings
  const blockers = obj.blockers;
  if (!Array.isArray(blockers)) {
    return 'Field "blockers" must be an array';
  }
  for (let i = 0; i < blockers.length; i++) {
    if (typeof blockers[i] !== 'string') {
      return `Field "blockers[${i}]" must be a string`;
    }
  }

  return null;
}

const AIOutputDialog: React.FC<AIOutputDialogProps> = ({
  open,
  projectId,
  stepId,
  stepName,
  onClose,
  onSuccess,
}) => {
  const [text, setText] = useState<string>('');
  const [submitting, setSubmitting] = useState<boolean>(false);
  // Debounced validation: store the raw text, validate a debounced snapshot.
  const [debouncedText, setDebouncedText] = useState<string>('');

  // Reset text whenever the dialog is (re)opened for a fresh step.
  useEffect(() => {
    if (open) {
      setText('');
      setDebouncedText('');
      setSubmitting(false);
    }
  }, [open, projectId, stepId]);

  // Debounce 300ms — avoid running validation on every keystroke.
  useEffect(() => {
    const handle = window.setTimeout(() => {
      setDebouncedText(text);
    }, 300);
    return () => window.clearTimeout(handle);
  }, [text]);

  const validationError = useMemo<string | null>(() => {
    if (!debouncedText.trim()) {
      return null; // empty state — neither valid nor invalid
    }
    return validateAIOutputJson(debouncedText);
  }, [debouncedText]);

  const isEmpty = !text.trim();
  const isValid = !isEmpty && validationError === null;

  const handleSubmit = async () => {
    if (!isValid) {
      return;
    }
    setSubmitting(true);
    try {
      const res = await submitAIOutput(projectId, stepId, text);
      // res is the TData<bool> wrapper: { Tag, Message, Data }
      if (res?.Tag === 1) {
        message.success('AI output submitted. Step marked COMPLETED.');
        onSuccess();
        onClose();
      } else {
        message.error(res?.Message || 'Failed to submit AI output');
      }
    } catch (e: unknown) {
      const err = e as { message?: string };
      message.error(err?.message || 'Failed to submit AI output');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <Modal
      title={
        <Space>
          <span>Paste AI Output</span>
          <Tooltip title="Open the AI output template documentation in a new tab.">
            <Link href="/docs/ai-output-template" target="_blank" rel="noreferrer">
              <QuestionCircleOutlined />
            </Link>
          </Tooltip>
        </Space>
      }
      open={open}
      onCancel={onClose}
      width={720}
      destroyOnClose
      footer={
        <Space style={{ display: 'flex', justifyContent: 'space-between', width: '100%' }}>
          <div>
            {isEmpty ? null : isValid ? (
              <Text type="success">
                <CheckCircleOutlined /> Valid
              </Text>
            ) : (
              <Text type="danger">
                <CloseCircleOutlined /> Invalid: {validationError}
              </Text>
            )}
          </div>
          <Space>
            <Button onClick={onClose}>Cancel</Button>
            <Button type="primary" loading={submitting} disabled={!isValid} onClick={handleSubmit}>
              Submit
            </Button>
          </Space>
        </Space>
      }
    >
      {stepName && (
        <div style={{ marginBottom: 8 }}>
          <Text type="secondary">
            Step: <Text strong>{stepName}</Text> ({stepId})
          </Text>
        </div>
      )}
      <Input.TextArea
        value={text}
        onChange={(e) => setText(e.target.value)}
        rows={15}
        placeholder={'Paste AI output JSON here. Required fields:\n{\n  "project": "oneforma",\n  "wave": "wave_1",\n  "step": "scan_c_source_component_extraction",\n  "responsibility": "ai",\n  "completed_at": "2026-07-25T10:00:00Z",\n  "inputs_used": ["D:/path/to/source"],\n  "outputs": [\n    {\n      "file_name": "semantic_layer_draft.yaml",\n      "file_path": ".tmp/semantic_layer_draft.yaml",\n      "summary": { "files_scanned": 81 }\n    }\n  ],\n  "quality_metrics": {\n    "completeness": 0.85,\n    "confidence": 0.90,\n    "notes": "Source code scan covered 81 files."\n  },\n  "next_step_recommendation": "Proceed to Wave 2 probe scan.",\n  "blockers": []\n}'}
        style={{
          fontFamily: 'ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, "Liberation Mono", "Courier New", monospace',
          fontSize: 12,
        }}
      />
    </Modal>
  );
};

export default AIOutputDialog;
