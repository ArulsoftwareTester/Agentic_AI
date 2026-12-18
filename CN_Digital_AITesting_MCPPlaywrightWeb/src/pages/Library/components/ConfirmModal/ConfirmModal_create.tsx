import React, { useMemo, useState, useEffect } from 'react';
import { Select, Tag, Spin } from 'antd';
import styles from './ConfirmModal.module.less';
import applyIcon from '../../../../assets/icon/apply.png';
import rightIcon from '../../../../assets/icon/createRight.png';

// 与库页保持一致的测试用例字段类型（若后续统一到 types 则可替换）
interface TestCase {
  Id?: string;
  TestId?: string; // API 中的测试用例ID字段
  TestName?: string;
  Module?: string;
  Priority?: number;
  TestCaseDetail?: string;
  ExpectedResult?: string;
  TestPhase?: string;
  // 兼容别名
  testName?: string;
  testSteps?: string;
  expectedResults?: string;
}

// Breaking Change 数据结构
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
}

// API 响应数据结构
interface ApiResponseData {
  BreakingChange?: BreakingChangeData;
  TestCaseList?: TestCase[];
}

// 保存草稿的数据格式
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

interface ConfirmModalProps {
  visible: boolean;
  onCancel: () => void;
  onConfirm: (data: SaveDraftData[]) => void; // 修改：传递数据给父组件
  onSaveDraft?: (data: SaveDraftData[]) => void; // 修改：传递数据给父组件
  testCase?: TestCase | null;
  testCases?: TestCase[]; // 预留：支持一次展示多个更新项
  // 新增：API 数据
  breakingChangeData?: BreakingChangeData | null;
  apiResponseData?: ApiResponseData | null;
  // 保持向后兼容
  chapterName?: string;
  featureDescription?: string;
  loading?: boolean; // 新增：加载状态
  selectedLibraryId?: string | null; // 新增：选中的库 ID
}

const ConfirmModal: React.FC<ConfirmModalProps> = ({
  visible,
  onCancel,
  onConfirm,
  onSaveDraft,
  testCase,
  testCases,
  breakingChangeData,
  apiResponseData,
  // 保持向后兼容
  chapterName = 'Phone Number Format Validation',
  featureDescription = 'Mandatory validation of valid carrier segments (only supports active mainland China carrier segments such as 13x/14x/15x/17x/18x/19x; excludes virtual segments like 170/171). Added support for international phone numbers, which must include a country code prefix (e.g., +86138001380000). Pure 11-digit numbers will be deemed invalid. Prohibits spaces, parentheses, or other separators (e.g., "138 0013 8000" or "13800138000" are invalid).',
  loading = false,
  selectedLibraryId = null
}) => {
  // 组装展示的列表数据；优先使用 API 数据
  const items: TestCase[] = useMemo(() => {
    // 优先使用 API 响应中的 TestCaseList
    if (apiResponseData?.TestCaseList && apiResponseData.TestCaseList.length > 0) {
      return apiResponseData.TestCaseList;
    }
    // 其次使用传入的 testCases
    if (Array.isArray(testCases) && testCases.length > 0) return testCases;
    // 最后使用单个 testCase
    return testCase ? [testCase] : [];
  }, [testCase, testCases, apiResponseData]);

  // 获取 Breaking Change 信息，优先使用 API 数据
  const displayBreakingChange = useMemo(() => {
    if (apiResponseData?.BreakingChange) {
      return apiResponseData.BreakingChange;
    }
    return breakingChangeData;
  }, [apiResponseData, breakingChangeData]);

  // 构造第一部分显示的数据
  const headerDisplayData = useMemo(() => {
    if (displayBreakingChange) {
      return [
        // { 
        //   label: 'Change ID', 
        //   value: displayBreakingChange.ChangeID || '', 
        //   className: styles.displayText 
        // },
        // { 
        //   label: 'Module', 
        //   value: displayBreakingChange.Module || '', 
        //   className: styles.displayText 
        // },
        {
          label: 'Chapter Name:',
          value: displayBreakingChange.ChangeName || '',
          className: styles.displayText
        },
        {
          label: 'New Feature Descripition:',
          value: displayBreakingChange.ChangeDescription || '',
          className: `${styles.displayText} ${styles.large}`
        }
      ];
    }
    // 向后兼容：使用原有的 chapterName 和 featureDescription
    return [
      { label: 'Chapter Name', value: chapterName, className: styles.displayText },
      { label: 'New Feature Description', value: featureDescription, className: `${styles.displayText} ${styles.large}` }
    ];
  }, [displayBreakingChange, chapterName, featureDescription]);

  // 为每个测试用例创建编辑状态
  const [editableItems, setEditableItems] = useState<TestCase[]>([]);

  // 当items变化时，同步更新editableItems
  useEffect(() => {
    setEditableItems(items.map(item => ({ ...item })));
  }, [items]);

  // 将 editableItems 转换为 API 需要的格式
  const mapToApiFormat = (items: TestCase[]): SaveDraftData[] => {
    return items.map(item => ({
      id: item.Id || '',
      suiteId: '', // 需要从其他地方获取或设置默认值
      testId: item.TestId || item.Id || '',
      testName: item.TestName || item.testName || '',
      module: item.Module || '',
      priority: item.Priority || 0,
      testCaseDetail: item.TestCaseDetail || '',
      testPhase: item.TestPhase || '',
      expectedResult: item.ExpectedResult || item.expectedResults || '',
      status: '', // 需要从其他地方获取或设置默认值
      actualResult: '', // 通常为空或从其他地方获取
      postResult: '', // 通常为空或从其他地方获取
      tag: '', // 需要从其他地方获取或设置默认值
      libraryId: selectedLibraryId || '', // 需要从其他地方获取或设置默认值
      type: '' // 需要从其他地方获取或设置默认值
    }));
  };

  // 保存草稿功能 - 现在只是准备数据并调用回调
  const handleSaveDraft = () => {
    const draftData = mapToApiFormat(editableItems);

    // 将数据传递给父组件处理
    if (onSaveDraft) {
      onSaveDraft(draftData);
    }
  };

  // Apply 功能 - 准备数据并调用回调
  const handleApply = () => {
    const applyData = mapToApiFormat(editableItems);

    // 将数据传递给父组件处理
    onConfirm(applyData);
  };

  // 更新测试用例字段
  const updateTestCase = (index: number, field: keyof TestCase, value: string | number) => {
    setEditableItems(prev =>
      prev.map((item, i) =>
        i === index ? { ...item, [field]: value } : item
      )
    );
  };



  if (!visible) return null;

  return (
    <div className={styles.confirmModal}>
      <div className={styles.modalOverlay} onClick={onCancel}>
        <div className={styles.modal} onClick={(e) => e.stopPropagation()}>
          {/* 第一部分：显示信息和操作按钮 */}
          <div className={styles.header}>
            <div className={styles.infoSection}>
              {headerDisplayData.map((item, index) => (
                <div key={index} className={styles.infoItem}>
                  <label className={styles.label}>{item.label}</label>
                  <div className={item.className} title={item.value}>{item.value}</div>
                </div>
              ))}
            </div>
            <div className={styles.actions}>
              <button className={styles.button} onClick={onCancel}>Cancel</button>
              <button className={`${styles.button} ${styles.draft}`} onClick={handleSaveDraft}>Save Draft</button>
              <button className={`${styles.button} ${styles.primary}`} onClick={handleApply}>
                <img src={applyIcon} alt="apply" className={styles.buttonIcon} />
                Apply
              </button>
              <button
                className={styles.button}
                onClick={onCancel}
                title="Close"
              >
                ✕
              </button>
            </div>
          </div>

          {/* 第二部分：可编辑的测试用例列表 */}

          <div className={styles.content}>
            <Spin spinning={loading}>
              {editableItems.length === 0 ? (
                <div className={styles.emptyContent}>
                  {loading ? '正在加载数据...' : '暂无内容'}
                </div>
              ) : (
                editableItems.map((item, index) => (
                  // 为每个测试用例项添加箭头和内容容器
                  <div key={item.Id || item.testName || index} className={styles.testCaseItemWithArrow}>
                    {/* 左侧箭头 */}
                    <div className={styles.arrowContainer}>
                      <div className={styles.arrowIcon}>
                        <img src={rightIcon} alt="apply" className={styles.buttonIcon} />
                      </div>
                    </div>

                    {/* 右侧测试用例内容 */}
                    <div className={styles.testCaseContent}>
                      <div className={styles.testCaseTitle}>
                        <p className={styles.testCaseTitleTag}>New Create</p>
                        <p className={styles.testCaseTitleFont}>Updated Test Case</p>
                      </div>

                      <div className={styles.fieldContainer}>
                        <label className={styles.label}>Test Case ID</label>
                        <input
                          className={styles.input}
                          value={item.TestId || item.Id || ''}
                          onChange={(e) => updateTestCase(index, 'TestId', e.target.value)}
                          placeholder="输入测试用例ID"
                        />
                      </div>

                      <div className={styles.fieldContainer}>
                        <label className={styles.label}>Test Case Name</label>
                        <input
                          className={styles.input}
                          value={item.TestName || item.testName || ''}
                          onChange={(e) => updateTestCase(index, 'TestName', e.target.value)}
                          placeholder="输入测试用例名称"
                        />
                      </div>

                      <div className={styles.fieldContainer}>
                        <label className={styles.label}>Module</label>
                        <input
                          className={styles.input}
                          value={item.Module || ''}
                          onChange={(e) => updateTestCase(index, 'Module', e.target.value)}
                          placeholder="输入模块名称"
                        />
                      </div>

                      <div className={styles.fieldContainer}>
                        <label className={styles.label}>Priority</label>
                        <input
                          className={styles.input}
                          type="number"
                          value={item.Priority || ''}
                          onChange={(e) => updateTestCase(index, 'Priority', parseInt(e.target.value) || 0)}
                          placeholder="输入优先级"
                        />
                      </div>

                      <div className={styles.fieldContainer}>
                        <label className={styles.label}>Preconditions</label>
                        <textarea
                          className={styles.textarea}
                          value={item.TestCaseDetail || ''}
                          onChange={(e) => updateTestCase(index, 'TestCaseDetail', e.target.value)}
                          placeholder="输入前置条件"
                        />
                      </div>

                      <div className={styles.fieldContainer}>
                        <label className={styles.label}>Test Steps</label>
                        <textarea
                          className={styles.textarea}
                          value={item.testSteps || item.TestCaseDetail || ''}
                          onChange={(e) => updateTestCase(index, 'testSteps', e.target.value)}
                          placeholder="输入测试步骤"
                        />
                      </div>

                      <div className={styles.fieldContainer}>
                        <label className={styles.label}>Expected Results</label>
                        <textarea
                          className={styles.textarea}
                          value={item.expectedResults || item.ExpectedResult || ''}
                          onChange={(e) => updateTestCase(index, 'expectedResults', e.target.value)}
                          placeholder="输入预期结果"
                        />
                      </div>

                      <div className={styles.fieldContainer}>
                        <label className={styles.label}>Test Phase</label>
                        <Select
                          mode="multiple"
                          value={item.TestPhase ? item.TestPhase.split(',').map(phase => phase.trim()) : []}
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
                  </div>
                ))
              )}
            </Spin>
          </div>
        </div>
      </div>
    </div>
  );
};

export default ConfirmModal;