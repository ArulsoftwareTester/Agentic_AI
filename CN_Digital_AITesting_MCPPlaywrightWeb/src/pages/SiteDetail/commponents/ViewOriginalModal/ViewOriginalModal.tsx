import React, { useState, useEffect } from 'react';
import { Spin, message } from 'antd';
import styles from './ViewOriginalModal.module.less';

import arrowRightIcon from '../../../../assets/icon/createRight.png';
import { GetCaseDetailByTestCaseId } from '@/api/projectApi';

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

interface CaseTempData {
  ProjectId?: number | null;
  FileUploadId?: number | null;
  TestId?: string;
  TestName?: string;
  TestCaseDetail?: string;
  Module?: string;
  Priority?: number;
  ExpectedResult?: string;
  Preconditions?: string | null;
  RoleId?: string;
  Status?: number;
  CaseArchiveId?: number;
  OptimizeBatchLogId?: number;
  ReasonsOptimization?: string | null;
  BaseVersion?: number | null;
  BaseModifyTime?: string | null;
  BaseModifierId?: number | null;
  BaseCreateTime?: string | null;
  BaseCreatorId?: number | null;
  Id?: string;
  Token?: string | null;
  Role?: string;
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
}) => {
  // 状态管理
  const [caseArchiveData, setCaseArchiveData] = useState<CaseArchiveData | null>(null);
  const [caseTempData, setCaseTempData] = useState<CaseTempData | null>(null);
  const [isLoadingCaseArchive, setIsLoadingCaseArchive] = useState(false);
  // const [hasOptimizedData, setHasOptimizedData] = useState(false);
  // 当modal可见时，加载数据
  useEffect(() => {
    const loadData = async () => {
      if (!visible) return;

      if (pageSource === 'main') {
        setIsLoadingCaseArchive(true);

        try {
          // 情况1: 使用原始数据作为左侧显示
          if (originalTestCaseData) {
            console.log('使用主页面传递的原始数据:', originalTestCaseData);
            setCaseArchiveData(convertTestCaseToCaseArchive(originalTestCaseData));
          }

          // 情况2: 如果有caseTempId，尝试获取数据
          if (caseTempId && caseTempId !== '0' && caseTempId !== 'null' && caseTempId !== '') {
            console.log('正在获取数据，caseTempId:', caseTempId);
            const response = await GetCaseDetailByTestCaseId({
              testCaseId: caseTempId
            });

            console.log('API响应:=======', response);

            const responseData = response.data.Data;

            if (responseData) {
              // 设置CaseArchive数据（左侧）
              if (responseData.CaseArchive) {
                setCaseArchiveData(responseData.CaseArchive);
                console.log('设置CaseArchive数据:', responseData.CaseArchive);
              }

              // 设置CaseTemp数据（右侧）
              if (responseData.CaseTemp) {
                setCaseTempData(responseData.CaseTemp);
                console.log('设置CaseTemp数据:', responseData.CaseTemp);
              }

          

              // 如果有CaseTemp数据，标记为已有优化数据
              // if (responseData.CaseTemp) {
              //   setHasOptimizedData(true);
              // }
            }
          }
        } catch (error) {
          console.error('获取数据失败:', error);
          message.error('获取数据失败');

          // 出错时，使用原始数据
          if (originalTestCaseData) {
            setCaseArchiveData(convertTestCaseToCaseArchive(originalTestCaseData));
            console.log('接口出错，使用原始数据作为回退');
          }
        } finally {
          setIsLoadingCaseArchive(false);
        }
      }
    };

    loadData();
  }, [visible, caseTempId, pageSource, originalTestCaseData]);

  // 当modal关闭时清空数据
  useEffect(() => {
    if (!visible) {
      setCaseArchiveData(null);
      setCaseTempData(null);
  
      // setHasOptimizedData(false);

    }
  }, [visible]);

  // 处理CaseTemp数据中的RoleId到Role的转换
  const getCaseTempWithRole = (data: CaseTempData) => {
    if (!data) return null;

    // 如果已经有Role字段，直接返回
    if (data.Role) {
      return data;
    }

    // 否则从RoleId中提取Role
    return {
      ...data,
      Role: data.RoleId || ''
    };
  };

  // 渲染测试用例卡片
  const renderTestCaseCard = (
    data: CaseArchiveData | CaseTempData | null,
    title: string,
    isRightSide?: boolean
  ) => {
    // 如果是右侧卡片且数据是CaseTemp，处理Role字段
    let displayData = data;
    if (isRightSide && data && 'RoleId' in data) {
      displayData = getCaseTempWithRole(data as CaseTempData);
    }

    return (
      <div className={`${styles.testCaseItem} ${isRightSide ? styles.rightTestCase : styles.leftTestCase}`}>
        <h4 className={styles.testCaseTitle}>
          <div className={styles.original}>
            {title}
          </div>
        </h4>

        {displayData ? (
          <div className={styles.testCaseList}>
            <div className={styles.testCaseCard}>
              {/* 短文本字段 */}
              <div className={`${styles.fieldContainer} ${styles.shortText}`}>
                <div className={styles.label}>Test Case ID</div>
                <div className={styles.displayText} title={displayData.TestId || '-'}>
                  {displayData.TestId || '-'}
                </div>
              </div>

              <div className={`${styles.fieldContainer} ${styles.shortText}`}>
                <div className={styles.label}>Test Case Name</div>
                <div className={styles.displayText} title={displayData.TestName || '-'}>
                  {displayData.TestName || '-'}
                </div>
              </div>

              <div className={`${styles.fieldContainer} ${styles.shortText}`}>
                <div className={styles.label}>Module</div>
                <div className={styles.displayText} title={displayData.Module || '-'}>
                  {displayData.Module || '-'}
                </div>
              </div>

              <div className={`${styles.fieldContainer} ${styles.shortText}`}>
                <div className={styles.label}>Priority</div>
                <div className={styles.displayText} title={String(displayData.Priority || '-')}>
                  {displayData.Priority || '-'}
                </div>
              </div>

              <div className={`${styles.fieldContainer} ${styles.shortText}`}>
                <div className={styles.label}>Role</div>
                <div className={styles.displayText} title={'Role' in displayData ? displayData.Role || '-' :
                  ('RoleId' in displayData ? displayData.RoleId || '-' : '-')}>
                  {'Role' in displayData ? displayData.Role || '-' :
                    ('RoleId' in displayData ? displayData.RoleId || '-' : '-')}
                </div>
              </div>

              {/* 长文本字段 - 使用滚动区域 */}
              <div className={`${styles.fieldContainer} ${styles.longText}`}>
                <div className={styles.label}>Preconditions</div>
                <div className={styles.displayText} title={displayData.Preconditions || '-'}>
                  {formatTextWithLineBreaks(displayData.Preconditions || '-')}
                </div>
              </div>

              <div className={`${styles.fieldContainer} ${styles.longText}`}>
                <div className={styles.label}>Test Steps</div>
                <div className={styles.displayText} title={displayData.TestCaseDetail || '-'}>
                  {formatTextWithLineBreaks(displayData.TestCaseDetail || '-')}
                </div>
              </div>

              <div className={`${styles.fieldContainer} ${styles.longText}`}>
                <div className={styles.label}>Expected Results</div>
                <div className={styles.displayText} title={displayData.ExpectedResult || '-'}>
                  {formatTextWithLineBreaks(displayData.ExpectedResult || '-')}
                </div>
              </div>

              {/* 右侧卡片显示优化原因 */}
              {isRightSide && 'ReasonsOptimization' in displayData && displayData.ReasonsOptimization && (
                <div className={`${styles.fieldContainer} ${styles.longText}`}>
                  <div className={styles.label}>Optimization Reasons</div>
                  <div className={styles.displayText}>
                    {formatTextWithLineBreaks(displayData.ReasonsOptimization)}
                  </div>
                </div>
              )}
            </div>
          </div>
        ) : (
          <div className={styles.emptyContent}>
            No test case data available
          </div>
        )}
      </div>
    );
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



  if (!visible) return null;

  return (
    <div className={styles.confirmModal}>
      <div className={styles.modalOverlay} onClick={onCancel}>
        <div className={styles.modal} onClick={(e) => e.stopPropagation()}>
          <div className={styles.header}>
            <h1>View Original Test Case</h1>
            <div className={styles.actions}>
              <button className={styles.button} onClick={onCancel}>Close</button>
              <div onClick={onCancel} title="Close" style={{ marginTop: '5px' }}>✕</div>
            </div>
          </div>

          <div className={styles.content}>
            <Spin spinning={isLoadingCaseArchive} tip="Loading test case data...">
              <div className={styles.comparisonContainer}>
                {/* 左侧列 - CaseArchive原始测试用例信息 */}
                <div className={styles.leftColumn}>
                  {renderTestCaseCard(caseArchiveData, 'Original Test Case', false)}
                </div>

                {/* 中间列 - 箭头 */}
                <div className={styles.middleColumn}>
                  <div className={styles.arrowContainer}>
                    <img src={arrowRightIcon} alt="arrow" className={styles.arrowIcon} />
                  </div>
                </div>

                {/* 右侧列 - CaseTemp优化后的结果 */}
                <div className={styles.rightColumn}>
                  <div className={styles.rightColumnContent}>
                    {renderTestCaseCard(caseTempData, 'Current Test Case', true)}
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