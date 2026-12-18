import React, { useEffect, useState } from 'react';
import { Modal, Button, Spin, Tag, message } from 'antd';
import { ArrowRightOutlined, CheckCircleOutlined, SwapOutlined } from '@ant-design/icons';
import { GetWriteBackPreview, WriteBackStandardSteps } from '@/api/projectApi';
import type { WriteBackPreviewModel, WriteBackVariableMapping, Step } from '@/types/suite';
import styles from './WriteBackReviewModal.module.less';

interface WriteBackReviewModalProps {
  visible: boolean;
  testCaseId: string;
  suiteId?: string;
  onCancel: () => void;
  onSuccess: () => void;
}

const WriteBackReviewModal: React.FC<WriteBackReviewModalProps> = ({
  visible,
  testCaseId,
  suiteId,
  onCancel,
  onSuccess,
}) => {
  const [previewData, setPreviewData] = useState<WriteBackPreviewModel | null>(null);
  const [loading, setLoading] = useState(false);
  const [confirmLoading, setConfirmLoading] = useState(false);

  useEffect(() => {
    if (visible && testCaseId) {
      loadPreviewData();
    } else {
      setPreviewData(null);
      setLoading(false);
      setConfirmLoading(false);
    }
  }, [visible, testCaseId, suiteId]);

  const loadPreviewData = async () => {
    setLoading(true);
    try {
      const response = await GetWriteBackPreview({
        testCaseId,
        suiteId: suiteId || '',
      });
      if (response.data?.Tag === 1) {
        setPreviewData(response.data.Data);
      } else {
        message.error(response.data?.Message || 'Failed to load preview data');
      }
    } catch (error: any) {
      message.error('Failed to load preview data: ' + (error.message || 'Unknown error'));
    } finally {
      setLoading(false);
    }
  };

  const handleConfirm = async () => {
    if (!previewData) return;

    setConfirmLoading(true);
    try {
      const stepsBase64 = encodeStepsToBase64(previewData.TargetSteps);
      const response = await WriteBackStandardSteps({
        testCaseId: testCaseId,
        suiteId: suiteId || '',
        targetSteps: stepsBase64,
        targetTestCaseDetail: previewData.TargetTestCaseDetail,
        targetExpectedResult: previewData.TargetExpectedResult,
      });

      if (response.data?.Tag === 1) {
        message.success('Write-back completed successfully');
        onSuccess();
        onCancel();
      } else {
        message.error(response.data?.Message || 'Write-back failed');
      }
    } catch (error: any) {
      message.error('Write-back failed: ' + (error.message || 'Unknown error'));
    } finally {
      setConfirmLoading(false);
    }
  };

  const encodeStepsToBase64 = (steps: Step[]): string => {
    const stepsObj = { steps };
    const json = JSON.stringify(stepsObj);
    return btoa(unescape(encodeURIComponent(json)));
  };

  const renderStepCard = (step: Step, index: number, isModified: boolean) => {
    const actionText = renderVariablePlaceholders(step.action || '');
    const expectationText = renderVariablePlaceholders(step.expectation || '');

    return (
      <div
        key={index}
        className={`${styles.stepCard} ${isModified ? styles.modified : ''}`}
      >
        <div className={styles.stepNo}>
          Step {step.step_no != null ? String(step.step_no) : index + 1}
        </div>
        <div className={styles.stepAction}>{actionText}</div>
        {step.expectation && (
          <div className={styles.stepExpectation}>
            <strong>Expectation:</strong> {expectationText}
          </div>
        )}
      </div>
    );
  };

  const renderVariablePlaceholders = (text: string): React.ReactNode => {
    if (!text) return text;
    const parts = text.split(/(\{[^}]+\})/g);
    return parts.map((part, i) => {
      if (/^\{[^}]+\}$/.test(part)) {
        return (
          <Tag key={i} className={styles.variableTag}>
            {part}
          </Tag>
        );
      }
      return part;
    });
  };

  const isStepModified = (originalStep: Step | undefined, processedStep: Step): boolean => {
    if (!originalStep || !processedStep) return true;
    return originalStep.action !== processedStep.action ||
      originalStep.expectation !== processedStep.expectation;
  };

  return (
    <Modal
      title={
        <span>
          <SwapOutlined style={{ marginRight: 8 }} />
          Write Back Standard Steps
        </span>
      }
      open={visible}
      onCancel={onCancel}
      width={1100}
      footer={null}
      destroyOnHidden
    >
      {loading ? (
        <div className={styles.loadingContainer}>
          <Spin size="large" tip="Loading preview data..." />
        </div>
      ) : !previewData ? (
        <div className={styles.errorContainer}>No preview data available</div>
      ) : (
        <>
          <div className={styles.comparisonContainer}>
            <div className={styles.leftColumn}>
              <div className={styles.columnTitle}>Original Steps</div>
              {previewData.SourceSteps?.map((step: Step, index: number) =>
                renderStepCard(step, index, false)
              )}
            </div>
            <div className={styles.middleColumn}>
              <ArrowRightOutlined style={{ fontSize: 24, color: '#1890ff' }} />
            </div>
            <div className={styles.rightColumn}>
              <div className={styles.columnTitle}>Standard Steps (After Write-Back)</div>
              {previewData.TargetSteps?.map((step: Step, index: number) =>
                renderStepCard(
                  step,
                  index,
                  index < (previewData.SourceSteps?.length || 0) &&
                    isStepModified(previewData.SourceSteps?.[index], step)
                )
              )}
            </div>
          </div>

          {previewData.ChangeSummary && (
            <div className={styles.summaryPanel}>
              <div className={styles.summaryTitle}>Change Summary</div>
              <span className={styles.summaryItem}>
                Steps: <span>{previewData.ChangeSummary.SourceStepCount}</span> →{' '}
                <span>{previewData.ChangeSummary.TargetStepCount}</span>
              </span>
              <span className={styles.summaryItem}>
                Actions changed: <span>{previewData.ChangeSummary.ActionChangedCount}</span>
              </span>
              <span className={styles.summaryItem}>
                Expectations changed: <span>{previewData.ChangeSummary.ExpectationChangedCount}</span>
              </span>
              <span className={styles.summaryItem}>
                Variables preserved: <span>{previewData.ChangeSummary.VariablesPreservedCount}</span>
              </span>
              <span className={styles.summaryItem}>
                Deterministic values restored: <span>{previewData.ChangeSummary.DeterministicValuesRestoredCount}</span>
              </span>
            </div>
          )}

          {previewData.VariableMappings && previewData.VariableMappings.length > 0 && (
            <div className={styles.variablePanel}>
              <div className={styles.summaryTitle}>Variable Preservation</div>
              {previewData.VariableMappings.filter((m: WriteBackVariableMapping) => m.IsPreserved).map((m: WriteBackVariableMapping, i: number) => (
                <span key={i} className={styles.variableItem}>
                  <CheckCircleOutlined style={{ color: '#52c41a', marginRight: 4 }} />
                  <Tag className={styles.variableTag}>{`{${m.UserVarName}}`}</Tag>
                  {m.ResolvedValue && m.ResolvedValue !== m.OriginalValue && (
                    <span className={styles.restoredValue}>
                      ← {m.ResolvedValue}
                    </span>
                  )}
                </span>
              ))}
            </div>
          )}

          <div className={styles.footer}>
            <Button onClick={onCancel}>Cancel</Button>
            <Button
              type="primary"
              onClick={handleConfirm}
              loading={confirmLoading}
              disabled={!previewData.HasDifferences}
            >
              Confirm Write Back
            </Button>
          </div>
          {!previewData.HasDifferences && (
            <div className={styles.hintText}>
              No differences detected between original and target steps. Write-back is not needed.
            </div>
          )}
        </>
      )}
    </Modal>
  );
};

export default WriteBackReviewModal;
