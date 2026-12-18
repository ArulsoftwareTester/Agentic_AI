import React, { useState, useEffect } from 'react';
import { Modal, Table, Upload, message, Input } from 'antd';
import { useNavigate } from 'react-router-dom';
import styles from './index.module.less';
import type { UploadProps } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { downloadTemplate, getVersionList, ConfirmImportBreakingChange } from '../../../api/projectApi';
import importIcon from '../../../assets/icon/import.png';

// 定义Breaking Changes数据类型
interface BreakingChange {
    key: number;
    check: boolean;
    module: string;
    changeTitle: string;
    changeDescription: string;
    changeID: string;
    projectId: string;
}

// 定义New Feature Description数据类型
interface NewFeatureDescription {
    changeID: any;
    changeName: any;
    key: number;
    check: boolean;
    chapterName: string;
    newChangeDescription: string;
    changeType: string;
    changeTitle: string;
    projectId: string;
}

interface BreakingChangesModalProps {
    title: string;
    visible: boolean;
    onCancel: () => void;
    onSure: (params: {
        id: string | null,
        selectedProject: string | null,
        selectedChanges: BreakingChange[]
    }) => void;
}

const BreakingChangesModal: React.FC<BreakingChangesModalProps> = ({
    title,
    visible,
    onCancel,
    // onSure
}) => {

    const navigate = useNavigate();
    // const [uploadId, setUploadId] = useState<string | null>(null);
    const [breakingChanges, setBreakingChanges] = useState<BreakingChange[]>([]);
    const [newFeatureDescriptions, setNewFeatureDescriptions] = useState<NewFeatureDescription[]>([]);
    const [activeTab, setActiveTab] = useState<'breaking' | 'newFeature'>('breaking');
    // const [uploadStatus, setUploadStatus] = useState({
    //     total: 0,
    //     success: 0,
    //     fail: 0
    // });
    const [loading, setLoading] = useState(false);
    const [uploading, setUploading] = useState(false);
    // const [allSelected, setAllSelected] = useState(true);
    const [releaseVersion, setReleaseVersion] = useState<string>('');
    const [versionList, setVersionList] = useState<{ version: string, changeStatus: number }[]>([]);

    // 组件加载时获取版本列表
    useEffect(() => {
        if (visible) {
            fetchVersionList();
        }
    }, [visible]);

    // 根据当前标签页和数据更新全选状态
    // useEffect(() => {
    //     if (activeTab === 'breaking') {
    //         setAllSelected(breakingChanges.length > 0 && breakingChanges.every(item => item.check));
    //     } else {
    //         setAllSelected(newFeatureDescriptions.length > 0 && newFeatureDescriptions.every(item => item.check));
    //     }
    // }, [activeTab, breakingChanges, newFeatureDescriptions]);

    // 处理全选/全不选
    // const handleSelectAll = (checked: boolean) => {
    //     if (activeTab === 'breaking') {
    //         const updatedChanges = breakingChanges.map(item => ({
    //             ...item,
    //             check: checked
    //         }));
    //         setBreakingChanges(updatedChanges);
    //     } else {
    //         const updatedChanges = newFeatureDescriptions.map(item => ({
    //             ...item,
    //             check: checked
    //         }));
    //         setNewFeatureDescriptions(updatedChanges);
    //     }
    //     setAllSelected(checked);
    // };

    // 处理单个复选框变化
    // const handleCheckChange = (key: number, checked: boolean) => {
    //     if (activeTab === 'breaking') {
    //         const updatedChanges = breakingChanges.map(item =>
    //             item.key === key ? { ...item, check: checked } : item
    //         );
    //         setBreakingChanges(updatedChanges);
    //         const allChecked = updatedChanges.every(item => item.check);
    //         setAllSelected(allChecked);
    //     } else {
    //         const updatedChanges = newFeatureDescriptions.map(item =>
    //             item.key === key ? { ...item, check: checked } : item
    //         );
    //         setNewFeatureDescriptions(updatedChanges);
    //         const allChecked = updatedChanges.every(item => item.check);
    //         setAllSelected(allChecked);
    //     }
    // };

    // Breaking Changes 表格列定义
    const breakingChangesColumns: ColumnsType<BreakingChange> = [
        // {
        //     title: (
        //         <input
        //             type="checkbox"
        //             checked={allSelected}
        //             onChange={(e) => handleSelectAll(e.target.checked)}
        //         />
        //     ),
        //     dataIndex: 'check',
        //     key: 'check',
        //     width: 50,
        //     render: (checked: boolean, record: BreakingChange) => (
        //         <input
        //             type="checkbox"
        //             checked={checked}
        //             onChange={(e) => handleCheckChange(record.key, e.target.checked)}
        //         />
        //     )
        // },
        {
            title: 'Module',
            dataIndex: 'module',
            key: 'module',
            width: 150,
        },
        {
            title: 'Change Title',
            dataIndex: 'changeTitle',
            key: 'changeTitle',
            width: 200,
        },
        {
            title: 'Change Description',
            dataIndex: 'changeDescription',
            key: 'changeDescription',
        }
    ];

    // New Feature Description 表格列定义
    const newFeatureColumns: ColumnsType<NewFeatureDescription> = [
        // {
        //     title: (
        //         <input
        //             type="checkbox"
        //             checked={allSelected}
        //             onChange={(e) => handleSelectAll(e.target.checked)}
        //         />
        //     ),
        //     dataIndex: 'check',
        //     key: 'check',
        //     width: 50,
        //     render: (checked: boolean, record: NewFeatureDescription) => (
        //         <input
        //             type="checkbox"
        //             checked={checked}
        //             onChange={(e) => handleCheckChange(record.key, e.target.checked)}
        //         />
        //     )
        // },
        {
            title: 'Chapter Name',
            dataIndex: 'chapterName',
            key: 'chapterName',
            width: 200,
        },
        {
            title: 'New Change Description',
            dataIndex: 'newChangeDescription',
            key: 'newChangeDescription',
        }
    ];

    const getSelectedProject = () => {
        const projectString = localStorage.getItem('selectedProject');
        return projectString ? JSON.parse(projectString) : 0;
    };

    const uploadProps: UploadProps = {
        name: 'file',
        action: import.meta.env.VITE_API_BASE_URL + '/api/BreakingChange/UploadBreakingChange',
        maxCount: 1,
        accept: '.xlsx,.xls',
        data: {
            releaseVersion: releaseVersion,
            projectId: getSelectedProject(),
        },
        beforeUpload: () => {
            if (!releaseVersion) {
                message.error('请先选择 Release Version');
                return false;
            }
            setUploading(true);
            return true;
        },
        onChange(info) {

            if (info.file.status !== 'uploading') {
                if (info.file.response?.Tag == 1) {
                    const response = info.file.response?.Data;
                    if (response && response.BreakingChangesList && response.NewFeatureDescriptionList) {
                        console.log("daoru", response);
                        // 处理 Breaking Changes 数据
                        const breakingChangesData = response.BreakingChangesList.map((item: any, index: number) => (
                            console.log("breakingChanges", item),
                            {
                            key: index + 1,
                            check: true,
                            module: item.Module || '',
                            changeTitle: item.ChangeTitle || '',
                            changeDescription: item.ChangeDescription || '',
                            changeID: item.ChangeID,
                            status: item.ChangeStatus === 0 ? 'Fail' : 'Success',
                            changeType: 0,
                            projectId:item.ProjectId
                        }));

                        // 处理 New Feature Description 数据
                        const newFeatureData = response.NewFeatureDescriptionList.map((item: any, index: number) => ({
                            key: index + 1,
                            check: true,
                            chapterName: item.ChangeName,
                            changeName: item.ChangeName || `Chapter ${index + 1}`,
                            newChangeDescription: item.ChangeDescription || '',
                            changeType: 2,
                            changeTitle: item.ChangeTitle,
                            changeID: item.ChangeID,
                            projectId:item.ProjectId
                        }));

                        setBreakingChanges(breakingChangesData);
                        setNewFeatureDescriptions(newFeatureData);
                        // setAllSelected(true);
                        setUploading(false);

                        // 根据当前活动标签页设置上传状态
                        // const currentData = activeTab === 'breaking' ? breakingChangesData : newFeatureData;
                        // setUploadStatus({
                        //     total: currentData.length,
                        //     success: currentData.length ,
                        //     fail: 0
                        // });
                    }
                }
            }
            if (info.file.status === 'done') {
                if (info.file.response?.Tag == 1) {
                    message.success(`${info.file.name} file uploaded successfully`);
                } else {
                    message.error(`${info.file.response.Message}`);
                    setUploading(false);
                    // 清空上传内容
                    setBreakingChanges([]);
                    setNewFeatureDescriptions([]);
                    // setUploadStatus({
                    //     total: 0,
                    //     success: 0,
                    //     fail: 0
                    // });
                    // setAllSelected(true);
                    // setUploadId(null);
                }
            } else if (info.file.status === 'error') {
                message.error(`${info.file.name} file upload failed.`);
                setUploading(false);
            }
        },
    };

    // const handleSure = async () => {
    // if (breakingChanges.length === 0) {
    //     message.warning('请先上传Breaking Changes文件');
    //     return;
    // }

    // const projectString = localStorage.getItem('selectedProject');
    // const selectedProject = projectString ? JSON.parse(projectString) : null;
    // if (!selectedProject) {
    //     message.warning('未找到选中的项目信息');
    //     return;
    // }

    // // 获取选中的Breaking Changes
    // const selectedChanges = breakingChanges.filter(item => item.check);

    // if (selectedChanges.length === 0) {
    //     message.warning('请至少选择一个Breaking Change');
    //     return;
    // }

    // setLoading(true);
    // try {
    //     // 跳转到Breaking Changes详情页面，传递相关数据
    //     navigate('/breaking-changes', {
    //         state: {
    //             fileUploadId: uploadId,
    //             breakingChanges: breakingChanges,
    //             newFeatureDescriptions: newFeatureDescriptions,
    //             releaseVersion: releaseVersion,
    //             projectId: selectedProject
    //         }
    //     });

    //     // 关闭模态框
    //     onCancel();
    //     message.success('跳转到Breaking Changes页面');
    // } catch (error) {
    //     console.error('跳转失败:', error);
    //     message.error('跳转失败，请重试');
    // } finally {
    //     setLoading(false);
    // }
    // };

    const handleSure = async () => {
        if (!releaseVersion) {
            message.warning('请先填写 Release Version');
            return;
        }

        if (breakingChanges.length === 0 && newFeatureDescriptions.length === 0) {
            message.warning('请先上传 Breaking Changes 文件');
            return;
        }
        // 构造 breakingChangesList
        const breakingChangesList = breakingChanges.map(item => (
            console.log("breakingChanges", item),
            {
            id: 0,
            token: '',
            baseCreateTime: new Date().toISOString(),
            baseCreatorId: 0,
            baseVersion: 0,
            baseModifyTime: new Date().toISOString(),
            baseModifierId: 0,
            baseIsDelete: 0,
            changeName: item.module, // 或根据实际字段调整
            changeDescription: item.changeDescription,
            changeStatus: 0, // 假设 1 表示成功/有效
            releaseVersion: releaseVersion,
            changeID: item.changeID ? item.changeID : '', // 如有需要可生成唯一 ID
            module: item.module,
            changeType: 0,
            changeTitle: item.changeTitle,
            compareStatus: 0,
            projectId:item.projectId
        }));

        // 构造 newFeaturesList
        const newFeaturesList = newFeatureDescriptions.map(item => (
            console.log("newFeatureDescriptions", item),
            {
            id: 0,
            token: '',
            baseCreateTime: new Date().toISOString(),
            baseCreatorId: 0,
            baseVersion: 0,
            baseModifyTime: new Date().toISOString(),
            baseModifierId: 0,
            baseIsDelete: 0,
            changeName: item.changeName,
            changeDescription: item.newChangeDescription,
            changeStatus: 0,
            releaseVersion: releaseVersion,
            changeID: item.changeID ? item.changeID : '', // 如有需要可生成唯一 ID
            module: '', // 如果 New Feature 没有 module 字段，可留空或设默认值
            changeType: 2,
            changeTitle: item.changeTitle,
            compareStatus: 0,
            projectId:item.projectId
        }));

        setLoading(true);
        console.log(breakingChangesList, newFeaturesList, releaseVersion);
        try {
            const response = await ConfirmImportBreakingChange({
                breakingChangesList,
                newFeaturesList,
                releaseVersion
            });

            if (response.data?.Tag === 1) {
                message.success('导入成功！');
                onCancel(); // 关闭弹窗
                setReleaseVersion('');
                setBreakingChanges([]);
                setNewFeatureDescriptions([]);
                setTimeout(() => {
                    navigate('/breaking-changes', {
                        state: {
                            releaseVersion: releaseVersion, // 传递版本号
                            fromModal: true,  // 明确标识是从模态框跳转
                            showRollback: false, // 不显示回退按钮
                            selectDisabled: true,// 禁用select下拉
                            type: 1
                        }
                    })
                }, 1000);
            } else {
                message.error(response.data?.Message || '导入失败');
            }
        } catch (error) {
            console.error('提交失败:', error);
            message.error('提交失败，请重试');
        } finally {
            setLoading(false);
        }
    };



    // 获取版本列表
    const fetchVersionList = async () => {
        try {
            const response = await getVersionList({
                module: "Data Import Function",
                projectId: getSelectedProject()
            });
            if (response.data && response.data.Data) {
                // 将返回的大写字段转换为小写字段
                const formattedData = response.data.Data.map((item: any) => ({
                    version: item.Version,
                    changeStatus: item.ChangeStatus
                }));
                setVersionList(formattedData);
                // 如果有版本数据且当前没有选中版本，默认选择第一个
                if (formattedData.length > 0 && !releaseVersion) {
                    setReleaseVersion(formattedData[0].version);
                }
            }
        } catch (error) {
            console.error('获取版本列表失败:', error);
            message.error('获取版本列表失败');
        }
    };

    const handleDownloadTemplate = async () => {
        try {
            // 调用下载模板接口
            const response = await downloadTemplate();
            // 检查响应数据
            if (response.data && response.data.Data) {
                const base64Data = response.data.Data.FileContents;

                // 将 base64 转换为 Blob
                const byteCharacters = atob(base64Data);
                const byteNumbers = new Array(byteCharacters.length);
                for (let i = 0; i < byteCharacters.length; i++) {
                    byteNumbers[i] = byteCharacters.charCodeAt(i);
                }
                const byteArray = new Uint8Array(byteNumbers);
                const blob = new Blob([byteArray], {
                    type: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
                });

                // 创建下载链接
                const url = window.URL.createObjectURL(blob);
                const link = document.createElement('a');
                link.href = url;
                link.download = 'Breaking Changes Template.xlsx';
                document.body.appendChild(link);
                link.click();

                // 清理
                document.body.removeChild(link);
                window.URL.revokeObjectURL(url);

                message.success('模板下载成功');
            } else {
                message.error('下载失败：服务器返回数据格式错误');
            }
        } catch (error) {
            console.error('下载模板失败:', error);
            message.error('下载模板失败，请重试');
        }
    };

    return (
        <Modal
            footer={null}
            title={<div style={{ fontSize: '20px', fontWeight: 'bold' }}>{title}</div>}
            open={visible}
            width={1200}
            onCancel={onCancel}
            className={styles.breakingChangesModal}
        >
            {/* 全局加载遮罩层 */}
            {uploading && (
                <div className={styles.modalLoadingOverlay}>
                    <div className={styles.modalSpinner}></div>
                    <p>Processing Breaking Changes file, please wait...</p>
                </div>
            )}

            <div className={styles.btns}>
                <div className={styles.cancleBtn} onClick={onCancel}>Cancel</div>
                <div className={styles.confirmBtn} onClick={handleSure}>
                    <img src={importIcon} alt="import" style={{ width: '16px', height: '16px', marginRight: '8px' }} />
                    {loading ? 'Processing...' : `Import (${breakingChanges.length + newFeatureDescriptions.length})`}
                </div>
            </div>

            <div className={styles.contentContainer}>
                {/* Release Version Section */}
                <div className={styles.releaseSection}>
                    <div className={styles.sectionTitle}>*Release Version</div>
                    <Input
                        value={releaseVersion}
                        onChange={(e) => setReleaseVersion(e.target.value)}
                        className={styles.releaseSelect}
                        style={{ width: '100%', marginBottom: '12px' }}
                        placeholder="请输入版本"
                    />
                    <div className={styles.recentUploads}>
                        <span>Recent uploads: </span>
                        {versionList.map((version) => (
                            <span
                                key={version.version}
                                className={styles.uploadLink}
                                onClick={() => setReleaseVersion(version.version)}
                            >
                                {version.version}
                            </span>
                        ))}
                    </div>
                </div>

                <div className={styles.uploadSection}>
                    {/* Download Template */}
                    <div className={styles.templateSection}>
                        <div className={styles.sectionTitle}>Download template</div>
                        <div className={styles.templateItem} onClick={handleDownloadTemplate}>
                            <div className={styles.excelIcon}></div>
                            <span>Breaking Changes List.xls</span>
                            <div className={styles.downloadIcon}></div>
                        </div>
                    </div>

                    {/* Upload Section */}
                    <div className={styles.uploadArea}>
                        <div className={styles.sectionTitle}>Upload Breaking Changes List</div>
                        <div className={styles.uploadCase}>
                            {/* <div className={styles.title}>Upload Breaking Changes</div> */}
                            <Upload {...uploadProps}>
                                <div className={styles.uploadCaseBtn}>
                                    {uploading ? 'Uploading...' : 'Upload'}
                                </div>
                            </Upload>
                        </div>
                    </div>
                </div>


            </div>
            {/* Tabs Section */}
            <div className={styles.tabsSection}>
                <div className={styles.tabs}>
                    <div
                        className={activeTab === 'breaking' ? styles.tabActive : styles.tab}
                        onClick={() => setActiveTab('breaking')}
                    >
                        Breaking Change List
                    </div>
                    <div
                        className={activeTab === 'newFeature' ? styles.tabActive : styles.tab}
                        onClick={() => setActiveTab('newFeature')}
                    >
                        New Changes Description
                    </div>
                </div>
            </div>
            <div className={styles.uploadStatus}>
                <div className={styles.uploadAll}>Uploaded <span>{
                    activeTab === 'breaking' ? breakingChanges.length : newFeatureDescriptions.length
                }</span></div>
                <div className={styles.uploadError}>Fail <span>0</span></div>
                <div className={styles.uploadSuccess}>Success <span>{
                    activeTab === 'breaking' ? breakingChanges.length : newFeatureDescriptions.length
                }</span></div>
            </div>

            {activeTab === 'breaking' ? (
                <Table<BreakingChange>
                    dataSource={breakingChanges}
                    columns={breakingChangesColumns}
                    pagination={false}
                    style={{ marginTop: '20px' }}
                    scroll={{ y: 300 }}
                />
            ) : (
                <Table<NewFeatureDescription>
                    dataSource={newFeatureDescriptions}
                    columns={newFeatureColumns}
                    pagination={false}
                    style={{ marginTop: '20px' }}
                    scroll={{ y: 300 }}
                />
            )}
        </Modal>
    );
};

export default BreakingChangesModal;