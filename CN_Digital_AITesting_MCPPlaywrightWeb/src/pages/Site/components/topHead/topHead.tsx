import './topHead.less';
import React, { useState, useEffect, useRef, useLayoutEffect, useCallback } from 'react';

import dayjs from 'dayjs';
import { Input, message, Switch, Tooltip } from 'antd';
import { SettingOutlined } from '@ant-design/icons';
import {
  createSuiteUpdate
} from '@/api/projectApi';
import EnvAccountModal from '../envAccountModal';
import type { VerdictSummary } from '@/utils/verdictDisplay';

// 添加一个辅助函数来检查是否为1970开头的无效时间
const isValidTime = (timeStr: string): boolean => {
  if (!timeStr) return false;

  try {
    const date = dayjs(timeStr);
    if (!date.isValid()) return false;

    // 检查是否为1970年1月1日（Unix时间戳起始时间）
    return date.year() !== 1970 || date.month() !== 0 || date.date() !== 1;
  } catch (error) {
    return false;
  }
};

// 格式化时间，如果是1970开头则返回空字符串或默认值
const formatTimeDisplay = (timeStr: string, format: string, fallback: string = '-'): string => {
  if (!timeStr || !isValidTime(timeStr)) {
    return fallback;
  }

  try {
    return dayjs(timeStr).format(format);
  } catch (error) {
    return fallback;
  }
};

const { TextArea } = Input;

// Task 1 (P1): semantics of the decomposed pass-rate card. The headline rate
// excludes wall_held / environment_blocked / vacuous — they are RBAC or
// environment conclusions, NOT functional passes.
const VERDICT_RATE_TOOLTIP =
  '分母 = 全部已注记用例；wall_held（权限墙成立）/ environment_blocked（环境无写权限）/ vacuous（空洞通过）不计入功能通过。' +
  ' / Denominator = all annotated cases; wall_held / environment_blocked / vacuous are NOT functional passes.';

interface TopHeadProps {
  statsInfo?: {
    Id?: string;
    Count?: number;
    Pass?: number;
    Fail?: number;
    Pending?: number;
    Running?: number;
    NoStartCount?: number;
    NoRunCount?: number;
    CancelledCount?: number;
    BaseModifyTime?: string;
    Description?: string;
    RunTime?: string

  };
  onClickStat?: (type: 'pass' | 'fail' | 'total' | 'running') => void;
  onConfirm: (params?: { id?: string; description: string; runTime?: string }) => void;
  onLockedSearch?: (isLocked: boolean) => void;
  lockedSearchChecked?: boolean;
  onSetEnvironmentId?: (isLocked: string) => void;
  onEnvironmentInitialized?: (environmentId: string) => void;
  suiteName?: string; // 新增：当前选中的项目名称
  accountCount?: number;
  /** Verdict pass-rate breakdown (Task 1 P1). Optional: absent → "no
   *  annotations" state, never fabricated numbers. */
  verdictSummary?: VerdictSummary;
}

const TopHead: React.FC<TopHeadProps> = ({ accountCount, onEnvironmentInitialized, statsInfo, onClickStat, onConfirm, onLockedSearch, lockedSearchChecked, onSetEnvironmentId, suiteName, verdictSummary }) => {
  const [localStats, setLocalStats] = useState(statsInfo || {});

  // 监听 statsInfo 的变化，同步更新 localStats
  useEffect(() => {
    if (statsInfo) {
      setLocalStats(statsInfo);
    }
  }, [statsInfo]);

  const defaultStats = {
    ...localStats,
  };

  const [description, setDescription] = useState('');
  const [showDesc, setShowDesc] = useState(false);
  const [showEnvModal, setShowEnvModal] = useState(false);
  const [selectedEnvironmentId, setSelectedEnvironmentId] = useState<string>('');
  const [selectedEnvironmentName, setSelectedEnvironmentName] = useState<string>('');
  const [selectedAccountIds, setSelectedAccountIds] = useState<string[]>([]);
  /** 以「Test pass start」芯片为锚 + 手动微调（与 extraRightPx=650 时期一致） */
  const testPassChipAnchorRef = useRef<HTMLDivElement>(null);
  const [descPos, setDescPos] = useState({ left: 0, top: 0 });

  const updateDescPosition = useCallback(() => {
    const anchor = testPassChipAnchorRef.current;
    if (!anchor || !showDesc) return;
    const ar = anchor.getBoundingClientRect();
    const popupW = 288;
    const edge = 12;
    const vw = window.innerWidth;
    const maxLeft = Math.max(edge, vw - popupW - edge);
    const leftNudgePx = -18;
    const extraRightPx = 650;
    const gapBelowChipPx = 22;
    const extraDownPx = 40;
    const rawLeft = ar.left + leftNudgePx + extraRightPx;
    const left = Math.max(edge, Math.min(rawLeft, maxLeft));
    setDescPos({ left, top: ar.bottom + gapBelowChipPx + extraDownPx });
  }, [showDesc]);

  useLayoutEffect(() => {
    let alive = true;
    updateDescPosition();
    if (!showDesc) {
      return () => {
        alive = false;
      };
    }
    const raf1 = requestAnimationFrame(() => {
      requestAnimationFrame(() => {
        if (alive) updateDescPosition();
      });
    });
    return () => {
      alive = false;
      cancelAnimationFrame(raf1);
    };
  }, [updateDescPosition, showDesc]);

  useEffect(() => {
    if (!showDesc) return;
    updateDescPosition();
    window.addEventListener('resize', updateDescPosition);
    window.addEventListener('scroll', updateDescPosition, true);
    return () => {
      window.removeEventListener('resize', updateDescPosition);
      window.removeEventListener('scroll', updateDescPosition, true);
    };
  }, [showDesc, updateDescPosition]);

  useEffect(() => {
    const envId = sessionStorage.getItem('selectedEnvironmentId');
    const envName = sessionStorage.getItem('selectedEnvironmentName');
    const accountIdsStr = sessionStorage.getItem('selectedAccountIds');

    if (envId) {
      setSelectedEnvironmentId(envId);
      if (onSetEnvironmentId) {
        onSetEnvironmentId(envId); // 通知父组件
      }

      if (onEnvironmentInitialized) {
        onEnvironmentInitialized(envId);
      }
    }
    if (envName) {
      setSelectedEnvironmentName(envName);
    }
    if (accountIdsStr) {
      try {
        const ids = JSON.parse(accountIdsStr);
        if (Array.isArray(ids)) {
          setSelectedAccountIds(ids);
        }
      } catch (e) {
        console.warn('Failed to parse selectedAccountIds from sessionStorage', e);
      }
    }
  }, [sessionStorage.getItem('selectedEnvironmentName')]); // 只在挂载时执行一次


  const toggleDescription = () => {
    setDescription(defaultStats.Description || '');
    setShowDesc(!showDesc);
  };

  const toggleEnvModal = () => {
    setShowEnvModal(!showEnvModal);
  };



  const handleEnvModalConfirm = (environmentId: string, environmentName: string, accountIds: string[]) => {
    if (onSetEnvironmentId) {
      onSetEnvironmentId(environmentId);
    }
    setSelectedEnvironmentId(environmentId);
    setSelectedEnvironmentName(environmentName);
    setSelectedAccountIds(accountIds);
  };

  const handleClick = (type: 'pass' | 'fail' | 'total' | 'running' | 'queued' | 'cancelled') => {
    if (onClickStat) {
      onClickStat(type as 'pass' | 'fail' | 'total' | 'running');
    }
  };

  // 获取本地存储的项目信息
  const getSelectedProject = () => {
    const projectString = localStorage.getItem('activeThemeId');
    return projectString;
  };
  const handleConfirm = async () => {
    const res = await createSuiteUpdate({
      // id: defaultStats.Id,
      id: getSelectedProject(),
      description: description,
      runTime: dayjs(new Date()).format("YYYY-MM-DD HH:mm:ss"),
      name: suiteName || '' // 使用传入的项目名称
      // projectId: getSelectedProject()
    });
    if (res.data?.Tag === 1) {
      message.success('保存成功');
      setShowDesc(false);
      // 更新本地状态中的RunTime为当前时间
      const currentTime = dayjs(new Date()).format("YYYY-MM-DD HH:mm:ss");
      setLocalStats(prev => ({
        ...prev,
        RunTime: currentTime
      }));
      onConfirm();
    } else {
      message.error(res.data?.Message || '保存失败');
    }
  };



  const topList = [
    {
      label: 'Total',
      value: defaultStats.Count || 0,
      time: defaultStats.BaseModifyTime,
      type: 'total' as const,
    },
    {
      label: 'Pass',
      value: defaultStats.Pass || 0,
      type: 'pass' as const,
    },
    {
      label: 'Fail',
      value: defaultStats.Fail || 0,
      type: 'fail' as const,
    },
    {
      label: 'Running',
      value: defaultStats.Running || 0,
      type: 'running' as const,
    },
  ];


  return (
    <div className="topHead">
      <div className="topList">
        {topList.map((item, index) => (
          <div
            className="topItem"
            key={item.label}
            onClick={item.type ? () => handleClick(item.type) : undefined}
            style={{ cursor: item.type ? 'pointer' : 'default' }}
          >
            <div className="topItemBody">
              <div className="kpiLabel">{item.label}</div>
              <div className="kpiValue">{item.value}</div>
              {index === 0 && (
                <div className="kpiFoot">
                  <span className="kpiFootLabel">Last run time</span>
                  <span className="kpiFootTime">{formatTimeDisplay(item.time || '', 'MM-DD HH:mm', '-')}</span>
                </div>
              )}
            </div>
          </div>
        ))}
        {/* 合并的右侧区域 */}
        <div className="combinedSection">
          <div className="testPassRunTimeWrap">
            <div className="combinedItem" onClick={toggleDescription} role="button" tabIndex={0} onKeyDown={(e) => e.key === 'Enter' && toggleDescription()}>
              <div className="sectionLabel">Test pass run time</div>
              <div className="passRow">
                <span className="passTime">{formatTimeDisplay(defaultStats.RunTime || '', 'YYYY-MM-DD HH:mm', '-')}</span>
              </div>
            </div>
          </div>

          <div className="divider" aria-hidden />

          <Tooltip title={VERDICT_RATE_TOOLTIP} placement="bottom">
            <div className="combinedItem verdictRateItem">
              <div className="sectionLabel">功能通过率 / Functional pass rate</div>
              {verdictSummary?.hasAnnotations ? (
                <>
                  <div className="verdictRateRow">
                    <span className="verdictRateValue">{verdictSummary.functionalPassRate}</span>
                    <span className="verdictRateCap">功能通过 / functional pass</span>
                  </div>
                  <div className="verdictBreakdown">
                    <span className="vChip vOk"><i className="vDot" />功能通过 {verdictSummary.functionalPass}</span>
                    <span className="vChip vWall"><i className="vDot" />wall_held 权限墙 {verdictSummary.wallHeld}</span>
                    <span className="vChip vEnv"><i className="vDot" />环境受限 {verdictSummary.environmentBlocked}</span>
                    <span className="vChip vVac"><i className="vDot" />空洞 {verdictSummary.vacuous}</span>
                    {verdictSummary.other > 0 && (
                      <span className="vChip vOther"><i className="vDot" />其他 {verdictSummary.other}</span>
                    )}
                  </div>
                </>
              ) : (
                <div className="verdictRateRow">
                  <span className="verdictRateValue verdictRateMuted">—</span>
                  <span className="verdictRateCap">无注记 / no annotations</span>
                </div>
              )}
            </div>
          </Tooltip>

          <div className="divider" aria-hidden />

          <div className="combinedItem lockedItem">
            <div className="sectionLabel">Locked Script Cases</div>
            <div className="switchContainer">
              <Switch
                size="small"
                checked={!!lockedSearchChecked}
                checkedChildren="Yes"
                unCheckedChildren="All"
                onChange={(checked) => onLockedSearch && onLockedSearch(checked)}
              />
            </div>
          </div>

          <div className="divider" aria-hidden />

          <div className="combinedItem envAccountItem" onClick={toggleEnvModal} role="button" tabIndex={0} onKeyDown={(e) => e.key === 'Enter' && toggleEnvModal()}>
            <div className="sectionLabel">Environment & Account</div>
            <div className="envSection">
              <SettingOutlined />
              <span className="envName">{selectedEnvironmentName || '—'}</span>
              <span className="envSep">|</span>
              <span className="accountCount">{accountCount ?? 0} Accounts</span>
            </div>
          </div>
        </div>
      </div>

      {showDesc && (
        <div
          className="topDesc"
          style={{ position: 'fixed', left: descPos.left, top: descPos.top, zIndex: 1050 }}
        >
          <div className="descTitle">Description</div>
          <div className="descInput">
            <TextArea
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Description"
              autoSize={{ minRows: 2, maxRows: 5 }}
            />
          </div>
          <div className="topBtn">
            <div className="btnCancel" onClick={toggleDescription}>Cancel</div>
            <div className="btnConfirm" onClick={handleConfirm}>Confirm</div>
          </div>
        </div>
      )}

      {/* Environment & Account Modal */}
      <EnvAccountModal
        visible={showEnvModal}
        onClose={toggleEnvModal}
        onConfirm={handleEnvModalConfirm}
        initialEnvironmentId={selectedEnvironmentId}
        initialAccountIds={selectedAccountIds}
      />
    </div>
  );
};

export default TopHead; 