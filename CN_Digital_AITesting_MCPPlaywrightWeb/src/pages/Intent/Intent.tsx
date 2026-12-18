import React, { useState, useEffect } from 'react';
import { Button, Input, Modal, Form, Spin } from 'antd';
import { useParams, useSearchParams } from 'react-router-dom';
import {
  CheckCircleOutlined,
  MenuOutlined,
  ArrowLeftOutlined,
  AppstoreOutlined,
  PlusOutlined,
  EyeOutlined,
  DeleteOutlined,
  CloseCircleOutlined,
  PlayCircleOutlined,
  BulbOutlined,
  InfoCircleOutlined,
  SaveOutlined
} from '@ant-design/icons';
import { getTestcaseDetail, getTestCaseRunResult, GetListJsonEnvironment, BatchAddCasesAndCreateGroup } from '@/api/projectApi';
import type { suiteDetail } from '@/types/suite';
import { PRIMARY_CTA_GRADIENT_CLASS, modalFooterPairedButtonStyle, primaryCtaButtonStyle } from '@/constants';
import './index.less';

// 定义 TestResult 类型
// interface TestResult {
//   Started: boolean;
//   Steps: any[];
//   VideoUrl?: string;
// }

interface IntentType {
  name: string;
  steps: number[];
  output: string;
}

// 路由参数接口
interface RouteParams {
  id: string;
  [key: string]: string | undefined;
}

const Intent: React.FC = () => {
  // 路由参数
  const { id } = useParams<RouteParams>();
  const [searchParams] = useSearchParams();
  const urlSuiteId = searchParams.get('suiteId');
  const testCaseIdFromQuery = searchParams.get('testCaseId');
  const [environmentId, setEnvironmentId] = useState<string>('');

  // 优先使用查询参数中的 testCaseId，其次使用路由参数中的 id
  const testCaseId = testCaseIdFromQuery || id;

  // 测试用例数据
  const [testDetail, setTestDetail] = useState<suiteDetail>({ TestName: '', Id: '', Module: '', Priority: 0, Role: '' });
  // const [runDetail, setRunDetail] = useState<TestResult>({ Started: true, Steps: [] });
  const [allSteps, setAllSteps] = useState<string[]>([]);
  const [isLoading, setIsLoading] = useState<boolean>(true);
  const [error, setError] = useState<string | null>(null);
  // 视频相关状态
  const [currentVideoUrl, setCurrentVideoUrl] = useState<string>('');
  // const [mediaMode, setMediaMode] = useState<'screenshot' | 'video'>('screenshot');

  // 获取本地存储的项目信息
  const getSelectedProject = () => {
    const projectString = localStorage.getItem('selectedProject');
    return projectString ? JSON.parse(projectString) : 0;
  };

  // 在组件加载时获取环境ID
  useEffect(() => {
    if (urlSuiteId) {
      sessionStorage.setItem('lastSuiteId', urlSuiteId);
    }

    const fetchAndSetEnvironmentId = async () => {
      // 1. 先尝试从 localStorage 获取
      const savedEnvId = sessionStorage.getItem('selectedEnvironmentId');
      if (savedEnvId) {
        setEnvironmentId(savedEnvId);
        console.log('从 localStorage 加载环境ID:', savedEnvId);
        return;
      }

      // 2. 如果没有，则调用接口获取第一条
      const projectId = getSelectedProject();
      try {
        const envResponse = await GetListJsonEnvironment({ projectId });
        if (envResponse?.data?.Data && envResponse.data.Data.length > 0) {
          const firstEnvId = envResponse.data.Data[0].Id;
          setEnvironmentId(firstEnvId);
          console.log('未找到 localStorage 环境ID，使用接口第一条:', firstEnvId);
          // 可选：自动保存到 localStorage（保持一致性）
          sessionStorage.setItem('selectedEnvironmentId', firstEnvId);
        } else {
          console.warn('环境列表为空，无法设置 environmentId');
          setEnvironmentId(''); // 或设为 null，但需确保后续 API 能处理
        }
      } catch (envError) {
        console.error('获取环境列表失败:', envError);
      }
    };

    fetchAndSetEnvironmentId();
  }, [urlSuiteId]);

  // 预定义的意图分组建议
  const defaultIntents: IntentType[] = [];

  // 状态管理
  const [selectedStepIndices, setSelectedStepIndices] = useState<Set<number>>(new Set());
  const [intents, setIntents] = useState<IntentType[]>(JSON.parse(JSON.stringify(defaultIntents))); // 深拷贝
  const [currentView, setCurrentView] = useState<'detail' | 'intent'>('detail');
  const [toast, setToast] = useState({ visible: false, message: '', isError: false });
  const [progressCount, setProgressCount] = useState<number>(0);
  // Modal状态
  const [isGroupModalVisible, setIsGroupModalVisible] = useState(false);
  const [isViewModalVisible, setIsViewModalVisible] = useState(false);
  const [isAddStepsModalVisible, setIsAddStepsModalVisible] = useState(false);
  const [groupInfo, setGroupInfo] = useState<any>(null);
  const [intentName, setIntentName] = useState('');
  const [selectedStepsArray, setSelectedStepsArray] = useState<number[]>([]);
  const [currentIntentIdx, setCurrentIntentIdx] = useState<number>(-1);
  const [stepsToAdd, setStepsToAdd] = useState<Set<number>>(new Set());

  // 获取测试用例详情
  useEffect(() => {
    if (testCaseId && environmentId) {
      fetchTestCaseDetail(testCaseId);
    }
  }, [testCaseId, environmentId]);

  // 获取测试用例详情
  const fetchTestCaseDetail = async (testCaseId: string) => {
    if (!environmentId) {
      console.log('环境ID未设置，跳过获取详情');
      setIsLoading(false);
      return;
    }

    setIsLoading(true);
    setError(null);
    try {
      const detailRes = await getTestcaseDetail({ TestCaseId: testCaseId, environmentId });
      if (detailRes.data.Data) {
        setTestDetail(detailRes.data.Data);
      }

      const runRes = await getTestCaseRunResult({ TestCaseId: testCaseId, environmentId });
      if (runRes.data.Data && runRes.data.Data.Steps) {
        // setRunDetail(runRes.data.Data);
        // 提取步骤文本
        const steps = runRes.data.Data.Steps.map((step: any, index: number) => {
          const stepText = step.action || step.Description || step.Step || `Step ${index + 1}`;
          return stepText;
        });
        setAllSteps(steps);

        // 处理视频 URL
        const videoUrlStr = runRes.data.Data.VideoUrl;
        if (videoUrlStr) {
          const videoUrls = videoUrlStr.split(',').filter((url: string) => url.trim());
          if (videoUrls.length > 0) {
            setCurrentVideoUrl(videoUrls[0]);
            // setMediaMode('video');
          }
        }
      }
    } catch (err) {
      setError('Failed to fetch test case details');
      console.error('Error fetching test case details:', err);
      // 如果API调用失败，使用默认步骤
      setAllSteps([
        "登录系统", "点击'项目管理'菜单", "点击'新建项目'按钮", "在项目名称输入框输入'测试项目'",
        "在项目类型下拉框选择'标注'", "在项目描述输入框输入'这是一个测试项目'", "点击'上传文件'按钮",
        "选择文件 sample_data.csv", "点击'确认上传'", "在权限设置区域勾选'公开'", "点击'高级设置'展开",
        "在负责人输入框选择'张三'", "在截止日期选择器选择'2026-12-31'", "在预算输入框输入'10000'",
        "在标签输入框输入'测试,自动化'", "点击'下一步'按钮", "在成员列表添加'李四'", "在成员列表添加'王五'",
        "设置成员角色为'审核员'", "点击'完成'按钮", "等待页面加载完成", "验证项目列表出现",
        "验证项目名称为'测试项目'", "验证项目类型为'标注'", "验证项目状态为'进行中'",
        "点击项目名称进入详情", "验证项目详情页显示正确信息", "验证文件列表包含上传的文件",
        "验证成员列表包含张三、李四、王五", "验证项目创建成功提示"
      ]);
    } finally {
      setIsLoading(false);
    }
  };

  // 显示提示
  const showToast = (msg: string, isError = false) => {
    setToast({ visible: true, message: msg, isError });
    setTimeout(() => setToast({ visible: false, message: '', isError: false }), 3000);
  };

  // 更新进度
  const updateProgress = (): number => {
    const groupedSteps = new Set<number>();
    intents.forEach((intent: IntentType) => {
      intent.steps.forEach((step: number) => groupedSteps.add(step));
    });
    const count = groupedSteps.size;
    setProgressCount(count);
    return count;
  };

  // 渲染详细步骤视图
  const renderDetailView = () => {
    return (
      <div id="detailView">
        <div className="bg-white border border-gray-200 rounded-lg">
          <div className="px-4 py-3 border-b border-gray-200 bg-gray-50">
            <h3 className="text-sm font-semibold text-gray-700">Original Test Steps ({allSteps.length} steps)</h3>
            <p className=" text-gray-500 mt-1">Click to select multiple steps (Ctrl+Click), then click "Group Selected Steps"</p>
          </div>
          <div id="stepsList" className="divide-y divide-gray-100">
            {allSteps.map((step: any, idx: number) => {
              const isSelected = selectedStepIndices.has(idx);
              const isGrouped = intents.some((i: IntentType) => i.steps.includes(idx));
              const stepClass = "step-item flex items-center gap-3 p-3 hover:bg-gray-50 border-b border-gray-100 " + (isSelected ? "selected" : "") + (isGrouped ? " bg-green-50" : "");
              const badgeClass = isGrouped ? "bg-green-100 text-green-700" : "bg-gray-100 text-gray-600";
              const textClass = "text-sm " + (isGrouped ? "text-gray-500 line-through" : "text-gray-800");

              return (
                <div
                  key={idx}
                  className={stepClass}
                  draggable
                  onDragStart={(e) => {
                    e.dataTransfer.setData('stepIdx', idx.toString());
                    e.dataTransfer.effectAllowed = 'copy';
                  }}
                  onClick={() => {
                    const newSelected = new Set(selectedStepIndices);
                    if (newSelected.has(idx)) {
                      // 如果已选中，取消选中
                      newSelected.delete(idx);
                    } else {
                      // 如果未选中，添加到选中集合
                      newSelected.add(idx);
                    }
                    setSelectedStepIndices(newSelected);
                  }}
                >
                  <MenuOutlined className="text-gray-300 drag-handle" />
                  <div className="flex items-center gap-2 flex-1">
                    <span className={"w-6 h-6 " + badgeClass + " rounded-full flex items-center justify-center  font-medium"}>{idx + 1}</span>
                    <span className={textClass}>{step}</span>
                    {isGrouped && <span className=" text-green-600 ml-2"><CheckCircleOutlined /> grouped</span>}
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      </div>
    );
  };

  // 渲染意图视图
  const renderIntentView = () => {
    return (
      <div id="intentView">
        <div className="bg-white border border-gray-200 rounded-lg">
          <div className="px-4 py-3 border-b border-gray-200 bg-gray-50 flex items-center justify-between">
            <h3 className="text-sm font-semibold text-gray-700 flex items-center gap-2">
              <AppstoreOutlined className="text-blue-500" />
              Intent Groups ({intents.length} intents, {allSteps.length} steps)
            </h3>
            <Button
              type="text"
              size="small"
              onClick={addIntent}
              className=" text-blue-600 hover:text-blue-800"
            >
              <PlusOutlined className="mr-1" /> Add Intent
            </Button>
          </div>
          <div id="intentsContainer" className="p-4 space-y-3">
            {intents.map((intent: IntentType, intentIdx: number) => {
              const stepsHtml = intent.steps.map((stepIdx: number) => (
                <div key={stepIdx} className="flex items-center gap-2 text-sm p-2 bg-gray-50 rounded step-in-intent">
                  <MenuOutlined className="text-gray-300 " />
                  <span className="text-gray-600 w-6">{stepIdx + 1}</span>
                  <span className="flex-1">{allSteps[stepIdx]}</span>
                  <Button
                    type="text"
                    size="small"
                    onClick={() => removeStepFromIntent(intentIdx, stepIdx)}
                    className="text-gray-400 hover:text-red-500 "
                  >
                    <CloseCircleOutlined />
                  </Button>
                </div>
              ));

              return (
                <div key={intentIdx} className="intent-card bg-white border border-gray-200 rounded-lg overflow-hidden">
                  <div className="intent-card-header">
                    <div className="flex items-center gap-3 flex-1">
                      <span className="group-badge text-white  px-2 py-0.5 rounded-full">Intent</span>
                      <Input
                        value={intent.name}
                        onChange={(e) => updateIntentName(intentIdx, e.target.value)}
                        className="intent-name-input text-sm font-medium text-gray-800 bg-transparent border border-gray-200 rounded px-2 py-1 w-72 focus:border-blue-400 focus:outline-none"
                      />
                      <span className=" text-gray-400">@out: {intent.output || 'none'}</span>
                    </div>
                    <div className="flex items-center gap-2">
                      <Button
                        type="text"
                        size="small"
                        onClick={() => previewIntent(intentIdx)}
                        className="text-gray-400 hover:text-blue-600 "
                      >
                        <EyeOutlined />
                      </Button>
                      <Button
                        type="text"
                        size="small"
                        onClick={() => deleteIntent(intentIdx)}
                        className="text-gray-400 hover:text-red-600 "
                      >
                        <DeleteOutlined />
                      </Button>
                    </div>
                  </div>
                  <div className="intent-card-content">
                    {stepsHtml.length > 0 ? stepsHtml : (
                      <p className=" text-gray-400 text-center py-2">No steps yet. Drag steps from left.</p>
                    )}
                    <Button
                      type="text"
                      size="small"
                      onClick={() => openAddStepsModal(intentIdx)}
                      className="mt-2 w-full border-2 border-dashed border-gray-200 rounded-lg p-2 text-center text-gray-400 hover:border-blue-400 hover:text-blue-600 transition"
                    >
                      <PlusOutlined className="mr-1" /> Add steps
                    </Button>
                  </div>
                </div>
              );
            })}
          </div>
        </div>
        <div className="mt-4 p-3 bg-blue-50 border border-blue-200 rounded-lg">
          <div className="flex items-start gap-2">
            <BulbOutlined className="text-blue-500 mt-0.5" />
            <div className=" text-blue-800">
              <p className="font-medium mb-1">💡 Intent Refactoring Tips</p>
              <p>• Each intent = ONE atomic business action</p>
              <p>• Use <code className="bg-white px-1 py-0.5 rounded">@in</code> / <code className="bg-white px-1 py-0.5 rounded">@out</code> for data flow</p>
              <p>• Intent names like <code className="bg-white px-1 py-0.5 rounded">project.xxx</code> help AI reuse</p>
            </div>
          </div>
        </div>
      </div>
    );
  };

  // 检查步骤是否已经被添加到任何 intent 中
  const isStepAlreadyAdded = (stepIdx: number): boolean => {
    return intents.some((intent) => intent.steps.includes(stepIdx));
  };

  // 将选中的步骤组成新意图
  const groupSelectedSteps = () => {
    if (selectedStepIndices.size === 0) {
      showToast('Please select steps first', true);
      return;
    }

    // 检查是否有步骤已经被添加到 intent 中
    const stepsArray = Array.from(selectedStepIndices).sort((a, b) => a - b);
    const alreadyAddedSteps = stepsArray.filter(stepIdx => isStepAlreadyAdded(stepIdx));

    if (alreadyAddedSteps.length > 0) {
      showToast(`Steps ${alreadyAddedSteps.map(idx => idx + 1).join(', ')} have already been added to intents`, true);
      return;
    }

    // 检查步骤序号是否大于最后一个 intent 里最后一条 step 的步骤序号
    if (intents.length > 0) {
      // 获取最后一个 intent
      const lastIntent = intents[intents.length - 1];
      // 获取最后一个 intent 里的最后一条 step 的步骤序号
      const lastStepIdx = Math.max(...lastIntent.steps);
      // 检查选中的步骤是否都大于 lastStepIdx
      const invalidSteps = stepsArray.filter(stepIdx => stepIdx <= lastStepIdx);

      if (invalidSteps.length > 0) {
        showToast(`Steps ${invalidSteps.map(idx => idx + 1).join(', ')} cannot be added. Please select steps after step ${lastStepIdx + 1}`, true);
        return;
      }
    }

    setSelectedStepsArray(stepsArray);
    setIntentName('intent.' + Date.now());
    setIsGroupModalVisible(true);
  };

  // 处理创建意图
  const handleCreateIntent = () => {
    if (!intentName) {
      showToast('Please enter intent name', true);
      return;
    }

    setIntents((prev: IntentType[]) => [...prev, {
      name: intentName,
      steps: selectedStepsArray,
      output: ''
    }]);

    setSelectedStepIndices(new Set());
    showToast('Created intent "' + intentName + '" with ' + selectedStepsArray.length + ' steps');
    setCurrentView('intent');
    setIsGroupModalVisible(false);
  };

  // 打开添加步骤模态框
  const openAddStepsModal = (intentIdx: number) => {
    setCurrentIntentIdx(intentIdx);
    setStepsToAdd(new Set());
    setIsAddStepsModalVisible(true);
  };

  // 处理步骤选择
  const handleStepSelect = (stepIdx: number) => {
    setStepsToAdd(prev => {
      const newSteps = new Set(prev);
      if (newSteps.has(stepIdx)) {
        newSteps.delete(stepIdx);
      } else {
        newSteps.add(stepIdx);
      }
      return newSteps;
    });
  };

  // 处理添加步骤
  const handleAddSteps = () => {
    if (stepsToAdd.size === 0) {
      showToast('Please select steps first', true);
      return;
    }

    const stepsArray = Array.from(stepsToAdd).sort((a, b) => a - b);

    // 检查步骤是否已经被添加到任何 intent 中
    const alreadyAddedSteps = stepsArray.filter(stepIdx => isStepAlreadyAdded(stepIdx));
    if (alreadyAddedSteps.length > 0) {
      showToast(`Steps ${alreadyAddedSteps.map(idx => idx + 1).join(', ')} have already been added to intents`, true);
      return;
    }

    // 检查步骤序号是否大于最后一个 intent 里最后一条 step 的步骤序号
    if (intents.length > 0) {
      const lastIntent = intents[intents.length - 1];
      const lastStepIdx = Math.max(...lastIntent.steps);
      const invalidSteps = stepsArray.filter(stepIdx => stepIdx <= lastStepIdx);

      if (invalidSteps.length > 0) {
        showToast(`Steps ${invalidSteps.map(idx => idx + 1).join(', ')} cannot be added. Please select steps after step ${lastStepIdx + 1}`, true);
        return;
      }
    }

    // 添加步骤到当前 intent
    setIntents(prev => {
      const newIntents = [...prev];
      stepsArray.forEach(stepIdx => {
        if (!newIntents[currentIntentIdx].steps.includes(stepIdx)) {
          newIntents[currentIntentIdx].steps.push(stepIdx);
        }
      });
      newIntents[currentIntentIdx].steps.sort((a, b) => a - b);
      return newIntents;
    });

    showToast(`Added ${stepsArray.length} steps to intent`, false);
    setIsAddStepsModalVisible(false);
  };

  // 添加新意图
  const addIntent = () => {
    setIntentName('intent.' + Date.now());
    setSelectedStepsArray([]);
    setIsGroupModalVisible(true);
  };

  // 删除意图
  const deleteIntent = (intentIdx: number) => {
    Modal.confirm({
      title: 'Confirm Delete',
      content: 'Delete this intent? Steps will become ungrouped.',
      onOk: () => {
        setIntents((prev: IntentType[]) => prev.filter((_, idx) => idx !== intentIdx));
        showToast('Intent deleted');
      },
      okText: 'Confirm',
      cancelText: 'Cancel'
    });
  };

  // 从意图中移除步骤
  const removeStepFromIntent = (intentIdx: number, stepIdx: number) => {
    setIntents((prev: IntentType[]) => {
      const newIntents = [...prev];
      newIntents[intentIdx].steps = newIntents[intentIdx].steps.filter((s: number) => s !== stepIdx);
      return newIntents;
    });
    showToast('Step removed from intent');
  };

  // 更新意图名称
  const updateIntentName = (intentIdx: number, name: string) => {
    setIntents((prev: IntentType[]) => {
      const newIntents = [...prev];
      newIntents[intentIdx].name = name;
      return newIntents;
    });
    showToast('Intent renamed to "' + name + '"');
  };

  // 预览意图
  const previewIntent = (intentIdx: number) => {
    const intent = intents[intentIdx];
    showToast('Preview: ' + intent.name + '\n' + intent.steps.length + ' steps, output: ' + (intent.output || 'none'));
  };

  // 转换为 Group Case
  const convertToGroupCase = async () => {
    const totalSteps = intents.reduce((sum: number, i: IntentType) => sum + i.steps.length, 0);
    if (totalSteps < allSteps.length) {
      showToast('⚠️ Not all steps are grouped! ' + totalSteps + '/' + allSteps.length + ' steps grouped. Please group all steps first.', true);
      return;
    }

    // 检查 testCaseId 是否存在
    if (!testCaseId) {
      showToast('Test case ID is required', true);
      return;
    }

    // 检查 intents 是否为空
    if (intents.length === 0) {
      showToast('At least one intent is required', true);
      return;
    }

    // 检查 environmentId 是否存在
    if (!environmentId) {
      showToast('Environment ID is required', true);
      return;
    }

    // 构建 Group Case 信息
    const groupCaseInfo = {
      name: 'Group: ' + (intents[0]?.name?.split('.')[0] || 'Project') + ' Full Workflow',
      intents: intents.map((intent: IntentType, idx: number) => ({
        name: intent.name,
        steps: intent.steps.map((s: number) => allSteps[s]),
        output: intent.output || 'output_' + idx
      }))
    };

    // 构建 API 参数
    const apiParams = {
      cases: intents.map((intent: IntentType) => ({
        id: 0,
        token: '',
        baseCreateTime: new Date().toISOString(),
        baseCreatorId: 0,
        baseVersion: 0,
        baseModifyTime: new Date().toISOString(),
        baseModifierId: 0,
        baseIsDelete: 0,
        projectId: getSelectedProject(),
        libraryId: 0,
        fileUploadId: 0,
        testId: testCaseId,
        testName: intent.name,
        testCaseDetail: intent.steps.map((s: number) => allSteps[s]).join('\n'),
        module: testDetail.Module || '',
        priority: parseInt(testDetail.Priority?.toString() || '0') || 0,
        status: '',
        expectedResult: '',
        actualResult: '',
        runResult: 0,
        runStatus: 0,
        isLockQuery: true,
        mD5: '',
        tag: '',
        testPhase: '',
        preconditions: '',
        roleId: testDetail.Role || '',
        optimizeBatchLogId: 0,
        casetempId: 0,
        caseArchiveId: 0,
        requestresolution: '',
        isAutomation: 0,
        newCreate: 0
      })),
      environmentId: environmentId
    };

    console.log('API Parameters:', apiParams);

    try {
      // 调用后端 API
      const response = await BatchAddCasesAndCreateGroup(apiParams);

      if (response.data && response.data.Tag === 1) {
        console.log('Group Case created successfully:', response.data);
        showToast('✅ Group Case created! ' + intents.length + ' intents, ' + totalSteps + ' steps. Check the Library.', false);

        // 显示 Group Case 详情
        setGroupInfo(groupCaseInfo);
        setIsViewModalVisible(true);
      } else {
        showToast('Failed to create Group Case: ' + (response.data?.Message || 'Unknown error'), true);
      }
    } catch (error) {
      console.error('Error creating Group Case:', error);
      showToast('Failed to create Group Case. Please try again.', true);
    }
  };

  // 初始化和更新进度
  useEffect(() => {
    updateProgress();
  }, [intents]);

  // 返回到测试用例详情页
  const goBack = () => {
    window.history.back();
  };

  return (
    <>
      <div className="flex flex-col min-h-screen">

        {/* 头部工具栏 */}
        <div className="bg-white border-b border-gray-200 px-6 py-3">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-4">
              <Button
                type="default"
                onClick={goBack}
                className="px-3 py-1.5 bg-white text-gray-700 text-sm rounded-md hover:bg-gray-50 transition"
              >
                <ArrowLeftOutlined className="mr-1" /> Back
              </Button>
              <h2 className="text-lg font-semibold text-gray-900">Convert test steps as intent</h2>
              <div className="flex rounded-md shadow-sm border border-gray-300">
                <Button
                  type="default"
                  onClick={() => setCurrentView('detail')}
                  className={currentView === 'detail' ? 'view-btn px-4 py-1.5 text-sm font-medium rounded-l-md bg-blue-600 text-white' : 'view-btn px-4 py-1.5 text-sm font-medium rounded-l-md bg-white text-gray-700 hover:bg-gray-50'}
                >
                  Detailed Steps
                </Button>
                <Button
                  type="default"
                  onClick={() => setCurrentView('intent')}
                  className={currentView === 'intent' ? 'view-btn px-4 py-1.5 text-sm font-medium rounded-r-md bg-blue-600 text-white' : 'view-btn px-4 py-1.5 text-sm font-medium rounded-r-md bg-white text-gray-700 hover:bg-gray-50'}
                >
                  Intent View
                </Button>
              </div>
              <div className="h-6 w-px bg-gray-300"></div>
              <div className="flex gap-2">
                <Button
                  type="default"
                  onClick={groupSelectedSteps}
                  disabled={selectedStepIndices.size === 0}
                  className="px-3 py-1.5 text-white text-sm rounded-md transition disabled:opacity-50 btn-primary"
                >
                  <AppstoreOutlined className="mr-1" /> Group Selected Steps
                </Button>
                <Button
                  type="default"
                  onClick={convertToGroupCase}
                  className="px-3 py-1.5 text-white text-sm rounded-md transition btn-secondary"
                >
                  <SaveOutlined className="mr-1" /> Convert to Group Case
                </Button>
              </div>
            </div>
            <div className=" text-gray-500">
              <InfoCircleOutlined className="mr-1" /> Select steps → Click "Group" → Name intent
            </div>
          </div>
        </div>

        {/* 下方内容区域 */}
        <div className="flex-1 bg-gray-50">
          <div className="container">
            <div className="flex flex-row gap-4">
              {/* 左侧：用例信息区 */}
              <div className="w-1/3 bg-white border border-gray-200 rounded-lg p-5 overflow-y-auto mr-2.5 mb-2.5">
                <h1 className="text-xl font-semibold text-gray-900 mb-4">Test Case Info</h1>
                <div className="space-y-3">
                  <div>
                    <label className=" text-gray-500 uppercase font-semibold">Test Case ID</label>
                    <p className="text-sm font-medium text-gray-900 mt-1">{testDetail.Id || 'N/A'}</p>
                  </div>
                  <div>
                    <label className=" text-gray-500 uppercase font-semibold">Test Case Name</label>
                    <p className="text-sm font-medium text-gray-900 mt-1">{testDetail.TestName || 'N/A'}</p>
                  </div>
                  <div className="grid grid-cols-2 gap-4">
                    <div>
                      <label className=" text-gray-500 uppercase font-semibold">Module</label>
                      <p className="text-sm text-gray-900 mt-1">{testDetail.Module || 'N/A'}</p>
                    </div>
                    <div>
                      <label className=" text-gray-500 uppercase font-semibold">Priority</label>
                      <p className="text-sm text-gray-900 mt-1">{testDetail.Priority || 'N/A'}</p>
                    </div>
                  </div>
                  <div>
                    <label className=" text-gray-500 uppercase font-semibold">Role</label>
                    <p className="text-sm text-gray-900 mt-1">{testDetail.Role || 'N/A'}</p>
                  </div>
                </div>

                <div className="mt-6">
                  <label className=" text-gray-500 uppercase font-semibold">Video of the running process</label>
                  <div className="bg-gray-100 rounded-lg h-28 flex items-center justify-center border border-gray-200 mt-2">
                    {currentVideoUrl ? (
                      <video
                        controls
                        src={`${import.meta.env.VITE_API_BASE_URL}${currentVideoUrl}`}
                        style={{ width: '100%', height: '100%' }}
                      />
                    ) : (
                      <PlayCircleOutlined className="text-3xl text-gray-400" />
                    )}
                  </div>
                </div>

                <div className="mt-4 p-3 bg-blue-50 rounded-lg">
                  <div className="flex items-center gap-2 text-sm">
                    <BulbOutlined className="text-blue-600" />
                    <span className="font-medium text-blue-800">Refactoring Progress</span>
                  </div>
                  <div className="mt-2  text-blue-700">
                    <span>{progressCount}</span> / {allSteps.length} steps grouped into intents
                  </div>
                  <div className="w-full bg-blue-200 rounded-full h-1.5 mt-1">
                    <div
                      className="bg-blue-600 h-1.5 rounded-full"
                      style={{ width: (progressCount / allSteps.length) * 100 + '%' }}
                    ></div>
                  </div>
                </div>
              </div>

              {/* 右侧：详细步骤/意图视图 */}
              <div className="flex-1 overflow-y-auto">
                {isLoading ? (
                  <div className="flex items-center justify-center h-64">
                    <Spin size="large" tip="Loading test case steps..." />
                  </div>
                ) : error ? (
                  <div className="flex items-center justify-center h-64 text-red-500">
                    <p>{error}</p>
                  </div>
                ) : (
                  <>
                    {/* 详细步骤视图 */}
                    {currentView === 'detail' && renderDetailView()}

                    {/* 意图视图 */}
                    {currentView === 'intent' && renderIntentView()}
                  </>
                )}
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Toast 提示 */}
      {toast.visible && (
        <div className="fixed bottom-5 right-5 text-white px-4 py-2 rounded-lg shadow-lg text-sm transition-all z-50 toast-enter" style={{ backgroundColor: toast.isError ? '#dc2626' : '#10b981' }}>
          <CheckCircleOutlined className="mr-2" /> {toast.message}
        </div>
      )}

      {/* 创建意图 Modal */}
      <Modal
        title={selectedStepsArray.length > 0 ? 'Create New Intent' : 'Add New Intent'}
        open={isGroupModalVisible}
        onOk={handleCreateIntent}
        onCancel={() => setIsGroupModalVisible(false)}
        okText="Save"
        cancelText="Cancel"
        cancelButtonProps={{ style: modalFooterPairedButtonStyle }}
        okButtonProps={{
          type: 'primary',
          className: PRIMARY_CTA_GRADIENT_CLASS,
          style: { ...primaryCtaButtonStyle, ...modalFooterPairedButtonStyle },
        }}
      >
        <Form layout="vertical">
          <Form.Item
            label="Intent Name"
            rules={[{ required: true, message: 'Please enter intent name' }]}
          >
            <Input
              value={intentName}
              onChange={(e) => setIntentName(e.target.value)}
              placeholder="e.g., project.create_project"
            />
          </Form.Item>
          {selectedStepsArray.length > 0 && (
            <Form.Item label="Selected Steps">
              <div className="text-sm text-gray-600">
                {selectedStepsArray.map((idx) => (
                  <div key={idx}>{idx + 1}. {allSteps[idx]}</div>
                ))}
              </div>
            </Form.Item>
          )}
        </Form>
      </Modal>

      {/* 查看 Group Case Modal */}
      <Modal
        title="Group Case Details"
        open={isViewModalVisible}
        onCancel={() => setIsViewModalVisible(false)}
        footer={[
          <Button key="close" onClick={() => setIsViewModalVisible(false)}>
            Close
          </Button>
        ]}
      >
        {groupInfo && (
          <div>
            <div className="mb-4">
              <h4 className="font-semibold">Group: {groupInfo.name}</h4>
            </div>
            <div className="mb-4">
              <h4 className="font-semibold">Intents:</h4>
              <div className="mt-2 space-y-2">
                {groupInfo.intents.map((i: any, idx: number) => (
                  <div key={idx} className="p-2 border rounded">
                    <div className="font-medium">{i.name}</div>
                    <div className="text-sm text-gray-600">{i.steps.length} steps, @out: {i.output}</div>
                  </div>
                ))}
              </div>
            </div>
            <div>
              <h4 className="font-semibold">Data flow:</h4>
              <div className="mt-2 text-sm">
                {intents.map((_, i: number) => 'Case' + (i + 1) + '.' + (intents[i]?.output || 'none')).join(' → ')}
              </div>
            </div>
          </div>
        )}
      </Modal>

      {/* 添加步骤 Modal */}
      <Modal
        title="Add Steps"
        open={isAddStepsModalVisible}
        onCancel={() => setIsAddStepsModalVisible(false)}
        onOk={handleAddSteps}
        okText="Add"
        cancelText="Cancel"
        cancelButtonProps={{ style: modalFooterPairedButtonStyle }}
        okButtonProps={{
          type: 'primary',
          className: PRIMARY_CTA_GRADIENT_CLASS,
          style: { ...primaryCtaButtonStyle, ...modalFooterPairedButtonStyle },
        }}
      >
        <div className="max-h-80 overflow-y-auto">
          {allSteps.map((step: string, idx: number) => {
            const isSelected = stepsToAdd.has(idx);
            const isAdded = isStepAlreadyAdded(idx);

            return (
              <div
                key={idx}
                className={`flex items-center gap-2 p-2 ${isSelected ? 'bg-blue-50' : ''} ${isAdded ? 'opacity-50' : ''}`}
                onClick={() => !isAdded && handleStepSelect(idx)}
                style={{ cursor: isAdded ? 'not-allowed' : 'pointer' }}
              >
                <input
                  type="checkbox"
                  checked={isSelected}
                  onChange={() => !isAdded && handleStepSelect(idx)}
                  disabled={isAdded}
                />
                <span className="w-6 h-6 bg-gray-100 text-gray-600 rounded-full flex items-center justify-center font-medium">{idx + 1}</span>
                <span className="flex-1 text-sm">{step}</span>
                {isAdded && <span className="text-green-600 text-sm">Added</span>}
              </div>
            );
          })}
        </div>
      </Modal>
    </>
  );
};

export default Intent;