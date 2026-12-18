import { Dropdown, Button, message, Tag, Space } from 'antd';
import React, { useState, useEffect, useRef } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  CaretDownOutlined,
  PlusCircleOutlined,
  AppstoreAddOutlined,
  SettingOutlined,
} from '@ant-design/icons';
import { useQuery } from 'react-query';
import { createOrUpadteProject, deleteProject } from '@/api/projectApi';
import styles from './ProjectSelector.module.less';
import ActionModal from '@/components/CommonActionModal/ActionModal';
import DeleteConfirmModal from '@/components/CustomModal/CustomModal';
import { useAppContext } from '@/context/AppContext';
import { fetchProjectListForUser } from '@/hooks/useProjectDefaultPlatform';
import BatchActionModal from '../ActionModal/ActionModal';

type ProjectSelectorProps = {
  onProjectChange?: (projectId: string) => void;
};

interface FieldConfig {
  name: string;
  label: string;
  type: "number" | "text" | "password" | "input";
  placeholder?: string;
  rules: { required: boolean; message: string; }[];
}

// 添加自定义字段配置类型
type BatchFieldConfig = {
  name: string;
  label: string;
  type: 'number' | 'text' | 'select' | 'radio' | 'password' | 'checkbox' | 'import' | 'groupTitle';
  placeholder?: string;
  rules?: any[];
  options?: { value: string; label: string }[];
  customRender?: React.ReactNode;
};

// 项目接口 - 根据API返回的数据结构定义
interface Project {
  Id: string;
  Name: string;
  IsInUse: boolean;
  // App 渠道配置 JSON（Project Setting 保存：{appPlatform, appiumServerUrl}）
  AppSettingsJson?: string | null;
  // 可能还有其他字段，根据实际API返回添加
  [key: string]: any;
}

// App 渠道配置结构（AppSettingsJson 反序列化目标）
interface ProjectAppSettings {
  appPlatform: string;
  appiumServerUrl: string;
}

// 解析项目 AppSettingsJson：空/畸形/非对象容错返回 null（视为"无配置"）
const parseAppSettings = (raw?: string | null): ProjectAppSettings | null => {
  if (!raw) return null;
  try {
    const parsed = JSON.parse(raw);
    if (parsed && typeof parsed === 'object' && !Array.isArray(parsed)) {
      return {
        appPlatform: typeof parsed.appPlatform === 'string' ? parsed.appPlatform : 'web',
        appiumServerUrl: typeof parsed.appiumServerUrl === 'string' ? parsed.appiumServerUrl : '',
      };
    }
    return null;
  } catch {
    return null;
  }
};

const ProjectSelector: React.FC<ProjectSelectorProps> = ({ onProjectChange }) => {
  const navigate = useNavigate();

  const { user } = useAppContext();

  // 新增：悬停状态映射
  const [hoveredProjectId, setHoveredProjectId] = useState<string | null>(null);

  // 新增：存储当前操作的项目ID和名称
  const [currentProject, setCurrentProject] = useState<{
    id: string;
    name: string;
    isInUse?: boolean;
  } | null>(null);

  const fetchData = async () => {
    // 项目列表取数逻辑收敛到共享 hook（创建用例抽屉默认平台继承复用同一份缓存）
    return fetchProjectListForUser(user);
  };

  const { data, refetch, isLoading } = useQuery(
    ['ProjectList', user?.UserId],
    fetchData,
    {
      enabled: !!user,
      staleTime: 5 * 60 * 1000,
      cacheTime: 10 * 60 * 1000,
    }
  );

  const [selectedProjectId, setSelectedProjectId] = useState<string | null>(null);
  const [selectedProjectName, setSelectedProjectName] = useState<string>('Create new project');
  const [deleteModalVisible, setDeleteModalVisible] = useState(false);
  const [projectToDelete, setProjectToDelete] = useState<string | null>(null);
  const [deleteLoading, setDeleteLoading] = useState(false);
  const [isProjectListEmpty, setIsProjectListEmpty] = useState(true);
  const [isCopyModalVisible, setIsCopyModalVisible] = useState(false);
  const [isBatchModalVisible, setIsBatchModalVisible] = useState(false);

  // 打开设置弹窗时回显的 App 配置快照（保存时判断"用户是否改动过 App 配置"）
  const appSettingsEchoRef = useRef<{ existed: boolean; values: ProjectAppSettings }>({
    existed: false,
    values: { appPlatform: 'web', appiumServerUrl: '' },
  });

  // 监听项目列表变化，更新列表是否为空的状态
  useEffect(() => {
    setIsProjectListEmpty(!data || data.length === 0);
  }, [data]);

  // 处理项目选择逻辑 - 优化版本
  useEffect(() => {
    // 如果正在加载或数据为空，不执行任何操作
    if (isLoading || !data) {
      return;
    }

    // 如果列表为空，默认显示创建新项目
    if (data.length === 0) {
      setSelectedProjectId(null);
      setSelectedProjectName('Create new project');
      return;
    }

    // 尝试获取本地存储的上次选择的项目
    const savedProjectId = localStorage.getItem('selectedProject');
    let targetProject = null;

    if (savedProjectId) {
      try {
        const projectId = JSON.parse(savedProjectId);
        targetProject = data.find((project: Project) => project.Id === projectId);
      } catch (error) {
        console.error('Failed to parse selected project:', error);
        localStorage.removeItem('selectedProject');
      }
    }

    // 如果没有找到保存的项目，使用第一个项目
    if (!targetProject) {
      targetProject = data[0];
    }

    // 设置选中的项目
    if (targetProject) {
      setSelectedProjectId(targetProject.Id);
      setSelectedProjectName(targetProject.Name);
      // 只在需要时更新 localStorage
      if (savedProjectId !== JSON.stringify(targetProject.Id)) {
        localStorage.setItem('selectedProject', JSON.stringify(targetProject.Id));
      }
    }
  }, [data, isLoading]);

  const handleConfirm = async (values: { projectName: string }) => {
    try {
      const result = await createOrUpadteProject({ name: values.projectName });
      if (result?.status !== 200) {
        throw new Error(result.data.message || '创建失败');
      }
      message.success('创建成功');
      refetch();
      setIsCopyModalVisible(false);
    } catch (error) {
      console.error('创建项目失败:', error);
      message.error('创建项目失败，请重试');
    }
  };

  const handleDeleteConfirm = async () => {
    // 使用 currentProject 或 projectToDelete
    if (!currentProject?.id && !projectToDelete) {
      message.warning('无法获取项目ID');
      return;
    }

    // 获取要删除的项目ID（已经是字符串类型）
    const deleteId = currentProject?.id || projectToDelete;

    if (!deleteId) {
      message.warning('无法获取项目ID');
      return;
    }

    setDeleteLoading(true);
    try {
      // 直接传递字符串ID，不需要转换
      const result = await deleteProject({ Id: deleteId });

      // 检查返回结果
      if (result?.data?.Tag !== 1) {
        throw new Error(result?.data?.message || '删除失败');
      }

      message.success('删除成功');
      localStorage.removeItem('activeThemeId');

      // 如果删除的是当前选中的项目，清除选中状态
      if (deleteId === selectedProjectId) {
        setSelectedProjectId(null);
        setSelectedProjectName('Create new project');
        localStorage.removeItem('selectedProject');
      }

      // 刷新项目列表
      await refetch();

      // 关闭模态框并清除状态
      setDeleteModalVisible(false);
      setCurrentProject(null);
      setProjectToDelete(null);

    } catch (error) {
      console.error('删除项目失败:', error);
      message.error(error instanceof Error ? error.message : '删除失败，请重试');
    } finally {
      setDeleteLoading(false);
    }
  };

  // 修改：处理打开设置模态框
  const handleSettingModal = (projectId: string, projectName: string, isInUse: boolean) => (event: React.MouseEvent<HTMLElement>) => {
    event.stopPropagation();
    // 保存当前项目信息
    setCurrentProject({
      id: projectId,  // 直接使用字符串
      name: projectName,
      isInUse: isInUse
    });
    // 回显 App 渠道配置：从当前项目 AppSettingsJson 解析（空/畸形 → 默认 web/空串）
    const project = data?.find((item: Project) => item.Id === projectId);
    const appSettings = parseAppSettings(project?.AppSettingsJson);
    // 快照用于保存时判断"用户是否改动过 App 配置"
    appSettingsEchoRef.current = {
      existed: !!appSettings,
      values: appSettings ?? { appPlatform: 'web', appiumServerUrl: '' },
    };
    // 设置当前项目信息到表单，保持 projectName 可编辑
    setBatchFormValues({
      projectName: projectName, // 设置初始值，但允许用户修改
      optionType: isInUse ? 'inuse' : 'unused',
      libraryId: '',
      newLibraryName: '',
      description: '',
      appPlatform: appSettings?.appPlatform || 'web',
      appiumServerUrl: appSettings?.appiumServerUrl || '',
    });
    setIsBatchModalVisible(true);
  };

  // 新增：处理打开删除确认模态框
  const handleOpenDeleteModal = () => {
    // 关闭BatchActionModal
    setIsBatchModalVisible(false);

    // 检查是否有当前项目信息
    if (currentProject && currentProject.id) {
      // 直接使用字符串ID
      setProjectToDelete(currentProject.id);
      setDeleteModalVisible(true);
    } else {
      message.warning('无法获取项目信息');
    }
  };

  const handleCloseDeleteModal = () => {
    setDeleteModalVisible(false);
    setProjectToDelete(null);
    setCurrentProject(null); // 清除当前项目信息
  };

  const handleProjectSelect = (projectId: string, projectName: string) => {
    setSelectedProjectId(projectId);
    setSelectedProjectName(projectName);
    localStorage.setItem('selectedProject', JSON.stringify(projectId));

    // 添加时间戳确保URL变化
    const timestamp = new Date().getTime();

    if (typeof onProjectChange === 'function') {
      onProjectChange(projectId);
    }

    // 添加时间戳参数强制刷新页面
    navigate(`/home?refresh=${timestamp}`);
  };

  // 处理点击下拉按钮的逻辑
  const handleDropdownClick = () => {
    localStorage.removeItem('activeThemeId');
    if (isProjectListEmpty) {
      // 如果列表为空，直接打开创建项目模态框
      setIsCopyModalVisible(true);
    }
  };

  // 修改：根据项目的IsInUse字段渲染状态标签
  const renderStatusTag = (project: Project) => {
    return project.IsInUse ? (
      <Tag color="green" style={{ marginLeft: 8, fontSize: 12 }}>
        In Use
      </Tag>
    ) : (
      <Tag color="default" style={{ marginLeft: 8, fontSize: 12 }}>
        Unused
      </Tag>
    );
  };

  // 修改：渲染项目项内容 - 根据悬停状态显示不同内容
  const renderProjectItem = (project: Project) => {
    const isHovered = hoveredProjectId === project.Id;

    return (
      <Space
        onMouseEnter={() => setHoveredProjectId(project.Id)}
        onMouseLeave={() => setHoveredProjectId(null)}
        style={{ width: '100%', justifyContent: 'space-between' }}
      >
        <span>{project.Name}</span>
        {isHovered ? (
          // 悬停状态：显示设置图标，传入IsInUse状态
          <SettingOutlined
            style={{ fontSize: 16, marginLeft: 8, cursor: 'pointer' }}
            onClick={handleSettingModal(project.Id, project.Name, project.IsInUse)}
          />
        ) : (
          // 非悬停状态：根据IsInUse字段显示状态标签
          renderStatusTag(project)
        )}
      </Space>
    );
  };


  const handleBatchAddToSuite = async (values: any) => {
    try {
      const isInUse = values.optionType === 'inuse';
      // App 渠道配置提交口径：项目已有配置，或用户改动过 App 配置时才提交；
      // 无配置且未改动传 null（后端 null=不修改，避免无谓覆盖）
      const appValues = {
        appPlatform: values.appPlatform || 'web',
        appiumServerUrl: values.appiumServerUrl || '',
      };
      const echo = appSettingsEchoRef.current;
      const appChanged = JSON.stringify(echo.values) !== JSON.stringify(appValues);
      const appSettingsJson = echo.existed || appChanged ? JSON.stringify(appValues) : null;
      const params = {
        name: values.projectName,
        id: currentProject?.id, // 当前操作的项目ID
        isInUse: isInUse,
        appSettingsJson: appSettingsJson,
      };

      console.log('更新项目参数:', params);

      const result = await createOrUpadteProject(params);
      console.log('更新项目参数111:', result);
      if (result?.data.Tag !== 1) {
        throw new Error(result.data.message || '更新失败');
      }

      message.success('更新成功');
      setIsBatchModalVisible(false);
      setCurrentProject(null); // 清除当前项目信息
      refetch(); // 刷新项目列表

      // 如果更新的是当前选中的项目，更新显示的项目名称
      if (selectedProjectId === currentProject?.id) {
        setSelectedProjectName(values.projectName);
      }

    } catch (error) {
      console.error('更新项目失败:', error);
      message.error('更新失败，请重试');
    }
  };

  const [batchFormValues, setBatchFormValues] = useState({
    projectName: '',
    optionType: 'inuse' as 'inuse' | 'unused',
    libraryId: '',
    newLibraryName: '',
    description: '',
    appPlatform: 'web',
    appiumServerUrl: '',
  });

  const getBatchFormFields = (): BatchFieldConfig[] => [
    {
      name: 'projectName',
      label: 'Project Name',
      type: 'text',
      placeholder: 'Please enter project name',
      rules: [{ required: true, message: 'Please enter project name!' }],
    },
    {
      name: 'optionType',
      label: 'Project in use/unused',
      type: 'radio',
      rules: [{ required: true, message: 'Please choose an option' }],
      options: [
        { label: 'In use', value: 'inuse' },
        { label: 'Unused', value: 'unused' },
      ],
    },
    {
      name: 'appGroupTitle',
      label: 'App 渠道配置（Appium）',
      type: 'groupTitle',
    },
    {
      name: 'appPlatform',
      label: 'App Platform',
      type: 'select',
      placeholder: 'Please select app platform',
      options: [
        { label: 'Web', value: 'web' },
        { label: 'Android', value: 'android' },
        { label: 'iOS', value: 'ios' },
      ],
    },
    {
      name: 'appiumServerUrl',
      label: 'Appium Server URL',
      type: 'text',
      placeholder: 'Please enter Appium server URL (optional)',
      rules: [{ pattern: /^https?:\/\/\S+$/i, message: 'Please enter a valid URL (http/https)' }],
    },
  ];
  const projectMenuItems = [
    ...(user?.UserName === "admin" ? [
      {
        key: 'create',
        label: (
          <span className={styles.projectCreateButton} onClick={() => setIsCopyModalVisible(true)}>
            <PlusCircleOutlined style={{ marginRight: 6 }} />
            Create new project
          </span>
        ),
      }
    ] : []),
    ...(data?.map((project: Project) => ({
      key: project.Id,
      label: renderProjectItem(project),
    })) || []),
  ];

  const projectMenu = {
    onClick: (eventObj: any) => {
      console.log('projectMenu被点了', data);
      if (eventObj.key !== 'create') {
        const selectedProject = data?.find((project: Project) => project.Id === eventObj.key);
        if (selectedProject) {
          handleProjectSelect(eventObj.key, selectedProject.Name);
          sessionStorage.setItem('selectedEnvironmentId', '');
          sessionStorage.setItem('selectedEnvironmentName', '')
        }
      }
    },
    items: projectMenuItems,
  };

  // 定义表单字段配置
  const createProjectFields: FieldConfig[] = [
    {
      name: 'projectName',
      label: 'Project Name',
      type: 'input',
      placeholder: 'Please enter project name',
      rules: [
        { required: true, message: 'Please enter project name!' },
      ]
    }
  ];

  // 处理BatchActionModal关闭
  const handleBatchModalCancel = () => {
    setIsBatchModalVisible(false);
    setCurrentProject(null); // 清除当前项目信息
  };

  return (
    <>
      <Dropdown menu={projectMenu} trigger={['click']}>
        <Button
          type="text"
          className={styles.projectSelectBtn}
          icon={<AppstoreAddOutlined />}
          onClick={handleDropdownClick}
          loading={isLoading}
        >
          {isLoading ? 'Loading...' : selectedProjectName}{' '}
          {!isLoading && <CaretDownOutlined style={{ fontSize: 10, marginLeft: 4 }} />}
        </Button>
      </Dropdown>

      <ActionModal
        title="Create new project"
        visible={isCopyModalVisible}
        onOk={handleConfirm}
        onCancel={() => setIsCopyModalVisible(false)}
        confirmText="Confirm"
        fields={createProjectFields}
      />

      <DeleteConfirmModal
        visible={deleteModalVisible}
        title="Confirm Delete"
        content="Are you sure you want to delete this project? This action cannot be undone."
        onConfirm={handleDeleteConfirm}
        onCancel={handleCloseDeleteModal}
        confirmLoading={deleteLoading}
      />

      {/* 弹窗组件 */}
      <BatchActionModal
        title="Project Setting"
        visible={isBatchModalVisible}
        onOk={handleBatchAddToSuite}
        onCancel={handleBatchModalCancel}
        onDelete={handleOpenDeleteModal}
        confirmText="Save"
        fields={getBatchFormFields()}
        values={batchFormValues}
        onChange={(values) =>
          setBatchFormValues((prev) => ({ ...prev, ...(values as Partial<typeof prev>) }))
        }
      />
    </>
  );
};

export { ProjectSelector };