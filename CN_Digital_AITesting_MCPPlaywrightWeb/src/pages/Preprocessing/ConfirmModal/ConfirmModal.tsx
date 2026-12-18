import React, { useState, useEffect } from 'react';
import { Tag, Button, Input, Spin, message } from 'antd';
import {
  CloseOutlined,
  SaveOutlined,
  ExclamationCircleOutlined
} from '@ant-design/icons';
import styles from './ConfirmModal.module.less';
import aiIcon from '../../../assets/icon/ai.png';
import arrowRightIcon from '../../../assets/icon/createRight.png';
import { GetCaseArchiveByCaseTempId } from '@/api/projectApi';

const { TextArea } = Input;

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
  RoleId?: string;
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
}

// 新增：OptimizeInsight 接口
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

// 新增：CaseTemp 接口定义
interface CaseTempData {
  ProjectId?: number;
  FileUploadId?: number;
  TestId?: string;
  TestName?: string;
  TestCaseDetail?: string;
  Module?: string;
  Priority?: number;
  ExpectedResult?: string;
  Preconditions?: string;
  RoleId?: string;
  Status?: number;
  CaseArchiveId?: number;
  OptimizeBatchLogId?: number;
  ReasonsOptimization?: string;
  BaseVersion?: number;
  BaseModifyTime?: string;
  BaseModifierId?: number;
  BaseCreateTime?: string;
  BaseCreatorId?: number;
  Id?: string;
  Token?: string | null;
}

// 添加接口定义
interface SaveDraftData {
  id: string;
  suiteId: string;
  testId: string;
  testName: string;
  module: string;
  priority: number;
  status: string;
  expectedResult: string;
  actualResult: string;
  postResult: string;
  testCaseDetail: string;
  tag: string;
  testPhase: string;
  type: string;
}

interface ConfirmModalUpdateProps {
  visible: boolean;
  onCancel: () => void;
  onConfirm: (data: SaveDraftData[]) => void;
  onSaveDraft?: (data: SaveDraftData[]) => void;
  testCase?: TestCase | null;
  testCases?: TestCase[];
  changeId?: string;
  module?: string;
  changeTitle?: string;
  changeDescription?: string;
  loading?: boolean;
  chapterName?: string;
  featureDescription?: string;
  caseTempId?: string;
  pageSource?: 'main' | 'other'; // 'main'表示主页面的弹窗，'other'表示其他页面
  // 新增属性：传递原始数据（当 caseTempId 为 0 或 null 时使用）
  originalTestCaseData?: TestCase;
}

const ConfirmModalUpdate: React.FC<ConfirmModalUpdateProps> = ({
  visible,
  onCancel,
  caseTempId, // 接收父组件传递的Id
}) => {
  const inlineStyles = {
    bottomDrawer: {
      position: 'fixed' as const,
      bottom: '-50px',
      left: '50%',
      right: '50%',
      zIndex: 19999,
      background: 'white',
      boxShadow: '0 4px 12px rgba(0, 0, 0, 0.15)',
      borderRadius: '12px 12px 0 0',
      transition: 'all 0.3s ease-out',
      transform: 'translate(-50%, -50%) scale(0.5)',
      opacity: 0,
      width: '65%',
      minHeight: '350px',
      maxHeight: '600px',
      overflow: 'hidden' as const,
      display: 'flex' as const,
      flexDirection: 'column' as const,
      visibility: 'hidden' as const,
    },
    bottomDrawerOpen: {
      transform: 'translate(-50%, -50%) scale(1)',
      opacity: 1,
      visibility: 'visible' as const,
    },
    bottomDrawerHeader: {
      display: 'flex' as const,
      justifyContent: 'space-between' as const,
      alignItems: 'center' as const,
      padding: '16px 24px',
      background: '#f0f2f5',
      borderBottom: '1px solid #e8e8e8',
      fontSize: '22px',
      fontWeight: 600,
    },
    bottomDrawerCloseBtn: {
      cursor: 'pointer' as const,
      color: '#999',
      fontSize: '20px',
      transition: 'color 0.2s',
    },
    bottomDrawerContent: {
      flex: 1,
      overflow: 'auto' as const,
      padding: '24px',
      background: 'white',
      fontSize: '16px',
      whiteSpace: 'pre-wrap' as const,
      wordWrap: 'break-word' as const,
      lineHeight: 1.8,
    },
    bottomDrawerActions: {
      display: 'flex' as const,
      gap: '8px',
      alignItems: 'center' as const,
    },
  };

  // 添加状态存储CaseArchive数据
  const [caseArchiveData, setCaseArchiveData] = useState<CaseArchiveData | null>(null);
  // 新增：存储 OptimizeInsight 数据
  const [optimizeInsightData, setOptimizeInsightData] = useState<OptimizeInsightData | null>(null);
  // 新增：存储 CaseTemp 数据
  const [caseTempData, setCaseTempData] = useState<CaseTempData | null>(null);
  const [isLoadingCaseArchive, setIsLoadingCaseArchive] = useState(false);

  // 当modal可见且caseTempId存在时，获取CaseArchive数据
  useEffect(() => {
    const loadLeftColumnData = async () => {
      // 修改条件：无论 pageSource 是什么，只要有 caseTempId 就尝试加载数据
      if (!visible || !caseTempId) return; // 仅检查可见性和 caseTempId

      setIsLoadingCaseArchive(true);

      try {
        console.log('正在获取CaseArchive数据，caseTempId:', caseTempId);
        const response = await GetCaseArchiveByCaseTempId({
          caseTempId: caseTempId
        });

        console.log('CaseArchive API响应:', response);

        const responseData = response.data.Data;

        // 存储 OptimizeInsight 数据
        if (responseData && responseData.OptimizeInsight) {
          setOptimizeInsightData(responseData.OptimizeInsight);
          console.log('获取到OptimizeInsight数据:', responseData.OptimizeInsight);
        } else {
          console.log('未获取到OptimizeInsight数据');
          setOptimizeInsightData(null);
        }

        // 存储 CaseTemp 数据（预处理后的数据）
        if (responseData && responseData.CaseTemp) {
          setCaseTempData(responseData.CaseTemp);
          console.log('获取到CaseTemp数据:', responseData.CaseTemp);
        } else {
          console.log('未获取到CaseTemp数据');
          setCaseTempData(null);
        }

        // 如果接口返回了 CaseArchive 数据，使用接口数据
        if (responseData && responseData.CaseArchive) {
          setCaseArchiveData(responseData.CaseArchive);
          console.log('使用接口返回的CaseArchive数据');
        }
        // 接口没有返回CaseArchive数据，显示无数据
        else {
          console.log('接口未返回CaseArchive数据');
          setCaseArchiveData(null);
        }
      } catch (error) {
        console.error('获取CaseArchive数据失败:', error);
        message.error('获取CaseArchive数据失败');
        setCaseArchiveData(null);
        setOptimizeInsightData(null);
        setCaseTempData(null);
      } finally {
        setIsLoadingCaseArchive(false);
      }
    };

    loadLeftColumnData();
  }, [visible, caseTempId]);

  // 当modal关闭时清空数据
  useEffect(() => {
    if (!visible) {
      setCaseArchiveData(null);
      setOptimizeInsightData(null);
      setCaseTempData(null);
    }
  }, [visible]);

  const [editableItems, setEditableItems] = useState<TestCase[]>([]);

  // Test Steps 弹窗状态
  const [testStepsDrawerVisible, setTestStepsDrawerVisible] = useState(false);
  const [currentTestStepsIndex, setCurrentTestStepsIndex] = useState<number | null>(null);
  const [currentTestStepsContent, setCurrentTestStepsContent] = useState<string>('');

  // Precondition 弹窗状态
  const [preconditionDrawerVisible, setPreconditionDrawerVisible] = useState(false);
  const [currentPreconditionIndex, setCurrentPreconditionIndex] = useState<number | null>(null);
  const [currentPreconditionContent, setCurrentPreconditionContent] = useState<string>('');

  // Expected Result 弹窗状态
  const [expectedResultDrawerVisible, setExpectedResultDrawerVisible] = useState(false);
  const [currentExpectedResultIndex, setCurrentExpectedResultIndex] = useState<number | null>(null);
  const [currentExpectedResultContent, setCurrentExpectedResultContent] = useState<string>('');

  const updateTestCase = (index: number, field: keyof TestCase, value: string | number) => {
    setEditableItems((prev) =>
      prev.map((item, i) => (i === index ? { ...item, [field]: value } : item))
    );
  };

  const handleClosePreconditionDrawer = () => {
    setPreconditionDrawerVisible(false);
    setCurrentPreconditionIndex(null);
    setCurrentPreconditionContent('');
  };

  const handleSavePrecondition = () => {
    if (currentPreconditionIndex !== null) {
      updateTestCase(currentPreconditionIndex, 'TestCaseDetail', currentPreconditionContent);
    }
    handleClosePreconditionDrawer();
  };

  const handleCloseExpectedResultDrawer = () => {
    setExpectedResultDrawerVisible(false);
    setCurrentExpectedResultIndex(null);
    setCurrentExpectedResultContent('');
  };

  const handleSaveExpectedResult = () => {
    if (currentExpectedResultIndex !== null) {
      updateTestCase(currentExpectedResultIndex, 'ExpectedResult', currentExpectedResultContent);
    }
    handleCloseExpectedResultDrawer();
  };

  // 处理Test Steps弹窗关闭
  const handleCloseTestStepsDrawer = () => {
    setTestStepsDrawerVisible(false);
    setCurrentTestStepsIndex(null);
    setCurrentTestStepsContent('');
  };

  // 处理Test Steps保存
  const handleSaveTestSteps = () => {
    if (currentTestStepsIndex !== null) {
      updateTestCase(currentTestStepsIndex, 'testSteps', currentTestStepsContent);
    }
    handleCloseTestStepsDrawer();
  };

  const renderTestPhase = (testPhase?: string) => {
    if (!testPhase) return null;
    const phases = testPhase.split(',').map((phase) => phase.trim());
    return phases.map((phase) => {
      let color = '#5ED895';
      if (phase === 'Integration Testing') color = '#F7CD5A';
      else if (phase === 'System Testing') color = '#B5D15F';
      else if (phase === 'Acceptance Testing') color = '#5CC4ED';
      return <Tag key={phase} color={color} style={{ marginBottom: '4px' }}>{phase}</Tag>;
    });
  };

  // 处理文本中的换行符
  const formatTextWithLineBreaks = (text?: string) => {
    if (!text) return '';
    return text.split('\n').map((line, index) => (
      <React.Fragment key={index}>
        {line}
        <br />
      </React.Fragment>
    ));
  };

  const handleCopyText = async (text: string | number) => {
    try {
      const textToCopy = String(text || '-');
      await navigator.clipboard.writeText(textToCopy);
      message.success('复制成功');
    } catch (err) {
      const textArea = document.createElement('textarea');
      textArea.value = String(text || '-');
      document.body.appendChild(textArea);
      textArea.select();
      try {
        document.execCommand('copy');
        message.success('复制成功');
      } catch {
        message.error('复制失败');
      }
      document.body.removeChild(textArea);
    }
  };

  if (!visible) return null;

  return (
    <div className={styles.confirmModal}>
      <div className={styles.modalOverlay} onClick={onCancel}>
        <div className={styles.modal} onClick={(e) => e.stopPropagation()}>
          <div className={styles.header}>
            <h1>View Preprocessed Test Case</h1>
            <div className={styles.actions}>
              <button className={styles.button} onClick={onCancel}>close</button>
              {/* <div onClick={onCancel} title="Close">✕</div> */}
            </div>
          </div>

          <div className={styles.content}>
            <Spin spinning={isLoadingCaseArchive}>
              <div className={styles.comparisonContainer}>
                {/* 左侧列 */}
                <div className={styles.leftColumn}>
                  {/* 左侧 AI Suggestion - 淡红色背景 */}
                  <div className={`${styles.aiSuggestions} ${styles.leftAi}`}>
                    <div className={`${styles.aiSuggestionItem} ${styles.transparent}`}>
                      <ExclamationCircleOutlined className={styles.aiIcon} style={{ color: '#DF3935' }} />
                      <div className={styles.aiContent}>
                        <div className={styles.aiTitle} style={{ color: '#DF3935' }}>Problem Identification:</div>
                        {/* 显示 Problem 内容 */}
                        {optimizeInsightData?.Problem && (
                          <div className={styles.aiDescription}>
                            {formatTextWithLineBreaks(optimizeInsightData.Problem)}
                          </div>
                        )}
                      </div>
                    </div>
                  </div>

                  {/* 左侧：CaseArchive数据 */}
                  <div className={`${styles.testCaseItem} ${styles.leftTestCase}`}>
                    <h4 className={styles.testCaseTitle}>
                      <div className={styles.original}>
                        {caseTempId && caseTempId !== '0' && caseTempId !== 'null'
                          ? 'Case Archive'
                          : 'Original Test Case'}
                      </div>
                    </h4>

                    {isLoadingCaseArchive ? (
                      <div className={styles.loadingContent}>正在加载CaseArchive数据...</div>
                    ) : caseArchiveData ? (
                      <div className={styles.testCaseList}>
                        <div className={styles.testCaseCard}>
                          <div className={styles.fieldContainer}>
                            <div className={styles.label}>Test Case ID</div>
                            <div className={styles.displayText} title={caseArchiveData.TestId || '-'}>
                              {caseArchiveData.TestId || '-'}
                            </div>
                          </div>

                          <div className={styles.fieldContainer}>
                            <div className={styles.label}>Test Case Name</div>
                            <div className={styles.displayText} title={caseArchiveData.TestName || '-'}>
                              {caseArchiveData.TestName || '-'}
                            </div>
                          </div>

                          <div className={styles.fieldContainer}>
                            <div className={styles.label}>Module</div>
                            <div className={styles.displayText} title={caseArchiveData.Module || '-'}>
                              {caseArchiveData.Module || '-'}
                            </div>
                          </div>

                          <div className={styles.fieldContainer}>
                            <div className={styles.label}>Role</div>
                            <div className={styles.displayText} title={ caseArchiveData.RoleId || '-'}>
                              { caseArchiveData.RoleId  || '-'}
                            </div>
                          </div>

                          <div className={styles.fieldContainer}>
                            <div className={styles.label}>Priority</div>
                            <div className={styles.displayText} title={String(caseArchiveData.Priority || '-')}>
                              {caseArchiveData.Priority || '-'}
                            </div>
                          </div>

                          <div className={styles.fieldContainer}>
                            <div className={styles.label}>Preconditions</div>
                            <div className={styles.displayText} title={caseArchiveData.Preconditions || '-'}>
                              {caseArchiveData.Preconditions || '-'}
                            </div>
                          </div>

                          <div className={styles.fieldContainer}>
                            <div className={styles.label}>Test Steps</div>
                            <div className={styles.displayText} title={caseArchiveData.TestCaseDetail || '-'}>
                              {caseArchiveData.TestCaseDetail || '-'}
                            </div>
                          </div>

                          <div className={styles.fieldContainer}>
                            <div className={styles.label}>Expected Results</div>
                            <div className={styles.displayText} title={caseArchiveData.ExpectedResult || '-'}>
                              {caseArchiveData.ExpectedResult || '-'}
                            </div>
                          </div>

                          {/* <div className={styles.fieldContainer}>
                            <div className={styles.label}>Optimize Batch Log ID</div>
                            <div className={styles.displayText} title={String(caseArchiveData.OptimizeBatchLogId || '-')}>
                              {caseArchiveData.OptimizeBatchLogId || '-'}
                            </div>
                          </div> */}
                        </div>
                      </div>
                    ) : (
                      <div className={styles.emptyContent}>
                        暂无CaseArchive数据
                      </div>
                    )}
                  </div>
                </div>

                {/* 中间列 - 箭头 */}
                <div className={styles.middleColumn}>
                  <div className={styles.arrowContainer}>
                    <img src={arrowRightIcon} alt="arrow" className={styles.arrowIcon} />
                  </div>
                </div>

                {/* 右侧列 */}
                <div className={styles.rightColumn}>
                  {/* 右侧 AI Suggestion - 蓝色背景 */}
                  <div className={`${styles.aiSuggestions} ${styles.rightAi}`}>
                    <div className={`${styles.aiSuggestionItem} ${styles.transparent}`}>
                      <img src={aiIcon} alt="AI" className={styles.aiIcon} />
                      <div className={styles.aiContent}>
                        <div className={styles.aiTitle}>Reasons for Optimization:</div>
                        {/* 显示 Optimization 内容 */}
                        {optimizeInsightData?.Optimization ? (
                          <div className={styles.aiDescription}>
                            {formatTextWithLineBreaks(optimizeInsightData.Optimization)}
                          </div>
                        ) : caseTempData?.ReasonsOptimization ? (
                          <div className={styles.aiDescription}>
                            {formatTextWithLineBreaks(caseTempData.ReasonsOptimization)}
                          </div>
                        ) : null}
                      </div>
                    </div>
                  </div>

                  <div className={`${styles.testCaseItem} ${styles.rightTestCase}`}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '16px' }}>
                      <h4 className={`${styles.testCaseTitle} ${styles.noBorder}`}>
                        <div className={styles.original}>
                          <div>
                            <div>Preprocessed Test Cases</div>
                          </div>
                        </div>
                      </h4>
                    </div>

                    {/* 如果有CaseTemp数据，显示CaseTemp数据 */}
                    {caseTempData ? (
                      <div className={styles.testCaseList}>
                        <div className={`${styles.testCaseCard} ${styles.editableCard}`}>
                          <div className={styles.fieldContainer}>
                            <div className={styles.label}>Test Case ID</div>
                            <div className={styles.displayText} title={caseTempData.TestId || '-'}>
                              {caseTempData.TestId || '-'}
                            </div>
                          </div>

                          <div className={styles.fieldContainer}>
                            <div className={styles.label}>Test Case Name</div>
                            <div className={styles.displayText} title={caseTempData.TestName || '-'}>
                              {caseTempData.TestName || '-'}
                            </div>
                          </div>

                            <div className={styles.fieldContainer}>
                            <div className={styles.label}>Role</div>
                            <div className={styles.displayText} title={ caseTempData.RoleId || '-'}>
                              { caseTempData.RoleId  || '-'}
                            </div>
                          </div>

                          <div className={styles.fieldContainer}>
                            <div className={styles.label}>Module</div>
                            <div className={styles.displayText} title={caseTempData.Module || '-'}>
                              {caseTempData.Module || '-'}
                            </div>
                          </div>

                          <div className={styles.fieldContainer}>
                            <div className={styles.label}>Priority</div>
                            <div className={styles.displayText} title={String(caseTempData.Priority || '-')}>
                              {caseTempData.Priority || '-'}
                            </div>
                            <div className={styles.copyIcon} onClick={() => handleCopyText(String(caseTempData.Priority || '-'))}>
                              {/* 复制图标可以在这里添加 */}
                            </div>
                          </div>

                          <div className={styles.fieldContainer}>
                            <div className={styles.label}>Preconditions</div>
                            <div className={styles.displayText} title={caseTempData.Preconditions || '-'}>
                              {caseTempData.Preconditions || '-'}
                            </div>
                          </div>

                          <div className={styles.fieldContainer}>
                            <div className={styles.label}>Test Steps</div>
                            <div className={styles.displayText} title={caseTempData.TestCaseDetail || '-'}>
                              {caseTempData.TestCaseDetail || '-'}
                            </div>
                          </div>

                          <div className={styles.fieldContainer}>
                            <div className={styles.label}>Expected Results</div>
                            <div className={styles.displayText} title={caseTempData.ExpectedResult || '-'}>
                              {caseTempData.ExpectedResult || '-'}
                            </div>
                          </div>

                          {/* <div className={styles.fieldContainer}>
                            <div className={styles.label}>Reasons for Optimization</div>
                            <div className={styles.displayText} title={caseTempData.ReasonsOptimization || '-'}>
                              {formatTextWithLineBreaks(caseTempData.ReasonsOptimization) || '-'}
                            </div>
                          </div> */}

                          {/* <div className={styles.fieldContainer}>
                            <div className={styles.label}>Status</div>
                            <div className={styles.displayText} title={String(caseTempData.Status || '-')}>
                              {caseTempData.Status || '-'}
                            </div>
                          </div> */}
                        </div>
                      </div>
                    ) : editableItems.length > 0 ? (
                      // 如果没有CaseTemp数据但有editableItems，显示editableItems
                      <div className={styles.testCaseList}>
                        {editableItems.map((item, index) => (
                          <div
                            key={item.Id || item.TestId || index}
                            className={`${styles.testCaseCard} ${styles.editableCard}`}
                          >
                            <div className={styles.fieldContainer}>
                              <div className={styles.label}>Test Case ID</div>
                              <div className={styles.displayText} title={item.TestId || item.Id || '-'}>
                                {item.TestId || item.Id || '-'}
                              </div>
                            </div>

                            <div className={styles.fieldContainer}>
                              <div className={styles.label}>Test Case Name</div>
                              <div className={styles.displayText} title={item.TestName || item.testName || '-'}>
                                {item.TestName || item.testName || '-'}
                              </div>
                            </div>

                            <div className={styles.fieldContainer}>
                              <div className={styles.label}>Module</div>
                              <div className={styles.displayText} title={item.Module || '-'}>
                                {item.Module || '-'}
                              </div>
                            </div>

                            <div className={styles.fieldContainer}>
                              <div className={styles.label}>Priority</div>
                              <div className={styles.displayText} title={String(item.Priority || '-')}>
                                {item.Priority || '-'}
                              </div>
                            </div>

                            <div className={styles.fieldContainer}>
                              <div className={styles.label}>Preconditions</div>
                              <div className={styles.displayText} title={item.TestCaseDetail || '-'}>
                                {item.TestCaseDetail || '-'}
                              </div>
                            </div>

                            <div className={styles.fieldContainer}>
                              <div className={styles.label}>Test Steps</div>
                              <div className={styles.displayText} title={item.testSteps || '-'}>
                                {item.testSteps || '-'}
                              </div>
                            </div>

                            <div className={styles.fieldContainer}>
                              <div className={styles.label}>Expected Results</div>
                              <div className={styles.displayText} title={item.ExpectedResult || '-'}>
                                {item.ExpectedResult || '-'}
                              </div>
                            </div>

                            <div className={styles.fieldContainer}>
                              <div className={styles.label}>Test Phase</div>
                              <div className={styles.phaseTags}>{renderTestPhase(item.TestPhase)}</div>
                            </div>
                          </div>
                        ))}
                      </div>
                    ) : (
                      <div className={styles.emptyContent}>
                        {'暂无测试用例数据'}
                      </div>
                    )}
                  </div>
                </div>
              </div>
            </Spin>
          </div>
        </div>
      </div>

      {/* 弹窗部分保持不变 */}
      {/* Test Steps 弹窗 */}
      {testStepsDrawerVisible && (
        <div style={{ ...inlineStyles.bottomDrawer, ...inlineStyles.bottomDrawerOpen }}>
          <div style={inlineStyles.bottomDrawerHeader}>
            <h3>Test Steps</h3>
            <div style={inlineStyles.bottomDrawerActions}>
              <Button type="default" icon={<SaveOutlined />} onClick={handleSaveTestSteps} size="small" shape="round">
                Save
              </Button>
              <CloseOutlined style={inlineStyles.bottomDrawerCloseBtn} onClick={handleCloseTestStepsDrawer} />
            </div>
          </div>
          <div style={inlineStyles.bottomDrawerContent}>
            <TextArea
              value={currentTestStepsContent}
              onChange={(e) => setCurrentTestStepsContent(e.target.value)}
              placeholder="请输入详细的测试步骤..."
              style={{ flex: 1, minHeight: '200px', resize: 'none', fontSize: '14px', lineHeight: '1.6' }}
              autoSize={{ minRows: 15 }}
            />
          </div>
        </div>
      )}

      {/* Precondition 弹窗 */}
      {preconditionDrawerVisible && (
        <div style={{ ...inlineStyles.bottomDrawer, ...inlineStyles.bottomDrawerOpen }}>
          <div style={inlineStyles.bottomDrawerHeader}>
            <h3>Preconditions</h3>
            <div style={inlineStyles.bottomDrawerActions}>
              <Button type="default" icon={<SaveOutlined />} onClick={handleSavePrecondition} size="small" shape="round">
                Save
              </Button>
              <CloseOutlined style={inlineStyles.bottomDrawerCloseBtn} onClick={handleClosePreconditionDrawer} />
            </div>
          </div>
          <div style={inlineStyles.bottomDrawerContent}>
            <TextArea
              value={currentPreconditionContent}
              onChange={(e) => setCurrentPreconditionContent(e.target.value)}
              placeholder="请输入前置条件..."
              style={{ flex: 1, minHeight: '200px', resize: 'none', fontSize: '14px', lineHeight: '1.6' }}
              autoSize={{ minRows: 15 }}
            />
          </div>
        </div>
      )}

      {/* Expected Result 弹窗 */}
      {expectedResultDrawerVisible && (
        <div style={{ ...inlineStyles.bottomDrawer, ...inlineStyles.bottomDrawerOpen }}>
          <div style={inlineStyles.bottomDrawerHeader}>
            <h3>Expected Results</h3>
            <div style={inlineStyles.bottomDrawerActions}>
              <Button type="default" icon={<SaveOutlined />} onClick={handleSaveExpectedResult} size="small" shape="round">
                Save
              </Button>
              <CloseOutlined style={inlineStyles.bottomDrawerCloseBtn} onClick={handleCloseExpectedResultDrawer} />
            </div>
          </div>
          <div style={inlineStyles.bottomDrawerContent}>
            <TextArea
              value={currentExpectedResultContent}
              onChange={(e) => setCurrentExpectedResultContent(e.target.value)}
              placeholder="请输入预期结果..."
              style={{ flex: 1, minHeight: '200px', resize: 'none', fontSize: '14px', lineHeight: '1.6' }}
              autoSize={{ minRows: 15 }}
            />
          </div>
        </div>
      )}
    </div>
  );
};

export default ConfirmModalUpdate;