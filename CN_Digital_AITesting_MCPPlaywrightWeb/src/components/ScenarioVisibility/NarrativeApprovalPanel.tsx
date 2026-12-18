/**
 * Spec: visualize-complex-scenario-process ADD 4 — P71 Narrative Approval
 * Panel (moves the CLI approval flow into the UI).
 *
 * Reads narrative_journey_candidates.draft.json via the same artifact-read
 * channel (readHarnessArtifact, MCP port 8002). Shows every candidate:
 * cq_id / title (中英) / involved pages / step count / approved status +
 * approver + time. Approve / Revoke call approveNarrativeJourney
 * (POST /api/harness/narrative-journey/approve, X-Harness-Token auth).
 *
 * Degradation: draft.json missing or corrupt → bilingual empty state +
 * disabled buttons, no unhandled exception. HTTP 401 → bilingual auth error.
 */
import { useState, type FC } from 'react';
import { Alert, Button, Card, Empty, Space, Spin, Tag, Typography, message } from 'antd';
import { CheckOutlined, ReloadOutlined, StopOutlined } from '@ant-design/icons';
import { approveNarrativeJourney } from '@/api/projectApi';
import { useHarnessArtifact } from './useHarnessArtifact';
import { asObject } from './lib';
import type { NarrativeCandidate, NarrativeJourneyDraft } from './types';

const { Text } = Typography;

interface Props {
  project: string | null | undefined;
}

interface Banner {
  type: 'success' | 'warning' | 'error';
  text: string;
}

const NarrativeApprovalPanel: FC<Props> = ({ project }) => {
  const draft = useHarnessArtifact<NarrativeJourneyDraft>(
    project,
    'narrative_journey_candidates.draft.json',
    !!project && project !== 'Unknown',
  );
  const [submittingId, setSubmittingId] = useState<string | null>(null);
  const [banner, setBanner] = useState<Banner | null>(null);

  const draftData = asObject<NarrativeJourneyDraft>(draft.data);
  const candidates: NarrativeCandidate[] | null =
    draftData && Array.isArray(draftData.candidates) ? draftData.candidates : null;
  const unavailable =
    draft.status === 'missing' || draft.status === 'error' || (draft.status === 'ready' && !candidates);
  const noProject = !project || project === 'Unknown';

  const handleApprove = async (candidate: NarrativeCandidate, approve: boolean) => {
    if (!project) return;
    setSubmittingId(candidate.cq_id);
    setBanner(null);
    try {
      await approveNarrativeJourney(project, candidate.cq_id, approve);
      message.success(approve ? 'Approved 已批准' : 'Revoked 已撤销');
      setBanner(
        approve
          ? { type: 'success', text: 'Approved — re-run case_generator to take effect 已批准，需重跑 case_generator 生效' }
          : { type: 'warning', text: 'Revoked — re-run case_generator to take effect 已撤销，需重跑 case_generator 生效' },
      );
      draft.reload();
    } catch (err) {
      const status = (err as { response?: { status?: number } })?.response?.status;
      if (status === 401) {
        setBanner({ type: 'error', text: 'Authentication failed (check HARNESS_TOKEN) 认证失败' });
      } else {
        const detail = err instanceof Error && err.message ? `: ${err.message}` : '';
        setBanner({ type: 'error', text: `Approval failed 审批失败${detail}` });
      }
    } finally {
      setSubmittingId(null);
    }
  };

  if (noProject) {
    return <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No project selected 未选择项目" />;
  }

  if (draft.status === 'loading' || draft.status === 'idle') {
    // 'idle' is the hook's pre-effect initial state — without this branch the
    // first render falls through every guard and `candidates!.map` crashes on
    // null (reproduced: clicking the Journey Approval tab blanked the app).
    // The noProject return above already covers the only stuck-idle case.
    return (
      <div style={{ textAlign: 'center', padding: 32 }}>
        <Spin />
      </div>
    );
  }

  if (unavailable) {
    // draft.json missing OR corrupt — empty state, no exception thrown.
    return (
      <Empty
        image={Empty.PRESENTED_IMAGE_SIMPLE}
        description={
          <span>
            No narrative journey draft yet (narrative_journey_candidates.draft.json missing or
            corrupt) — run the narrative_journey_candidates stage first
            暂无叙事旅程草稿（narrative_journey_candidates.draft.json 缺失或损坏），请先运行
            narrative_journey_candidates 阶段
          </span>
        }
      >
        {draft.status === 'error' && (
          <Button size="small" icon={<ReloadOutlined />} onClick={draft.reload}>
            Retry 重试
          </Button>
        )}
      </Empty>
    );
  }

  return (
    <div>
      {banner && (
        <Alert type={banner.type} showIcon style={{ marginBottom: 12 }} message={banner.text} />
      )}

      <Space size={8} wrap style={{ marginBottom: 12 }}>
        <Text type="secondary">
          Draft generated at 草稿生成于 {draftData?.generated_at || '—'} · status 状态:
        </Text>
        <Tag color={draftData?.status === 'requires_human_confirmation' ? 'gold' : 'default'}>
          {draftData?.status || '—'}
        </Tag>
      </Space>

      {candidates!.map((c) => {
        const approved = !!c.confirmation?.approved;
        const pages = [
          ...new Set((c.steps ?? []).map((s) => s.page || s.page_unit || '').filter(Boolean)),
        ];
        return (
          <Card key={c.cq_id} size="small" style={{ marginBottom: 12 }}>
            <Space size={6} wrap>
              <Tag color="purple">{c.cq_id}</Tag>
              <Text strong style={{ color: '#1f1f1f' }}>
                {c.title_en || c.title_zh}
              </Text>
              {approved ? <Tag color="green">Approved 已批准</Tag> : <Tag color="gold">Pending 待审批</Tag>}
            </Space>
            {c.title_en && c.title_zh && (
              <div>
                <Text type="secondary">{c.title_zh}</Text>
              </div>
            )}
            {(c.goal_en || c.goal_zh) && (
              <div style={{ marginTop: 4 }}>
                <Text style={{ fontSize: 12 }}>{c.goal_en || c.goal_zh}</Text>
                {c.goal_en && c.goal_zh && (
                  <div>
                    <Text type="secondary" style={{ fontSize: 12 }}>
                      {c.goal_zh}
                    </Text>
                  </div>
                )}
              </div>
            )}
            <Space size={4} wrap style={{ marginTop: 6 }}>
              {c.role && <Tag>{c.role}</Tag>}
              <Tag color="blue">{(c.steps ?? []).length} steps 步</Tag>
              {pages.map((p) => (
                <Tag key={p} color="cyan">
                  {p}
                </Tag>
              ))}
            </Space>
            {(c.steps ?? []).length > 0 && (
              <div style={{ marginTop: 8, padding: '6px 10px', background: '#fafafa', borderRadius: 6 }}>
                {(c.steps ?? []).map((s, si) => (
                  <div key={si} style={{ fontSize: 12, padding: '2px 0' }}>
                    <Text strong>#{s.order ?? si + 1}</Text>{' '}
                    <Text>{s.action_en || '—'}</Text>
                    {s.expected_en && (
                      <Text type="secondary"> — expect: {s.expected_en}</Text>
                    )}
                    {s.page && <Tag style={{ marginLeft: 6 }}>{s.page}</Tag>}
                  </div>
                ))}
              </div>
            )}
            {approved && (c.confirmation?.confirmed_by || c.confirmation?.confirmed_at) && (
              <div style={{ marginTop: 6 }}>
                <Text type="secondary">
                  Approver 批准人: {c.confirmation?.confirmed_by || '—'} · Time 时间:{' '}
                  {c.confirmation?.confirmed_at || '—'}
                </Text>
              </div>
            )}
            <div style={{ marginTop: 8 }}>
              <Button
                type="primary"
                size="small"
                danger={approved}
                icon={approved ? <StopOutlined /> : <CheckOutlined />}
                loading={submittingId === c.cq_id}
                onClick={() => handleApprove(c, !approved)}
              >
                {approved ? 'Revoke 撤销' : 'Approve 批准'}
              </Button>
            </div>
          </Card>
        );
      })}
    </div>
  );
};

export default NarrativeApprovalPanel;
