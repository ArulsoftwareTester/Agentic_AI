import React, { useState } from 'react';
import { Button, ConfigProvider, message } from 'antd';
import { createStyles } from 'antd-style';
import type { ButtonProps } from 'antd/lib';

const useStyle = createStyles(({ prefixCls, css }) => ({
  linearGradientButton: css`
    &.${prefixCls}-btn-primary:not([disabled]):not(
        .${prefixCls}-btn-dangerous
      ) {
      > span {
        position: relative;
        z-index: 1;
      }

      &::before {
        content: '';
        background-image: linear-gradient(90deg, #00359b 0%, #5b21b6 45%, #e6007e 100%);
        position: absolute;
        inset: 0;
        opacity: 1;
        transition: all 0.3s;
        border-radius: inherit;
        z-index: 0;
      }

      &:hover::before {
        background-image: linear-gradient(270deg, #00359b 0%, #5b21b6 40%, #e6007e 100%);
        filter: brightness(1.1);
      }
    }
  `,
}));

const CommonButton: React.FC<ButtonProps> = (props) => {
  const { styles } = useStyle();

  return (
    <ConfigProvider
      button={{
        className: styles.linearGradientButton,
      }}
    >
      <Button {...props} type="primary">
        {props.children}
      </Button>
    </ConfigProvider>
  );
};

import TableModal from '@/pages/Home/TableModal/TableModal';
import ActionModal from '../CommonActionModal/ActionModal';
import { getLibraryGet, importBatchTestCase, libraryCreate } from '@/api/projectApi';
import { useNavigate } from 'react-router-dom';
import { useQuery } from 'react-query';

interface UploadButtonProps extends ButtonProps {
  selectedLibraryId?: string | null; // 新增：Library页面选中的库ID
  onRefresh?: () => void; // 新增：导入成功后的刷新回调
}

const UploadButton: React.FC<UploadButtonProps> = (props) => {
  const { selectedLibraryId, onRefresh, ...restProps } = props;
  const [isCopyModalVisible, setIsCopyModalVisible] = useState(false);
  const [importFileId, setImportFileId] = useState<string | null>(null);
  const [importProjectId, setImportProjectId] = useState<string | null>(null);
  const [isImportConfirmModalOpen, setIsImportConfirmModalOpen] = useState(false);
  const [importConfirmValues, setImportConfirmValues] = useState({
    optionType: 'select', // 默认选中第一个选项
    libraryId: '',
    newLibraryName: '',
    description: ''
  });

  const navigate = useNavigate();

  interface LibraryItem {
    Name: string;
    Description: string;
    TestCaseNum: Number;
    BaseVersion: number;
    BaseModifyTime: string;
    Id: string;
  }

  type FieldConfig = {
    name: string;
    label: string;
    type: "text" | "radio" | "select" | "import";
    placeholder?: string;
    rules?: { required: boolean; message: string; }[];
    options?: { label: string; value: string }[];
    hidden?: boolean;
    customRender?: React.ReactNode; // 自定义渲染内容
  }

  // 上传测试用例
  const uploadTestCase = () => {
    setIsCopyModalVisible(true);
  }
  // 确认导入
  const handleImportTestCase = async (params: { id: string | null; selectedProject: string | null }) => {
    debugger
    const { id, selectedProject } = params;

    if (!id) {
      message.warning('未获取到上传文件ID，请重新上传');
      return;
    }

    if (!selectedProject) {
      message.warning('未找到选中的项目信息');
      return;
    }

    setImportFileId(id);
    setImportProjectId(selectedProject);
    
    // 如果在Library页面且有选中的库ID,直接调用导入接口
    if (selectedLibraryId) {
      try {
        const importRes = await importBatchTestCase({
          ProjectId: selectedProject,
          FileUploadId: id,
          TestAccountId: '',
          LibraryId: selectedLibraryId
        });

        if (importRes?.status !== 200) {
          throw new Error(importRes.data.message || '导入失败');
        }

        message.success('导入成功');
        setIsCopyModalVisible(false);
        // 调用刷新回调而不是刷新页面
        if (onRefresh) {
          onRefresh();
        } else {
          setTimeout(() => {
            navigate('/library');
          }, 500);
        }
      } catch (error: any) {
        message.error(`导入失败: ${error.message || '未知错误'}`);
        console.error('导入错误:', error);
      }
      return;
    }
    
    // 否则打开选择库的弹窗
    setIsImportConfirmModalOpen(true);
  };

  // 处理导入确认表单提交
  const handleImportConfirm = async (values: any) => {
    if (!importFileId || !importProjectId) {
      message.warning('未获取到上传文件或项目信息');
      return;
    }

    let libraryIdToUse = '';

    try {
      // 如果用户选择创建新库
      if (values.optionType === 'create') {
        if (!values.newLibraryName?.trim()) {
          message.warning('请输入新库名称');
          return;
        }

        const projectString = localStorage.getItem('selectedProject');
        const selectedProject = projectString ? JSON.parse(projectString) : null;

        // 创建新库
        const createRes = await libraryCreate({
          projectId: selectedProject,
          name: values.newLibraryName,
          description: values.description
        });

        if (createRes?.data?.Tag !== 1) {
          throw new Error(createRes?.data?.Message || '创建库失败');
        }

        libraryIdToUse = createRes.data.Data;
        message.success('库创建成功');
      } else {
        // 使用现有库
        if (!values.libraryId) {
          message.warning('请选择库');
          return;
        }
        libraryIdToUse = values.libraryId;
      }

      // 导入测试用例
      const importRes = await importBatchTestCase({
        ProjectId: importProjectId,
        FileUploadId: importFileId,
        TestAccountId: '',
        LibraryId: libraryIdToUse
      });

      if (importRes?.status !== 200) {
        throw new Error(importRes.data.message || '导入失败');
      }

      message.success('导入成功');
      setTimeout(() => {
        navigate('/library');
      }, 1000)
      closeImportConfirmModal();
      setIsCopyModalVisible(false);
    } catch (error: any) {
      message.error(`操作失败: ${error.message || '未知错误'}`);
      console.error('导入错误:', error);
    }
  };

  // 关闭导入确认模态框
  const closeImportConfirmModal = () => {
    setIsImportConfirmModalOpen(false);
    setImportConfirmValues({
      optionType: 'select', // 重置时也默认选中第一个
      libraryId: '',
      newLibraryName: '',
      description: ''
    });
  };

  // 获取库列表数据
  const { data: libraryData } = useQuery('libraryList', () => {
    const projectString = localStorage.getItem('selectedProject');
    const selectedProject = projectString ? JSON.parse(projectString) : null;
    return getLibraryGet({
      pageSize: 100,
      pageIndex: 1,
      sort: "id",
      sortType: "desc",
      totalCount: 0,
      projectId: selectedProject,
      name: ""
    }).then(res => res.data);
  });

  // 动态生成导入确认字段配置
  const getImportConfirmFields = (): FieldConfig[] => {
    const libraryOptions = (libraryData?.Data || []).map((lib: LibraryItem) => ({
      label: lib.Name,
      value: lib.Id
    }));

    // 基础字段 - 两个radio选项
    const baseFields: FieldConfig[] = [
      {
        name: "optionType",
        label: "Select or Create",
        type: "radio",
        placeholder: "Please choose or create a library",
        rules: [{ required: true, message: "Please choose an option" }],
        options: [
          { label: "Select a library", value: "select" },
          { label: "Create a library", value: "create" }
        ]
      }
    ];

    // 根据选择类型添加不同字段
    if (importConfirmValues.optionType === 'select') {
      return [
        ...baseFields,
        {
          name: "libraryId",
          label: "Library",
          type: "select",
          placeholder: "Please select a library",
          rules: [{ required: true, message: "Please select a library" }],
          options: libraryOptions
        }
      ];
    } else {
      return [
        ...baseFields,
        {
          name: "newLibraryName",
          label: "Library Name",
          type: "text",
          placeholder: "Please enter a library name. eg: xxx Test Cases",
          rules: [{ required: true, message: "Please enter a library name" }]
        },
        {
          name: "description",
          label: "Description",
          type: "text",
          placeholder: "Please enter description. eg: Test xxx.com website",
          rules: [{ required: true, message: "Please enter description" }]
        }
      ];
    }
  };

  return (
    <>
      <Button {...restProps} onClick={uploadTestCase}>
        {props.children}
      </Button>
      {/* 导入测试用例模态框 */}
      <TableModal
        title="Import Test Case"
        visible={isCopyModalVisible}
        onCancel={() => setIsCopyModalVisible(false)}
        onSure={handleImportTestCase}
      />

      {/* 导入确认模态框 */}
      <ActionModal
        title="Import to library"
        visible={isImportConfirmModalOpen}
        onOk={handleImportConfirm}
        onCancel={closeImportConfirmModal}
        confirmText="Confirm"
        fields={getImportConfirmFields()}
        values={importConfirmValues}
        onChange={(values) => setImportConfirmValues(prev => ({ ...prev, ...values }))}
      />
    </>
  );
};


export { CommonButton, UploadButton };
