import React, { useState, useEffect } from 'react';
import { Button, Select, message, Spin } from 'antd';
import { ArrowLeftOutlined, DownloadOutlined, CloudDownloadOutlined, EnterOutlined } from '@ant-design/icons';
import { useNavigate, useLocation } from 'react-router-dom';
import styles from './index.module.less';
import xls from '@/assets/icon/xls.png';
import card from '@/assets/icon/card.png';
import importIcon from '@/assets/icon/import.png';
import applyIcon from '@/assets/icon/applyR.png';
import deleteIcon from '@/assets/icon/delete_black.png';
import BreakingChangeDrawer from './components/BreakingChangeDrawer';
import CustomModal from '@/components/CustomModal/CustomModal';
import CustomModalBlue from '@/components/CustomModalBlue/CustomModalBlue';
import CustomModalProcess from '@/components/CustomModalProcess/CustomModalProcess';
import { GetHistoryList, getVersionList, deleteFormModuleAndVersion, RollBack, DownloadHistory, GetHistoryVersionList } from '@/api/projectApi';


const { Option } = Select;

// 定义数据类型
interface ChangeItem {
    type: 'change';
    changeId: string;
    module: string;
    changeTitle: string;
    changeDescription: string;
    batchId?: string;
}

interface NewFeatureItem {
    type: 'newFeature';
    newFeatureName: string;
    newFeatureDescription: string;
    batchId?: string;
}

type BreakingChangeItem = ChangeItem | NewFeatureItem;

// API返回的数据类型
interface ApiBreakingChangeItem {
    ChangeName: string;
    ChangeDescription: string;
    ChangeStatus: number;
    ReleaseVersion: string;
    ChangeID: string;
    Module: string;
    ChangeType: string;
    ChangeTitle: string;
    CompareStatus: number | null;
    BaseVersion: number;
    BaseModifyTime: string;
    BaseModifierId: number;
    BaseCreateTime: string;
    BaseCreatorId: number;
    Id: string;
    Token: string | null;
    BatchId: string | number | null;
}

// API返回的数据结构
interface ApiHistoryResponse {
    Total: number;
    Data: {
        breakingChangesList: ApiBreakingChangeItem[];
        newFeaturesList: ApiBreakingChangeItem[];
    };
    Tag: number;
    Message: string | null;
    Description: string | null;
}

const BreakingChanges: React.FC = () => {
    const navigate = useNavigate();
    const location = useLocation();
    const [drawerOpen, setDrawerOpen] = useState(false);
    const [selectedItem, setSelectedItem] = useState<BreakingChangeItem | null>(null);
    const [versionList, setVersionList] = useState<{ version: string; changeStatus: number }[]>([]);
    const [selectedVersion, setSelectedVersion] = useState<string>('');
    const [breakingChanges, setBreakingChanges] = useState<BreakingChangeItem[]>([]);
    const [loading, setLoading] = useState(false);
    const [totalCount, setTotalCount] = useState(0);
    const [deleteModalVisible, setDeleteModalVisible] = useState(false);
    const [deleteLoading, setDeleteLoading] = useState(false);
    const [rollbackModalVisible, setRollbackModalVisible] = useState(false);
    const [applyModalVisible, setApplyModalVisible] = useState(false);
    const [processModalVisible, setProcessModalVisible] = useState(false);
    const [rollbackLoading, setRollbackLoading] = useState(false);
    const [currentBatchId, setCurrentBatchId] = useState<string | null>(null);

    // 从路由状态中获取数据
    const routeState = location.state as {
        fileUploadId?: string;
        breakingChanges?: any[];
        newFeatureDescriptions?: any[];
        releaseVersion?: string;
        projectId?: string;
        fromHistory?: boolean;
        fromModal?: boolean;
        showRollback?: boolean;
        selectDisabled?: boolean;
        type?: string;
    } | null;

    const isFromModal = !!routeState?.fromModal;
    const showRollbackButton = routeState?.showRollback ?? false;
    const selectDisabled = routeState?.selectDisabled ?? false;

    console.log('isFromModal', isFromModal);
    console.log('routeState', routeState);

    // 获取本地存储的项目信息
    const getSelectedProject = () => {
        const projectString = localStorage.getItem('selectedProject');
        return projectString ? JSON.parse(projectString) : 0;
    };

    // 获取版本列表
    const fetchVersionList = async () => {
        try {
            const response = await GetHistoryVersionList({
                module: "Data Import Function",
                projectId: getSelectedProject()
            });
            if (response.data && response.data.Data) {
                console.log("==API返回数据1111:", response.data);
                const formattedData = response.data.Data.map((item: any) => ({
                    version: item.Version,
                    changeStatus: item.ChangeStatus
                }));
                setVersionList(formattedData);
                if (formattedData.length > 0 && !isFromModal && !selectedVersion) {
                    setSelectedVersion(formattedData[0].version);
                }
            }
        } catch (error) {
            console.error('获取版本列表失败:', error);
            message.error('获取版本列表失败');
        }
    };

    // 获取历史数据列表 - 修复版本
    const fetchHistoryList = async (version: string) => {
        if (!version) return;

        setLoading(true);
        try {
            const response = await GetHistoryList({
                releaseVersion: version
            });

            console.log("==API返回数据:", response.data);

            if (response.data && response.data.Data) {
                const apiData = response.data as ApiHistoryResponse;

                // 计算总数量
                const breakingChangesCount = apiData.Data.breakingChangesList?.length || 0;
                const newFeaturesCount = apiData.Data.newFeaturesList?.length || 0;
                const total = breakingChangesCount + newFeaturesCount;
                setTotalCount(total);

                let extractedBatchId: string | null = null;

                // 合并两个列表的数据
                const allItems: ApiBreakingChangeItem[] = [
                    ...(apiData.Data.breakingChangesList || []),
                    ...(apiData.Data.newFeaturesList || [])
                ];

                // 提取 BatchId
                if (allItems.length > 0) {
                    for (const item of allItems) {
                        const bid = item.BatchId;
                        if (bid != null) {
                            const str = String(bid).trim();
                            if (str !== '') {
                                extractedBatchId = str;
                                break;
                            }
                        }
                    }
                }
                setCurrentBatchId(extractedBatchId);

                // 转换 breakingChangesList 数据
                const formattedData: BreakingChangeItem[] = [];

                // 处理 breakingChangesList
                if (apiData.Data.breakingChangesList && Array.isArray(apiData.Data.breakingChangesList)) {
                    const changeItems: ChangeItem[] = apiData.Data.breakingChangesList.map((item) => ({
                        type: 'change',
                        changeId: item.ChangeID || '',
                        module: item.Module || '',
                        changeTitle: item.ChangeTitle || item.ChangeName || '',
                        changeDescription: item.ChangeDescription || '',
                        batchId: item.BatchId ? String(item.BatchId) : ''
                    }));
                    formattedData.push(...changeItems);
                }

                // 处理 newFeaturesList
                if (apiData.Data.newFeaturesList && Array.isArray(apiData.Data.newFeaturesList)) {
                    const newFeatureItems: NewFeatureItem[] = apiData.Data.newFeaturesList.map((item) => ({
                        type: 'newFeature',
                        newFeatureName: item.ChangeName || '',
                        newFeatureDescription: item.ChangeDescription || '',
                        batchId: item.BatchId ? String(item.BatchId) : ''
                    }));
                    formattedData.push(...newFeatureItems);
                }

                console.log("==转换后的数据:", formattedData);
                setBreakingChanges(formattedData);
            } else {
                // 如果没有数据，清空状态
                setBreakingChanges([]);
                setTotalCount(0);
                setCurrentBatchId(null);
            }
        } catch (error) {
            // 出错时清空数据
            setBreakingChanges([]);
            setTotalCount(0);
            setCurrentBatchId(null);
            console.error('获取历史列表失败:', error);
            message.error('获取历史列表失败');
        } finally {
            setLoading(false);
        }
    };

    // 组件挂载时获取版本列表
    useEffect(() => {
        fetchVersionList();
    }, []);

    useEffect(() => {
        // 如果路由状态中有 releaseVersion，优先使用它
        if (routeState?.releaseVersion) {
            setSelectedVersion(routeState.releaseVersion);
        }
    }, [routeState?.releaseVersion]);

    // 处理从modal跳转过来的情况
    useEffect(() => {
        // 如果有选中的版本，就获取数据
        if (selectedVersion) {
            // 如果是从modal跳转且携带了数据，使用modal的数据
            if (isFromModal && routeState?.breakingChanges) {
                console.log('使用Modal携带的数据');
                const formattedData: BreakingChangeItem[] = [];

                // 处理 breakingChanges 数据
                if (routeState.breakingChanges && Array.isArray(routeState.breakingChanges)) {
                    const changeItems: ChangeItem[] = routeState.breakingChanges.map((item, index) => ({
                        type: 'change',
                        changeId: item.key?.toString() || `change-${index + 1}`,
                        module: item.module || '',
                        changeTitle: item.changeTitle || '',
                        changeDescription: item.changeDescription || ''
                    }));
                    formattedData.push(...changeItems);
                }

                // 处理 newFeatureDescriptions 数据
                if (routeState.newFeatureDescriptions && Array.isArray(routeState.newFeatureDescriptions)) {
                    const newFeatureItems: NewFeatureItem[] = routeState.newFeatureDescriptions.map((item) => ({
                        type: 'newFeature',
                        newFeatureName: item.chapterName || '',
                        newFeatureDescription: item.newChangeDescription || ''
                    }));
                    formattedData.push(...newFeatureItems);
                }

                setBreakingChanges(formattedData);
                setTotalCount(formattedData.length);
            } else {
                // 其他情况都调用API获取数据
                console.log('调用API获取版本数据:', selectedVersion);
                fetchHistoryList(selectedVersion);
            }
        } else {
            // 没有选中版本时，清空列表
            setBreakingChanges([]);
            setTotalCount(0);
        }
    }, [selectedVersion, isFromModal, routeState]);

    // 其他处理函数保持不变...
    const handleGoBack = () => {
        navigate(-1);
    };

    const handleItemClick = (item: BreakingChangeItem) => {
        setSelectedItem(item);
        setDrawerOpen(true);
    };

    const handleDrawerClose = () => {
        setDrawerOpen(false);
        setSelectedItem(null);
    };

    const handleVersionChange = (value: string) => {
        setSelectedVersion(value);
    };

    const handleGoToLibrary = () => {
        navigate('/library');
    };

    // 弹出框
    const handleShowApplyModal = () => {
        setApplyModalVisible(true);
    };


    const handleDeleteClick = () => {
        setDeleteModalVisible(true);
    };

    const handleDeleteCancel = () => {
        setDeleteModalVisible(false);
    };

    const handleDeleteConfirm = async () => {
        if (!selectedVersion) {
            message.error('请先选择版本');
            return;
        }

        if (!currentBatchId) {
            message.error('未找到有效的 BatchId，无法删除');
            return;
        }

        setDeleteLoading(true);
        try {
            await deleteFormModuleAndVersion({
                BatchId: currentBatchId,
                Type: showRollbackButton ? 2 : 1
            });
            message.success('删除成功');

            // 重新获取最新版本列表
            const response = await getVersionList({ module: "Data Import Function", projectId: getSelectedProject() });
            const formatted = response.data?.Data?.map((item: any) => ({
                version: item.Version,
                changeStatus: item.ChangeStatus
            })) || [];

            setVersionList(formatted);

            // 确定下一个要展示的版本
            let nextVersion = '';
            if (formatted.length > 0) {
                const stillExists = formatted.some((v: any) => v.version === selectedVersion);
                nextVersion = stillExists ? selectedVersion : formatted[0].version;
            }

            // 清空当前数据
            setBreakingChanges([]);
            setTotalCount(0);

            // 如果有下一个版本，获取其数据
            if (nextVersion) {
                setSelectedVersion(nextVersion);
                await fetchHistoryList(nextVersion);
            } else {
                setSelectedVersion('');
            }

            setDeleteModalVisible(false);

            // 清理路由状态（仅当从 modal 进来）
            if (isFromModal) {
                navigate('.', {
                    replace: true,
                    state: {}
                });
            }

        } catch (error) {
            console.error('删除失败:', error);
            message.error('删除失败，请重试');
        } finally {
            setDeleteLoading(false);
        }
    };

    const handleRollbackClick = () => {
        setRollbackModalVisible(true);
    };

    const handleRollbackCancel = () => {
        setRollbackModalVisible(false);
    };

    const handleApplyCancel = () => {
        setApplyModalVisible(false);
    };



    const handleProcessConfirm = () => {
        setProcessModalVisible(false);
        navigate('/library');
    };



    const handleRollbackConfirm = async () => {
        setRollbackLoading(true);
        try {
            // 调用回退API
            let response = await RollBack({ releaseVersion: selectedVersion, batchId: currentBatchId });
            if (response.data && response.data.Tag === 1) {
                message.success(response.data.Message);
                setRollbackModalVisible(false);
                fetchHistoryList(selectedVersion);
            }
        } catch (error) {
            console.error('回退失败:', error);
            message.error('回退失败，请重试');
        } finally {
            setRollbackLoading(false);
        }
    };




    // 下载
    const DownloadHistoryBtn = async () => {
        console.log('下载历史数据');
        try {
            const response = await DownloadHistory({
                releaseVersion: selectedVersion,
                batchId: currentBatchId,
            });

            const blob = response.data;

            let filename = 'history_data.xlsx';
            const disposition = response.headers['content-disposition'];
            if (disposition) {
                const utf8Filename = disposition.match(/filename\*=UTF-8''(.+)/i);
                if (utf8Filename) {
                    filename = decodeURIComponent(utf8Filename[1]);
                } else {
                    const asciiFilename = disposition.match(/filename=["']?([^"']+)["']?/i);
                    if (asciiFilename) {
                        filename = asciiFilename[1];
                    }
                }
            }

            if (!filename.includes('.')) {
                filename += '.xlsx';
            }

            // 触发浏览器下载
            const url = URL.createObjectURL(blob);
            const a = document.createElement('a');
            a.href = url;
            a.download = filename;
            document.body.appendChild(a);
            a.click();
            document.body.removeChild(a);
            URL.revokeObjectURL(url);

            message.success('文件下载成功');
        } catch (error: any) {
            console.error('下载失败:', error);

            // 如果请求失败，可能是后端返回了错误 JSON
            if (error.response?.data instanceof Blob) {
                const text = await error.response.data.text();
                try {
                    const errJson = JSON.parse(text);
                    message.error(errJson.Message || '下载失败');
                } catch {
                    message.error('下载失败，请重试');
                }
            } else {
                message.error('下载失败，请重试');
            }
        }
    };

    const handleApplyConfirm = async () => {
        setApplyModalVisible(false);
        setProcessModalVisible(true);
        // 调用API上传数据到库
        // await applyChangesToLibrary(breakingChanges);
        // message.success('Changes applied to library successfully');
    };

    const renderChangeItem = (item: ChangeItem, index: number) => (
        <div key={`change-${index}`} className={styles.listItem}>
            <div className={styles.itemNumber}>{index + 1}</div>
            <div className={styles.infoSection}>
                <div className={styles.infoItem}>
                    <div className={styles.label}>Change ID:</div>
                    <div className={styles.displayText}>{item.changeId || ' '}</div>
                </div>
                <div className={styles.infoItem}>
                    <div className={styles.label}>Module:</div>
                    <div className={styles.displayText}>{item.module || ' '}</div>
                </div>
                <div className={styles.infoItem}>
                    <div className={styles.label}>Change Title:</div>
                    <div className={styles.displayText}>{item.changeTitle || ' '}</div>
                </div>
                <div className={styles.infoItem}>
                    <div className={styles.label}>Change Description:</div>
                    <div className={`${styles.displayText} ${styles.large}`}>{item.changeDescription || ' '}</div>
                </div>
                <div className={styles.cardItem} onClick={() => handleItemClick(item)}>
                    <img src={card} alt="Card" className={styles.cardImage} />
                </div>
            </div>
        </div>
    );

    const renderNewFeatureItem = (item: NewFeatureItem, index: number) => (
        <div key={`feature-${index}`} className={styles.listItem}>
            <div className={styles.itemNumber}>{index + 1}</div>
            <div className={styles.infoSection}>
                <div className={styles.infoItem}>
                    <div className={styles.label}>New Feature Name:</div>
                    <div className={styles.displayText}>{item.newFeatureName || ' '}</div>
                </div>
                <div className={styles.infoItem}>
                    <div className={styles.label}>New Feature Description:</div>
                    <div className={`${styles.displayText} ${styles.large}`}>{item.newFeatureDescription || ' '}</div>
                </div>
                <div className={styles.cardItem} onClick={() => handleItemClick(item)}>
                    <img src={card} alt="Card" className={styles.cardImage} />
                </div>
            </div>
        </div>
    );

    return (
        <div className={styles.breakingChangesContainer}>
            {/* JSX 部分保持不变 */}
            <div className={styles.header}>
                <Button
                    type="text"
                    icon={<ArrowLeftOutlined />}
                    onClick={handleGoBack}
                    className={styles.backButton}
                >
                    Breaking Changes
                </Button>
            </div>

            <div className={styles.statisticsSection}>
                <div className={styles.headerMain}>
                    {selectDisabled ? (
                        <div className={styles.readonlyDiv} style={{ width: 200, marginLeft: 20, padding: '4px 11px', border: '1px solid #d9d9d9', borderRadius: 4, backgroundColor: '#fafafa' }}>
                            {selectedVersion || routeState?.releaseVersion || 'N/A'}
                        </div>
                    ) : (
                        <Select
                            value={selectedVersion}
                            onChange={handleVersionChange}
                            style={{ width: 200, marginLeft: 20 }}
                            placeholder="Select Version"
                            disabled={selectDisabled}
                        >
                            {versionList.map((version) => (
                                <Option key={version.version} value={version.version}>
                                    {version.version}
                                </Option>
                            ))}
                        </Select>
                    )}

                    <div className={styles.actions}>
                        {showRollbackButton && (
                            <div className={styles.deleteButton} onClick={handleRollbackClick} style={{ color: '#FF4D4F', fontWeight: 600 }}>
                                <EnterOutlined />
                                <span style={{ paddingLeft: '10px' }}>Roll Back</span>
                            </div>
                        )}

                        <div className={styles.deleteButton} onClick={handleDeleteClick}>
                            <img src={deleteIcon} alt="delete" style={{ width: '16px', height: '16px', marginRight: '8px' }} />
                            Delete
                        </div>

                        {isFromModal ? (
                            <div className={styles.applyButton} onClick={handleShowApplyModal}>
                                <img src={applyIcon} alt="apply" style={{ width: '16px', height: '16px', marginRight: '8px' }} />
                                Apply Changes to Library  {breakingChanges.length}
                            </div>
                        ) : (
                            <div className={styles.applyButton} onClick={handleGoToLibrary}>
                                <img src={importIcon} alt="import" style={{ width: '16px', height: '16px', marginRight: '8px' }} />
                                Go to Library
                            </div>
                        )}
                    </div>
                </div>
                <div className={styles.totalChange}>
                    <div className={styles.totalLeft}>
                        <div className={styles.changeNum}>Total breaking change: {totalCount}</div>
                        <div className={styles.notice}>Notice To Product Managers:<span>Import breaking changes in advance to preview their impact on test cases, facilitating early assessment and adjustments.</span></div>
                    </div>
                    <div className={styles.totaRight}>
                        <div className={styles.originalFile}>Original File: <img src={xls} alt="" /><span>Breaking Changes List.xls</span></div>
                        <div className={styles.downloadButton} onClick={DownloadHistoryBtn}><DownloadOutlined /> Download</div>
                        <div className={styles.uploadButton}><CloudDownloadOutlined /> Update</div>
                    </div>
                </div>
            </div>

            <div className={styles.content}>
                <Spin spinning={loading}>
                    <div className={styles.tableList}>
                        {breakingChanges.map((item, index) => {
                            if (item.type === 'change') {
                                return renderChangeItem(item, index);
                            } else {
                                return renderNewFeatureItem(item, index);
                            }
                        })}
                        {!loading && breakingChanges.length === 0 && (
                            <div style={{ textAlign: 'center', padding: '40px', color: '#999' }}>
                                No data available
                            </div>
                        )}
                    </div>
                </Spin>
            </div>

            <BreakingChangeDrawer
                open={drawerOpen}
                onClose={handleDrawerClose}
                data={selectedItem}
            />

            <CustomModal
                visible={deleteModalVisible}
                title="Really Delete？"
                content="The release changes will be deleted"
                onCancel={handleDeleteCancel}
                onConfirm={handleDeleteConfirm}
                confirmLoading={deleteLoading}
            />

            <CustomModal
                visible={rollbackModalVisible}
                title="Really Roll Back？"
                content="The version will be rolled back to previous state"
                onCancel={handleRollbackCancel}
                onConfirm={handleRollbackConfirm}
                confirmLoading={rollbackLoading}
            />


            <CustomModalBlue
                visible={applyModalVisible}
                title="Confirm changes ？"
                content="The processing will take a few minutes"
                onCancel={handleApplyCancel}
                onConfirm={handleApplyConfirm}
                confirmLoading={rollbackLoading}
            />

            <CustomModalProcess
                visible={processModalVisible}
                title="Processing"
                content=""
                buttonText='Go to Library'
                onConfirm={handleProcessConfirm}
            />
        </div>
    );
};

export default BreakingChanges;