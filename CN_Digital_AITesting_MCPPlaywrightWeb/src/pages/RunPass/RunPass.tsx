import React, { useState, useCallback, useRef, useEffect } from 'react';
import { useNavigate, useLocation } from 'react-router-dom';
import { Button, Steps, message } from 'antd';
import ConfigurationStep from './components/ConfigurationStep';
import ChooseTestCasesStep from './components/ChooseTestCasesStep';
import ExecuteTestCasesStep from './components/ExecuteTestCasesStep';
import ReportStep from './components/ReportStep';
import './index.less';
import { BatchRunSaveForm, BatchSaveForm } from '@/api/projectApi';
import { CommonButton } from '@/components/CommonButton/CommonButton';

const { Step } = Steps;

// 定义第一步表单的数据接口
interface ConfigurationFormData {
  parallelRuntimeEnvironment: number;
  retentionTime: number;
  environmentId: number;
  testingPhase: string;
  siteRepleaseVersion: string;
}

// 定义测试用例项的数据接口
interface TestCaseItem {
  id: number;
  name: string;
  role: string;
  count: number;
  description: string;
  testerName: string;
  isSelected: boolean;
  isManualSelected: boolean;
  suiteId?: string;
  actualCount?: number;
  isBatchRunSuite?: boolean;
  testCaseIds?: string;
}

const TestCaseManagement: React.FC = () => {
  const navigate = useNavigate();
  const location = useLocation();
  // 从路由状态获取 batchRunId（如果是已存在的运行记录）
  const {
    batchRunId: routeBatchRunId,
    isExistingRun: routeIsExistingRun,
    targetStep: routeTargetStep,
    // fromHomeView,
  } = location.state || {};

  // 步骤状态
  const [currentStep, setCurrentStep] = useState<number>(0);
  const [completedSteps, setCompletedSteps] = useState<Set<number>>(new Set([0]));

  // 表单数据状态
  const [configurationFormData, setConfigurationFormData] = useState<ConfigurationFormData | null>(null);

  // 提交状态
  const [isSubmitting, setIsSubmitting] = useState<boolean>(false);

  // batchRunId 状态 - 优先从路由获取，否则为新建状态
  const [batchRunId, setBatchRunId] = useState<string>(routeBatchRunId?.toString() || '');

  // 标记是否为已存在的运行记录
  const [isExistingRun, setIsExistingRun] = useState<boolean>(!!routeIsExistingRun);

  // 存储第二步的测试用例数据
  const [batchRunSuites, setBatchRunSuites] = useState<TestCaseItem[]>([]);
  const [allProjectSuites, setAllProjectSuites] = useState<TestCaseItem[]>([]);

  // 创建ref来获取ChooseTestCasesStep内部的数据
  const chooseTestCasesRef = useRef<{
    getBatchRunModules: () => TestCaseItem[];
    getAllProjectModules: () => TestCaseItem[];
  }>(null);

  // 步骤定义
  const stepItems = [
    { title: 'Configuration', number: '1' },
    { title: 'Choose test cases', number: '2' },
    { title: 'Execute test cases', number: '3' },
    { title: 'Report', number: '4' }
  ];

  // 获取当前选中的项目ID
  const getSelectedProjectId = useCallback((): number => {
    try {
      const projectString = localStorage.getItem('selectedProject');
      return projectString ? JSON.parse(projectString) : 0;
    } catch (error) {
      console.error('Failed to parse selected project:', error);
      return 0;
    }
  }, []);

  // 加载已存在的运行记录
  const loadExistingRun = useCallback(async (id: string) => {
    try {
      // TODO: 调用API获取已存在的运行记录数据
      console.log('Loading existing run with ID:', id);

      setIsExistingRun(true);

      message.info('Loading existing run configuration...');
    } catch (error) {
      console.error('Failed to load existing run:', error);
      message.error('Failed to load existing run');
      // 加载失败时重置为新建状态
      setBatchRunId('');
      setIsExistingRun(false);
      setCurrentStep(0);
    }
  }, []);

  // 创建新的运行记录
  const createNewRun = useCallback(() => {
    console.log('Creating new run');
    setCurrentStep(0);
    setIsExistingRun(false);
    // 清空之前的数据
    setConfigurationFormData(null);
    setBatchRunSuites([]);
    setAllProjectSuites([]);
  }, []);

  // 初始化：根据 batchRunId 加载已有记录或创建新记录
  useEffect(() => {
    if (routeBatchRunId) {
      // 从路由来的，是已存在的运行
      setBatchRunId(routeBatchRunId.toString());
      loadExistingRun(routeBatchRunId.toString());

      // 支持从 Home 的 View / Report 内跳转到指定 step
      const { filterStatus, fromReport } = location.state || {};
      const desiredStep =
        routeTargetStep !== undefined
          ? routeTargetStep
          : fromReport
            ? 2
            : 2;

      setTimeout(() => {
        setCurrentStep(desiredStep);
        setCompletedSteps(new Set(Array.from({ length: desiredStep + 1 }, (_, i) => i)));
        if (fromReport && filterStatus) {
          sessionStorage.setItem('reportFilterStatus', filterStatus);
        }
      }, 200);
    } else {
      // 新建运行
      createNewRun();
    }
  }, [routeBatchRunId, loadExistingRun, createNewRun, location.state]);

  // 处理步骤变化（点击步骤条跳转）
  const handleStepChange = (step: number) => {
    if (step > currentStep + 1 && !completedSteps.has(step)) {
      message.warning('Please complete the current step before proceeding');
      return;
    }
    setCurrentStep(step);
  };

  // 处理配置表单数据变化
  const handleConfigurationDataChange = useCallback((data: ConfigurationFormData) => {
    setConfigurationFormData(data);
  }, []);

  // 接收ChooseTestCasesStep的数据变化
  const handleTestCasesDataChange = useCallback((batchRun: TestCaseItem[], allProject: TestCaseItem[]) => {
    setBatchRunSuites(batchRun);
    setAllProjectSuites(allProject);
  }, []);

  // 验证配置表单
  const validateConfigurationForm = useCallback((): boolean => {
    if (!configurationFormData) {
      message.warning('Please complete the configuration form');
      return false;
    }

    if (!configurationFormData.testingPhase || !configurationFormData.environmentId) {
      message.warning('Please select Testing Environment and Testing Phase');
      return false;
    }

    return true;
  }, [configurationFormData]);

  // 保存配置并调用接口
  // 保存配置并调用接口
  const handleSaveConfiguration = useCallback(async () => {
    if (!validateConfigurationForm()) {
      return;
    }

    const projectId = getSelectedProjectId();
    if (!projectId) {
      message.error('Please select a project first');
      return;
    }

    try {
      setIsSubmitting(true);

      // 基础请求数据
      const baseRequestData = {
        projectId: projectId,
        parallelRuntimeEnvironment: configurationFormData!.parallelRuntimeEnvironment,
        retentionTime: configurationFormData!.retentionTime,
        environmentId: configurationFormData!.environmentId,
        testingPhase: configurationFormData!.testingPhase,
        siteRepleaseVersion: configurationFormData!.siteRepleaseVersion || 'string'
      };

      // 判断是新增还是编辑
      let requestData: any;

      if (batchRunId && isExistingRun) {
        // 编辑模式：如果有batchRunId且是已存在的运行记录
        requestData = {
          ...baseRequestData,
          id: batchRunId // 使用已有的batchRunId作为Id
        };
        console.log('Updating existing configuration with ID:', batchRunId);
      } else {
        // 新增模式：Id传空字符串
        requestData = {
          ...baseRequestData,
          id: '' // 新增时Id传空
        };
        console.log('Creating new configuration');
      }

      console.log('Saving configuration:', requestData);

      const response = await BatchRunSaveForm(requestData);
      if (response.data?.Tag === 1) {
        message.success('Configuration saved successfully');

        if (response.data?.Data) {
          const newBatchRunId = response.data.Data.toString();
          setBatchRunId(newBatchRunId);

          if (!isExistingRun) {
            setIsExistingRun(true);
          }
        }

        setCompletedSteps(prev => new Set([...prev, 0, 1]));
        setCurrentStep(1);
      } else {
        message.error(response.data?.Message || 'Failed to save configuration');
      }
    } catch (error: any) {
      console.error('Save configuration error:', error);
      message.error(error?.message || 'An error occurred while saving configuration');
    } finally {
      setIsSubmitting(false);
    }
  }, [configurationFormData, getSelectedProjectId, navigate, validateConfigurationForm, batchRunId, isExistingRun]);

  // 验证测试用例选择
  const validateTestCases = useCallback((): boolean => {
    // 获取所有选中的测试用例
    const allSelectedItems = [...batchRunSuites, ...allProjectSuites].filter(item => item.isSelected);

    if (allSelectedItems.length === 0) {
      message.warning('Please select at least one test case');
      return false;
    }

    return true;
  }, [batchRunSuites, allProjectSuites]);

  const handleBackToChooseTestCases = useCallback(() => {
    // 直接跳转到第二步
    setCurrentStep(1);

    // 可选：显示提示信息
    message.info('返回选择测试用例页面，您可以添加更多套件');

    // 可选：如果需要刷新第二步的数据，可以在这里调用相关方法
    // 但 ChooseTestCasesStep 组件内部会基于 batchRunId 重新获取数据
  }, []);

  // 保存测试用例选择
  const handleSaveTestCases = useCallback(async () => {
    if (!batchRunId) {
      message.error('Batch Run ID is missing. Please complete configuration first.');
      return;
    }

    if (!validateTestCases()) {
      return;
    }

    try {
      setIsSubmitting(true);

      // 获取所有选中的测试用例
      const allSelectedItems = [...batchRunSuites, ...allProjectSuites].filter(item => item.isSelected);

      // 构建批量保存的请求数据
      const saveData = allSelectedItems.map(item => ({
        batchRunId: batchRunId,
        suiteId: item.suiteId!,
        tester: item.testerName,
        module: item.name
      }));

      console.log('Saving test cases:', saveData);

      const response = await BatchSaveForm(saveData);

      if (response?.data?.Tag === 1) {
        message.success(response.data.Message || 'Test cases saved successfully');
        setCompletedSteps(prev => new Set([...prev, 1, 2]));
        setCurrentStep(2);
      } else {
        message.error(response?.data?.Message || 'Failed to save test cases');
      }
    } catch (error: any) {
      console.error('Save test cases error:', error);
      message.error(error?.message || 'An error occurred while saving test cases');
    } finally {
      setIsSubmitting(false);
    }
  }, [batchRunId, batchRunSuites, allProjectSuites, validateTestCases]);

  // 处理下一步按钮点击
  const handleNext = useCallback(async () => {
    switch (currentStep) {
      case 0:
        // 第一步：保存配置
        await handleSaveConfiguration();
        break;
      case 1:
        // 第二步：保存测试用例选择
        await handleSaveTestCases();
        break;
      case 2:
        setCompletedSteps(prev => new Set([...prev, 2, 3]));
        setCurrentStep(3);
        break;
      case 3:
        // 第四步：已经是最后一步，不做任何操作
        // 可以在这里添加返回首页或完成操作的逻辑
        break;
      default:
        break;
    }
  }, [currentStep, handleSaveConfiguration, handleSaveTestCases]);

  // 处理上一步按钮点击
  const handlePrevious = useCallback(() => {
    if (currentStep > 0) {
      setCurrentStep(currentStep - 1);
    }
  }, [currentStep]);



  // 根据当前步骤渲染对应的组件
  const renderStepContent = useCallback(() => {
    switch (currentStep) {
      case 0:
        return <ConfigurationStep
          onDataChange={handleConfigurationDataChange}
          batchRunId={batchRunId} />;
      case 1:
        return (
          <ChooseTestCasesStep
            batchRunId={batchRunId} // 关键：将batchRunId传递给ChooseTestCasesStep
            onDataChange={handleTestCasesDataChange}
            ref={chooseTestCasesRef}
            key={batchRunId}
          />
        );
      case 2:
        return (
          <ExecuteTestCasesStep
            onAddMoreSuites={handleBackToChooseTestCases}
            batchRunId={batchRunId} // 关键：将batchRunId传递给ExecuteTestCasesStep
          />
        );
      case 3:
        return (
          <ReportStep
            batchRunId={batchRunId} // 关键：将batchRunId传递给ReportStep
          />
        );
      default:
        return <ConfigurationStep onDataChange={handleConfigurationDataChange} />;
    }
  }, [currentStep, batchRunId, handleConfigurationDataChange, handleTestCasesDataChange]);

  // 获取下一步按钮的文本
  const getNextButtonText = useCallback((): string => {
    switch (currentStep) {
      case 0:
        return 'Save and Next →';
      case 1:
        return 'Save Test Cases →';
      case 2:
        return 'View Report →';
      case 3:
        return ''; // 或者直接返回空字符串 ''
      default:
        return 'Next →';
    }
  }, [currentStep]);

  return (
    <div className="testcase-container">
      <h1>
        <span
          className='header-title'
          onClick={() => navigate('/')}
          style={{ cursor: 'pointer' }}
          role="button"
          tabIndex={0}
          onKeyDown={(e) => e.key === 'Enter' && navigate('/')}
        ></span>
        Run Pass
      </h1>

      <div className="header-total">
        <div className="stats-container">
          <div className="stats-item">
            {/* 步骤条 */}
            <div className="steps-container">
              <Steps
                current={currentStep}
                size="small"
                onChange={handleStepChange}
                className="custom-steps"
                labelPlacement="vertical"
              >
                {stepItems.map((item, index) => {
                  const isCurrent = currentStep === index;
                  const isAccessible = completedSteps.has(index) || index <= currentStep + 1;

                  return (
                    <Step
                      key={index}
                      title={
                        <div className="step-title-wrapper" style={{ opacity: isAccessible ? 1 : 0.4 }}>
                          {item.title}
                        </div>
                      }
                      icon={
                        <div
                          className="step-icon"
                          style={{
                            width: '24px',
                            height: '24px',
                            borderRadius: '50%',
                            border: isCurrent ? '1px solid #1890ff' : '1px solid #d9d9d9',
                            background: isCurrent ? '#006BD3' : 'transparent',
                            display: 'flex',
                            alignItems: 'center',
                            justifyContent: 'center',
                            fontSize: '12px',
                            fontWeight: 500,
                            color: isCurrent ? '#fff' : isAccessible ? '#666' : '#bbb',
                            transition: 'all 0.3s',
                            marginTop: '10px',
                            cursor: isAccessible ? 'pointer' : 'not-allowed'
                          }}
                        >
                          {item.number}
                        </div>
                      }
                      className={`step-item ${isCurrent ? 'active-step' : ''}`}
                      style={{ cursor: isAccessible ? 'pointer' : 'not-allowed' }}
                    />
                  );
                })}
              </Steps>
            </div>
          </div>
        </div>

        {/* 右侧按钮区域 */}
        <div className="action-buttons">
          <Button
            style={{
              marginRight: 8,
              border: '1px solid #BCC2CC',
              width: '110px',
              height: '32px',
              borderRadius: '13px'
            }}
            onClick={handlePrevious}
            disabled={currentStep === 0 || isSubmitting}
          >
            ← Previous
          </Button>
          {currentStep < stepItems.length - 1 && (
            <CommonButton
              onClick={handleNext}
              style={{
                width: '204px',
                height: '32px'
              }}
              disabled={isSubmitting}
              loading={isSubmitting}
            >
              {getNextButtonText()}
            </CommonButton>
          )}
        </div>
      </div>

      <div className="table-wrapper">
        <div className="testcase-table">
          <div>
            {renderStepContent()}
          </div>
        </div>
      </div>
    </div>
  );
};

export default TestCaseManagement;