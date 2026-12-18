import React from 'react';
import { Button, Space, Tooltip, Divider, Badge, message } from 'antd';
import { BugOutlined, ExclamationCircleOutlined, BlockOutlined, ApartmentOutlined } from '@ant-design/icons';
import dayjs from 'dayjs';
import arrowUp from '@/assets/icon/arror-up.png';
import type { suiteDetail, TestResult } from '@/types/suite';

/**
 * Wave 4 Task 14: Extracted from testCasePage.tsx (page-header section).
 *
 * Top-of-page header showing the test case ID/name, run-status badge,
 * last-run timestamp, prev/next navigation arrows, and the toolbar button
 * group (View Original / Export / Delete / Lock Script / Trace / Debug Info /
 * Alias Dict).
 *
 * Purely presentational — all state and handlers come via props.
 */

export interface TestCaseToolbarProps {
  /** Test case detail (TestId, TestName, RunResult, EndRunTime, RunGuid). */
  detail: suiteDetail;
  /** Current run detail (for Started/Finished status). */
  runDetail: TestResult;
  /** True when the current run has at least one failed step. */
  hasFailedStep: boolean;
  /** Navigate back to the suite list. */
  onBack: () => void;
  /** Navigate to the previous test case in the suite. */
  onPrev: (e: React.MouseEvent) => void;
  /** Navigate to the next test case in the suite. */
  onNext: (e: React.MouseEvent) => void;
  /** Current index in the suite case list (-1 if not in a suite). */
  currentIndexInSuite: number;
  /** Full list of test case IDs in the current suite. */
  testCaseIdList: string[];
  /** Unified confirm handler (viewOriginal / delete / lock / unlock). */
  onConfirm: (type: string) => void;
  /** Export case info to Excel. */
  onExport: () => void;
  /** True when the script is locked (Lock Script mode). */
  isLockScriptMode: boolean;
  /** Open the Execution Trace panel. */
  onOpenTrace: () => void;
  /** Open the Element Alias Dictionary drawer. */
  onOpenAlias: () => void;
  /** Open the Element DNA Registry drawer. */
  onOpenDna: () => void;
  /** Open the Debug Info drawer. */
  onOpenDebugInfo: () => void;
  /** Unread count badge for Debug Info. */
  debugInfoUnreadCount: number;
}

export const TestCaseToolbar: React.FC<TestCaseToolbarProps> = ({
  detail,
  runDetail,
  hasFailedStep,
  onBack,
  onPrev,
  onNext,
  currentIndexInSuite,
  testCaseIdList,
  onConfirm,
  onExport,
  isLockScriptMode,
  onOpenTrace,
  onOpenAlias,
  onOpenDna,
  onOpenDebugInfo,
  debugInfoUnreadCount,
}) => {
  const canGoPrev = currentIndexInSuite > 0;
  const canGoNext = currentIndexInSuite >= 0 && currentIndexInSuite < testCaseIdList.length - 1;

  return (
    <div className="page-header">
      <div className="page-header-title" onClick={onBack}>{detail.TestId} {detail.TestName}
        {((): React.ReactNode => {
          if (hasFailedStep) {
            return <span className="runResult Fail">Fail</span>;
          }
          if (runDetail?.Started && !runDetail?.Finished) {
            return <span className="runResult running">Running</span>;
          }
          return (
            <span className={`runResult ${detail.RunResult === 0 ? 'not-run' : detail.RunResult === 1 ? 'Pass' : detail.RunResult === 2 ? 'Fail' : detail.RunResult === 3 ? 'Cancelled' : detail.RunResult === 4 ? 'Blocked' : 'unknown'}`}>
              {detail.RunResult === 0 ? 'not-run' : detail.RunResult === 1 ? 'Pass' : detail.RunResult === 2 ? 'Fail' : detail.RunResult === 3 ? 'Cancelled' : detail.RunResult === 4 ? 'Blocked' : 'Unknown'}
            </span>
          );
        })()}
        <span style={{ fontWeight: 'normal', color: '#ccc', paddingLeft: '10px' }}>
          Last run time{' '}
          {(() => {
            const t = detail.EndRunTime;
            if (!t || t.startsWith('1970-01-01') || !dayjs(t).isValid()) return '\u2014';
            return dayjs(t).format('YYYY-MM-DD HH:mm');
          })()}
        </span>
      </div>
      <Space className="page-action" size={8}>
        <span style={{ display: 'inline-flex', gap: '8px', alignItems: 'center', pointerEvents: 'none' }}>
          <Tooltip title="Previous Test Case" placement="bottom">
            <span onClick={onPrev} style={{ pointerEvents: 'auto', background: '#fff', border: 'none', fontSize: '22px', padding: '5px', borderRadius: '12px', cursor: canGoPrev ? 'pointer' : 'not-allowed', opacity: canGoPrev ? 1 : 0.5, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
              <img src={arrowUp} alt="prev" style={{ width: '22px', height: '22px' }} />
            </span>
          </Tooltip>
          <Tooltip title="Next Test Case" placement="bottom">
            <span onClick={onNext} style={{ pointerEvents: 'auto', background: '#fff', border: 'none', fontSize: '22px', padding: '5px', borderRadius: '12px', cursor: canGoNext ? 'pointer' : 'not-allowed', opacity: canGoNext ? 1 : 0.5, display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
              <img src={arrowUp} alt="next" style={{ width: '22px', height: '22px', transform: 'rotate(180deg)' }} />
            </span>
          </Tooltip>
        </span>
        <Divider type="vertical" style={{ height: '24px', margin: '0 4px' }} />
        <Button type="link" size="small" style={{ color: '#000' }} onClick={() => onConfirm('viewOriginal')}>View Original</Button>
        <Button type="link" size="small" style={{ color: '#000' }} onClick={onExport}>Export</Button>
        <Button type="link" size="small" style={{ color: '#000' }} onClick={() => onConfirm('delete')}>Delete</Button>
        <Divider type="vertical" style={{ height: '24px', margin: '0 4px' }} />
        {!isLockScriptMode ?
          <Button type="link" size="small" style={{ color: '#000' }} onClick={() => { message.info({ content: 'Locking script...', duration: 3 }); onConfirm('lock'); }}>Lock Script</Button> :
          <Button type="link" size="small" style={{ color: '#000' }} onClick={() => { message.info({ content: 'Unlocking script...', duration: 3 }); onConfirm('unlock'); }}>Unlock Script</Button>
        }
        <Tooltip title="Execution Trace: Visualize the execution flow">
          <Button type="link" size="small" style={{ color: '#000' }} icon={<BugOutlined />} disabled={!detail?.RunGuid} onClick={onOpenTrace}>Trace</Button>
        </Tooltip>
        <Tooltip title="Debug Info: Diagnose why it failed and how to fix it">
          <Badge count={debugInfoUnreadCount} size="small" offset={[-2, 2]}>
            <Button type="link" size="small" style={{ color: '#000' }} icon={<ExclamationCircleOutlined />} onClick={onOpenDebugInfo}>Debug Info</Button>
          </Badge>
        </Tooltip>
        <Tooltip title="Element Alias Dictionary: Map test terms to actual UI labels for auto-healing">
          <Button type="link" size="small" style={{ color: '#000' }} icon={<BlockOutlined />} onClick={onOpenAlias}>Alias Dict</Button>
        </Tooltip>
        <Tooltip title="Element DNA Registry: Static localization strategy chains for dynamic-text controls">
          <Button type="link" size="small" style={{ color: '#000' }} icon={<ApartmentOutlined />} onClick={onOpenDna}>DNA</Button>
        </Tooltip>
      </Space>
    </div>
  );
};

export default TestCaseToolbar;
