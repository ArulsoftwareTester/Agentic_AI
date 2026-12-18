import { Button, Tooltip, Select, Tag, Dropdown, Menu, Popover } from 'antd';
import {
    EllipsisOutlined,
    DownOutlined,
    ExclamationCircleOutlined,
    RightSquareOutlined,
    TagOutlined,
    FileTextOutlined,
    InfoCircleOutlined,
    CheckCircleOutlined,
    CalendarOutlined,
    UnorderedListOutlined,
    AimOutlined,
    UserOutlined,
    FlagOutlined,
    AppstoreOutlined,
    ArrowUpOutlined,
    ApartmentOutlined,
    SettingOutlined,
    BookOutlined,
} from '@ant-design/icons';
import dayjs from 'dayjs';
import { message } from 'antd';
import { createOrUpdateTest } from '@/api/projectApi';
import type { CaseVerdictAnnotation } from '@/api/harnessService';
import { getVerdictTagNode } from '@/utils/verdictDisplay';
import type { NavigateFunction } from 'react-router-dom';
import type { TestCase, SuiteItem, SearchFilters, PaginationState, RunningQueueItem, VariableDependencyGraph } from './types';
import setting from '@/assets/icon/setting.png';
import { buildCaseDetailUrl, getProjectIdFromUrlOrStorage } from '@/utils/routeContext';

interface ColumnDeps {
    activeKey: SuiteItem | string;
    urlSuiteId: string | null;
    environmentId: string;
    pagination: PaginationState;
    searchFilters: SearchFilters;
    selectedMapType: number | undefined;
    styles: Record<string, string>;
    navigate: NavigateFunction;
    sortInfo: { sort: string; sortType: 'asc' | 'desc' };
    openDetailBottomDrawer: (title: string, content: string) => void;
    getBatchDetail: (id: string) => void;
    handleConfirm: (record: TestCase) => void;
    handleRunSingle: (id: string) => void;
    handleLockScript: (id: string, isLocked: boolean) => void;
    updateTestCaseAutomationLocally: (id: string, val: number) => void;
    handleSearch: (values: any) => void;
    openTagEditor: (record: TestCase, e: React.MouseEvent) => void;
    openAiSuggestion: (record: TestCase) => void;
    dependencyGraph: VariableDependencyGraph | null;
    refreshTestCaseList: () => Promise<void>;
    /** Task 1 (P1) verdict annotations keyed by caseId — wall_held /
     *  environment_blocked / vacuous render a tag next to the result.
     *  Undefined/missing → no tag (无注记). */
    verdictMap?: Record<string, CaseVerdictAnnotation>;
}

const getStatusDisplay = (status: string) => {
    const config: Record<string, { bg: string; color: string }> = {
        'New create': { bg: '#E3EFDC', color: '#52c41a' },
        'Update': { bg: '#EAF1FC', color: 'var(--oneforma-purple)' },
        'Delete': { bg: '#FBE7E5', color: '#ff4d4f' },
    };
    const c = config[status] || { bg: '#E3EFDC', color: '#52c41a' };
    return (
        <div style={{
            backgroundColor: c.bg, height: '15px', lineHeight: '15px', padding: '0 6px',
            color: c.color, fontSize: '10px', fontWeight: '500', position: 'absolute', top: '-30px', right: 0,
        }}>
            {status}
        </div>
    );
};

export function getTestCaseColumns(deps: ColumnDeps) {
    const {
        activeKey, urlSuiteId, environmentId, pagination, searchFilters, selectedMapType,
        styles, navigate, sortInfo,
        openDetailBottomDrawer, getBatchDetail, handleConfirm,
        handleRunSingle: _handleRunSingle, handleLockScript: _handleLockScript, updateTestCaseAutomationLocally,
        openTagEditor, openAiSuggestion,
        dependencyGraph,
        refreshTestCaseList,
        verdictMap,
    } = deps;

    const getCurrentSuiteId = () =>
        (typeof activeKey === 'object' && activeKey?.Id) || urlSuiteId || '';

    return [
        {
            title: (<><TagOutlined /> Test Case ID</>),
            dataIndex: 'TestId',
            key: 'TestId',
            width: 172,
            sorter: true,
            sortOrder: sortInfo.sort === 'TestId' ? (sortInfo.sortType === 'asc' ? 'ascend' : 'descend') : undefined,
            render: (TestId: string, record: TestCase) => {
                const url = buildCaseDetailUrl({
                    caseId: record.Id,
                    projectId: getProjectIdFromUrlOrStorage(window.location.search),
                    suiteId: getCurrentSuiteId(),
                    environmentId,
                    page: pagination.current > 1 ? pagination.current : undefined,
                    pageSize: pagination.pageSize,
                    testCaseName: searchFilters.testCaseName,
                    testCaseId: searchFilters.testCaseId,
                    module: searchFilters.module,
                    priority: searchFilters.priority,
                    status: searchFilters.status,
                    isAutomation: searchFilters.isAutomation,
                    libraryId: searchFilters.libraryId,
                    mapType: selectedMapType,
                });
                return (
                    <a
                        href={url}
                        target="_blank"
                        rel="noopener noreferrer"
                        onClick={(e) => {
                            if (!e.ctrlKey && !e.metaKey) {
                                e.preventDefault();
                                navigate(url);
                            }
                        }}
                        style={{ color: 'var(--oneforma-purple)', textDecoration: 'underline', cursor: 'pointer' }}
                    >
                        {TestId}
                    </a>
                );
            },
        },
        {
            title: (<><BookOutlined /> Knowledge</>), dataIndex: 'Knowledge', key: 'Knowledge', width: 150,
            hidden: true,
            render: (text: string) => <div className={styles.truncatedContent}>{text || '-'}</div>,
        },
        {
            title: (<><TagOutlined /> Tag</>), dataIndex: 'Tag', key: 'Tag', width: 150,
            hidden: true,
            render: (text: string, record: TestCase) => (
                <div>
                    <div
                        style={{
                            minHeight: '32px', lineHeight: '20px', background: '#F4F4F4', width: '100px',
                            padding: '0 8px', borderRadius: '13px', color: text ? '#000' : '#989898',
                            cursor: record.IsLockQuery ? 'pointer' : 'not-allowed', fontSize: '12px',
                            display: 'flex', alignItems: 'center', opacity: record.IsLockQuery ? 1 : 0.5,
                        }}
                        onClick={(e) => record.IsLockQuery && openTagEditor(record, e)}
                    >
                        <img src={setting} alt="" width="13" height="13" style={{ marginRight: '5px' }} />
                        {text || 'Add tag'}
                    </div>
                </div>
            ),
        },
        {
            title: (<><ApartmentOutlined /> Dep</>), key: 'dependency', width: 50, align: 'center' as const,
            render: (_: unknown, record: TestCase) => {
                const depInfo = dependencyGraph?.TestCases?.find(tc => tc.TestCaseId === record.Id);
                if (!depInfo) return null;
                
                const outVariables = depInfo.OutVariables ?? [];
                const consumedBy = depInfo.ConsumedBy ?? [];
                const dependsOn = depInfo.DependsOn ?? [];
                
                if (!outVariables.length && !consumedBy.length && !dependsOn.length) return null;

                const testCaseNameMap = new Map(
                    (dependencyGraph?.TestCases ?? []).map(tc => [tc.TestCaseId, tc.TestCaseName])
                );

                const content = (
                    <div style={{ maxWidth: 300 }}>
                        {outVariables.length > 0 && (
                            <div>
                                <div style={{ fontWeight: 600, marginBottom: 4 }}>Produces</div>
                                {outVariables.map((v, i) => (
                                    <div key={i} style={{ fontSize: 12 }}>
                                        {v.UserVarName}: {v.ResolvedValue}
                                    </div>
                                ))}
                            </div>
                        )}
                        {consumedBy.length > 0 && (
                            <div style={{ marginTop: 8 }}>
                                <div style={{ fontWeight: 600, marginBottom: 4 }}>Consumed by</div>
                                {consumedBy.map(id => (
                                    <div key={id} style={{ fontSize: 12 }}>{testCaseNameMap.get(id) || id}</div>
                                ))}
                            </div>
                        )}
                        {dependsOn.length > 0 && (
                            <div style={{ marginTop: 8 }}>
                                <div style={{ fontWeight: 600, marginBottom: 4 }}>Depends on</div>
                                {dependsOn.map(id => (
                                    <div key={id} style={{ fontSize: 12 }}>{testCaseNameMap.get(id) || id}</div>
                                ))}
                            </div>
                        )}
                    </div>
                );

                return (
                    <Popover content={content} title="Variable Dependencies" trigger="click">
                        <span style={{ cursor: 'pointer' }} onClick={(e) => e.stopPropagation()}>🔗</span>
                    </Popover>
                );
            },
        },
        {
            title: (<><FileTextOutlined /> Test Case Name</>), dataIndex: 'TestName', key: 'TestName', width: 200,
            sorter: (a: TestCase, b: TestCase) => a.TestName.localeCompare(b.TestName),
            render: (text: string) => <div className={styles.truncatedContent}>{text}</div>,
        },
        {
            title: (<><InfoCircleOutlined /> Status</>), dataIndex: 'RunStatus', key: 'RunStatus', width: 130,
            sorter: (a: TestCase, b: TestCase) => parseInt(a.RunStatus, 10) - parseInt(b.RunStatus, 10),
            render: (status: string) => {
                const n = parseInt(status, 10);
                const map: Record<number, { cls: string; text: string }> = {
                    0: { cls: 'norun', text: 'Not Run' },
                    1: { cls: 'queued', text: 'Queued' },
                    2: { cls: 'running', text: 'Running' },
                    3: { cls: 'finish', text: 'Finished' },
                    4: { cls: 'queued', text: 'Deferred' },
                };
                const cfg = map[n];
                if (!cfg) return null;
                return (
                    <div className="statusName">
                        <div className={`line ${cfg.cls ? cfg.cls + 'bg' : ''}`}></div>
                        <div className={`font ${cfg.cls}`}>{cfg.text}</div>
                    </div>
                );
            },
        },
        {
            title: (<><CheckCircleOutlined /> Run result</>), dataIndex: 'RunResult', key: 'RunResult', width: 240,
            sorter: (a: TestCase, b: TestCase) => parseInt(a.RunResult, 10) - parseInt(b.RunResult, 10),
            render: (status: string, record: any) => {
                const onClick = () => getBatchDetail(record.Id);
                // Task 1 (P1): verdict annotation tag next to the result —
                // wall_held / environment_blocked / vacuous are NOT functional
                // passes and must be visible even when the raw result is Pass.
                const verdictTag = getVerdictTagNode(verdictMap?.[String(record.Id)]);
                const withVerdictTag = (node: React.ReactElement) => (
                    verdictTag ? (
                        <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6, flexWrap: 'wrap' }}>
                            {node}{verdictTag}
                        </span>
                    ) : node
                );
                const n = parseInt(status, 10);
                if (n === 0) return <span className="pending" onClick={onClick}>Pending</span>;
                if (n === 1) return withVerdictTag(<span className="pass" onClick={onClick}>Pass</span>);
                if (n === 2) {
                    // Blocked: upstream dependency failed; Fail: own failure
                    const isBlocked = record.PostResult && record.PostResult.includes('上游依赖');
                    // Translate Chinese PostResult to English for tooltip
                    const tooltipText = record.PostResult
                        ? record.PostResult.replace(/上游依赖/g, 'Upstream dependency').replace(/执行失败，无法获取输入变量/g, 'execution failed, unable to get input variables')
                        : '';
                    return withVerdictTag(
                        <span className={isBlocked ? 'blocked' : 'fail'} onClick={onClick} title={tooltipText || ''} style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                            {isBlocked ? 'Blocked' : 'Fail'}
                            {!isBlocked && (
                                <Tooltip title="View AI Analysis">
                                    <span
                                      style={{ color: '#fff', cursor: 'pointer', fontSize: 12, fontWeight: 600, background: 'rgba(255,255,255,0.25)', borderRadius: '8px', padding: '1px 7px', lineHeight: '18px', letterSpacing: '0.02em' }}
                                      onClick={(e) => { e.stopPropagation(); openAiSuggestion(record); }}
                                    >
                                      AI
                                    </span>
                                </Tooltip>
                            )}
                        </span>
                    );
                }
                if (n === 3) return <span className="cancelled" onClick={onClick}>Cancelled</span>;
                return null;
            },
        },
        {
            title: (<><CalendarOutlined /> Test Date</>), dataIndex: 'StartRunTime', key: 'StartRunTime', width: 200,
            sorter: (a: TestCase, b: TestCase) => {
                if (!a.StartRunTime || a.StartRunTime.startsWith('1970-')) return 1;
                if (!b.StartRunTime || b.StartRunTime.startsWith('1970-')) return -1;
                return new Date(a.StartRunTime).getTime() - new Date(b.StartRunTime).getTime();
            },
            render: (text: string) => {
                if (!text || text.startsWith('1970-01-01')) return <span>-</span>;
                try {
                    const f = dayjs(text).format('YYYY-MM-DD HH:mm:ss');
                    return f.startsWith('1970-') ? <span>-</span> : <span>{f}</span>;
                } catch { return <span>-</span>; }
            },
        },
        {
            title: (<><UnorderedListOutlined /> Test Steps</>), dataIndex: 'TestCaseDetail', key: 'TestCaseDetail', width: 400,
            render: (html: string, record: TestCase) => (
                <div style={{ position: 'relative' }}>
                    <div className={styles.truncatedContent} style={{ marginRight: 24 }} dangerouslySetInnerHTML={{ __html: html || '' }} />
                    <Button
                        type="link" className="moreBtn"
                        icon={<EllipsisOutlined style={{ fontSize: '28px', fontWeight: 'bold' }} />}
                        onClick={() => openDetailBottomDrawer(`Test Steps - ${record.TestName}`, record.TestCaseDetail)}
                    />
                </div>
            ),
        },
        {
            title: (<><AimOutlined /> Expected Results</>), dataIndex: 'ExpectedResult', key: 'ExpectedResult', width: 400,
            render: (html: string, record: TestCase) => (
                <div style={{ position: 'relative' }}>
                    <div className={styles.truncatedContent} style={{ marginRight: 24 }} dangerouslySetInnerHTML={{ __html: html || '' }} />
                    <Button
                        type="link" className="moreBtn"
                        icon={<EllipsisOutlined style={{ fontSize: '28px', fontWeight: 'bold' }} />}
                        onClick={() => openDetailBottomDrawer(`Expected Results - ${record.TestName}`, record.ExpectedResult)}
                    />
                </div>
            ),
        },
        { title: (<><UserOutlined /> Role</>), dataIndex: 'Role', key: 'Role', width: 200 },
        {
            title: (<><FlagOutlined /> Test Phase</>), dataIndex: 'TestPhase', key: 'TestPhase', width: 180,
            render: (testPhase: string, record: TestCase) => {
                const testPhaseOptions = [
                    { value: 'Unit Testing', label: 'Unit Testing', color: '#5ED895' },
                    { value: 'Integration Testing', label: 'Integration Testing', color: '#F7CD5A' },
                    { value: 'System Testing', label: 'System Testing', color: '#B5D15F' },
                    { value: 'Acceptance Testing', label: 'Acceptance Testing', color: '#5CC4ED' },
                ];
                const safeTestPhase = testPhase || '';
                const testPhaseArray = safeTestPhase ? safeTestPhase.split(', ').filter(p => p.trim()) : [];
                const knownValues = testPhaseOptions.map(o => o.value);
                testPhaseArray.filter(p => !knownValues.includes(p)).forEach(v => {
                    if (!testPhaseOptions.find(o => o.value === v)) {
                        testPhaseOptions.push({ value: v, label: v, color: 'default' });
                    }
                });
                return (
                    <Select
                        mode="multiple" value={testPhaseArray} placeholder="Select Test Phase"
                        style={{ width: '100%' }} allowClear
                        onChange={async (values: string[]) => {
                            try {
                                const response = await createOrUpdateTest({
                                    id: record.Id,
                                    suiteId: getCurrentSuiteId(),
                                    testId: record.TestId, testName: record.TestName,
                                    module: record.Module || '', priority: record.Priority || 0,
                                    status: record.Status || '', expectedResult: record.ExpectedResult || '',
                                    actualResult: record.ActualResult || '', postResult: record.PostResult || '',
                                    testCaseDetail: record.TestCaseDetail || '', tag: record.Tag || '',
                                    testPhase: values.join(', '), type: record.MapType?.toString() || '',
                                    preconditions: record.Preconditions || '', role: record.Role || '',
                                    libraryId: record.LibraryId || '', breakingId: record.BrckingChangeId || '',
                                    requestresolution: record.RequestResolution || '',
                                    isAutomation: record.IsAutomation || 0,
                                });
                                if (response?.data?.Tag === 1) {
                                    message.success('测试阶段更新成功');
                                    refreshTestCaseList();
                                } else {
                                    message.error('测试阶段更新失败');
                                }
                            } catch (_) {
                                message.error('更新测试阶段失败');
                            }
                        }}
                    >
                        {testPhaseOptions.map(o => (
                            <Select.Option key={o.value} value={o.value}>
                                <Tag color={o.color}>{o.label}</Tag>
                            </Select.Option>
                        ))}
                    </Select>
                );
            },
        },
        {
            title: (<><AppstoreOutlined /> Module</>), dataIndex: 'Module', key: 'Module', width: 120,
            sorter: (a: TestCase, b: TestCase) => a.Module.localeCompare(b.Module),
            render: (text: string) => <div className={styles.truncatedContent}>{text}</div>,
        },
        {
            title: (<><ArrowUpOutlined /> Priority</>), dataIndex: 'Priority', key: 'Priority', width: 100,
            render: (status: string) => {
                const n = parseInt(status, 10);
                if (n === 1) return <span>High</span>;
                if (n === 2) return <span>Medium</span>;
                if (n === 3) return <span>Low</span>;
                return null;
            },
        },
        {
            title: (<><SettingOutlined /> Operation</>), key: 'action', fixed: 'right' as const, width: 180,
            render: (_: unknown, record: TestCase) => {
                const currentAutomationText = record.IsAutomation === 1 ? 'Automation' : record.IsAutomation === 2 ? 'Partial-automation' : 'Manual';

                const automationMenu = (
                    <Menu
                        onClick={async ({ key, domEvent }) => {
                            domEvent.stopPropagation();
                            const newVal = parseInt(key);
                            try {
                                updateTestCaseAutomationLocally(record.Id, newVal);
                                const response = await createOrUpdateTest({
                                    id: record.Id, suiteId: getCurrentSuiteId(),
                                    testId: record.TestId, testName: record.TestName,
                                    module: record.Module || '', priority: record.Priority || 0,
                                    status: record.Status || '', expectedResult: record.ExpectedResult || '',
                                    actualResult: record.ActualResult || '', postResult: record.PostResult || '',
                                    testCaseDetail: record.TestCaseDetail || '', tag: record.Tag || '',
                                    testPhase: record.TestPhase || '', type: record.MapType?.toString() || '',
                                    preconditions: record.Preconditions || '', role: record.Role || '',
                                    libraryId: record.LibraryId || '', breakingId: record.BrckingChangeId || '',
                                    requestresolution: record.RequestResolution || '',
                                    isAutomation: newVal,
                                });
                                if (response?.data?.Tag === 1) {
                                    message.success('successfully updated');
                                } else {
                                    updateTestCaseAutomationLocally(record.Id, record.IsAutomation!);
                                    message.error(response.data?.Message || 'Failed to update automation type');
                                }
                            } catch {
                                updateTestCaseAutomationLocally(record.Id, record.IsAutomation!);
                                message.error('Failed to update automation type');
                            }
                        }}
                    >
                        {[{ key: '1', label: 'Automation' }, { key: '0', label: 'Manual' }, { key: '2', label: 'Partial-automation' }].map(item => (
                            <Menu.Item key={item.key}>
                                <div style={{ color: '#000', fontWeight: record.IsAutomation === parseInt(item.key) ? 'bold' : 'normal' }}>
                                    {item.label}
                                </div>
                            </Menu.Item>
                        ))}
                    </Menu>
                );

                return (
                    <div style={{ position: 'relative' }}>
                        {record.MapType === 2 && getStatusDisplay('New create')}
                        {record.MapType === 0 && getStatusDisplay('Update')}
                        {record.MapType === 1 && getStatusDisplay('Delete')}
                        <div>
                            <Dropdown overlay={automationMenu} trigger={['click']} overlayClassName="automation-dropdown">
                                <a href="#" onClick={(e) => { e.preventDefault(); e.stopPropagation(); }} className="automation-dropdown-trigger"
                                    style={{
                                        background: '#F5F5F5',
                                        color: '#2F3133', padding: '5px', fontWeight: 'normal',
                                    }}>
                                    {currentAutomationText} <DownOutlined />
                                </a>
                            </Dropdown>
                            <span style={{ margin: '0 10px' }}>|</span>
                            {record.BrckingChangeId && (
                                <span style={{ color: '#006BD3', cursor: 'pointer' }} onClick={(e) => { e.stopPropagation(); handleConfirm(record); }}>
                                    <RightSquareOutlined style={{ marginRight: 8 }} />confirm
                                </span>
                            )}
                            {record.AccountId === '0' && (
                                <ExclamationCircleOutlined style={{ color: 'red', position: 'absolute', top: 35 }} />
                            )}
                        </div>
                    </div>
                );
            },
        },
    ];
}

export function getRunningQueueColumns() {
    return [
        { title: 'Test CaseID', dataIndex: 'testCaseId', key: 'testCaseId', width: 200 },
        { title: 'Suite', dataIndex: 'suite', key: 'suite', width: 200 },
        { title: 'Environment', dataIndex: 'EnvironmentName', key: 'EnvironmentName', width: 200 },
        { title: 'Test Case Name', dataIndex: 'testCaseName', key: 'testCaseName', width: 200 },
        {
            title: 'Status', dataIndex: 'status', key: 'status', width: 200,
            render: (status: string, record: RunningQueueItem) => {
                const map: Record<string, { cls: string }> = {
                    'Not Run': { cls: 'norun' },
                    'Queued': { cls: 'queued' },
                    'Running': { cls: 'running' },
                    'Finished': { cls: 'finish' },
                    'Deferred': { cls: 'queued' },
                    'Blocked': { cls: 'blocked' },
                };
                const cfg = map[status];
                if (!cfg) return null;
                return (
                    <div className="statusName">
                        <div className={`line ${cfg.cls ? cfg.cls + 'bg' : ''}`}></div>
                        <div className={`font ${cfg.cls}`}>{status}</div>
                        {record.status !== 'Queued' && record.status !== 'Deferred' && (
                            <div style={{ color: '#ADAFAF' }}>
                                Run time {record.StartRunTime ? dayjs(record.StartRunTime).format('HH:mm') : '--'}
                            </div>
                        )}
                    </div>
                );
            },
        },
    ];
}
