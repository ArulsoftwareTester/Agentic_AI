import './ExecuteHeader.less';
import React, { useState, useEffect, useRef } from 'react';
import * as echarts from 'echarts';

import dayjs from 'dayjs';
import { Input, message } from 'antd';
import { SettingOutlined } from '@ant-design/icons';
import {
  createSuiteUpdate,
  GetListJsonEnvironment,
  GetPageListJsonAgentAccountSecret,
} from '@/api/projectApi';
import EnvAccountModal from '../../../../Site/components/envAccountModal/envAccountModal';

const { TextArea } = Input;

interface TopHeadProps {
  statsInfo?: {
    Id?: string;
    TotalCaseCount?: number;      // 总数
    SuccessCaseCount?: number;     // 成功数
    FailedCaseCount?: number;      // 失败数
    RequestResolutionCount?: number; // 待处理数
    SuccessRate?: number;          // 成功率（百分比）
    Description?: string;
    RunTime?: string;
    BaseModifyTime?: string;
  };
  onClickStat?: (type: 'pass' | 'fail' | 'pending') => void;
  onConfirm: (params?: { id?: string; description: string; runTime?: string }) => void;
  onLockedSearch?: (isLocked: boolean) => void;
  onSetEnvironmentId?: (isLocked: string) => void;
  suiteName?: string;
}

const TopHead: React.FC<TopHeadProps> = ({ statsInfo, onClickStat, onConfirm, onSetEnvironmentId, suiteName }) => {
  const [localStats, setLocalStats] = useState(statsInfo || {});
  const passRateChartRef = useRef<HTMLDivElement>(null);
  const completedRateChartRef = useRef<HTMLDivElement>(null);
  const passRateChartInstance = useRef<echarts.ECharts | null>(null);
  const completedRateChartInstance = useRef<echarts.ECharts | null>(null);
  const [selectedEnvironmentId, setSelectedEnvironmentId] = useState<string>('');
  const [accountCount, setAccountCount] = useState<number>(0);

  useEffect(() => {
    if (statsInfo) {
      setLocalStats(statsInfo);
    }
  }, [statsInfo]);

  // 从 sessionStorage 读取环境信息
  useEffect(() => {
    const envId = sessionStorage.getItem('selectedEnvironmentId');
    const envName = sessionStorage.getItem('selectedEnvironmentName');
    const accountIdsStr = sessionStorage.getItem('selectedAccountIds');

    if (envId) {
      setSelectedEnvironmentId(envId);
      if (onSetEnvironmentId) {
        onSetEnvironmentId(envId); // 通知父组件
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
  }, []); // 只在挂载时执行一次

  const defaultStats = {
    ...localStats,
  };

  // 使用后台返回的成功率，如果没有则计算
  const passRate = defaultStats.SuccessRate !== undefined
    ? Math.round(defaultStats.SuccessRate)
    : (defaultStats.TotalCaseCount
      ? Math.round(((defaultStats.SuccessCaseCount || 0) / defaultStats.TotalCaseCount) * 100)
      : 0);

  // 完成率 = (成功 + 失败) / 总数 * 100
  const completedRate = defaultStats.TotalCaseCount
    ? Math.round(((defaultStats.SuccessCaseCount || 0) + (defaultStats.FailedCaseCount || 0)) / defaultStats.TotalCaseCount * 100)
    : 0;

  // 初始化饼图
  useEffect(() => {
    if (passRateChartRef.current) {
      // 销毁之前的实例
      if (passRateChartInstance.current) {
        passRateChartInstance.current.dispose();
      }

      // 创建新的实例
      passRateChartInstance.current = echarts.init(passRateChartRef.current);

      // 配置选项
      const option = {
        series: [
          {
            type: 'pie',
            radius: ['70%', '90%'],
            center: ['50%', '50%'],
            avoidLabelOverlap: false,
            silent: true,
            label: {
              show: false
            },
            emphasis: {
              disabled: true
            },
            data: [
              {
                value: passRate,
                itemStyle: {
                  color: '#B3E09C'
                }
              },
              {
                value: 100 - passRate,
                itemStyle: {
                  color: '#FAB5B5'
                }
              }
            ]
          }
        ]
      };

      passRateChartInstance.current.setOption(option);
    }

    if (completedRateChartRef.current) {
      // 销毁之前的实例
      if (completedRateChartInstance.current) {
        completedRateChartInstance.current.dispose();
      }

      // 创建新的实例
      completedRateChartInstance.current = echarts.init(completedRateChartRef.current);

      // 配置选项
      const option = {
        series: [
          {
            type: 'pie',
            radius: ['70%', '90%'],
            center: ['50%', '50%'],
            avoidLabelOverlap: false,
            silent: true,
            label: {
              show: false
            },
            emphasis: {
              disabled: true
            },
            data: [
              {
                value: completedRate,
                itemStyle: {
                  color: '#4FC2B0'
                }
              },
              {
                value: 100 - completedRate,
                itemStyle: {
                  color: '#D8D8D8'
                }
              }
            ]
          }
        ]
      };

      completedRateChartInstance.current.setOption(option);
    }

    // 组件卸载时销毁图表
    return () => {
      if (passRateChartInstance.current) {
        passRateChartInstance.current.dispose();
      }
      if (completedRateChartInstance.current) {
        completedRateChartInstance.current.dispose();
      }
    };
  }, [passRate, completedRate]);

  const [description, setDescription] = useState('');
  const [showDesc, setShowDesc] = useState(false);
  const [showEnvModal, setShowEnvModal] = useState(false);
  const [selectedEnvironmentName, setSelectedEnvironmentName] = useState<string>('');
  const [selectedAccountIds, setSelectedAccountIds] = useState<string[]>([]);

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
    setSelectedEnvironmentName(environmentName);
    setSelectedAccountIds(accountIds);
  };

  const handleClick = (type: 'pass' | 'fail' | 'pending') => {
    if (onClickStat) {
      onClickStat(type);
    }
  };

  const getSelectedProject = () => {
    const projectString = localStorage.getItem('activeThemeId');
    return projectString;
  };

  const handleConfirm = async () => {
    const res = await createSuiteUpdate({
      id: getSelectedProject(),
      description: description,
      runTime: dayjs(new Date()).format("YYYY-MM-DD HH:mm:ss"),
      name: suiteName || ''
    });
    if (res.data?.Tag === 1) {
      message.success('保存成功');
      setShowDesc(false);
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

  // 在组件加载时获取环境ID
  useEffect(() => {
    console.log("----")
    const fetchAndSetEnvironmentId = async () => {
      // 1. 先尝试从 sessionStorage 获取
      const savedEnvId = sessionStorage.getItem('selectedEnvironmentId');
      const savedEnvName = sessionStorage.getItem('selectedEnvironmentName');

      // if (savedEnvId && savedEnvName) {
      //   setEnvironmentId(savedEnvId);
      //   // 注意：这里我们先不设置 accountCount，因为需要重新拉取账号列表（避免 stale data）
      //   console.log('从 sessionStorage 加载环境ID:', savedEnvId);
      // }

      const projectId = getSelectedProject();
      let finalEnvId = savedEnvId;
      let finalEnvName = savedEnvName;

      try {
        // 2. 如果没有缓存，或你想强制刷新（可选），就调用接口获取环境列表
        if (!savedEnvId || !savedEnvName) {
          console.log('从接口获取环境列表...');
          const envResponse = await GetListJsonEnvironment({ projectId });
          console.log('环境列表接口返回数据:', envResponse);

          const envList = envResponse?.data?.Data || [];
          const defaultEnv = envList.find((env: { IsDefault: boolean }) => env.IsDefault === true);
          const selectedEnv = defaultEnv || envList[0];

          if (selectedEnv) {
            finalEnvId = selectedEnv.Id;
            finalEnvName = selectedEnv.EnvironmentName;
            // setEnvironmentId(finalEnvId || '');
            sessionStorage.setItem('selectedEnvironmentId', finalEnvId || '');
            sessionStorage.setItem('selectedEnvironmentName', finalEnvName || '');

          } else {
            console.warn('环境列表为空，无法设置 environmentId');
            // setEnvironmentId('');
            return;
          }
        }

        // 3. 使用 finalEnvId 调用第二个接口：获取账号列表
        if (finalEnvId) {
          const accountResponse = await GetPageListJsonAgentAccountSecret({
            pageSize: 1000,
            pageIndex: 1,
            environmentId: finalEnvId,
          });

          const accountCount = accountResponse?.data?.Total || 0;
          console.log('账号数量:', accountCount);

          // 存入 sessionStorage
          sessionStorage.setItem('accountCount', String(accountCount));

          // 更新状态（用于传给 TopHead）
          setAccountCount(accountCount); 
        }
      } catch (error) {
        console.error('初始化环境或账号失败:', error);
        message.error('Failed to load environment or account list.');
      }
    };

    fetchAndSetEnvironmentId();
  }, []);

  const topList = [
    {
      label: 'Pass',
      value: defaultStats.SuccessCaseCount || 0,
      type: 'pass' as const,
    },
    {
      label: 'Fail',
      value: defaultStats.FailedCaseCount || 0,
      type: 'fail' as const,
    },
    {
      label: 'Request resolution',
      value: defaultStats.RequestResolutionCount || 0,
      type: 'pending' as const,
    },
  ];

  return (
    <div className="topHead">
      <div className="topList">
        {/* 饼图区域 */}
        <div className="chartItem">
          <div className="pieChartContainer">
            {/* 第一个饼图 - Pass rate */}
            <div className="pieChartWrapper">
              <div className="pieChartBox">
                <div
                  ref={passRateChartRef}
                  className="echarts-pie"
                  style={{ width: '60px', height: '60px' }}
                ></div>
              </div>
              <div className="pieText">
                <div className="pieLabel">Pass rate</div>
                <div className="pieValue">{passRate}%</div>
              </div>
            </div>

            {/* 第二个饼图 - Completed */}
            <div className="pieChartWrapper">
              <div className="pieChartBox">
                <div
                  ref={completedRateChartRef}
                  className="echarts-pie"
                  style={{ width: '60px', height: '60px' }}
                ></div>
              </div>
              <div className="pieText">
                <div className="pieLabel">Completed</div>
                <div className="pieValue">{completedRate}%</div>
              </div>
            </div>
          </div>
        </div>

        {/* 原有的三列 */}
        {topList.map((item) => (
          <div
            className="topItem"
            key={item.label}
            onClick={item.type ? () => handleClick(item.type) : undefined}
            style={{ cursor: item.type ? 'pointer' : 'default' }}
          >
            <div className="topVal">{item.label}</div>
            <div className="topName">
              <div className="topLabel"> {item.value}</div>
            </div>
          </div>
        ))}

        {/* 合并的右侧区域 */}
        <div className="combinedSection">
          {/* Environment & Account */}
          <div className="combinedItem envAccountItem" onClick={toggleEnvModal}>
            <div className="sectionLabel" style={{ marginTop: '5px' }}>Environment & Account </div>
            <div className="envSection">
              <SettingOutlined /> {selectedEnvironmentName}
              <span style={{ color: '#ccc', padding: '0 5px' }}>|</span>
              <span className="accountCount"> {(sessionStorage.accountCount || accountCount)}Accounts</span>
            </div>
          </div>
        </div>
      </div>

      {showDesc &&
        <div className='topDesc'>
          <div className="descTitle">Description</div>
          <div className="descInput">
            <TextArea
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Description"
              autoSize={{ minRows: 2, maxRows: 5 }}
            />
          </div>
          <div className='topBtn'>
            <div className='btnCancel' onClick={toggleDescription}>Cancel</div>
            <div className='btnConfirm' onClick={handleConfirm}>Comfirm</div>
          </div>
        </div>
      }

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