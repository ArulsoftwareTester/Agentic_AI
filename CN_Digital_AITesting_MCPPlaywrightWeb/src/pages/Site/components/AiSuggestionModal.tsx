import React, { useState, useEffect } from 'react';
import { Modal, Spin, Typography, Card, Button, message, Tag, Timeline, Alert, Progress } from 'antd';
import {
  RobotOutlined,
  SearchOutlined,
  LinkOutlined,
  BulbOutlined,
  CopyOutlined,
  WarningOutlined,
  ExclamationCircleOutlined,
  InfoCircleOutlined,
  ThunderboltOutlined,
  DownloadOutlined,
  CheckOutlined,
  CloseOutlined,
} from '@ant-design/icons';
import { getAiSuggestion, acceptLlmDiagnosis } from '@/api/projectApi';

const { Paragraph, Text } = Typography;

interface AiSuggestionModalProps {
  visible: boolean;
  onClose: () => void;
  testCaseName: string;
  testCaseId: number | string | null;
  suiteId: number | string | null;
}

interface DebugInfoErrorItem {
  StepNo: number;
  Category: string;
  Severity: string;
  Message: string;
  Detail: string | null;
  Suggestion: string | null;
  ExpectedValue: string | null;
  ActualValue: string | null;
  ExecutionSource: string | null;
  Phase: string | null;
  StackTrace?: string | null;
  RunGuid?: string | null;
}

interface AiAnalysisData {
  issueSummary: string;
  aiSuggestion: string;
  whatFailed: string;
  whyItFailed: string;
  quickFix: string;
  copyForAiText: string;
  errors: DebugInfoErrorItem[] | null;
  // Phase 4 (Plugin L6): diagnosis source + confidence
  source: string;       // "rule" (default) or "llm" (LLM fallback)
  confidence: number;   // 0.0-1.0 (only meaningful when source === "llm")
}

const severityIcon = (severity: string) => {
  switch (severity) {
    case 'Error':
      return <ExclamationCircleOutlined style={{ color: '#ff4d4f' }} />;
    case 'Warn':
      return <WarningOutlined style={{ color: '#fa8c16' }} />;
    default:
      return <InfoCircleOutlined style={{ color: '#1890ff' }} />;
  }
};

const categoryColor = (category: string): string => {
  switch (category) {
    case 'Variable':
    case 'Dependency':
      return 'orange';
    case 'Execution':
      return 'red';
    case 'Validation':
      return 'purple';
    case 'System':
      return 'default';
    default:
      return 'default';
  }
};

/** 判断是否为基础设施崩溃事件 */
const isCrashError = (err: DebugInfoErrorItem): boolean => {
  const msg = err.Message || '';
  return msg.startsWith('[INFRASTRUCTURE_CRASH]') ||
         msg.startsWith('[MCP_SERVER_UNREACHABLE]') ||
         msg.startsWith('[BACKEND_CRASH]') ||
         msg.startsWith('[BROWSER_CRASH]');
};

const AiSuggestionModal: React.FC<AiSuggestionModalProps> = ({
  visible,
  onClose,
  testCaseName,
  testCaseId,
  suiteId,
}) => {
  const [analysis, setAnalysis] = useState<AiAnalysisData | null>(null);
  const [loading, setLoading] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    const effectiveSuiteId = suiteId || '';
    if (visible && testCaseId && effectiveSuiteId) {
      setLoading(true);
      setAnalysis(null);
      setErrorMsg(null);
      getAiSuggestion(testCaseId, effectiveSuiteId)
        .then((res: any) => {
          const data = res?.data?.Data || res?.Data;
          if (data) {
            const result: AiAnalysisData = {
              issueSummary: data.IssueSummary || data.issueSummary || '',
              aiSuggestion: data.AiSuggestion || data.aiSuggestion || '',
              whatFailed: data.WhatFailed || data.whatFailed || '',
              whyItFailed: data.WhyItFailed || data.whyItFailed || '',
              quickFix: data.QuickFix || data.quickFix || '',
              copyForAiText: data.CopyForAiText || data.copyForAiText || '',
              errors: data.Errors || data.errors || null,
              source: data.Source || data.source || 'rule',
              confidence: typeof data.Confidence === 'number'
                ? data.Confidence
                : (typeof data.confidence === 'number' ? data.confidence : 0),
            };
            setAnalysis(result);
          } else {
            setAnalysis(null);
            setErrorMsg('API returned no data');
          }
        })
        .catch((err: any) => {
          setAnalysis(null);
          setErrorMsg(err?.message || 'Failed to fetch AI analysis');
        })
        .finally(() => setLoading(false));
    } else if (visible && testCaseId && !effectiveSuiteId) {
      setAnalysis(null);
      setErrorMsg('Missing suiteId in current URL');
    }
  }, [visible, testCaseId, suiteId]);

  const handleCopyForAi = () => {
    const textToCopy = analysis?.copyForAiText || buildFallbackCopyText();
    if (!textToCopy) {
      message.warning('No content to copy');
      return;
    }
    navigator.clipboard.writeText(textToCopy).then(() => {
      message.success('Copied — paste into your AI assistant');
    }).catch(() => {
      message.error('Failed to copy');
    });
  };

  const handleDownloadLog = () => {
    const textToDownload = analysis?.copyForAiText || buildFallbackCopyText();
    if (!textToDownload) {
      message.warning('No content to download');
      return;
    }
    const runGuid = analysis?.errors?.find(e => e.RunGuid)?.RunGuid || 'unknown';
    const timestamp = new Date().toISOString().replace(/[:.]/g, '-');
    const filename = `debug-${testCaseName.replace(/[^a-zA-Z0-9]/g, '_')}-${runGuid.substring(0, 8)}-${timestamp}.md`;
    const blob = new Blob([textToDownload], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = filename;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    URL.revokeObjectURL(url);
    message.success(`Downloaded: ${filename}`);
  };

  const buildFallbackCopyText = () => {
    if (!analysis) return '';
    let text = '';
    if (analysis.whyItFailed) text += `## Root Cause\n${analysis.whyItFailed}\n\n`;
    if (analysis.whatFailed) text += `## Evidence\n${analysis.whatFailed}\n\n`;
    if (analysis.quickFix) text += `## Fix\n${analysis.quickFix}\n\n`;
    text += `## Meta\n- TestCase: ${testCaseName}\n- SuiteId: ${suiteId}\n`;
    return text;
  };

  const isLlmDiagnosis = analysis?.source === 'llm';
  const [acceptingLlm, setAcceptingLlm] = useState(false);
  const [llmAccepted, setLlmAccepted] = useState(false);
  const [llmRejected, setLlmRejected] = useState(false);

  // Reset accept/reject state when a new analysis is loaded
  useEffect(() => {
    setLlmAccepted(false);
    setLlmRejected(false);
  }, [analysis]);

  const handleAcceptLlm = async () => {
    if (!analysis || !testCaseId || !suiteId) return;
    setAcceptingLlm(true);
    try {
      const runGuid = analysis.errors?.find(e => e.RunGuid)?.RunGuid || '';
      const payload = {
        TestCaseId: Number(testCaseId),
        SuiteId: Number(suiteId),
        TestCaseName: testCaseName,
        RunGuid: runGuid,
        WhatFailed: analysis.whatFailed,
        WhyItFailed: analysis.whyItFailed,
        QuickFix: analysis.quickFix,
        Confidence: analysis.confidence,
      };
      await acceptLlmDiagnosis(payload);
      setLlmAccepted(true);
      message.success('LLM diagnosis accepted — saved to DebugInfo (source: llm)');
    } catch (err: any) {
      message.error(err?.message || 'Failed to accept LLM diagnosis');
    } finally {
      setAcceptingLlm(false);
    }
  };

  const handleRejectLlm = () => {
    setLlmRejected(true);
    message.info('LLM diagnosis rejected — no changes saved');
  };

  const hasNewData = analysis && (analysis.whyItFailed || analysis.whatFailed || analysis.quickFix);

  const renderEvidenceChain = () => {
    if (!analysis?.errors || analysis.errors.length === 0) return null;

    return (
      <Timeline
        style={{ marginTop: 8 }}
        items={analysis.errors.map((err, idx) => ({
          color: err.Severity === 'Error' ? 'red' : err.Severity === 'Warn' ? 'orange' : 'blue',
          children: (
            <div key={idx}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 4 }}>
                {severityIcon(err.Severity)}
                <Tag color={categoryColor(err.Category)}>{err.Category}</Tag>
                {err.StepNo > 0 && <Text type="secondary">Step {err.StepNo}</Text>}
                {err.Phase && <Text type="secondary" style={{ fontSize: 12 }}>[{err.Phase}]</Text>}
              </div>
              <Paragraph style={{ margin: 0, whiteSpace: 'pre-wrap', fontSize: 13 }}>
                {err.Message}
              </Paragraph>
              {err.Detail && (
                <Paragraph type="secondary" style={{ margin: '4px 0 0', fontSize: 12, whiteSpace: 'pre-wrap' }}>
                  {err.Detail}
                </Paragraph>
              )}
              {(err.ExpectedValue || err.ActualValue) && (
                <div style={{ marginTop: 4, fontSize: 12 }}>
                  <Text type="secondary">Expected: </Text>
                  <Text code>{err.ExpectedValue || '-'}</Text>
                  <Text type="secondary" style={{ marginLeft: 8 }}>Actual: </Text>
                  <Text code>{err.ActualValue || '-'}</Text>
                </div>
              )}
            </div>
          ),
        }))}
      />
    );
  };

  return (
    <Modal
      title={
        <span>
          <RobotOutlined style={{ marginRight: 8 }} />
          AI Analysis — {testCaseName}
        </span>
      }
      open={visible}
      onCancel={onClose}
      footer={null}
      width={960}
      styles={{ body: {  padding: 24, maxHeight: '80vh', overflowY: 'auto' } }}
      destroyOnHidden
    >
      {loading ? (
        <div style={{ textAlign: 'center', padding: '40px 0' }}><Spin size="large" /></div>
      ) : errorMsg && !analysis ? (
        <Paragraph type="secondary" style={{ textAlign: 'center' }}>{errorMsg}</Paragraph>
      ) : hasNewData ? (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }}>
          {/* Phase 4 (Plugin L6): LLM diagnosis badge + confidence bar */}
          {isLlmDiagnosis && (
            <Alert
              type="info"
              showIcon
              icon={<ThunderboltOutlined />}
              message={
                <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
                  <Tag color="blue" style={{ margin: 0 }}>LLM-generated</Tag>
                  <Text strong>confidence: {Math.round(analysis.confidence * 100)}%</Text>
                  <Progress
                    percent={Math.round(analysis.confidence * 100)}
                    size="small"
                    style={{ width: 120, margin: 0 }}
                    strokeColor={analysis.confidence >= 0.7 ? '#52c41a' : analysis.confidence >= 0.4 ? '#fa8c16' : '#ff4d4f'}
                  />
                  {llmAccepted && <Tag color="green" style={{ margin: 0 }}><CheckOutlined /> Accepted</Tag>}
                  {llmRejected && <Tag color="default" style={{ margin: 0 }}><CloseOutlined /> Rejected</Tag>}
                </div>
              }
              style={{ marginBottom: 0 }}
            />
          )}

          {/* 0. Infrastructure Crash Alert — highest priority, shown first */}
          {analysis?.errors && analysis.errors.some(isCrashError) && (
            <Alert
              type="error"
              showIcon
              icon={<ThunderboltOutlined />}
              message="Infrastructure Crash Detected"
              description={
                <div>
                  {analysis.errors.filter(isCrashError).map((crash, idx) => (
                    <div key={idx} style={{ marginBottom: 4 }}>
                      <Tag color="red">{crash.Category}</Tag>
                      <Text strong>{crash.Message}</Text>
                      {crash.Detail && (
                        <Paragraph type="secondary" style={{ margin: '4px 0 0', fontSize: 12, whiteSpace: 'pre-wrap' }}>
                          {crash.Detail}
                        </Paragraph>
                      )}
                      {crash.StackTrace && (
                        <Paragraph style={{ margin: '4px 0 0', fontSize: 11, fontFamily: 'monospace', whiteSpace: 'pre-wrap', color: '#999' }}>
                          {crash.StackTrace.length > 300 ? crash.StackTrace.substring(0, 300) + '...' : crash.StackTrace}
                        </Paragraph>
                      )}
                    </div>
                  ))}
                </div>
              }
              style={{ marginBottom: 8 }}
            />
          )}

          {/* 1. Root Cause — the most important, "I found the problem" */}
          <Card
            title={<span><SearchOutlined style={{ marginRight: 6, color: '#fa8c16' }} />Root Cause</span>}
            size="small"
            headStyle={{ background: '#fff7e6', borderRadius: '8px 8px 0 0' }}
          >
            <Paragraph style={{ whiteSpace: 'pre-wrap', margin: 0, fontSize: 14, fontWeight: 500 }}>
              {analysis?.whyItFailed || 'Root cause not determined.'}
            </Paragraph>
          </Card>

          {/* 2. Evidence Chain — context IS the information */}
          <Card
            title={<span><LinkOutlined style={{ marginRight: 6, color: '#1890ff' }} />Evidence Chain</span>}
            size="small"
            headStyle={{ background: '#e6f7ff', borderRadius: '8px 8px 0 0' }}
          >
            {analysis?.errors && analysis.errors.length > 0
              ? renderEvidenceChain()
              : (
                <Paragraph style={{ whiteSpace: 'pre-wrap', margin: 0 }}>
                  {analysis?.whatFailed || 'No detailed evidence available.'}
                </Paragraph>
              )
            }
          </Card>

          {/* 3. Fix — actionable suggestions */}
          <Card
            title={<span><BulbOutlined style={{ marginRight: 6, color: '#52c41a' }} />Fix</span>}
            size="small"
            headStyle={{ background: '#f6ffed', borderRadius: '8px 8px 0 0' }}
          >
            <Paragraph style={{ whiteSpace: 'pre-wrap', margin: 0 }}>
              {analysis?.quickFix || 'No fix suggestion available.'}
            </Paragraph>
          </Card>

          {/* Phase 4 (Plugin L6): Accept / Reject buttons for LLM diagnosis */}
          {isLlmDiagnosis && !llmAccepted && !llmRejected && (
            <div style={{ display: 'flex', justifyContent: 'center', gap: 12, padding: '8px 0', borderTop: '1px dashed #d9d9d9' }}>
              <Text type="secondary" style={{ alignSelf: 'center', fontSize: 12 }}>
                Optional review (spec §0.6.2): Accept to persist this LLM diagnosis to DebugInfo with source: "llm".
              </Text>
              <Button
                type="primary"
                icon={<CheckOutlined />}
                loading={acceptingLlm}
                onClick={handleAcceptLlm}
              >
                Accept
              </Button>
              <Button
                icon={<CloseOutlined />}
                onClick={handleRejectLlm}
              >
                Reject
              </Button>
            </div>
          )}

          <div style={{ display: 'flex', justifyContent: 'flex-end', gap: 8, marginTop: 8 }}>
            <Button
              icon={<DownloadOutlined />}
              onClick={handleDownloadLog}
            >
              Download Log
            </Button>
            <Button
              icon={<CopyOutlined />}
              onClick={handleCopyForAi}
              type="primary"
              ghost
            >
              Copy for AI
            </Button>
            <Button onClick={onClose}>Close</Button>
          </div>
        </div>
      ) : (
        /* Fallback: DB-cached IssueSummary/AiSuggestion */
        <div style={{ display: 'flex', gap: 24 }}>
          <Card
            title={<span><SearchOutlined style={{ marginRight: 6, color: '#fa8c16' }} />Issue Summary</span>}
            style={{ flex: 1 }}
            headStyle={{ background: '#fff7e6', borderRadius: '8px 8px 0 0' }}
          >
            <Paragraph style={{ whiteSpace: 'pre-wrap', margin: 0, minHeight: 80 }}>
              {analysis?.issueSummary || 'No data available.'}
            </Paragraph>
          </Card>
          <Card
            title={<span><BulbOutlined style={{ marginRight: 6, color: '#52c41a' }} />Suggestion</span>}
            style={{ flex: 1 }}
            headStyle={{ background: '#f6ffed', borderRadius: '8px 8px 0 0' }}
          >
            <Paragraph style={{ whiteSpace: 'pre-wrap', margin: 0, minHeight: 80 }}>
              {analysis?.aiSuggestion || 'No data available.'}
            </Paragraph>
          </Card>
        </div>
      )}
    </Modal>
  );
};

export default AiSuggestionModal;
