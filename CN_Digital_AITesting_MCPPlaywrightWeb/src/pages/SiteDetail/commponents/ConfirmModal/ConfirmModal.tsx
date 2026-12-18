import React, { useState, useEffect } from 'react';
import { Tag, Spin, message } from 'antd';
import {
  ExclamationCircleOutlined,
  LoadingOutlined
} from '@ant-design/icons';
import styles from './ConfirmModal.module.less';

import arrowRightIcon from '../../../../assets/icon/createRight.png';
import { GetCaseArchiveByCaseTempId, OptimizePostTestCaseToAIAgent } from '@/api/projectApi';
import applyIcon from '../../../../assets/icon/apply.png';
import aiIcon from '../../../../assets/icon/ai.png';

interface TestCase {
  Id?: string;
  TestId?: string;
  TestName?: string;
  Module?: string;
  Priority?: number;
  TestCaseDetail?: string;
  ExpectedResult?: string;
  TestPhase?: string;
  testName?: string;
  testSteps?: string;
  Preconditions?: string;
  Role?: string;
}

interface CaseArchiveData {
  ProjectId?: string | null;
  FileUploadId?: string | null;
  TestId?: string;
  TestName?: string;
  TestCaseDetail?: string;
  Module?: string;
  Priority?: number;
  Status?: string;
  ExpectedResult?: string;
  Preconditions?: string | null;
  RoleId?: string;
  MD5?: string | null;
  OptimizeBatchLogId?: number;
  BaseVersion?: number | null;
  BaseModifyTime?: string | null;
  BaseModifierId?: number | null;
  BaseCreateTime?: string | null;
  BaseCreatorId?: number | null;
  Id?: string;
  Token?: string | null;
  Role?: string;
}

interface OptimizeInsightData {
  CaseTempId?: number | string;
  OptimizeBatchLogId?: number;
  Problem?: string;
  Optimization?: string;
  BaseVersion?: number;
  BaseModifyTime?: string;
  BaseModifierId?: number;
  BaseCreateTime?: string;
  BaseCreatorId?: number;
  Id?: string;
  Token?: string | null;
}

// 新增接口：优化接口返回的数据结构
interface OptimizedCaseData {
  TestId?: string;
  TestName?: string;
  Module?: string;
  Priority?: number;
  Preconditions?: string;
  Role?: string;
  TestCaseDetail?: string; // 对应Test Steps
  ExpectedResult?: string;
}

interface OptimizeResponseData {
  Total: number;
  Data?: {
    CaseTempId: string;
    CaseTemps: Array<{
      TestCaseDetail: string;
    }>;
    OptimizeInsight: {
      Problem: string;
      Optimization: string;
    };
  };
  Tag: number;
  Message: string;
  Description: string | null;
}

interface ConfirmModalUpdateProps {
  visible: boolean;
  onCancel: () => void;
  caseTempId?: string;
  pageSource?: 'main' | 'other';
  originalTestCaseData?: TestCase;
  onSaveData?: (data: any) => Promise<boolean>;
}

const ConfirmModalUpdate: React.FC<ConfirmModalUpdateProps> = ({
  visible,
  onCancel,
  caseTempId,
  pageSource = 'other',
  originalTestCaseData,
  onSaveData
}) => {
  // 状态管理
  const [caseArchiveData, setCaseArchiveData] = useState<CaseArchiveData | null>(null);
  const [optimizedCaseData, setOptimizedCaseData] = useState<OptimizedCaseData | null>(null);
  const [optimizeInsightData, setOptimizeInsightData] = useState<OptimizeInsightData | null>(null);
  const [isLoadingCaseArchive, setIsLoadingCaseArchive] = useState(false);
  const [rightLoading, setRightLoading] = useState(false);
  const [hasOptimizedData, setHasOptimizedData] = useState(false);
  const [optimizeResponseData, setOptimizeResponseData] = useState<OptimizeResponseData | null>(null);
  // const [isReoptimizing, setIsReoptimizing] = useState(false);


  // 当modal可见时，加载数据
  useEffect(() => {
    const loadData = async () => {
      if (!visible) return;

      if (pageSource === 'main') {
        setIsLoadingCaseArchive(true);

        await new Promise(resolve => setTimeout(resolve, 3000));

        try {
          // 情况1: 使用原始数据作为左侧显示
          if (originalTestCaseData) {
            console.log('使用主页面传递的原始数据:', originalTestCaseData);
            setCaseArchiveData(convertTestCaseToCaseArchive(originalTestCaseData));
          }

          // 情况2: 如果有caseTempId，尝试获取CaseArchive数据
          if (caseTempId && caseTempId !== '0' && caseTempId !== 'null' && caseTempId !== '') {
            console.log('正在获取CaseArchive数据，caseTempId:', caseTempId);
            const response = await GetCaseArchiveByCaseTempId({
              caseTempId: caseTempId
            });

            console.log('CaseArchive API响应:', response);
            setTimeout(() => {
              const responseData = response.data.Data;

              // 存储 OptimizeInsight 数据
              if (responseData && responseData.OptimizeInsight) {
                setOptimizeInsightData(responseData.OptimizeInsight);
                console.log('获取到OptimizeInsight数据:', responseData.OptimizeInsight);
              } else {
                console.log('未获取到OptimizeInsight数据');
                setOptimizeInsightData(null);
              }

              // 如果接口返回了 CaseArchive 数据，使用接口数据
              if (responseData && responseData.CaseArchive) {
                setCaseArchiveData(responseData.CaseArchive);
                console.log('使用接口返回的CaseArchive数据');
              }

            }, 1000);


          }
        } catch (error) {
          console.error('获取CaseArchive数据失败:', error);
          message.error('获取CaseArchive数据失败');

          // 出错时，使用原始数据
          if (originalTestCaseData) {
            setCaseArchiveData(convertTestCaseToCaseArchive(originalTestCaseData));
            console.log('接口出错，使用原始数据作为回退');
          }
          setOptimizeInsightData(null);
        } finally {
          setIsLoadingCaseArchive(false);
        }

        // 如果还没有加载过优化数据，开始加载右侧数据
        if (!hasOptimizedData && caseTempId) {
          await loadOptimizedData(caseTempId);
        }
      }
    };

    loadData();
  }, [visible, caseTempId, pageSource, originalTestCaseData]);

  // 当modal关闭时清空数据
  useEffect(() => {
    if (!visible) {
      setCaseArchiveData(null);
      setOptimizedCaseData(null);
      setOptimizeInsightData(null);
      setHasOptimizedData(false);
      setOptimizeResponseData(null);
    }
  }, [visible]);

  // 加载优化数据的函数
  const loadOptimizedData = async (testCaseId: string) => {
    setRightLoading(true);
    setHasOptimizedData(true);

    try {
      console.log('开始调用优化接口，testCaseId:', testCaseId);

      // 调用优化接口
      const res = await OptimizePostTestCaseToAIAgent({ Id: testCaseId });

      console.log('优化接口响应:', res);
      setOptimizeResponseData(res.data);

      if (res.data && res.data.Tag === 1) {
        message.success(res.data.Message || '优化成功');

        // 处理优化返回的数据
        if (res.data.Data) {
          // 提取优化后的TestCaseDetail（对应Test Steps）
          const optimizedSteps = res.data.Data.CaseTemps?.[0]?.TestCaseDetail || '';

          // 创建优化后的数据对象
          const optimizedData: OptimizedCaseData = {
            // 使用左侧的基础信息
            TestId: caseArchiveData?.TestId || originalTestCaseData?.TestId || '',
            TestName: caseArchiveData?.TestName || originalTestCaseData?.TestName || '',
            Module: caseArchiveData?.Module || originalTestCaseData?.Module || '',
            Priority: caseArchiveData?.Priority || originalTestCaseData?.Priority || 0,
            Preconditions:
              caseArchiveData?.Preconditions ||
              originalTestCaseData?.Preconditions ||
              (originalTestCaseData as any)?.preconditions || // 兼容小写
              '',
            Role: caseArchiveData?.Role || originalTestCaseData?.Role || '',
            // 使用优化后的TestCaseDetail作为Test Steps
            TestCaseDetail: optimizedSteps,
            // ExpectedResult可以使用原来的或者根据需求处理
            ExpectedResult: caseArchiveData?.ExpectedResult || originalTestCaseData?.ExpectedResult || ''
          };

          console.log('设置优化后的测试用例数据:', optimizedData);
          setOptimizedCaseData(optimizedData);

          // 如果有OptimizeInsight数据，更新它
          if (res.data.Data.OptimizeInsight) {
            setOptimizeInsightData(res.data.Data.OptimizeInsight);
          }
        }
      } else {
        // message.error(res.data?.Message || '优化失败');
        // 即使失败，也显示一些模拟数据用于演示
        const mockOptimizedData = generateMockOptimizedData(caseArchiveData || originalTestCaseData);
        setOptimizedCaseData(mockOptimizedData);
      }
    } catch (error) {
      console.error('调用优化接口失败:', error);
      // message.error('优化处理失败，请重试');
      // 出错时显示模拟数据
      const mockOptimizedData = generateMockOptimizedData(caseArchiveData || originalTestCaseData);
      setOptimizedCaseData(mockOptimizedData);
    } finally {
      setRightLoading(false);
    }
  };

  // 重新优化的函数
  // const handleReoptimize = async () => {
  //   if (!caseTempId) return;

  //   setIsReoptimizing(true);
  //   setRightLoading(true);

  //   try {
  //     console.log('重新优化，caseTempId:', caseTempId);

  //     // 调用优化接口
  //     const res = await OptimizePostTestCaseToAIAgent({ Id: caseTempId });

  //     console.log('重新优化接口响应:', res);
  //     setOptimizeResponseData(res.data);

  //     if (res.data && res.data.Tag === 1) {
  //       message.success(res.data.Message || '重新优化成功');

  //       // 处理优化返回的数据
  //       if (res.data.Data) {
  //         const optimizedSteps = res.data.Data.CaseTemps?.[0]?.TestCaseDetail || '';

  //         const optimizedData: OptimizedCaseData = {
  //           TestId: caseArchiveData?.TestId || originalTestCaseData?.TestId || '',
  //           TestName: caseArchiveData?.TestName || originalTestCaseData?.TestName || '',
  //           Module: caseArchiveData?.Module || originalTestCaseData?.Module || '',
  //           Priority: caseArchiveData?.Priority || originalTestCaseData?.Priority || 0,
  //           Preconditions: caseArchiveData?.Preconditions || originalTestCaseData?.Preconditions || '',
  //           Role: caseArchiveData?.Role || originalTestCaseData?.Role || '',
  //           TestCaseDetail: optimizedSteps,
  //           ExpectedResult: caseArchiveData?.ExpectedResult || originalTestCaseData?.ExpectedResult || ''
  //         };

  //         setOptimizedCaseData(optimizedData);

  //         if (res.data.Data.OptimizeInsight) {
  //           setOptimizeInsightData(res.data.Data.OptimizeInsight);
  //         }
  //       }
  //     } else {
  //       message.error(res.data?.Message || '重新优化失败');
  //     }
  //   } catch (error) {
  //     console.error('重新优化失败:', error);
  //     message.error('重新优化失败，请重试');
  //   } finally {
  //     setIsReoptimizing(false);
  //     setRightLoading(false);
  //   }
  // };

  // 生成模拟优化数据
  const generateMockOptimizedData = (originalData: any): OptimizedCaseData => {
    if (!originalData) {
      return {
        TestId: '',
        TestName: '',
        Module: '',
        Priority: 0,
        Preconditions: '',
        Role: '',
        TestCaseDetail: '',
        ExpectedResult: ''
      };
    }

    return {
      // 保持左侧的基础信息不变
      TestId: originalData.TestId || originalData.Id || '',
      TestName: originalData.TestName || originalData.testName || '',
      Module: originalData.Module || '',
      Priority: originalData.Priority || 0,
      Preconditions: originalData.Preconditions || '',
      Role: originalData.Role || '',
      // 模拟优化后的Test Steps
      TestCaseDetail: originalData.TestCaseDetail || originalData.testSteps ?
        `${originalData.TestCaseDetail || originalData.testSteps}` : '',
      // 模拟优化后的Expected Result
      ExpectedResult: originalData.ExpectedResult ?
        `${originalData.ExpectedResult}` : ''
    };
  };

  const convertTestCaseToCaseArchive = (testCase: any): CaseArchiveData => {
    console.log('转换测试用例数据 - 原始数据:', testCase);
    console.log('转换测试用例数据 - Preconditions字段:', testCase.Preconditions);

    const convertedData = {
      TestId: testCase.TestId || testCase.Id || '',
      TestName: testCase.TestName || testCase.testName || '',
      Module: testCase.Module || '',
      Priority: testCase.Priority || 0,
      TestCaseDetail: testCase.TestCaseDetail || testCase.testSteps || '',
      ExpectedResult: testCase.ExpectedResult || '',
      // 重点修改这里：确保Preconditions正确赋值
      Preconditions: testCase.Preconditions || testCase.preconditions || '',
      Role: testCase.Role || '',
      Status: 'Active',
      OptimizeBatchLogId: 0,
      ProjectId: null,
      FileUploadId: null,
      RoleId: '',
      MD5: null,
      BaseVersion: null,
      BaseModifyTime: null,
      BaseModifierId: null,
      BaseCreateTime: null,
      BaseCreatorId: null,
      Token: null
    };

    console.log('转换后的数据 - Preconditions:', convertedData.Preconditions);
    return convertedData;
  };

  const formatTextWithLineBreaks = (text?: string) => {
    if (!text) return '';
    return text.split('\n').map((line, index) => (
      <React.Fragment key={index}>
        {line}
        <br />
      </React.Fragment>
    ));
  };

  // 应用优化结果
  const handleApplyOptimization = async () => {
    // console.log('应用优化结果',optimizeResponseData);
    if (optimizeResponseData && optimizeResponseData.Tag === 1 && optimizedCaseData) {
      try {
        // 将优化后的数据格式化为与主页面formValues匹配的格式
        const dataToSave = {
          TestName: optimizedCaseData.TestName,
          Module: optimizedCaseData.Module,
          Priority: optimizedCaseData.Priority,
          Preconditions: optimizedCaseData.Preconditions,
          Role: optimizedCaseData.Role,
          TestCaseDetail: optimizedCaseData.TestCaseDetail,
          ExpectedResult: optimizedCaseData.ExpectedResult,
        };

        // 如果有传入的保存函数，使用它
        if (onSaveData) {
          const success = await onSaveData(dataToSave);
          if (success) {
            // message.success('优化结果已应用并保存');
            onCancel(); // 关闭弹框
          }
        } else {
          // 如果没有传入保存函数，使用默认提示
          console.log('要保存的优化数据:', dataToSave);
          message.success('优化结果已应用（请调用保存函数）');
        }
      } catch (error) {
        console.error('应用优化结果失败:', error);
        message.error('应用优化结果失败，请重试');
      }
    } else {
      message.warning('请先完成优化或优化失败');
    }
  };

  // 渲染测试用例卡片
  const renderTestCaseCard = (
    data: CaseArchiveData | OptimizedCaseData | null,
    title: string,
    isOptimized?: boolean
  ) => (
    <div className={`${styles.testCaseItem} ${isOptimized ? styles.rightTestCase : styles.leftTestCase}`}>
      <h4 className={styles.testCaseTitle}>
        <div className={styles.original}>
          {title}
        </div>
        {isOptimized && optimizeResponseData && (
          <div className={styles.statusTag}>
            <Tag color={optimizeResponseData.Tag === 1 ? 'green' : 'red'}>
              Status: {optimizeResponseData.Tag === 1 ? 'Success' : 'Failed'}
            </Tag>
          </div>
        )}
      </h4>

      {data ? (
        <div className={styles.testCaseList}>
          <div className={styles.testCaseCard}>
            {/* 短文本字段 */}
            <div className={`${styles.fieldContainer} ${styles.shortText}`}>
              <div className={styles.label}>Test Case ID</div>
              <div className={styles.displayText} title={data.TestId || '-'}>
                {data.TestId || '-'}
              </div>
            </div>

            <div className={`${styles.fieldContainer} ${styles.shortText}`}>
              <div className={styles.label}>Test Case Name</div>
              <div className={styles.displayText} title={data.TestName || '-'}>
                {data.TestName || '-'}
              </div>
            </div>

            <div className={`${styles.fieldContainer} ${styles.shortText}`}>
              <div className={styles.label}>Module</div>
              <div className={styles.displayText} title={data.Module || '-'}>
                {data.Module || '-'}
              </div>
            </div>

            <div className={`${styles.fieldContainer} ${styles.shortText}`}>
              <div className={styles.label}>Priority</div>
              <div className={styles.displayText} title={String(data.Priority || '-')}>
                {data.Priority || '-'}
              </div>
            </div>

            <div className={`${styles.fieldContainer} ${styles.shortText}`}>
              <div className={styles.label}>Role</div>
              <div className={styles.displayText} title={data.Role || '-'}>
                {data.Role || '-'}
              </div>
            </div>

            {/* 长文本字段 - 使用滚动区域 */}
            <div className={`${styles.fieldContainer} ${styles.longText}`}>
              <div className={styles.label}>Preconditions</div>
              <div className={styles.displayText} title={data.Preconditions || '-'}>
                {formatTextWithLineBreaks(data.Preconditions || '-')}
              </div>
            </div>

            <div className={`${styles.fieldContainer} ${styles.longText}`}>
              <div className={styles.label}>Test Steps</div>
              <div className={styles.displayText} title={data.TestCaseDetail || '-'}>
                {formatTextWithLineBreaks(data.TestCaseDetail || '-')}
              </div>
            </div>

            <div className={`${styles.fieldContainer} ${styles.longText}`}>
              <div className={styles.label}>Expected Results</div>
              <div className={styles.displayText} title={data.ExpectedResult || '-'}>
                {formatTextWithLineBreaks(data.ExpectedResult || '-')}
              </div>
            </div>
          </div>
        </div>
      ) : (
        <div className={styles.emptyContent}>
          No test case data available
        </div>
      )}
    </div>
  );



  if (!visible) return null;

  return (
    <div className={styles.confirmModal}>
      <div className={styles.modalOverlay} onClick={onCancel}>
        <div className={styles.modal} onClick={(e) => e.stopPropagation()}>
          <div className={styles.header}>
            <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
              <h1>Optimize Test Cases</h1>
              <div className={styles.tipsContainer}>
                <ExclamationCircleOutlined style={{ color: '#F29202', fontSize: '14px' }} />
                <span className={styles.tipsText}>
                  <strong style={{ color: '#F29202', fontSize: '16px',fontWeight:'500' }}>Notice:</strong> Optimization of a test case is only applied to its steps, without splitting the case or creating new ones.
                </span>
              </div>
            </div>
            <div className={styles.actions}>

              {/* <Button 
                type="default" 
                onClick={handleReoptimize}
                loading={isReoptimizing}
                style={{ marginRight: '8px' }}
              >
                Re-optimize
              </Button> */}
              <button className={styles.button} onClick={onCancel}>Close</button>
              <button
                className={`${styles.button} ${styles.primary}`}
                onClick={handleApplyOptimization}
                // disabled={!optimizeResponseData || optimizeResponseData.Tag !== 1}
              >
                <img src={applyIcon} alt="apply" className={styles.buttonIcon} />Apply
              </button>
              <div onClick={onCancel} title="Close" style={{ marginTop: '5px' }}>✕</div>
            </div>
          </div>

          <div className={styles.content}>
            <Spin spinning={isLoadingCaseArchive} tip="Loading original test case...">
              <div className={styles.comparisonContainer}>

                {/* 左侧列 - 原始测试用例信息 */}
                <div className={styles.leftColumn}>
                  <div className={`${styles.aiSuggestions} ${styles.leftAi}`}>
                    <div className={`${styles.aiSuggestionItem} ${styles.transparent}`}>
                      <ExclamationCircleOutlined className={styles.aiIcon} style={{ color: '#DF3935' }} />
                      <div className={styles.aiContent}>
                        <div className={styles.aiTitle} style={{ color: '#DF3935' }}>Problem Identification:</div>
                        {/* 显示 Problem 内容 - 使用返回的JSON数据 */}
                        {(optimizeResponseData?.Data?.OptimizeInsight?.Problem || optimizeInsightData?.Problem) && (
                          <div className={styles.aiDescription}>
                            {formatTextWithLineBreaks(
                              optimizeResponseData?.Data?.OptimizeInsight?.Problem ||
                              optimizeInsightData?.Problem
                            )}
                          </div>
                        )}
                      </div>
                    </div>
                  </div>
                  {renderTestCaseCard(caseArchiveData, 'Original Test Case', false)}
                </div>

                {/* 中间列 - 箭头 */}
                <div className={styles.middleColumn}>
                  <div className={styles.arrowContainer}>
                    <img src={arrowRightIcon} alt="arrow" className={styles.arrowIcon} />
                  </div>
                </div>

                {/* 右侧列 - 优化后的结果 */}
                <div className={styles.rightColumn}>
                  <div className={`${styles.aiSuggestions} ${styles.rightAi}`}>
                    <div className={`${styles.aiSuggestionItem} ${styles.transparent}`}>
                      <img src={aiIcon} alt="AI" className={styles.aiIcon} />
                      <div className={styles.aiContent}>
                        <div className={styles.aiTitle}>Reasons for Optimization:</div>
                        {/* 显示 Optimization 内容 - 使用返回的JSON数据 */}
                        {(optimizeResponseData?.Data?.OptimizeInsight?.Optimization || optimizeInsightData?.Optimization) && (
                          <div className={styles.aiDescription}>
                            {formatTextWithLineBreaks(
                              optimizeResponseData?.Data?.OptimizeInsight?.Optimization ||
                              optimizeInsightData?.Optimization
                            )}
                          </div>
                        )}
                      </div>
                    </div>
                  </div>
                  <div className={styles.rightColumnContent}>

                    {rightLoading ? (
                      <div className={styles.loadingContent}>
                        <div style={{ textAlign: 'center', padding: '40px' }}>
                          <LoadingOutlined style={{ fontSize: 32, color: '#1890ff', marginBottom: '16px' }} />
                          <div style={{ fontSize: '14px', marginBottom: '8px' }}>
                            {"AI is processing and optimizing the test case..."}
                          </div>
                          <div style={{ fontSize: '12px', color: '#999', marginTop: '8px' }}>
                            This may take a few moments
                          </div>
                        </div>
                      </div>
                    ) : optimizedCaseData ? (
                      <div>
                        {renderTestCaseCard(optimizedCaseData, 'Optimized Test Cases', true)}

                      </div>
                    ) : (
                      <div className={styles.emptyContent}>
                        No optimized data available. Optimization will start automatically.
                      </div>
                    )}

                  </div>
                </div>
              </div>
            </Spin>
          </div>
        </div>
      </div>
    </div>
  );
};

export default ConfirmModalUpdate;