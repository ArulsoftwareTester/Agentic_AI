import React, { useMemo, useState, useEffect, useRef } from 'react';
import { Select, Tag, Dropdown, Button, Input, Spin } from 'antd';
import {
  DownOutlined,
  CopyOutlined,
  UnlockOutlined,
  CloseOutlined,
  SaveOutlined,
} from '@ant-design/icons';
import styles from './ConfirmModal_DU.module.less';
import applyIcon from '../../../../assets/icon/apply.png';
import aiIcon from '../../../../assets/icon/ai.png';
import arrowRightIcon from '../../../../assets/icon/createRight.png';
import type { TextAreaRef } from 'antd/es/input/TextArea';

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
}

interface BreakingChangeData {
  ChangeName?: string;
  ChangeDescription?: string;
  ChangeStatus?: number;
  ReleaseVersion?: string;
  ChangeID?: string;
  Module?: string;
  ChangeType?: string;
  ChangeTitle?: string;
  CompareStatus?: number | null;
  BaseVersion?: number;
  BaseModifyTime?: string;
  BaseModifierId?: number;
  BaseCreateTime?: string;
  BaseCreatorId?: number;
  Id?: string;
  Token?: string | null;
  Effect?: string;
}

interface ApiResponseData {
  BreakingChange?: {
    Data?: BreakingChangeData;
    Effect?: string;
  };
  TestCaseList?: TestCase[];
}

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
  breakingChangeData?: BreakingChangeData | null;
  apiResponseData?: ApiResponseData | null;
  changeId?: string;
  module?: string;
  changeTitle?: string;
  changeDescription?: string;
  loading?: boolean;
  chapterName?: string;
  featureDescription?: string;
}

const ConfirmModalUpdate: React.FC<ConfirmModalUpdateProps> = ({
  visible,
  onCancel,
  onConfirm,
  onSaveDraft,
  testCase,
  testCases,
  breakingChangeData,
  apiResponseData,
  changeId = 'BC-002',
  module = 'Data Import Function',
  changeTitle = 'Login change',
  changeDescription = 'In the Excel import template, the validation for the "Phone Number" field has been changed from 11-digit number to 12-digit number + must include area code',
  loading = false,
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

  const items: TestCase[] = useMemo(() => {
    if (apiResponseData?.TestCaseList && apiResponseData.TestCaseList.length > 0) {
      return apiResponseData.TestCaseList;
    }
    if (Array.isArray(testCases) && testCases.length > 0) return testCases;
    return testCase ? [testCase] : [];
  }, [testCase, testCases, apiResponseData]);

  const displayBreakingChange = useMemo(() => {
  const bc = apiResponseData?.BreakingChange;
  if (bc) {
    // 合并 Data 和顶层字段（如 Effect）
    return {
      ...(bc.Data || {}),
      Effect: bc.Effect ?? bc.Data?.Effect, // 优先用顶层 Effect
    };
  }
  return breakingChangeData || null;
}, [apiResponseData, breakingChangeData]);

  const headerDisplayData = useMemo(() => {
    if (displayBreakingChange) {
      return [
        { label: 'Change ID', value: displayBreakingChange.ChangeID || 'N/A', className: styles.displayText },
        { label: 'Module', value: displayBreakingChange.Module || 'N/A', className: styles.displayText },
        { label: 'Change Title', value: displayBreakingChange.ChangeTitle || 'N/A', className: styles.displayText },
        { label: 'Change Description', value: displayBreakingChange.ChangeDescription || 'N/A', className: `${styles.displayText} ${styles.large}` },
      ];
    }
    return [
      { label: 'Change ID', value: changeId, className: styles.displayText },
      { label: 'Module', value: module, className: styles.displayText },
      { label: 'Change Title', value: changeTitle, className: styles.displayText },
      { label: 'Change Description', value: changeDescription, className: `${styles.displayText} ${styles.large}` },
    ];
  }, [displayBreakingChange, changeId, module, changeTitle, changeDescription]);

  const [editableItems, setEditableItems] = useState<TestCase[]>([]);
  const [selectedAction, setSelectedAction] = useState<string>('Update');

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

  const testStepsInputRefs = useRef<(TextAreaRef | null)[]>([]);

  useEffect(() => {
    setEditableItems(items.map((item) => ({ ...item })));
    testStepsInputRefs.current = testStepsInputRefs.current.slice(0, items.length);
  }, [items]);

  const mapToApiFormat = (items: TestCase[]): SaveDraftData[] => {
    return items.map((item) => ({
      id: item.Id || '',
      suiteId: '',
      testId: item.TestId || item.Id || '',
      testName: item.TestName || item.testName || '',
      module: item.Module || '',
      priority: item.Priority || 0,
      testCaseDetail: item.TestCaseDetail || '',
      testPhase: item.TestPhase || '',
      expectedResult: item.ExpectedResult ?? '',
      status: '',
      actualResult: '',
      postResult: '',
      tag: '',
      type: items.length > 1 ? '1' : selectedAction == 'Delete' ? '2' : '0',
    }));
  };



  const handleSaveDraft = () => {
    const draftData = mapToApiFormat(editableItems);
    if (onSaveDraft) onSaveDraft(draftData);
  };

  const handleApply = () => {
    const applyData = mapToApiFormat(editableItems);
    onConfirm(applyData);
  };

  const updateTestCase = (index: number, field: keyof TestCase, value: string | number) => {
    setEditableItems((prev) =>
      prev.map((item, i) => (i === index ? { ...item, [field]: value } : item))
    );
  };

  // Test Steps
  const handleTestStepsClick = (index: number, content: string) => {
    setCurrentTestStepsIndex(index);
    setCurrentTestStepsContent(content);
    setTestStepsDrawerVisible(true);
  };
  const handleCloseTestStepsDrawer = () => {
    setTestStepsDrawerVisible(false);
    setCurrentTestStepsIndex(null);
    setCurrentTestStepsContent('');
  };
  const handleSaveTestSteps = () => {
    if (currentTestStepsIndex !== null) {
      updateTestCase(currentTestStepsIndex, 'testSteps', currentTestStepsContent);
    }
    handleCloseTestStepsDrawer();
  };

  // Precondition
  const handlePreconditionClick = (index: number, content: string) => {
    setCurrentPreconditionIndex(index);
    setCurrentPreconditionContent(content);
    setPreconditionDrawerVisible(true);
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

  // Expected Result
  const handleExpectedResultClick = (index: number, content: string) => {
    setCurrentExpectedResultIndex(index);
    setCurrentExpectedResultContent(content);
    setExpectedResultDrawerVisible(true);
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

  const handleActionSelect = (action: string) => {
    setSelectedAction(action);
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

  const handleCopyText = async (text: string | number) => {
    try {
      const textToCopy = String(text || '-');
      await navigator.clipboard.writeText(textToCopy);
    } catch (err) {
      const textArea = document.createElement('textarea');
      textArea.value = String(text || '-');
      document.body.appendChild(textArea);
      textArea.select();
      try {
        document.execCommand('copy');
      } catch { }
      document.body.removeChild(textArea);
    }
  };

  if (!visible) return null;

  return (
    <div className={styles.confirmModal}>
      <div className={styles.modalOverlay} onClick={onCancel}>
        <div className={styles.modal} onClick={(e) => e.stopPropagation()}>
          <div className={styles.header}>
            <div className={styles.infoSection}>
              {headerDisplayData.map((item, index) => (
                <div key={index} className={styles.infoItem}>
                  <label className={styles.label}>{item.label}</label>
                  <div className={item.className} title={item.value}>
                    {item.value}
                  </div>
                </div>
              ))}
            </div>
            <div className={styles.actions}>
              <button className={styles.button} onClick={onCancel}>Cancel</button>
              <button className={`${styles.button} ${styles.draft}`} onClick={handleSaveDraft}>Save Draft</button>
              <button className={`${styles.button} ${styles.primary}`} onClick={handleApply}>
                <img src={applyIcon} alt="apply" className={styles.buttonIcon} /> Apply
              </button>
              <button className={styles.button} onClick={onCancel} title="Close">✕</button>
            </div>
          </div>

          <div className={styles.aiSuggestions}>
            <div className={styles.aiSuggestionItem}>
              <img src={aiIcon} alt="AI" className={styles.aiIcon} />
              <div className={styles.aiTitle}>AI Suggestion</div>
              <div className={styles.aiContent}>
                <div className={styles.aiDescription}>{displayBreakingChange?.Effect}</div>
              </div>
            </div>
          </div>

          <div className={styles.content}>
            <Spin spinning={loading}>
              <div style={{ display: 'flex', gap: '24px' }}>
                {/* 左侧：原始测试用例 */}
                <div className={styles.testCaseItem} style={{ flex: 1 }}>
                  <h4 className={styles.testCaseTitle}>
                    <div className={styles.original}>Original Test Cases</div>
                    <div className={styles.unlockedScript}>
                      <span style={{ paddingRight: '5px' }}><UnlockOutlined /></span> Unlocked Script
                    </div>
                    <div className={styles.pass}>Pass</div>
                  </h4>

                  {items.length > 0 ? (
                    <div style={{ maxHeight: '600px', overflowY: 'auto' }}>
                      {items.map((item, index) => (
                        <div
                          key={item.Id || item.TestId || index}
                          style={{
                            marginBottom: '16px',
                            padding: '12px',
                            border: '1px solid #f0f0f0',
                            borderRadius: '4px',
                          }}
                        >
                          <div className={styles.fieldContainer}>
                            <div className={styles.label}>Test Case ID</div>
                            <div className={styles.displayText} title={item.TestId || item.Id || '-'}>
                              {item.TestId || item.Id || '-'}
                            </div>
                            <div className={styles.copyIcon} onClick={() => handleCopyText(item.TestId || item.Id || '-')}>
                              <CopyOutlined />
                            </div>
                          </div>

                          <div className={styles.fieldContainer}>
                            <div className={styles.label}>Test Case Name</div>
                            <div className={styles.displayText} title={item.TestName || item.testName || '-'}>
                              {item.TestName || item.testName || '-'}
                            </div>
                            <div className={styles.copyIcon} onClick={() => handleCopyText(item.TestName || item.testName || '-')}>
                              <CopyOutlined />
                            </div>
                          </div>

                          <div className={styles.fieldContainer}>
                            <div className={styles.label}>Module</div>
                            <div className={styles.displayText} title={item.Module || '-'}>
                              {item.Module || '-'}
                            </div>
                            <div className={styles.copyIcon} onClick={() => handleCopyText(item.Module || '-')}>
                              <CopyOutlined />
                            </div>
                          </div>

                          <div className={styles.fieldContainer}>
                            <div className={styles.label}>Priority</div>
                            <div className={styles.displayText} title={String(item.Priority || '-')}>
                              {item.Priority || '-'}
                            </div>
                            <div className={styles.copyIcon} onClick={() => handleCopyText(String(item.Priority || '-'))}>
                              <CopyOutlined />
                            </div>
                          </div>

                          <div className={styles.fieldContainer}>
                            <div className={styles.label}>Preconditions</div>
                            <div className={styles.displayTextAutoHeight} title={item.testSteps || '-'}>
                              {item.testSteps || '-'}
                            </div>
                            <div className={styles.copyIcon} onClick={() => handleCopyText(item.testSteps || '-')}>
                              <CopyOutlined />
                            </div>
                          </div>

                          <div className={styles.fieldContainer}>
                            <div className={styles.label}>Test Steps</div>
                            <div className={styles.displayTextAutoHeight} title={item.TestCaseDetail || '-'}>
                              {item.TestCaseDetail || '-'}
                            </div>
                            <div className={styles.copyIcon} onClick={() => handleCopyText(item.TestCaseDetail || '-')}>
                              <CopyOutlined />
                            </div>
                          </div>

                          <div className={styles.fieldContainer}>
                            <div className={styles.label}>Expected Results</div>
                            <div className={styles.displayTextAutoHeight} title={item.ExpectedResult || '-'}>
                              {item.ExpectedResult || '-'}
                            </div>
                            <div className={styles.copyIcon} onClick={() => handleCopyText(item.ExpectedResult || '-')}>
                              <CopyOutlined />
                            </div>
                          </div>

                          <div className={styles.fieldContainer}>
                            <div className={styles.label}>Test Phase</div>
                            <div className={styles.phaseTags}>{renderTestPhase(item.TestPhase)}</div>
                            <div className={styles.copyIcon} onClick={() => handleCopyText(item.TestPhase || '-')}>
                              <CopyOutlined />
                            </div>
                          </div>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <div className={styles.emptyContent}>
                      {loading ? '正在加载数据...' : '暂无原始测试用例数据'}
                    </div>
                  )}
                </div>

                <div className={styles.arrowContainer}>
                  <img src={arrowRightIcon} alt="arrow" className={styles.arrowIcon} />
                </div>

                {/* 右侧：可编辑测试用例 */}
                <div
                  className={styles.testCaseItem}
                  style={{
                    flex: 1,
                    backgroundColor: selectedAction === 'Delete' ? '#FFFAF9' : '#F9FAFF',
                  }}
                >
                  <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: '16px' }}>
                    <h4 className={`${styles.testCaseTitle} ${styles.noBorder}`}>
                      <div className={styles.original}>
                        <div>
                          <div className={`${styles.testCaseTitleTag} ${selectedAction === 'Delete' ? styles.deleteTag : ''}`}>
                            {selectedAction === 'Delete' ? 'Delete' : 'Update'}
                          </div>
                          {selectedAction === 'Delete' ? (
                            <del style={{ textDecorationColor: '#333', fontSize: '16px' }}>Delete Test Cases</del>
                          ) : (
                            <div>Updated Test Cases</div>
                          )}
                        </div>
                      </div>
                      <Dropdown
                        menu={{
                          items: [
                            { key: 'update', label: 'Update', onClick: () => handleActionSelect('Update') },
                            { key: 'delete', label: 'Delete', onClick: () => handleActionSelect('Delete') },
                          ],
                        }}
                        trigger={['click']}
                      >
                        <Button>{selectedAction} <DownOutlined /></Button>
                      </Dropdown>
                    </h4>
                  </div>

                  {editableItems.length === 0 ? (
                    <div className={styles.emptyContent}>
                      {loading ? '正在加载数据...' : '暂无测试用例数据'}
                    </div>
                  ) : (
                    <div style={{ maxHeight: '600px', overflowY: 'auto' }}>
                      {editableItems.map((item, index) => (
                        <div
                          key={item.Id || item.TestId || index}
                          style={{
                            marginBottom: '16px',
                            padding: '12px',
                            border: '1px solid rgb(240, 240, 240)',
                            borderRadius: '4px',
                          }}
                        >
                          <div className={styles.fieldContainer}>
                            <div className={styles.label}>Test Case ID</div>
                            <input
                              className={styles.input}
                              value={item.TestId || item.Id || ''}
                              onChange={(e) => updateTestCase(index, 'TestId', e.target.value)}
                              placeholder="输入测试用例ID"
                            />
                          </div>

                          <div className={styles.fieldContainer}>
                            <div className={styles.label}>Test Case Name</div>
                            <input
                              className={styles.input}
                              value={item.TestName || item.testName || ''}
                              onChange={(e) => updateTestCase(index, 'TestName', e.target.value)}
                              placeholder="输入测试用例名称"
                            />
                          </div>

                          <div className={styles.fieldContainer}>
                            <div className={styles.label}>Module</div>
                            <input
                              className={styles.input}
                              value={item.Module || ''}
                              onChange={(e) => updateTestCase(index, 'Module', e.target.value)}
                              placeholder="输入模块名称"
                            />
                          </div>

                          <div className={styles.fieldContainer}>
                            <div className={styles.label}>Priority</div>
                            <input
                              className={styles.input}
                              type="number"
                              value={item.Priority || ''}
                              onChange={(e) => updateTestCase(index, 'Priority', parseInt(e.target.value) || 0)}
                              placeholder="输入优先级"
                            />
                          </div>

                          {/* Preconditions - 弹窗编辑 */}
                          <div className={styles.fieldContainer}>
                            <div className={styles.label}>Preconditions</div>
                            <TextArea
                              className={styles.textarea}
                              value={item.testSteps || ''}
                              onClick={() => handlePreconditionClick(index, item.testSteps || '')}
                              placeholder="点击编辑前置条件"
                              readOnly
                              autoSize={{ minRows: 2 }}
                            />
                          </div>

                          {/* Test Steps - 弹窗编辑 */}
                          <div className={styles.fieldContainer}>
                            <div className={styles.label}>Test Steps</div>
                            <TextArea
                              ref={(el) => {
                                testStepsInputRefs.current[index] = el;
                              }}
                              className={styles.textarea}
                              value={item.TestCaseDetail || ''}
                              onClick={() => handleTestStepsClick(index, item.TestCaseDetail || '')}
                              placeholder="点击编辑测试步骤"
                              readOnly
                              autoSize={{ minRows: 2 }}
                            />
                          </div>

                          {/* Expected Results - 弹窗编辑 */}
                          <div className={styles.fieldContainer}>
                            <div className={styles.label}>Expected Results</div>
                            <TextArea
                              className={styles.textarea}
                              value={item.ExpectedResult || ''}
                              onClick={() => handleExpectedResultClick(index, item.ExpectedResult || '')}
                              placeholder="点击编辑预期结果"
                              readOnly
                              autoSize={{ minRows: 2 }}
                            />
                          </div>

                          <div className={styles.fieldContainer}>
                            <div className={styles.label}>Test Phase</div>
                            <Select
                              mode="multiple"
                              value={item.TestPhase ? item.TestPhase.split(',').map((phase) => phase.trim()) : []}
                              placeholder="Select Test Phase"
                              style={{ width: '100%' }}
                              allowClear
                              onChange={(values: string[]) => {
                                const stringValue = values.join(', ');
                                updateTestCase(index, 'TestPhase', stringValue);
                              }}
                            >
                              <Select.Option value="Unit Testing">
                                <Tag color="#5ED895">Unit Testing</Tag>
                              </Select.Option>
                              <Select.Option value="Integration Testing">
                                <Tag color="#F7CD5A">Integration Testing</Tag>
                              </Select.Option>
                              <Select.Option value="System Testing">
                                <Tag color="#B5D15F">System Testing</Tag>
                              </Select.Option>
                              <Select.Option value="Acceptance Testing">
                                <Tag color="#5CC4ED">Acceptance Testing</Tag>
                              </Select.Option>
                            </Select>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            </Spin>
          </div>
        </div>
      </div>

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