import { useState, type FC, type CSSProperties } from 'react';
import { Alert, Button, Space, message } from 'antd';
import { RocketOutlined, CloseOutlined } from '@ant-design/icons';
import { enqueueAllForProject } from '@/api/projectApi';
import { resolveSelectedEnvironment } from '@/utils/environment';

/** Props for the PipelineCompletionBanner. */
export interface PipelineCompletionBannerProps {
  /** Number of cases imported to DB by the import_postprocess stage. */
  importedCaseCount: number;
  /** Numeric project ID (from URL ?project=123) — used to resolve the
   * environment and call the enqueue endpoint. */
  projectId: string | null;
  /** Callback when the user dismisses the banner. */
  onDismiss: () => void;
}

/** Theme 5: Post-completion CTA banner.
 *
 * Appears when the pipeline's import_postprocess stage completes WITHOUT
 * auto-execute (i.e., --auto-execute was NOT set). Offers one-click
 * "Execute all imported cases" to transition cases from RunResult=NotRun
 * to RunStatus=NoStart (eligible for AutoJob pickup).
 *
 * Design:
 *   - INLINE banner (not a modal) — does NOT block other UI interactions
 *   - Persists until dismissed OR until the user clicks "Execute all"
 *     (which enqueues cases and auto-dismisses on success)
 *   - Primary button has a DARK background (Fluent design style)
 *   - Non-white text color for readability
 */
const PipelineCompletionBanner: FC<PipelineCompletionBannerProps> = ({
  importedCaseCount,
  projectId,
  onDismiss,
}) => {
  const [executing, setExecuting] = useState(false);

  /** Execute all imported cases — calls the backend EnqueueAllForProject
   * endpoint which transitions RunResult=NotRun → RunStatus=NoStart. */
  const handleExecuteAll = async () => {
    if (!projectId) {
      message.error('Cannot execute — no project ID available');
      return;
    }

    setExecuting(true);
    try {
      // Resolve the project's environment ID (required for enqueue).
      const env = await resolveSelectedEnvironment(projectId);
      if (!env || !env.id) {
        message.error(
          'No environment found for this project. Please select an environment first.',
        );
        setExecuting(false);
        return;
      }

      const res = await enqueueAllForProject({
        ProjectId: projectId,
        EnvironmentId: env.id,
      });

      const data = (res as any)?.data ?? res;
      const batchResult = data?.Data ?? data?.data ?? {};
      const enqueued = batchResult.TotalEnqueued ?? batchResult.totalEnqueued ?? 0;
      const failed = batchResult.TotalFailed ?? batchResult.totalFailed ?? 0;

      if (failed > 0 && enqueued === 0) {
        message.error(`Failed to enqueue cases: ${batchResult.EnqueueMismatchReason ?? 'unknown error'}`);
      } else if (failed > 0) {
        message.warning(`Enqueued ${enqueued} case(s), ${failed} failed. Check backend logs for details.`);
        onDismiss();
      } else {
        message.success(`Successfully enqueued ${enqueued} case(s) for execution. AutoJob will pick them up shortly.`);
        onDismiss();
      }
    } catch (err: any) {
      const errMsg = err?.response?.data?.Message ?? err?.message ?? String(err);
      message.error(`Failed to enqueue cases: ${errMsg}`);
    } finally {
      setExecuting(false);
    }
  };

  // Fluent-style dark background for the primary action button.
  const primaryButtonStyle: CSSProperties = {
    background: '#243a5e',
    borderColor: '#243a5e',
    color: '#fff',
    fontWeight: 600,
  };

  return (
    <Alert
      type="success"
      showIcon
      style={{
        marginTop: 12,
        marginBottom: 12,
        borderRadius: 8,
        border: '1px solid #d9f7be',
        background: 'linear-gradient(90deg, #f6ffed 0%, #fff 100%)',
      }}
      message={
        <span style={{ fontSize: 14, fontWeight: 600, color: '#1f2937' }}>
          ✅ Pipeline complete — {importedCaseCount} case{importedCaseCount === 1 ? '' : 's'} imported to DB.
        </span>
      }
      description={
        <div style={{ marginTop: 4 }}>
          <span style={{ fontSize: 12, color: '#595959', display: 'block', marginBottom: 10 }}>
            Cases are in the database with RunResult=NotRun. Execute them now to
            transition to RunStatus=NoStart so AutoJob can pick them up — or
            dismiss this banner and run them later from the Test Suite page.
          </span>
          <Space>
            <Button
              type="primary"
              icon={<RocketOutlined />}
              loading={executing}
              onClick={handleExecuteAll}
              style={primaryButtonStyle}
            >
              Execute all imported cases
            </Button>
            <Button
              icon={<CloseOutlined />}
              onClick={onDismiss}
              disabled={executing}
            >
              Dismiss
            </Button>
          </Space>
        </div>
      }
    />
  );
};

export default PipelineCompletionBanner;
