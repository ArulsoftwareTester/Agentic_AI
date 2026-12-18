import React, { useState } from 'react';
import { Modal, Table, Upload, message } from 'antd';
import styles from './index.module.less';
import type { UploadProps } from 'antd';

// 更新表格数据类型
interface TestCase {
    key: number;
    check: boolean;
    testCaseId: string;
    testCaseName: string;
    module: string;
    priority: string;
    preconditions: string;
    testSteps: string;
    expectedResults: string;
    status: 'true' | 'false';
    IsRepeated: boolean;
    // 新增字段用于存储后端需要的原始数据
    originalData?: any;
}

interface PrdModalProps {
    title: string;
    visible: boolean;
    onCancel: () => void;
    onSure: (params: {
        id: string | null,
        selectedProject: string | null,
        selectedTestCases: any[] // 修改为后端需要的格式
    }) => void;
}

const PrdModal: React.FC<PrdModalProps> = ({
    title,
    visible,
    onCancel,
    onSure
}) => {

    const [uploadId, setUploadId] = useState<string | null>(null);
    const [testCases, setTestCases] = useState<TestCase[]>([]);
    const [uploadStatus, setUploadStatus] = useState({
        total: 0,
        success: 0,
        fail: 0
    });
    const [loading, setLoading] = useState(false);
    const [uploading, setUploading] = useState(false); // 新增上传状态
    const [allSelected, setAllSelected] = useState(true);

    // 处理全选/全不选
    const handleSelectAll = (checked: boolean) => {
        const updatedTestCases = testCases.map(item => ({
            ...item,
            check: checked
        }));
        setTestCases(updatedTestCases);
        setAllSelected(checked);
    };

    // 处理单个复选框变化
    const handleCheckChange = (key: number, checked: boolean) => {
        const updatedTestCases = testCases.map(item =>
            item.key === key ? { ...item, check: checked } : item
        );
        setTestCases(updatedTestCases);

        // 检查是否所有项都被选中
        const allChecked = updatedTestCases.every(item => item.check);
        setAllSelected(allChecked);
    };

    const columns = [
        {
            title: (
                <input
                    type="checkbox"
                    checked={allSelected}
                    onChange={(e) => handleSelectAll(e.target.checked)}
                />
            ),
            dataIndex: 'check',
            key: 'check',
            render: (checked: boolean, record: TestCase) => (
                <input
                    type="checkbox"
                    checked={checked}
                    onChange={(e) => handleCheckChange(record.key, e.target.checked)}
                    style={record.IsRepeated ? { color: 'red' } : {}}
                />
            )
        },
        {
            title: 'Test Case ID',
            dataIndex: 'testCaseId',
            key: 'testCaseId',
            render: (text: string, record: TestCase) => (
                <span style={record.IsRepeated ? { color: 'red' } : {}}>
                    {text}
                </span>
            )
        },
        {
            title: 'Test Case Name',
            dataIndex: 'testCaseName',
            key: 'testCaseName',
            render: (text: string, record: TestCase) => (
                <span style={record.IsRepeated ? { color: 'red' } : {}}>
                    {text}
                </span>
            )
        },
        {
            title: 'Module',
            dataIndex: 'module',
            key: 'module',
            render: (text: string, record: TestCase) => (
                <span style={record.IsRepeated ? { color: 'red' } : {}}>
                    {text}
                </span>
            )
        },
        {
            title: 'Priority',
            dataIndex: 'priority',
            key: 'priority',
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
            render: (text: string, record: TestCase) => (
                <span style={record.IsRepeated ? { color: 'red' } : {}}>
                    {text}
                </span>
            )
        },
        {
            title: 'Test Steps',
            dataIndex: 'testSteps',
            key: 'testSteps',
            render: (text: string, record: TestCase) => (
                <span style={record.IsRepeated ? { color: 'red' } : {}}>
                    {text}
                </span>
            )
        },
        {
            title: 'Expected Results',
            dataIndex: 'expectedResults',
            key: 'expectedResults',
            render: (text: string, record: TestCase) => (
                <span style={record.IsRepeated ? { color: 'red' } : {}}>
                    {text}
                </span>
            )
        },
    ];

    const mapStatus = (IsRepeated: boolean): "true" | "false" => {
        return IsRepeated ? 'false' : 'true';
    };

    const props: UploadProps = {
        name: 'file',
        action: import.meta.env.VITE_API_BASE_URL + '/TestCase/UploadTestCaseByPRD',
        maxCount: 1,
        beforeUpload: () => {
            setUploading(true); // 使用新的上传状态
            return true;
        },
        onChange(info) {
            if (info.file.status !== 'uploading') {
                const response = info.file.response?.Data;
                const projectString = localStorage.getItem('selectedProject');
                const selectedProject = projectString ? JSON.parse(projectString) : null;

                if (response && Array.isArray(response)) {
                    const newTestCases = response.map((item, index) => ({
                        key: index + 1,
                        check: true,
                        testCaseId: item.TestId || `TC-${index + 1}`,
                        testCaseName: item.TestCaseName || item.TestName || '', // 修复：优先使用 TestCaseName，如果没有则用 TestName
                        module: item.Module || '',
                        priority: item.Priority?.toString() || '',
                        preconditions: item.Preconditions || '',
                        testSteps: item.TestSteps || item.TestCaseDetail || '', // 修复：优先使用 TestSteps，如果没有则用 TestCaseDetail
                        expectedResults: item.ExpectedResult || '',
                        status: mapStatus(item.IsRepeated),
                        IsRepeated: item.IsRepeated || false,
                        ProjectId: selectedProject,
                        // 保存原始数据用于后续转换
                        originalData: item
                    }));

                    const idFromServer = response[0]?.FileUploadId || 0;
                    setUploadId(idFromServer);
                    setTestCases(newTestCases);
                    setAllSelected(true);
                    setUploading(false); // 上传完成

                    const successCount = newTestCases.filter(item => !item.IsRepeated).length;
                    const failCount = newTestCases.filter(item => item.IsRepeated).length;

                    setUploadStatus({
                        total: newTestCases.length,
                        success: successCount,
                        fail: failCount
                    });
                }
            }
            if (info.file.status === 'done') {
                message.success(`${info.file.name} file uploaded successfully`);
            } else if (info.file.status === 'error') {
                message.error(`${info.file.name} file upload failed.`);
                setUploading(false); // 上传失败也要关闭loading
            }
        },
    };

    // 将选中的测试用例转换为后端需要的格式
    const convertToBackendFormat = (selectedCases: TestCase[]) => {
        return selectedCases.map(caseItem => ({
            id: 0, // 通常由后端生成
            token: "string", // 可能需要从其他地方获取
            baseCreateTime: new Date().toISOString(),
            baseCreatorId: 0, // 可能需要从用户信息获取
            baseVersion: 0,
            baseModifyTime: new Date().toISOString(),
            baseModifierId: 0,
            baseIsDelete: 0,
            projectId: '0', // 将在后续步骤中设置
            fileUploadId: uploadId ? uploadId.toString() : '0',
            testId: caseItem.testCaseId,
            testName: caseItem.testCaseName,
            module: caseItem.module,
            testCaseDetail: caseItem.testSteps, // 注意字段映射
            priority: parseInt(caseItem.priority) || 0,
            status: caseItem.status,
            expectedResult: caseItem.expectedResults,
            mD5: "string", // 可能需要计算或由后端处理
            isRepeated: caseItem.IsRepeated,
            libraryId: "string" // 将在后续步骤中设置
        }));
    };

    const handleSure = async () => {
        if (testCases.length === 0) {
            message.warning('请先上传PRD文件');
            return;
        }

        const projectString = localStorage.getItem('selectedProject');
        const selectedProject = projectString ? JSON.parse(projectString) : null;
        if (!selectedProject) {
            message.warning('未找到选中的项目信息');
            return;
        }

        // 获取选中的测试用例
        const selectedTestCases = testCases.filter(item => item.check);

        if (selectedTestCases.length === 0) {
            message.warning('请至少选择一个测试用例');
            return;
        }

        // 转换为后端需要的格式
        const backendTestCases = convertToBackendFormat(selectedTestCases);

        setLoading(true);
        try {
            await onSure({
                id: uploadId !== null && uploadId !== undefined ? uploadId.toString() : "0",
                selectedProject: selectedProject,
                selectedTestCases: backendTestCases
            });
        } catch (error) {
            console.error('导入失败:', error);
        } finally {
            setLoading(false);
        }
    };

    return (
        <Modal
            footer={null}
            title={<div style={{ fontSize: '20px', fontWeight: 'bold' }}>{title}</div>}
            open={visible}
            width={1414}
            onCancel={onCancel}
            className={styles.prdModal} // 添加类名用于样式控制
        >
            {/* 全局加载遮罩层 */}
            {uploading && (
                <div className={styles.modalLoadingOverlay}>
                    <div className={styles.modalSpinner}></div>
                    <p>Processing PRD file, please wait...</p>
                </div>
            )}

            <div className={styles.btns}>
                <div className={styles.cancleBtn} onClick={onCancel}>cancel</div>
                <div className={styles.confirmBtn} onClick={handleSure} >
                    {loading ? 'Processing...' : `Confirm import (${testCases.filter(item => item.check).length})`}
                </div>
            </div>
            <div className={styles.exportContent}>
                <div className={styles.uploadCase}>
                    <div className={styles.title}>Upload PRD</div>
                    <Upload {...props}>
                        <div className={styles.uploadCaseBtn}>
                            {uploading ? (
                                <span>Uploading...</span>
                            ) : (
                                'Upload PRD File'
                            )}
                        </div>
                    </Upload>
                </div>
            </div>
            <div className={styles.uploadStatus}>
                <div className={styles.uploadAll}>Uploaded <span>{uploadStatus.total}</span></div>
                <div className={styles.uploadError}>Fail <span>{uploadStatus.fail}</span></div>
                <div className={styles.uploadSuccess}>Success <span>{uploadStatus.success}</span></div>
            </div>
            <Table
                dataSource={testCases}
                columns={columns}
                pagination={false}
                style={{ marginTop: '20px' }}
            />
        </Modal>
    );
};

export default PrdModal;