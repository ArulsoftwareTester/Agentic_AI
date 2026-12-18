import React, { useState, useEffect } from 'react';
import { Card, message, Spin, Empty } from 'antd';
import ReactECharts from 'echarts-for-react';
import { useNavigate } from 'react-router-dom';
import './ReportStep.less';
import { GetEntity, getBatchRunList, GetTesterTestStatistics, GetModuleTestCaseStatistics, GetProblemsResultTopTenStatistics } from '@/api/projectApi';

interface ReportStepProps {
  batchRunId: string;
}

// 定义后台返回的数据结构
interface ApiResponseData {
  ProjectId: string;
  ParallelRuntimeEnvironment: number;
  RetentionTime: number;
  EnvironmentId: string;
  TestingPhase: number;
  SiteRepleaseVersion: string;
  RunStatus: number;
  BaseVersion: number;
  BaseModifyTime: string;
  BaseModifierId: string;
  BaseCreateTime: string;
  BaseCreatorId: string;
  Id: string;
  Token: null | string;
  TestingPhaseName: string;
  URL: string;
}

// 定义批量运行统计数据接口
interface BatchRunStats {
  BatchRunId: string;
  TotalCaseCount: number;
  SuccessCaseCount: number;
  FailedCaseCount: number;
  SuccessRate: number;
  CreateTime: string;
  RequestResolutionCount: number;
}

// 定义测试人员统计数据接口
interface TesterStats {
  Tester: string;
  PassCount: number;
  FailCount: number;
  PassRate: number;
}

// 定义模块统计数据接口
interface ModuleStats {
  Module: string;
  TotalCount: number;
  FailCount: number;
}

// 定义问题统计数据接口
interface ProblemStats {
  problemsResult?: string;
  problemCategory?: string;
  problemsStatistic?: number;
  rank?: string; // 前端计算排名
  name?: string; // 前端使用 problemCategory 或 problemsResult 作为名称
  count?: number; // 前端使用 problemsStatistic 作为计数
  resolvedValue?: string; // 默认使用计数作为 resolvedValue
  problemId?: string; // 添加问题ID用于跳转
  batchRunId?: string; // 添加batchRunId用于跳转
  // environmentId?: string; // 添加environmentId用于跳转
}
// 问题排名映射
const rankMap: Record<number, string> = {
  0: 'Top1',
  1: 'Top2',
  2: 'Top3',
  3: 'Top4',
  4: 'Top5',
  5: 'Top6',
  6: 'Top7',
  7: 'Top8',
  8: 'Top9',
  9: 'Top10',
};

const ReportStep: React.FC<ReportStepProps> = ({ batchRunId }) => {
  const navigate = useNavigate();
  const [loading, setLoading] = useState(true);
  const [reportData, setReportData] = useState<ApiResponseData | null>(null);
  const [statsData, setStatsData] = useState<BatchRunStats | null>(null);
  const [testerStats, setTesterStats] = useState<TesterStats[]>([]);
  const [moduleStats, setModuleStats] = useState<ModuleStats[]>([]);
  const [problemStats, setProblemStats] = useState<ProblemStats[]>([]);
  const [fetchError, setFetchError] = useState<string | null>(null);
  // const [environmentId, setEnvironmentId] = useState<string | null>(null);


  // 获取报告数据
  useEffect(() => {
    if (!batchRunId) {
      message.error('Batch Run ID is missing');
      setLoading(false);
      return;
    }

    const fetchData = async () => {
      try {
        setLoading(true);
        setFetchError(null);
        console.log('Fetching data for batchRunId:', batchRunId);

        // 从sessionStorage获取environmentId
        const envId = sessionStorage.getItem('selectedEnvironmentId');
        // setEnvironmentId(envId);

        if (!envId) {
          console.warn('No environmentId found in sessionStorage');
        }

        // 初始化所有响应为null
        let entityResponse = null;
        let statsResponse = null;
        let testerResponse = null;
        let moduleResponse = null;
        let problemResponse = null;

        // 总是请求GetEntity和getBatchRunList
        try {
          entityResponse = await GetEntity({ id: batchRunId });
          console.log('GetEntity response:', entityResponse);
        } catch (err) {
          console.error('GetEntity error:', err);
        }

        try {
          statsResponse = await getBatchRunList({ batchRunId: batchRunId });
          console.log('getBatchRunList response:', statsResponse);
        } catch (err) {
          console.error('getBatchRunList error:', err);
        }

        // 只有当有environmentId时才请求其他接口
        if (envId) {
          try {
            testerResponse = await GetTesterTestStatistics({
              batchRunId: batchRunId,
              environmentId: envId
            });
            console.log('GetTesterTestStatistics response:', testerResponse);
          } catch (err) {
            console.error('GetTesterTestStatistics error:', err);
          }

          try {
            moduleResponse = await GetModuleTestCaseStatistics({
              batchRunId: batchRunId,
              environmentId: envId
            });
            console.log('GetModuleTestCaseStatistics response:', moduleResponse);
          } catch (err) {
            console.error('GetModuleTestCaseStatistics error:', err);
          }

          try {
            problemResponse = await GetProblemsResultTopTenStatistics({
              batchRunId: batchRunId,
              environmentId: envId
            });
            console.log('GetProblemsResultTopTenStatistics response:', problemResponse);
          } catch (err) {
            console.error('GetProblemsResultTopTenStatistics error:', err);
          }
        }

        // 处理实体数据 - 如果失败，设置默认值
        if (entityResponse && entityResponse.data.Tag === 1 && entityResponse.data.Data) {
          setReportData(entityResponse.data.Data);
        }
        // 处理统计数据 - 如果失败，设置默认值
        if (statsResponse && statsResponse.data.Tag === 1 && statsResponse.data.Data && statsResponse.data.Data.length > 0) {
          const stats = statsResponse.data.Data[0];
          if (stats) {
            setStatsData(stats);
          } else {
            console.warn('No stats data found, using default');
            setStatsData({
              BatchRunId: batchRunId || '0',
              TotalCaseCount: 0,
              SuccessCaseCount: 0,
              FailedCaseCount: 0,
              SuccessRate: 0,
              CreateTime: new Date().toISOString(),
              RequestResolutionCount: 0
            });
          }
        } else {
          console.warn('No stats data available, using default');
          setStatsData({
            BatchRunId: batchRunId || '0',
            TotalCaseCount: 0,
            SuccessCaseCount: 0,
            FailedCaseCount: 0,
            SuccessRate: 0,
            CreateTime: new Date().toISOString(),
            RequestResolutionCount: 0
          });
        }

        // 处理测试人员统计数据 - 如果失败或没有数据，设置空数组
        if (testerResponse && testerResponse.data.Tag === 1 && testerResponse.data.Data) {
          const testers = testerResponse.data.Data || [];
          setTesterStats(testers);
          console.log('Tester stats:', testers);
        } else {
          console.warn('No tester data available, using empty array');
          setTesterStats([]);
        }

        // 处理模块统计数据 - 如果失败或没有数据，设置空数组
        if (moduleResponse && moduleResponse.data.Tag === 1 && moduleResponse.data.Data) {
          const modules = moduleResponse.data.Data || [];
          setModuleStats(modules);
          console.log('Module stats:', modules);
        } else {
          console.warn('No module data available, using empty array');
          setModuleStats([]);
        }

        // 处理问题统计数据 - 如果失败或没有数据，设置空数组
        if (problemResponse && problemResponse.data.Tag === 1 && problemResponse.data.Data) {
          const problems = problemResponse.data.Data || [];

          // 转换问题数据格式，添加排名和名称
          const formattedProblems = problems.map((item: any, index: number) => ({
            // 保留原始数据
            problemsResult: item.ProblemsResult,
            problemCategory: item.ProblemCategory,
            problemsStatistic: item.ProblemsStatistic,

            // 前端显示使用的字段
            rank: rankMap[index] || `Top${index + 1}`,
            name: item.ProblemCategory || item.ProblemsResult || 'Unknown Problem', // 使用 ProblemCategory 作为名称
            count: item.ProblemsStatistic || 0, // 使用 ProblemsStatistic 作为计数
            resolvedValue: (item.ProblemsStatistic || 0).toString(),

            // 添加跳转需要的参数
            problemId: `problem-${index}`, // 后端没有返回id，使用索引作为临时id
            batchRunId: batchRunId,
            // environmentId: envId
          }));

          setProblemStats(formattedProblems);
          console.log('Problem stats:', formattedProblems);
        } else {
          console.log('No problem data available, using empty array');
          setProblemStats([]);
        }

      } catch (error: any) {
        console.error('Fetch data error:', error);
        setFetchError(error?.message || 'An error occurred while fetching data');
        // 设置默认数据，确保UI能显示
        setStatsData({
          BatchRunId: batchRunId || '0',
          TotalCaseCount: 0,
          SuccessCaseCount: 0,
          FailedCaseCount: 0,
          SuccessRate: 0,
          CreateTime: new Date().toISOString(),
          RequestResolutionCount: 0
        });
        setTesterStats([]);
        setModuleStats([]);
        setProblemStats([]);
      } finally {
        setLoading(false);
      }
    };

    fetchData();
  }, [batchRunId]);

  // 格式化时间
  const formatTime = (timeStr: string) => {
    if (!timeStr) return '';
    const date = new Date(timeStr);
    return `${date.getFullYear()}.${String(date.getMonth() + 1).padStart(2, '0')}.${String(date.getDate()).padStart(2, '0')} ${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}`;
  };

  // 获取并行运行环境描述
  const getParallelRuntimeDescription = (value: number) => {
    const descriptions: Record<number, string> = {
      1: '1 (Slowest)',
      2: '2 (Slow)',
      3: '3 (Medium)',
      4: '4 (Fast)',
      5: '5 (Fastest)',
    };
    return descriptions[value] || `${value} (Custom)`;
  };

  // 获取保留时间描述
  const getRetentionTimeDescription = (days: number) => {
    return `${days} Day${days > 1 ? 's' : ''}`;
  };

  // 处理Requested resolution点击跳转
  const handleResolutionClick = (problem: ProblemStats) => {
      const envId = sessionStorage.getItem('selectedEnvironmentId');
    // 构建跳转参数
    const params = new URLSearchParams({
      batchRunId: problem.batchRunId || batchRunId,
      environmentId: envId || '',
      problemCategory: problem.problemCategory || '',
      
    });

    // 跳转到problemsSummary页面
    navigate(`/problemsSummary?${params.toString()}`);
  };

  const onTestersChartClick = (params: any) => {
    // 只处理柱状图的点击（系列名为 'Passed' 或 'Failed'）
    if (params.componentType === 'series' && (params.seriesName === 'Passed' || params.seriesName === 'Failed')) {
      if (params.seriesName === 'Passed') {
        handlePassedClick(); // 直接调用 Passed 跳转
      } else if (params.seriesName === 'Failed') {
        handleFailedClick(); // 直接调用 Failed 跳转
      }
    }
  };

  const renderTestersChart = () => {
    return (
      <ReactECharts
        option={getTestersOption()}
        style={{ height: '100%', width: '100%' }}
        onEvents={{
          'click': onTestersChartClick
        }}
      />
    );
  };

  // 饼图配置（使用API返回的统计数据）
  const getPieOption = () => {
    if (!statsData) {
      // 如果没有数据，返回默认配置
      return {
        title: {
          text: 'Pass rate\n0%',
          left: 'center',
          top: 'center',
          textStyle: {
            fontSize: 16,
            fontWeight: 'bold',
            color: '#404040',
            lineHeight: 22,
          },
        },
        series: [
          {
            type: 'pie',
            radius: ['65%', '85%'],
            avoidLabelOverlap: false,
            silent: true,
            itemStyle: {
              borderColor: '#fff',
              borderWidth: 2,
            },
            label: {
              show: false,
            },
            emphasis: {
              disabled: true,
            },
            color: ['#B3E09C', '#FAB5B5'],
            data: [
              { value: 0, name: 'Passed' },
              { value: 0, name: 'Failed' },
            ],
          },
        ],
      };
    }

    const passRate = statsData.SuccessRate.toFixed(1);

    return {
      title: {
        text: `Pass rate\n${passRate}%`,
        left: 'center',
        top: 'center',
        textStyle: {
          fontSize: 16,
          fontWeight: 'bold',
          color: '#404040',
          lineHeight: 22,
        },
      },
      series: [
        {
          type: 'pie',
          radius: ['65%', '85%'],
          avoidLabelOverlap: false,
          silent: true,
          itemStyle: {
            borderColor: '#fff',
            borderWidth: 2,
          },
          label: {
            show: false,
          },
          emphasis: {
            disabled: true,
          },
          color: ['#B3E09C', '#FAB5B5'],
          data: [
            { value: statsData.SuccessCaseCount, name: 'Passed' },
            { value: statsData.FailedCaseCount, name: 'Failed' },
          ],
        },
      ],
    };
  };

  // 测试人员分析柱状图（使用API返回的统计数据）
  const getTestersOption = () => {
    if (!testerStats || testerStats.length === 0) {
      // 如果没有数据，返回带提示的配置
      return {
        title: {
          text: '暂无测试人员数据',
          left: 'center',
          top: 'center',
          textStyle: {
            fontSize: 14,
            color: '#999'
          }
        },
        xAxis: {
          type: 'category',
          data: ['暂无数据'],
          axisLine: {
            lineStyle: {
              color: '#D8D8D8'
            }
          }
        },
        yAxis: [
          {
            type: 'value',
            name: 'Test Cases',
            show: true,
            axisLine: {
              lineStyle: {
                color: '#D8D8D8'
              }
            },
            axisLabel: {
              color: '#666',
              fontSize: 12
            },
            splitLine: {
              lineStyle: {
                color: '#F0F0F0',
                type: 'dashed'
              }
            }
          },
          {
            type: 'value',
            name: 'Pass Rate %',
            min: 0,
            max: 100,
            show: true,
            axisLine: {
              lineStyle: {
                color: '#D8D8D8'
              }
            },
            axisLabel: {
              color: '#666',
              fontSize: 12,
              formatter: '{value}%'
            },
            splitLine: {
              show: false
            }
          }
        ],
        series: [
          {
            name: 'Passed',
            type: 'bar',
            data: [0],
            itemStyle: {
              color: '#B3E09C'
            },
            barWidth: '25%'
          },
          {
            name: 'Failed',
            type: 'bar',
            data: [0],
            itemStyle: {
              color: '#FAB5B5'
            },
            barWidth: '25%'
          },
          {
            name: 'Pass Rate',
            type: 'line',
            yAxisIndex: 1,
            data: [0],
            itemStyle: {
              color: '#006BD3'
            },
            symbol: 'circle',
            symbolSize: 8,
            lineStyle: {
              width: 3
            }
          }
        ]
      };
    }

    // 提取测试人员名称
    const testerNames = testerStats.map(t => `Tester ${t.Tester}`);

    // 提取通过和失败数量
    const passedData = testerStats.map(t => t.PassCount);
    const failedData = testerStats.map(t => t.FailCount);

    // 提取通过率（转换为百分比）
    const passRateData = testerStats.map(t => (t.PassRate * 100).toFixed(1));

    return {
      tooltip: {
        trigger: 'axis',
        axisPointer: {
          type: 'shadow'
        },
        formatter: function (params: any) {
          let result = params[0].name + '<br/>';
          for (let i = 0; i < params.length; i++) {
            if (params[i].seriesName === 'Pass Rate') {
              result += params[i].marker + ' ' + params[i].seriesName + ': ' + params[i].value + '%<br/>';
            } else {
              result += params[i].marker + ' ' + params[i].seriesName + ': ' + params[i].value + '<br/>';
            }
          }
          return result;
        }
      },
      legend: {
        data: ['Passed', 'Failed', 'Pass Rate'],
        top: 10,
        textStyle: {
          fontSize: 12
        }
      },
      grid: {
        left: '10%',
        right: '10%',
        top: '20%',
        bottom: '15%',
      },
      xAxis: {
        type: 'category',
        data: testerNames,
        axisLine: {
          lineStyle: {
            color: '#D8D8D8'
          }
        },
        axisLabel: {
          color: '#666',
          fontSize: 12
        }
      },
      yAxis: [
        {
          type: 'value',
          name: 'Test Cases',
          axisLine: {
            lineStyle: {
              color: '#D8D8D8'
            }
          },
          axisLabel: {
            color: '#666',
            fontSize: 12
          },
          splitLine: {
            lineStyle: {
              color: '#F0F0F0',
              type: 'dashed'
            }
          }
        },
        {
          type: 'value',
          name: 'Pass Rate %',
          min: 0,
          max: 100,
          axisLine: {
            lineStyle: {
              color: '#D8D8D8'
            }
          },
          axisLabel: {
            color: '#666',
            fontSize: 12,
            formatter: '{value}%'
          },
          splitLine: {
            show: false
          }
        }
      ],
      series: [
        {
          name: 'Passed',
          type: 'bar',
          data: passedData,
          itemStyle: {
            color: '#B3E09C'
          },
          barWidth: '25%'
        },
        {
          name: 'Failed',
          type: 'bar',
          data: failedData,
          itemStyle: {
            color: '#FAB5B5'
          },
          barWidth: '25%'
        },
        {
          name: 'Pass Rate',
          type: 'line',
          yAxisIndex: 1,
          data: passRateData,
          itemStyle: {
            color: '#006BD3'
          },
          symbol: 'circle',
          symbolSize: 8,
          lineStyle: {
            width: 3
          }
        }
      ]
    };
  };

  // 模块分析柱状图（使用API返回的统计数据）
  const getModulesOption = () => {
    if (!moduleStats || moduleStats.length === 0) {
      // 如果没有数据，返回带提示的配置
      return {
        title: {
          text: '暂无模块数据',
          left: 'center',
          top: 'center',
          textStyle: {
            fontSize: 14,
            color: '#999'
          }
        },
        xAxis: {
          type: 'category',
          data: ['暂无数据'],
          axisLine: {
            lineStyle: {
              color: '#D8D8D8'
            }
          }
        },
        yAxis: {
          type: 'value',
          name: 'Test Cases',
          show: true,
          axisLine: {
            lineStyle: {
              color: '#D8D8D8'
            }
          },
          axisLabel: {
            color: '#666',
            fontSize: 12
          },
          splitLine: {
            lineStyle: {
              color: '#F0F0F0',
              type: 'dashed'
            }
          }
        },
        series: [
          {
            name: 'Total Cases',
            type: 'bar',
            data: [0],
            itemStyle: {
              color: '#4C9AFF'
            },
            barWidth: '35%'
          },
          {
            name: 'Failed Cases',
            type: 'bar',
            data: [0],
            itemStyle: {
              color: '#FAB5B5'
            },
            barWidth: '35%'
          }
        ]
      };
    }

    // 提取模块名称
    const moduleNames = moduleStats.map(m => m.Module);

    // 提取总数和失败数
    const totalData = moduleStats.map(m => m.TotalCount);
    const failedData = moduleStats.map(m => m.FailCount);

    return {
      tooltip: {
        trigger: 'axis',
        axisPointer: {
          type: 'shadow'
        },
        formatter: function (params: any) {
          let result = params[0].name + '<br/>';
          for (let i = 0; i < params.length; i++) {
            result += params[i].marker + ' ' + params[i].seriesName + ': ' + params[i].value + '<br/>';
          }
          return result;
        }
      },
      legend: {
        data: ['Total Cases', 'Failed Cases'],
        top: 10,
        textStyle: {
          fontSize: 12
        }
      },
      grid: {
        left: '12%',
        right: '8%',
        top: '20%',
        bottom: '15%',
      },
      xAxis: {
        type: 'category',
        data: moduleNames,
        axisLine: {
          lineStyle: {
            color: '#D8D8D8'
          }
        },
        axisLabel: {
          color: '#666',
          fontSize: 12,
          interval: 0,
          rotate: moduleNames.length > 4 ? 15 : 0 // 如果模块太多，稍微旋转标签
        }
      },
      yAxis: {
        type: 'value',
        name: 'Test Cases',
        axisLine: {
          lineStyle: {
            color: '#D8D8D8'
          }
        },
        axisLabel: {
          color: '#666',
          fontSize: 12
        },
        splitLine: {
          lineStyle: {
            color: '#F0F0F0',
            type: 'dashed'
          }
        }
      },
      series: [
        {
          name: 'Total Cases',
          type: 'bar',
          data: totalData,
          itemStyle: {
            color: '#4C9AFF'
          },
          barWidth: '35%'
        },
        {
          name: 'Failed Cases',
          type: 'bar',
          data: failedData,
          itemStyle: {
            color: '#FAB5B5'
          },
          barWidth: '35%'
        }
      ]
    };
  };

  // 获取问题数据（使用API返回的统计数据）
  const getProblemData = (): ProblemStats[] => {
    if (!problemStats || problemStats.length === 0) {
      // 如果没有数据，返回10条空数据
      const emptyProblems: ProblemStats[] = [];
      for (let i = 0; i < 10; i++) {
        emptyProblems.push({
          rank: rankMap[i] || `Top${i + 1}`,
          name: 'No data',
          count: 0,
          resolvedValue: '0',
          problemId: `empty-${i}`,
          batchRunId: batchRunId,
          // environmentId: environmentId
        });
      }
      return emptyProblems;
    }
    return problemStats;
  };

  // 计算柱状图最大宽度对应的数值
  const getMaxValue = (): number => {
    const problemData = getProblemData();
    if (problemData.length === 0) return 20;

    // 过滤掉 undefined 的值，并确保所有值都是数字
    const validCounts = problemData
      .map(item => item.count)
      .filter((count): count is number => count !== undefined && count !== null);

    if (validCounts.length === 0) return 20;
    return Math.max(...validCounts, 20);
  };

  if (loading) {
    return (
      <div className="container" style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', minHeight: '400px' }}>
        <Spin size="large" tip="Loading report data..." />
      </div>
    );
  }

  if (!reportData && fetchError) {
    return (
      <div className="container" style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', minHeight: '400px' }}>
        <div>
          <Empty description="Failed to load report data" />
          <p style={{ color: '#ff4d4f', marginTop: '10px' }}>{fetchError}</p>
        </div>
      </div>
    );
  }

  // 处理点击 Passed 跳转
  const handlePassedClick = () => {
    // 跳转到第三步，并传递 statusParam=1 (Passed)
    navigate(`/runpass`, {
      state: {
        batchRunId: batchRunId,
        targetStep: 2, // 第三步的索引是2
        filterStatus: 'pass',
        fromReport: true
      }
    });
  };

  // 处理点击 Failed 跳转
  const handleFailedClick = () => {
    // 跳转到第三步，并传递 statusParam=2 (Failed)
    navigate(`/runpass`, {
      state: {
        batchRunId: batchRunId,
        targetStep: 2, // 第三步的索引是2
        filterStatus: 'fail',
        fromReport: true
      }
    });
  };

  // 即使reportData为null，我们也使用默认值，所以这里可以安全地使用reportData
  const displayReportData = reportData || {
    ProjectId: 0,
    ParallelRuntimeEnvironment: 3,
    RetentionTime: 30,
    EnvironmentId: 0,
    TestingPhase: 0,
    SiteRepleaseVersion: '',
    RunStatus: 0,
    BaseVersion: 0,
    BaseModifyTime: '',
    BaseModifierId: 0,
    BaseCreateTime: new Date().toISOString(),
    BaseCreatorId: 0,
    Id: batchRunId,
    Token: null,
    TestingPhaseName: '',
    URL: ''
  };

  const displayProblemData = getProblemData();
  const maxValue = getMaxValue();
  const hasTesterData = testerStats && testerStats.length > 0;
  const hasModuleData = moduleStats && moduleStats.length > 0;
  const hasProblemData = problemStats && problemStats.length > 0;

  return (
    <div className="container">
      <div className="report-header">
        <div className='header-title'>
          <h2>Report</h2>
        </div>

        <div className="top-header">
          <div className='header-item'>
            <h3 className='item-font'>Testing Run Time</h3>
            <div className='item-time'>{formatTime(displayReportData.BaseCreateTime)}</div>
          </div>

          <div className='header-item'>
            <h3 className='item-font'>Testing Phase</h3>
            <div className='item-time'>{displayReportData.TestingPhaseName}</div>
          </div>

          <div className='header-item'>
            <h3 className='item-font'>Testing Environment</h3>
            <div className='item-time'>{displayReportData.URL}</div>
            {/* <div className='item-time' style={{ color: '#ADAFAF' }}>Environment ID: {displayReportData.EnvironmentId}</div> */}
          </div>

          <div className='header-item'>
            <h3 className='item-font'>Site Release Version</h3>
            <div className='item-time'>{displayReportData.SiteRepleaseVersion || 'N/A'}</div>
          </div>

          <div className='header-item'>
            <h3 className='item-font'>Parallel Runtime Environment</h3>
            <div className='item-time'>{getParallelRuntimeDescription(displayReportData.ParallelRuntimeEnvironment)}</div>
          </div>

          <div className='header-item'>
            <h3 className='item-font'>Retention time</h3>
            <div className='item-time'>{getRetentionTimeDescription(displayReportData.RetentionTime)}</div>
          </div>
        </div>
      </div>

      <Card className="report-card" style={{ marginBottom: '100px' }}>
        <div className="report-content" style={{ paddingBottom: '100px' }}>
          <div className="charts-container">
            {/* 第一行 */}
            <div className="charts-row">
              {/* 左侧区域：Total 和 饼图 */}
              <div className="chart-section left-top-section">
                <div className="section-title">
                  Total
                </div>
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', height: '100%', padding: '0 20px' }}>
                  <div className="total-number-wrapper">
                    <div className="total-label">Total</div>
                    <div className="total-number">{statsData?.TotalCaseCount || 0}</div>
                  </div>

                  <div className="divider"></div>

                  <div className='echarts'>
                    <ReactECharts
                      option={getPieOption()}
                      style={{ height: '260px', width: '260px' }}
                    />
                  </div>

                  <div className="chart-details">
                    <div className="detail-item clickable"
                      style={{ cursor: 'pointer' }}
                      onClick={handlePassedClick}>
                      <div className="detail-color" style={{ backgroundColor: '#B3E09C' }}></div>
                      <div className="detail-text">
                        <div className="detail-label">Passed</div>
                        <div className="detail-value">{statsData?.SuccessCaseCount || 0}</div>
                        <div>View cases</div>
                      </div>
                    </div>
                    <div className="detail-item clickable"
                      style={{ cursor: 'pointer' }}
                      onClick={handleFailedClick}>
                      <div className="detail-color" style={{ backgroundColor: '#FAB5B5' }}></div>
                      <div className="detail-text">
                        <div className="detail-label">Failed</div>
                        <div className="detail-value">{statsData?.FailedCaseCount || 0}</div>
                        <div>View cases</div>
                      </div>
                    </div>
                  </div>
                </div>
              </div>

              {/* 右侧区域：Analysis by Testers */}
              <div className="chart-section right-top-section">
                <div className="section-title">
                  Analysis by Testers
                  {!hasTesterData && <span style={{ fontSize: '12px', color: '#999', marginLeft: '10px' }}>(暂无数据)</span>}
                </div>
                <div className="chart-container-medium">
                  {hasTesterData ? (
                    renderTestersChart()
                  ) : (
                    <ReactECharts
                      option={getTestersOption()}
                      style={{ height: '100%', width: '100%' }}
                    />
                  )}
                </div>
              </div>
            </div>

            {/* 第二行 */}
            <div className="charts-row">
              {/* 左侧区域：Analysis by Modules */}
              <div className="chart-section left-bottom-section">
                <div className="section-title">
                  Analysis by Modules
                  {!hasModuleData && <span style={{ fontSize: '12px', color: '#999', marginLeft: '10px' }}>(暂无数据)</span>}
                </div>
                <div className="chart-container-medium">
                  <ReactECharts
                    option={getModulesOption()}
                    style={{ height: '100%', width: '100%' }}
                  />
                </div>
              </div>

              {/* 右侧区域：Problems Summary - 自定义柱状图方案 */}
              <div className="chart-section right-bottom-section">
                <div className="section-title">
                  Issues Summary
                  {!hasProblemData && <span style={{ fontSize: '12px', color: '#999', marginLeft: '10px' }}>(暂无数据)</span>}
                </div>
                <div className="problems-full-container">
                  {/* 左侧排名 */}
                  <div className="problems-ranks-side">
                    {displayProblemData.map((item, index) => (
                      <div key={index} className="rank-item">
                        {item.rank}
                      </div>
                    ))}
                  </div>

                  {/* 中间：自定义柱状图和数值 */}
                  <div className="problems-custom-chart">
                    {displayProblemData.map((item, index) => {
                      const count = item.count ?? 0;
                      const width = maxValue > 0 ? `${(count / maxValue) * 100}%` : '0%';

                      return (
                        <div key={index} className="chart-bar-container">
                          <div
                            className="chart-bar"
                            style={{
                              width: width,
                              backgroundColor: count > 0 ? '#9FCEFF' : '#E8E8E8',
                              borderRadius: '0 4px 4px 0',
                              opacity: count > 0 ? 1 : 0.5
                            }}
                          >
                            {/* 数值显示在柱状图右侧外部 */}
                            {count > 0 && <div className="bar-value">{count}</div>}
                          </div>
                          <div style={{ marginLeft: '15px' }}> {item.name} </div>
                        </div>
                      );
                    })}
                  </div>

                  {/* 右侧：问题描述（没有 Requested resolution） */}
                  <div className="problems-content-side">
                    {displayProblemData.map((item, index) => (
                      <div
                        key={index}
                        className="problem-item"
                        onClick={() => handleResolutionClick(item)}
                      // style={{ cursor: item.count > 0 ? 'pointer' : 'default' }}
                      >
                        {/* <div
                          className="problem-name"
                          style={{
                            color: item.count === 0 ? '#999' : 'inherit'
                          }}
                        >
                          {item.name}
                        </div> */}
                        <div
                          className="problem-resolution"

                        style={{
                          cursor: "pointer",
                          opacity:1
                        }}
                        >
                          <span className="resolution-label">
                            {item.resolvedValue} Requested resolution
                          </span>
                        </div>
                      </div>


                    ))}

                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </Card>
    </div>
  );
};

export default ReportStep;