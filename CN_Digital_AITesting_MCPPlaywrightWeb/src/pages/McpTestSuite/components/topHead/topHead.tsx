import './topHead.less';
import React, { useState, useEffect, useRef, useLayoutEffect, useCallback } from 'react';

import dayjs from 'dayjs'; // 引入dayjs用于格式化时间
import calendar from '@/assets/icon/calendar.png';
import { Input, message, Switch, Button } from 'antd';
import { SettingOutlined } from '@ant-design/icons';
import {
  createSuiteUpdate
} from '@/api/projectApi';
import EnvAccountModal from '../envAccountModal';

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
interface TopHeadProps {
  statsInfo?: {
    Id?: string;
    Count?: number;
    Pass?: number;
    Fail?: number;
    Pending?: number;
    Blocked?: number;
    BaseModifyTime?: string;
    Description?: string;
    RunTime?: string

  };
  onClickStat?: (type: 'pass' | 'fail') => void;
  onConfirm: (params?: { id?: string; description: string; runTime?: string }) => void;
  onLockedSearch?: (isLocked: boolean) => void;
  onSetEnvironmentId?: (isLocked: string) => void;
  onEnvironmentInitialized?: (environmentId: string) => void;
  suiteName?: string; // 新增：当前选中的项目名称
  accountCount?: number;
}

const TopHead: React.FC<TopHeadProps> = ({ accountCount, onEnvironmentInitialized, statsInfo, onClickStat, onConfirm, onLockedSearch, onSetEnvironmentId, suiteName }) => {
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

  const handleClick = (type: 'pass' | 'fail' | 'total' | 'blocked' | 'pending') => {
    if (onClickStat && (type === 'pass' || type === 'fail')) {
      onClickStat(type);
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
      // label: 'Total test case',
      label: 'Total',
      value: defaultStats.Count || 0,
      time: defaultStats.BaseModifyTime,
      type: 'total' as const,
    },
    {
      label: 'Pass',
      value: defaultStats.Pass || 0,
      type: 'pass' as const, // 明确指定类型为字面量
    },
    {
      label: 'Fail',
      value: defaultStats.Fail || 0,
      type: 'fail' as const, // 明确指定类型为字面量
    },
    {
      label: 'Blocked',
      value: defaultStats.Blocked || 0,
      type: 'blocked' as const,
    },
    {
      label: 'Pending',
      value: defaultStats.Pending || 0,
      type: 'pending' as const,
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
                <div className="passChip" ref={testPassChipAnchorRef}>
                  <img src={calendar} alt="" />
                  <span className="passChipText">Test pass start</span>
                </div>
                <span className="passTime">{formatTimeDisplay(defaultStats.RunTime || '', 'YYYY-MM-DD HH:mm', '-')}</span>
              </div>
            </div>
          </div>

          <div className="divider" aria-hidden />

          <div className="combinedItem lockedItem">
            <div className="sectionLabel">Locked Script Cases</div>
            <div className="switchContainer">
              <Switch
                size="small"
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
        <div className="topDesc" style={{ position: 'fixed', left: descPos.left, top: descPos.top, zIndex: 1050 }}>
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
            <Button type="link" size="small" onClick={toggleDescription}>Cancel</Button>
            <Button type="primary" size="small" onClick={handleConfirm}>Confirm</Button>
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