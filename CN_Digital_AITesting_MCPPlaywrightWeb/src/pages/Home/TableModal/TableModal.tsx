import React, { useState } from 'react';
import { Modal, Table, Upload, message, Tooltip, Input, Radio } from 'antd'; // 引入 Radio
import styles from './index.module.less';
import xls from '@/assets/icon/xls.png';
import go from '@/assets/icon/go.png';
import type { UploadProps } from 'antd';
import { downLoadTemplate, importBatchTestCase, DeleteCaseData, uploadTestCase } from '@/api/projectApi'; // 添加 DeleteCaseData
import CustomModalBlue from '@/components/CustomModalBlue/CustomModalBlue';
import { useNavigate } from 'react-router-dom';
import { CommonButton } from '@/components/CommonButton/CommonButton';
import { Button } from 'antd';

interface TestCase {
  key: number;
  check: boolean;
  testCaseName: string;
  module: string;
  priority: string;
  preconditions: string;
  testSteps: string;
  expectedResults: string;
  status: 'true' | 'false';
  role: string;
  IsRepeated: boolean;
  id?: string; // 添加 id 字段，用于删除
}

interface TableModalProps {
  title: string;
  visible: boolean;
  onCancel: () => void;
  onSure: (params: {
    id: string | null,
    selectedProject: string | null,
    preprocessingName: string | null  // 允许为 null
  }) => void;
}

const TableModal: React.FC<TableModalProps> = ({
  title,
  visible,
  onCancel,
  onSure
}) => {
  const navigate = useNavigate();
  const [uploadId, setUploadId] = useState<string | null>(null);
  const [testCases, setTestCases] = useState<TestCase[]>([]);
  const [applyModalVisible, setApplyModalVisible] = useState(false);
  const [rollbackLoading, setRollbackLoading] = useState(false);
  const [uploadStatus, setUploadStatus] = useState({
    total: 0,
    success: 0,
    fail: 0
  });
  const [preprocessingName, setPreprocessingName] = useState('');
  const [nameError, setNameError] = useState('');
  // 新增：导入类型（preprocess / direct）
  const [importType, setImportType] = useState<'preprocess' | 'direct'>('preprocess');
  // 直接导入时，记录后端返回的 LibraryId 用于跳转
  const [importedLibraryId, setImportedLibraryId] = useState<string | null>(null);

  const renderTruncatedText = (text: string, maxLength: number = 30) => {
    if (!text) return '';
    if (text.length <= maxLength) return text;
    return (
      <Tooltip title={text}>
        <span>{text.substring(0, maxLength)}...</span>
      </Tooltip>
    );
  };

  // 删除行函数
  const handleDeleteRow = async (record: TestCase) => {
    // 检查是否有 id
    if (!record.id) {
      message.error('Case ID not found');
      return;
    }

    try {
      // 根据 importType 确定 type 参数
      // type=1 对应 Preprocess test case
      // type=2 对应 Import test cases directly
      const deleteType = importType === 'preprocess' ? 1 : 2;

      // 调用删除接口
      const deleteRes = await DeleteCaseData({
        id: record.id,
        type: deleteType
      });

      if (deleteRes?.data?.Tag === 1) {
        // 删除成功，更新本地数据
        const newTestCases = testCases.filter(item => item.key !== record.key);
        setTestCases(newTestCases);

        // 重新计算统计
        const successCount = newTestCases.filter(item => !item.IsRepeated).length;
        const failCount = newTestCases.filter(item => item.IsRepeated).length;
        setUploadStatus({
          total: newTestCases.length,
          success: successCount,
          fail: failCount
        });

        message.success(deleteRes?.data?.Message || 'Delete success');
      } else {
        throw new Error(deleteRes?.data?.Message || 'Delete failed');
      }
    } catch (error: any) {
      console.error('Delete failed:', error);
      message.error(`Delete failed: ${error.message || 'Unknown error'}`);
    }
  };

  const columns = [
    {
      title: 'Test ID',
      dataIndex: 'testId',
      key: 'testId',
      width: 180,
    },

    {
      title: 'Test Case Name',
      dataIndex: 'testCaseName',
      key: 'testCaseName',
      width: 180,
      render: (text: string, record: TestCase) => (
        <span style={record.IsRepeated ? { color: 'red' } : {}}>
          {renderTruncatedText(text, 25)}
        </span>
      )
    },
    {
      title: 'Module',
      dataIndex: 'module',
      key: 'module',
      width: 120,
      render: (text: string, record: TestCase) => (
        <span style={record.IsRepeated ? { color: 'red' } : {}}>
          {renderTruncatedText(text, 20)}
        </span>
      )
    },
    {
      title: 'Priority',
      dataIndex: 'priority',
      key: 'priority',
      width: 80,
      render: (text: string, record: TestCase) => (
        <span style={record.IsRepeated ? { color: 'red' } : {}}>
          {text}
        </span>
      )
    },
    {
      title: 'Preconditions',
      dataIndex: 'preconditions',
      key: 'preconditions',
      width: 200,
      render: (text: string, record: TestCase) => (
        <span style={record.IsRepeated ? { color: 'red' } : {}}>
          {renderTruncatedText(text, 40)}
        </span>
      )
    },
    {
      title: 'Test Steps',
      dataIndex: 'testSteps',
      key: 'testSteps',
      width: 250,
      render: (text: string, record: TestCase) => (
        <span style={record.IsRepeated ? { color: 'red' } : {}}>
          {renderTruncatedText(text, 50)}
        </span>
      )
    },
    {
      title: 'Expected Results',
      dataIndex: 'expectedResults',
      key: 'expectedResults',
      width: 200,
      render: (text: string, record: TestCase) => (
        <span style={record.IsRepeated ? { color: 'red' } : {}}>
          {renderTruncatedText(text, 40)}
        </span>
      )
    },
    {
      title: 'Status',
      dataIndex: 'status',
      key: 'status',
      width: 80,
      render: (text: string, record: TestCase) => (
        <span style={record.IsRepeated ? { color: 'red' } : {}}>
          {text}
        </span>
      )
    },
    {
      title: 'Role',
      dataIndex: 'role',
      key: 'role',
      width: 100,
      render: (text: string, record: TestCase) => (
        <span style={record.IsRepeated ? { color: 'red' } : {}}>
          {renderTruncatedText(text, 15)}
        </span>
      )
    },
    // 新增操作列
    {
      title: 'Action',
      key: 'action',
      width: 80,
      render: (_: any, record: TestCase) => (
        <a onClick={() => handleDeleteRow(record)}>Delete</a>
      )
    }
  ];

  const mapStatus = (IsRepeated: boolean): "true" | "false" => {
    return IsRepeated ? 'false' : 'true';
  };

  // 根据 importType 获取上传配置
  const getUploadProps = (): UploadProps => {
    const projectData = JSON.parse(localStorage.getItem('selectedProject') || '{}');

    // 如果是直接导入模式
    if (importType === 'direct') {
      return {
        name: 'file',
        maxCount: 1,
        beforeUpload: (file) => {
          // 自定义上传
          const formData = new FormData();
          formData.append('file', file);
          formData.append('projectId', projectData);

          uploadTestCase(formData)
            .then((response: any) => {
              if (response?.data?.Tag === 1) {
                const data = response.data.Data;
                if (data && Array.isArray(data)) {
                  // 使用当前最大 key 避免重复
                  const currentMaxKey = testCases.length > 0 ? Math.max(...testCases.map(t => t.key)) : 0;
                  const newTestCases = data.map((item, index) => ({
                    key: currentMaxKey + index + 1,
                    check: true,
                    testCaseName: item.TestName || '',
                    module: item.Module || '',
                    priority: item.Priority?.toString() || '',
                    preconditions: item.Preconditions || '',
                    testSteps: item.TestCaseDetail || '',
                    expectedResults: item.ExpectedResult || '',
                    status: mapStatus(item.IsRepeated),
                    role: item.Role,
                    IsRepeated: item.IsRepeated || false,
                    id: item.Id?.toString(),
                    testId: item.TestId || '',
                  }));

                  const idFromServer = data[0]?.FileUploadId || null;
                  setUploadId(idFromServer);
                  setImportedLibraryId(data[0]?.LibraryId?.toString() || null);
                  setTestCases(prev => [...prev, ...newTestCases]);

                  const allTestCases = [...testCases, ...newTestCases];
                  const successCount = allTestCases.filter(item => !item.IsRepeated).length;
                  const failCount = allTestCases.filter(item => item.IsRepeated).length;

                  setUploadStatus({
                    total: allTestCases.length,
                    success: successCount,
                    fail: failCount
                  });

                  message.success('File uploaded successfully');
                }
              } else {
                message.error(response?.data?.Message || 'Upload failed');
              }
            })
            .catch(error => {
              console.error('Upload error:', error);
              message.error('File upload failed');
            });

          return false; // 阻止默认上传
        },
      };
    }

    // 预处理模式 - 使用原有的 action 上传
    return {
      name: 'file',
      action: import.meta.env.VITE_API_BASE_URL + '/TestCase/UploadTestCaseToArchive',
      maxCount: 1,
      data: () => ({
        projectId: projectData,
      }),
      onChange(info) {
        if (info.file.status !== 'uploading') {
          const response = info.file.response?.Data;

          if (response && Array.isArray(response)) {
            const currentMaxKey = testCases.length > 0 ? Math.max(...testCases.map(t => t.key)) : 0;
            const newTestCases = response.map((item, index) => ({
              key: currentMaxKey + index + 1,
              check: true,
              testCaseName: item.TestName || '',
              module: item.Module || '',
              priority: item.Priority?.toString() || '',
              preconditions: item.Preconditions || '',
              testSteps: item.TestCaseDetail || '',
              expectedResults: item.ExpectedResult || '',
              status: mapStatus(item.IsRepeated),
              role: item.RoleId,
              IsRepeated: item.IsRepeated || false,
              id: item.Id?.toString(),
              testId: item.TestId || '',
            }));

            const idFromServer = response[0]?.FileUploadId || null;
            setUploadId(idFromServer);
            setTestCases(prev => [...prev, ...newTestCases]);

            const allTestCases = [...testCases, ...newTestCases];
            const successCount = allTestCases.filter(item => !item.IsRepeated).length;
            const failCount = allTestCases.filter(item => item.IsRepeated).length;

            setUploadStatus({
              total: allTestCases.length,
              success: successCount,
              fail: failCount
            });
          }
        }
        if (info.file.status === 'done') {
          if (info.fileList[0].response?.Data?.length > 0) {
            message.success(`${info.file.name} file uploaded successfully`);
          } else {
            message.error(info.fileList[0].response?.Message || 'Upload failed');
          }
        } else if (info.file.status === 'error') {
          message.error(`${info.file.name} file upload failed.`);
        }
      },
    };
  };

  const rowClassName = (record: TestCase) => {
    return record.IsRepeated ? 'error-row' : '';
  };

  const validatePreprocessingName = (name: string): boolean => {
    if (importType === 'preprocess') {
      if (!name || name.trim() === '') {
        setNameError('Preprocessing name is required');
        return false;
      }
    }
    setNameError('');
    return true;
  };

  const handleNameChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const value = e.target.value;
    setPreprocessingName(value);
    validatePreprocessingName(value);
  };

  const handleSure = () => {
    if (importType === 'preprocess') {
      if (!validatePreprocessingName(preprocessingName)) {
        message.error('Please input a name of the preprocessing');
        return;
      }
    }
   
    // 检查是否已上传文件
    if (!uploadId || testCases.length === 0) {
      message.error('Please upload test cases first');
      return;
    }

    setApplyModalVisible(true);
  };

  const downloadTemplate = async () => {
    try {
      const res = await downLoadTemplate();
      if (!res?.data?.Data?.FileContents) {
        throw new Error('未接收到文件内容');
      }

      const base64String = res.data.Data.FileContents;
      const byteCharacters = atob(base64String);
      const byteArrays = [];
      for (let offset = 0; offset < byteCharacters.length; offset += 1024) {
        const slice = byteCharacters.slice(offset, offset + 1024);
        const byteNumbers = new Array(slice.length);
        for (let i = 0; i < slice.length; i++) {
          byteNumbers[i] = slice.charCodeAt(i);
        }
        const byteArray = new Uint8Array(byteNumbers);
        byteArrays.push(byteArray);
      }

      const mimeType = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';
      const blob = new Blob(byteArrays, { type: mimeType });
      const filename = res.data.Data.FileDownloadName;

      const url = window.URL.createObjectURL(blob);
      const link = document.createElement('a');
      link.href = url;
      link.setAttribute('download', filename);
      document.body.appendChild(link);
      link.click();
      document.body.removeChild(link);
      window.URL.revokeObjectURL(url);
    } catch (error: any) {
      console.error('下载模板错误:', error);
      message.error(`下载失败: ${error.message || '未知错误'}`);
    }
  };

  const handleApplyCancel = () => {
    setApplyModalVisible(false);
  };

  const handleApplyConfirm = async () => {
    console.log('handleApplyConfirm');
    setRollbackLoading(true);
    setApplyModalVisible(false);

    const projectString = localStorage.getItem('selectedProject');
    const selectedProject = projectString ? JSON.parse(projectString) : null;
    const newselectedTestSuiteId = sessionStorage.getItem('newselectedTestSuiteId');
    if (!selectedProject) {
      message.warning('未找到选中的项目信息');
      setRollbackLoading(false);
      return;
    }

    // 如果是直接导入，直接调用接口
    if (importType === 'direct') {
      try {
        // 直接导入，不需要库ID
        const importRes = await importBatchTestCase({
          ProjectId: selectedProject,
          FileUploadId: uploadId,
          // TestAccountld: '',
          LibraryId: newselectedTestSuiteId // 直接导入不需要库ID
        });

        if (importRes?.data?.Tag === 1) {
          message.success('Test cases imported successfully');

          const libraryId = importedLibraryId;

          // 重置状态
          setPreprocessingName('');
          setNameError('');
          setUploadId(null);
          setTestCases([]);
          setUploadStatus({ total: 0, success: 0, fail: 0 });
          setImportType('preprocess');
          setImportedLibraryId(null);
          onCancel();

          // 跳转到 Library 页面，带上 libraryId 高亮对应 module
          navigate(`/library${libraryId ? `?libraryId=${libraryId}` : ''}`);
        } else {
          throw new Error(importRes?.data?.Message || 'Import failed');
        }
      } catch (error) {
        console.error('Direct import failed:', error);
        message.error('Failed to import test cases directly');
      } finally {
        setRollbackLoading(false);
      }
    } else {
      // 预处理模式，调用原有的 onSure
      onSure({
        id: uploadId,
        selectedProject: selectedProject,
        preprocessingName: preprocessingName.trim()
      });
      setRollbackLoading(false);
    }
  };

  const handleModalCancel = () => {
    setPreprocessingName('');
    setNameError('');
    setUploadId(null);
    setTestCases([]);
    setUploadStatus({ total: 0, success: 0, fail: 0 });
    setImportType('preprocess');
    setImportedLibraryId(null);
    onCancel();
  };

  // 根据导入类型显示按钮文本
  const getButtonText = () => {
    if (importType === 'preprocess') {
      return `Preprocess (${uploadStatus.success})`;
    } else {
      return `Import (${uploadStatus.success})`;
    }
  };

  return (
    <Modal
      footer={null}
      title={<div style={{ fontSize: '20px', fontWeight: 'bold', height: '60px', lineHeight: '60px' }}>{title}</div>}
      open={visible}
      width={1414}
      onCancel={handleModalCancel}
      className={styles.tableModal}
    >
      <div className={styles.btns}>
        <Button 
          className={styles.newCancelBtn}
          onClick={handleModalCancel}
        >
          Cancel
        </Button>
        <CommonButton 
          className={styles.newConfirmBtn}
          icon={<i><img src={go} alt="" style={{ width: '15px', verticalAlign: 'middle', marginRight: '5px' }} /></i>}
          onClick={handleSure}
        >
          {getButtonText()}
        </CommonButton>
      </div>

      <div className={styles.nameInputContainer}>
        <div className={styles.nameLabel}>
          <span className={styles.requiredStar}>*</span>Preprocessing or Direct import
        </div>
      </div>

      {/* Radio 选择 */}
      <div className={styles.radioGroupContainer} style={{ marginBottom: '20px' }}>
        <Radio.Group
          value={importType}
          onChange={(e) => setImportType(e.target.value)}
          className={styles.importTypeRadio}
        >
          <Radio value="preprocess">Preprocess test cases</Radio>
          <Radio value="direct">Import test cases directly</Radio>
        </Radio.Group>
      </div>

      {/* 名称输入框（仅 preprocess 时显示） */}
      {importType === 'preprocess' && (
        <div className={styles.nameInputContainer}>
          <div className={styles.nameLabel}>
            <span className={styles.requiredStar}>*</span>Name of the preprocessing
          </div>
          <Input
            placeholder="Please input a name of the preprocessing"
            value={preprocessingName}
            onChange={handleNameChange}
            className={`${styles.preprocessingNameInput} ${nameError ? styles.inputError : ''}`}
            maxLength={100}
          />
          {nameError && <div className={styles.errorMessage}>{nameError}</div>}
        </div>
      )}

      <div className={styles.exportContent}>
        <div className={styles.downTemplate}>
          <div className={styles.title}>Download template</div>
          <div className={styles.tContent}>
            <img src={xls} alt="" />
            <div className={styles.tName}>Test Case.xls</div>
            <div className={styles.downLoad} onClick={downloadTemplate}></div>
          </div>
        </div>
        <div className={styles.uploadCase}>
          <div className={styles.title}>Upload test case</div>
          <Upload {...getUploadProps()}>
            <div className={styles.uploadCaseBtn}>Upload</div>
          </Upload>
        </div>
      </div>

      <div className={styles.uploadStatus}>
        <div className={styles.uploadAll}>Uploaded <span>{uploadStatus.total}</span></div>
        <div className={styles.uploadError}>Fail <span>{uploadStatus.fail}</span></div>
        <div className={styles.uploadSuccess}>Success <span>{uploadStatus.success}</span></div>
      </div>

      <div className={styles.tableContainer}>
        <Table
          dataSource={testCases}
          columns={columns}
          pagination={false}
          scroll={{ x: 'max-content' }}
          rowClassName={rowClassName}
          size="small"
        />
      </div>

      <CustomModalBlue
        visible={applyModalVisible}
        title={`Confirm to ${importType === 'preprocess' ? 'preprocess' : 'import'}?`}
        content={importType === 'preprocess' ? 'The processing will take a few minutes' : ''}
        onCancel={handleApplyCancel}
        onConfirm={handleApplyConfirm}
        confirmLoading={rollbackLoading}
      />
    </Modal>
  );
};

export default TableModal;