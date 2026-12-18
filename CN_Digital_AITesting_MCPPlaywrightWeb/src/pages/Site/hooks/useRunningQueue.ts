import { useState, useEffect, type Key } from 'react';
import { message } from 'antd';
import { useQuery } from 'react-query';
import {
    gestSuiteetTestCaseQueueList,
    createTestCaseRunBatch,
    cancelRunTestcase,
} from '@/api/projectApi';
import type { QueueItem, RunningQueueItem, SuiteItem, RowSelection } from '../types';
import { getSelectedProject } from '../types';

interface UseRunningQueueParams {
    activeKey: SuiteItem | string;
    environmentId: string;
}

export function useRunningQueue({ activeKey, environmentId }: UseRunningQueueParams) {
    const [runningQueueData, setRunningQueueData] = useState<RunningQueueItem[]>([]);
    const [selectedQueueRowKeys, setSelectedQueueRowKeys] = useState<any[]>([]);
    const [selectedQueueList, setSelectedQueueList] = useState<any[]>([]);
    const [isAccordionExpanded, setIsAccordionExpanded] = useState(false);

    const fetchQueueData = async () => {
        try {
            const response = await gestSuiteetTestCaseQueueList({ projectId: getSelectedProject() });
            return response.data;
        } catch (error) {
            console.error('获取运行队列数据失败:', error);
            return { Total: 0, Data: [] };
        }
    };

    const {
        data: queueData,
        isLoading,
        isError,
        refetch: refetchQueueData,
    } = useQuery('testCaseQueueList', fetchQueueData, {
        staleTime: 0,
        refetchInterval: 5000,
        notifyOnChangeProps: ['data'],
        refetchOnWindowFocus: false,
    });

    const getStatusText = (statusCode: number, postResult?: string): string => {
        switch (statusCode) {
            case 0: return 'Not Run';
            case 1: return 'Queued';
            case 2: return 'Running';
            case 3: return (postResult && postResult.includes('上游依赖')) ? 'Blocked' : 'Finished';
            case 4: return 'Deferred';
            default: return 'Unknown';
        }
    };

    useEffect(() => {
        if (queueData?.Data) {
            setRunningQueueData(
                queueData.Data.map((item: QueueItem) => ({
                    Id: item.Id,
                    key: item.Id,
                    testCaseId: item.TestId,
                    suite: item.SuiteName || '-',
                    testCaseName: item.TestName,
                    module: item.Module,
                    status: getStatusText(item.RunStatus, item.PostResult),
                    StartRunTime: item.StartRunTime,
                    EndRunTime: item.EndRunTime,
                    runLogId: item.Id,
                    batchRunId: item.Id,
                    EnvironmentName: item.EnvironmentName,
                    EnvironmentId: item.EnvironmentId,
                })),
            );
        }
    }, [queueData]);

    // Scroll handler for fixed-box positioning
    useEffect(() => {
        const handleScroll = () => {
            const fixedEl = document.getElementById('fixed-box');
            if (fixedEl) {
                fixedEl.style.bottom = `${window.scrollY * -1.2}px`;
            }
        };
        window.addEventListener('scroll', handleScroll);
        return () => window.removeEventListener('scroll', handleScroll);
    }, []);

    const getRunningCount = () =>
        queueData?.Data ? queueData.Data.filter((item: QueueItem) => item.RunStatus === 2).length : 0;

    const getTotalCount = () => queueData?.Data?.length || 0;

    const runningQueueRowSelection: RowSelection<RunningQueueItem> = {
        selectedRowKeys: selectedQueueRowKeys,
        onChange: (selectedKeys: Key[], selectedRows: any[]) => {
            setSelectedQueueRowKeys(selectedKeys);
            setSelectedQueueList(selectedRows);
        },
        getCheckboxProps: (record: RunningQueueItem) => ({
            disabled: record.status === 'Finished' || record.status === 'Not Run',
        }),
        type: 'checkbox',
    };

    const handleForceRunQueue = async () => {
        if (selectedQueueRowKeys.length === 0) {
            message.error('请选择要强制运行的测试用例');
            return;
        }
        const effectiveSuiteId = typeof activeKey === 'object' && activeKey !== null ? activeKey.Id : undefined;
        try {
            const res = await createTestCaseRunBatch({
                suiteId: effectiveSuiteId,
                testCaseIds: selectedQueueRowKeys,
                environmentId,
                projectId: getSelectedProject(),
            });
            if (res.data?.Tag === 1) {
                message.success(`已强制启动 ${selectedQueueRowKeys.length} 个测试用例运行`);
                refetchQueueData();
                setSelectedQueueRowKeys([]);
                setSelectedQueueList([]);
            } else {
                message.error(res.data?.Message || '强制运行失败');
            }
        } catch (error: any) {
            message.error(`强制运行失败: ${error.message || '未知错误'}`);
        }
    };

    const handleCancelQueueRun = async () => {
        if (selectedQueueList.length === 0) {
            message.error('请选择要取消的测试用例');
            return;
        }
        const testCaseData = selectedQueueList.map(item => ({
            testCaseId: item.Id,
            environmentId: item.EnvironmentId,
        }));
        try {
            const res = await cancelRunTestcase(testCaseData);
            if (res.data?.Tag === 1) {
                message.success(`已取消 ${selectedQueueRowKeys.length} 个测试用例的运行`);
                refetchQueueData();
                setSelectedQueueRowKeys([]);
                setSelectedQueueList([]);
            } else {
                throw new Error(res.data?.Message || '取消运行失败');
            }
        } catch (_error) {
            // silent
        }
    };

    const handleRefresh = async () => {
        setTimeout(() => setIsAccordionExpanded(true), 0);
        refetchQueueData();
        message.success('队列数据已刷新');
    };

    return {
        runningQueueData,
        selectedQueueRowKeys,
        isAccordionExpanded,
        setIsAccordionExpanded,
        isLoading,
        isError,
        getRunningCount,
        getTotalCount,
        runningQueueRowSelection,
        handleForceRunQueue,
        handleCancelQueueRun,
        handleRefresh,
        refetchQueueData,
    };
}
