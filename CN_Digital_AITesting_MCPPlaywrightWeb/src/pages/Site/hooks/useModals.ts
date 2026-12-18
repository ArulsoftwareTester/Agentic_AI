import { useState, useMemo, useCallback } from 'react';
import { message } from 'antd';
import { useQuery } from 'react-query';
import {
    deleteSuiteLeftList,
    createSuiteUpdate,
    suiteCreate,
    getTestCaseRunBatchDetailList,
    getTestCaseByBreakingChangeId,
    createOrUpdateTest,
    TestCaseApply,
    TestCaseSaveDraft,
    getLibraryGet,
} from '@/api/projectApi';
import type { TestCase, SuiteItem, StatusCase, DrawerFormValues } from '../types';
import { getSelectedProject } from '../types';

interface UseModalsParams {
    activeKey: SuiteItem | string;
    setActiveKey: (v: SuiteItem | string) => void;
    setTestCases: (v: TestCase[] | ((prev: TestCase[]) => TestCase[])) => void;
    environmentId: string;
    refetchSuiteList: () => Promise<any>;
    handleSearch: (values: any) => void;
}

export function useModals(params: UseModalsParams) {
    const {
        activeKey, setActiveKey, setTestCases,
        environmentId, refetchSuiteList, handleSearch,
    } = params;

    // Delete theme modal
    const [deleteModal, setDeleteModal] = useState<{ open: boolean; themeId: string | null }>({ open: false, themeId: null });

    // Status modal
    const [statusModal, setStatusModal] = useState<{ open: boolean; data: StatusCase[] }>({ open: false, data: [] });

    // Create suite modal
    const [createSuiteValues, setCreateSuiteValues] = useState({ name: '', description: '' });

    // Batch associate modal
    const [isBatchModalVisible, setIsBatchModalVisible] = useState(false);
    const [batchFormValues, setBatchFormValues] = useState({ libraryIds: [] as any[] });

    // Confirm modals (breaking change)
    const [confirmModal, setConfirmModal] = useState<{
        type: 'create' | 'update' | 'delete' | null;
        testCase: TestCase | null;
        breakingChangeData: any;
    }>({ type: null, testCase: null, breakingChangeData: null });

    // Bottom detail drawer
    const [bottomDrawer, setBottomDrawer] = useState<{ open: boolean; title: string; content: string }>({ open: false, title: '', content: '' });

    // Tag editor
    const [tagEditor, setTagEditor] = useState<{
        open: boolean; tagName: string; recordId: string; position: { top: number; left: number };
    }>({ open: false, tagName: '', recordId: '', position: { top: 0, left: 0 } });

    // Settings drawer
    const [isDrawerVisible, setDrawerVisible] = useState(false);

    // Create test case drawer
    const [isCreateDrawerVisible, setIsCreateDrawerVisible] = useState(false);

    // Drawer initial values
    const drawerInitialValues = useMemo((): DrawerFormValues => {
        if (typeof activeKey === 'object' && activeKey !== null) {
            return {
                id: activeKey.Id || '',
                projectId: activeKey.ProjectId || '',
                name: activeKey.Name || '',
                description: activeKey.Description || '',
                role: activeKey.Role || '',
                queueSize: String(activeKey.Maxmum) || '0',
                isBVT: activeKey.IsBVT || false,
                testPhase: activeKey.TestPhase || '',
                enableLoginMutex: activeKey.EnableLoginMutex ?? null,
            };
        }
        return { id: '', name: '', description: '', role: '', queueSize: '', projectId: '', testPhase: '', isBVT: false, enableLoginMutex: null };
    }, [activeKey]);

    // Library list
    const { data: libraryData } = useQuery('libraryList', () => {
        const projectString = localStorage.getItem('selectedProject');
        const selectedProject = projectString ? JSON.parse(projectString) : null;
        return getLibraryGet({
            pageSize: 100, pageIndex: 1, sort: 'id', sortType: 'desc',
            totalCount: 0, projectId: selectedProject, name: '', summeryinfo: true,
        }).then(res => res.data);
    });

    // --- Handlers ---

    const deleteTheme = useCallback((item: any) => {
        setDeleteModal({ open: true, themeId: item.Id });
    }, []);

    const handleDelete = useCallback(async () => {
        if (!deleteModal.themeId) return;
        try {
            const res = await deleteSuiteLeftList({ ids: deleteModal.themeId });
            if (res.data?.Tag === 1) {
                message.success('删除成功');
                refetchSuiteList();
                if (typeof activeKey === 'object' && activeKey.Id === deleteModal.themeId) {
                    setActiveKey('1');
                    setTestCases([]);
                }
            } else {
                message.error(res.data?.Message || '删除失败');
            }
            setDeleteModal({ open: false, themeId: null });
        } catch (error: any) {
            message.error(`删除失败: ${error.message || '未知错误'}`);
        }
    }, [deleteModal.themeId, activeKey, refetchSuiteList]);

    const handleSave = useCallback((values: DrawerFormValues) => {
        (async () => {
            try {
                const res = await createSuiteUpdate(values);
                if (res.data?.Tag === 1) {
                    message.success('保存成功');
                    const refreshedData = await refetchSuiteList();
                    if (typeof activeKey === 'object' && activeKey !== null && refreshedData?.data?.Data) {
                        const updatedItem = refreshedData.data.Data.find((item: SuiteItem) => item.Id === activeKey.Id);
                        if (updatedItem) setActiveKey(updatedItem);
                    }
                    setDrawerVisible(false);
                } else {
                    message.error(res.data?.Message || '保存失败');
                }
            } catch (error: any) {
                message.error(`保存失败: ${error.message || '未知错误'}`);
            }
        })();
    }, [activeKey, refetchSuiteList]);

    const handleCreateModalOk = useCallback(async (values: Record<string, any>) => {
        try {
            const res = await suiteCreate({ ...values, projectId: getSelectedProject() });
            if (res.data?.Tag === 1) {
                message.success('创建成功');
                refetchSuiteList();
                return true;
            } else {
                message.error(res.data?.Message || '创建失败');
                return false;
            }
        } catch (error: any) {
            message.error(`创建失败: ${error.message || '未知错误'}`);
            return false;
        }
    }, [refetchSuiteList]);

    const getBatchDetail = useCallback(async (testCaseId: string) => {
        const { data } = await getTestCaseRunBatchDetailList({ TestCaseId: testCaseId, environmentId });
        setStatusModal({
            open: true,
            data: data?.Data?.StepsDetail || [],
        });
    }, [environmentId]);

    const openDetailBottomDrawer = useCallback((title: string, content: string) => {
        setBottomDrawer({
            open: true,
            title,
            content: (content || '').replace(/\n/g, '<br>'),
        });
    }, []);

    const openTagEditor = useCallback((record: any, event?: React.MouseEvent) => {
        let position = { top: 0, left: 0 };
        if (event) {
            const element = event.currentTarget as HTMLElement;
            const rect = element.getBoundingClientRect();
            const scrollTop = window.pageYOffset || document.documentElement.scrollTop;
            const scrollLeft = window.pageXOffset || document.documentElement.scrollLeft;
            position = { top: rect.bottom + scrollTop + 100, left: rect.left + scrollLeft + 100 };
        }
        setTagEditor({ open: true, tagName: record.Tag, recordId: record.Id, position });
    }, []);

    const handleCreateOrUpdateTag = useCallback(async () => {
        try {
            const response: any = await createOrUpdateTest({ id: tagEditor.recordId, tag: tagEditor.tagName });
            if (response?.data.Tag === 1) {
                message.success('更新成功');
                handleSearch({});
                setTagEditor(prev => ({ ...prev, open: false }));
            } else {
                throw new Error('创建或更新测试用例失败');
            }
        } catch (_error) { }
    }, [tagEditor.recordId, tagEditor.tagName, handleSearch]);

    const handleConfirm = useCallback(async (record: TestCase) => {
        let breakingData = null;
        if (record.BrckingChangeId) {
            try {
                const response = await getTestCaseByBreakingChangeId({
                    breakingChangeId: record.BrckingChangeId,
                    testcaseid: record.Id,
                    type: record.MapType,
                });
                if (response.data?.Data) {
                    breakingData = response.data.Data.BreakingChange;
                }
            } catch (error) {
                console.error('获取 Breaking Change 详情失败:', error);
                message.error('获取详情失败，请重试');
                return;
            }
        }

        const typeMap: Record<number, 'create' | 'update' | 'delete'> = { 2: 'create', 0: 'update', 1: 'delete' };
        const modalType = record.MapType !== undefined ? typeMap[record.MapType] : null;

        if (modalType) {
            setConfirmModal({ type: modalType, testCase: record, breakingChangeData: breakingData });
        } else {
            message.warning('未知的操作类型');
        }
    }, []);

    const handleApply = useCallback(async (applyData: any[]) => {
        try {
            const response = await TestCaseApply(applyData);
            if (response.data?.Tag === 1) {
                message.success('Apply successfully');
                setConfirmModal({ type: null, testCase: null, breakingChangeData: null });
                refetchSuiteList();
            } else {
                message.error(response.data?.Message || 'Apply 失败');
            }
        } catch (error) {
            message.error('Apply 失败，请重试');
        }
    }, [refetchSuiteList]);

    const handleSaveDraft = useCallback(async (draftData: any[]) => {
        try {
            const response = await TestCaseSaveDraft(draftData);
            if (response.data?.Tag === 1) {
                message.success('Saved');
            } else {
                message.error(response.data?.Message || '保存草稿失败');
            }
        } catch (error) {
            message.error('保存草稿失败，请重试');
        }
    }, []);

    return {
        // Delete theme
        deleteModal,
        deleteTheme,
        handleDelete,
        setDeleteModal,

        // Status modal
        statusModal,
        setStatusModal,
        getBatchDetail,

        // Create suite
        createSuiteValues,
        setCreateSuiteValues,
        handleCreateModalOk,

        // Batch
        isBatchModalVisible,
        setIsBatchModalVisible,
        batchFormValues,
        setBatchFormValues,

        // Confirm modal
        confirmModal,
        setConfirmModal,
        handleConfirm,
        handleApply,
        handleSaveDraft,

        // Bottom drawer
        bottomDrawer,
        setBottomDrawer,
        openDetailBottomDrawer,

        // Tag editor
        tagEditor,
        setTagEditor,
        openTagEditor,
        handleCreateOrUpdateTag,

        // Settings drawer
        isDrawerVisible,
        setDrawerVisible,
        drawerInitialValues,
        handleSave,

        // Create test case drawer
        isCreateDrawerVisible,
        setIsCreateDrawerVisible,

        // Library data
        libraryData,
    };
}
