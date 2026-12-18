import React, { useState, useRef, useEffect } from 'react';
import { Select, Input, Card, Dropdown, Menu, message } from 'antd';
import type { InputRef } from 'antd/es/input';
import {
    GetListJsonEnvironment,
    getTestingPhaseList,
    SaveFormTestingPhase,
    DeleteFormTestingPhase,
    GetEntity,
} from '@/api/projectApi';
import { SettingOutlined, PlusCircleOutlined, CheckOutlined } from '@ant-design/icons';
import './ConfigurationStep.less';
import { useQuery, useMutation, useQueryClient } from 'react-query';

const { Option } = Select;

interface TestingPhaseOption {
    value: string;
    label: string;
    isNew?: boolean;
    isEditing?: boolean;
    isDefault?: boolean;
}

interface EnvironmentData {
    Id: string;
    EnvironmentName: string;
    HomePageURL: string;
    TargetServerURL: string;
    IsDefault: boolean;
    Description: string;
}

interface PhaseData {
    Id: string;
    TestingPhaseName: string;
    IsDefault: boolean;
}

interface SaveFormTestingPhaseParams {
    projectId: string;
    testingPhaseId?: string;
    testingPhaseName: string;
}

interface ConfigurationStepProps {
    onDataChange?: (data: {
        parallelRuntimeEnvironment: number;
        retentionTime: number;
        environmentId: number;
        testingPhase: string;
        siteRepleaseVersion: string;
    }) => void;
    batchRunId?: string;
}

const ConfigurationStep: React.FC<ConfigurationStepProps> = ({ onDataChange, batchRunId }) => {
    const [parallelRuntime, setParallelRuntime] = useState<string>('3');
    const [retentionTime, setRetentionTime] = useState<string>('3');
    const [testingEnvironment, setTestingEnvironment] = useState<string>('');
    const [testingPhase, setTestingPhase] = useState<string>('');
    const [siteReleaseVersion, setSiteReleaseVersion] = useState<string>('');
    const [hoveredOptionIndex, setHoveredOptionIndex] = useState<number | null>(null);
    const [isAddingNewPhase, setIsAddingNewPhase] = useState<boolean>(false);
    const [editingOptionValue, setEditingOptionValue] = useState<string | null>(null);
    const [editingOptionText, setEditingOptionText] = useState<string>('');

    const [testingPhaseOptions, setTestingPhaseOptions] = useState<TestingPhaseOption[]>([]);
    const [originalTestingPhaseOptions, setOriginalTestingPhaseOptions] = useState<TestingPhaseOption[]>([]);

    const newPhaseInputRef = useRef<InputRef>(null);
    const editingInputRef = useRef<InputRef>(null);
    const [selectOpen, setSelectOpen] = useState<boolean>(false);
    const queryClient = useQueryClient();

    // 暂存详情返回的ID，等待列表加载完成后设置
    const pendingEnvironmentId = useRef<string | null>(null);
    const pendingTestingPhaseId = useRef<string | null>(null);

    const getSelectedProject = () => {
        const projectString = localStorage.getItem('selectedProject');
        return projectString ? JSON.parse(projectString) : 0;
    };

    // 获取环境列表
    const { data: envData, isLoading: isEnvLoading } = useQuery(
        ['environmentList', getSelectedProject()],
        async () => {
            const response = await GetListJsonEnvironment({ projectId: getSelectedProject() });
            return response.data;
        },
    );

    // 获取测试阶段列表
    const { data: phaseData, isLoading: isPhaseLoading, refetch: refetchPhaseData } = useQuery(
        ['testingPhaseList', getSelectedProject()],
        async () => {
            const response = await getTestingPhaseList({ projectId: getSelectedProject() });
            return response.data;
        },
    );

    // 获取批运行详情
    const { isLoading: isDetailLoading } = useQuery(
        ['batchRunDetail', batchRunId],
        async () => {
            const response = await GetEntity({ id: batchRunId });
            return response.data;
        },
        {
            enabled: !!batchRunId,
            onSuccess: (response) => {
                if (response?.Tag === 1 && response.Data) {
                    const detail = response.Data;
                    setParallelRuntime(detail.ParallelRuntimeEnvironment?.toString() || '3');
                    setRetentionTime(detail.RetentionTime?.toString() || '3');
                    setSiteReleaseVersion(detail.SiteRepleaseVersion || '');

                    // 暂存ID
                    pendingEnvironmentId.current = detail.EnvironmentId?.toString() || null;
                    pendingTestingPhaseId.current = detail.TestingPhase?.toString() || null;

                    // 如果列表已加载，立即尝试设置
                    if (envData?.Data) {
                        applyPendingEnvironmentId();
                    }
                    if (phaseData?.Data) {
                        applyPendingTestingPhaseId();
                    }
                } else {
                    message.error(response?.Message || 'Failed to load batch run details');
                }
            },
            onError: (error: any) => {
                message.error(error?.message || 'Error loading batch run details');
            },
        },
    );

    // 应用暂存的环境ID
    const applyPendingEnvironmentId = () => {
        if (pendingEnvironmentId.current && envData?.Data) {
            const exists = envData.Data.some((env: EnvironmentData) => env.Id === pendingEnvironmentId.current);
            if (exists) {
                setTestingEnvironment(pendingEnvironmentId.current);
            } else {
                console.warn('Environment ID not found in list:', pendingEnvironmentId.current);
                // 回退到默认或第一个
                const defaultEnv = envData.Data.find((env: EnvironmentData) => env.IsDefault);
                setTestingEnvironment(defaultEnv ? defaultEnv.Id : envData.Data[0]?.Id || '');
            }
            pendingEnvironmentId.current = null;
        }
    };

    // 应用暂存的测试阶段ID
    const applyPendingTestingPhaseId = () => {
        if (pendingTestingPhaseId.current && phaseData?.Data) {
            const exists = phaseData.Data.some((phase: PhaseData) => phase.Id === pendingTestingPhaseId.current);
            if (exists) {
                setTestingPhase(pendingTestingPhaseId.current);
            } else {
                console.warn('Testing Phase ID not found in list:', pendingTestingPhaseId.current);
                const defaultPhase = phaseData.Data.find((phase: PhaseData) => phase.IsDefault);
                setTestingPhase(defaultPhase ? defaultPhase.Id : phaseData.Data[0]?.Id || '');
            }
            pendingTestingPhaseId.current = null;
        }
    };

    // 环境列表加载完成时处理
    useEffect(() => {
        if (envData?.Data) {
            applyPendingEnvironmentId();
            // 如果当前没有选中值，则设置默认环境
            if (!testingEnvironment) {
                const defaultEnv = envData.Data.find((env: EnvironmentData) => env.IsDefault);
                setTestingEnvironment(defaultEnv ? defaultEnv.Id : envData.Data[0]?.Id || '');
            }
        }
    }, [envData]);

    // 测试阶段列表加载完成时处理
    useEffect(() => {
        if (phaseData?.Data) {
            applyPendingTestingPhaseId();
            // 如果当前没有选中值，则设置默认阶段
            if (!testingPhase) {
                const defaultPhase = phaseData.Data.find((phase: PhaseData) => phase.IsDefault);
                setTestingPhase(defaultPhase ? defaultPhase.Id : phaseData.Data[0]?.Id || '');
            }
        }
    }, [phaseData]);

    // 当 batchRunId 变为空时重置表单（新建场景）
    useEffect(() => {
        if (!batchRunId) {
            setParallelRuntime('3');
            setRetentionTime('3');
            setTestingEnvironment('');
            setTestingPhase('');
            setSiteReleaseVersion('');
            pendingEnvironmentId.current = null;
            pendingTestingPhaseId.current = null;
        }
    }, [batchRunId]);

    // 保存/修改测试阶段的 mutation
    const saveTestingPhaseMutation = useMutation(
        async (params: SaveFormTestingPhaseParams) => {
            const response = await SaveFormTestingPhase(params);
            return response;
        },
        {
            onSuccess: (response) => {
                message.success(response?.data?.Message || '保存成功');
                queryClient.invalidateQueries(['testingPhaseList']);
                refetchPhaseData();
            },
            onError: (error: any) => {
                message.error(error?.message || '保存失败');
            },
        },
    );

    // 初始化测试阶段选项
    useEffect(() => {
        if (phaseData?.Data) {
            const options: TestingPhaseOption[] = phaseData.Data.map((phase: PhaseData) => ({
                value: phase.Id,
                label: phase.TestingPhaseName,
                isNew: false,
                isEditing: false,
                isDefault: phase.IsDefault,
            }));
            setTestingPhaseOptions(options);
            setOriginalTestingPhaseOptions(options);
        } else {
            setTestingPhaseOptions([]);
            setOriginalTestingPhaseOptions([]);
        }
    }, [phaseData]);

    // 向父组件传递表单数据
    const prevFormDataRef = React.useRef<string>('');
    useEffect(() => {
        if (!onDataChange) return;
        const currentFormData = JSON.stringify({
            parallelRuntimeEnvironment: parallelRuntime || 0,
            retentionTime: retentionTime || 0,
            environmentId: testingEnvironment || 0,
            testingPhase: testingPhase || 0,
            siteRepleaseVersion: siteReleaseVersion || '',
        });
        if (currentFormData !== prevFormDataRef.current) {
            prevFormDataRef.current = currentFormData;
            const formDataObj = JSON.parse(currentFormData);
            onDataChange(formDataObj);
        }
    }, [parallelRuntime, retentionTime, testingEnvironment, testingPhase, siteReleaseVersion, onDataChange]);

    // ================== 测试阶段管理函数 ==================
    const handleAddNewPhase = () => {
        const newValue = `new_phase_${Date.now()}`;
        const defaultLabel = '';
        const newOption: TestingPhaseOption = {
            value: newValue,
            label: defaultLabel,
            isNew: true,
            isEditing: true,
            isDefault: testingPhaseOptions.length === 0,
        };

        const updatedOptions = testingPhaseOptions.map((opt) => ({
            ...opt,
            isEditing: false,
        }));

        setTestingPhaseOptions([...updatedOptions, newOption]);
        setTestingPhase(newValue);
        setIsAddingNewPhase(true);
        setEditingOptionValue(newValue);
        setEditingOptionText(defaultLabel);
        setSelectOpen(true);
    };

    const handleSaveNewPhase = () => {
        if (!editingOptionText.trim()) {
            message.warning('请输入测试阶段名称');
            return;
        }

        const params: SaveFormTestingPhaseParams = {
            projectId: getSelectedProject(),
            testingPhaseName: editingOptionText.trim(),
        };
        saveTestingPhaseMutation.mutate(params);

        setTestingPhaseOptions((prev) =>
            prev.map((opt) =>
                opt.value === editingOptionValue ? { ...opt, isNew: false, isEditing: false } : opt,
            ),
        );

        setIsAddingNewPhase(false);
        setEditingOptionValue(null);
        setEditingOptionText('');
        setSelectOpen(false);
    };

    const handleCancelNewPhase = () => {
        if (editingOptionValue) {
            setTestingPhaseOptions((prev) => prev.filter((opt) => opt.value !== editingOptionValue));
            if (testingPhase === editingOptionValue) {
                setTestingPhase('');
            }
        }
        setIsAddingNewPhase(false);
        setEditingOptionValue(null);
        setEditingOptionText('');
    };

    const handleStartEditing = (option: TestingPhaseOption) => {
        const updatedOptions = testingPhaseOptions.map((opt) => ({
            ...opt,
            isEditing: false,
        }));

        const newOptions = updatedOptions.map((opt) =>
            opt.value === option.value ? { ...opt, isEditing: true } : opt,
        );

        setTestingPhaseOptions(newOptions);
        setEditingOptionValue(option.value);
        setEditingOptionText(option.label);
        setIsAddingNewPhase(false);
        setSelectOpen(true);

        setTimeout(() => {
            if (editingInputRef.current) {
                editingInputRef.current.focus();
            }
        }, 100);
    };

    const handleSaveEdit = () => {
        if (!editingOptionValue) return;

        if (!editingOptionText.trim()) {
            message.warning('请输入测试阶段名称');
            return;
        }

        const originalOption = originalTestingPhaseOptions.find((opt) => opt.value === editingOptionValue);
        if (originalOption && originalOption.label === editingOptionText.trim()) {
            setTestingPhaseOptions((prev) =>
                prev.map((opt) =>
                    opt.value === editingOptionValue ? { ...opt, label: editingOptionText.trim(), isEditing: false } : opt,
                ),
            );
            setEditingOptionValue(null);
            setEditingOptionText('');
            setSelectOpen(false);
            return;
        }

        const params: SaveFormTestingPhaseParams = {
            projectId: getSelectedProject(),
            testingPhaseId: editingOptionValue,
            testingPhaseName: editingOptionText.trim(),
        };
        saveTestingPhaseMutation.mutate(params);

        setTestingPhaseOptions((prev) =>
            prev.map((opt) =>
                opt.value === editingOptionValue ? { ...opt, label: editingOptionText.trim(), isEditing: false } : opt,
            ),
        );

        setEditingOptionValue(null);
        setEditingOptionText('');
        setSelectOpen(false);
    };

    const handleCancelEdit = () => {
        if (!editingOptionValue) return;

        const originalOption = originalTestingPhaseOptions.find((opt) => opt.value === editingOptionValue);

        setTestingPhaseOptions((prev) =>
            prev.map((opt) =>
                opt.value === editingOptionValue
                    ? {
                        ...opt,
                        label: originalOption?.label || opt.label,
                        isEditing: false,
                    }
                    : opt,
            ),
        );
        setEditingOptionValue(null);
        setEditingOptionText('');
    };

    // 删除测试阶段的 mutation
    const deleteTestingPhaseMutation = useMutation(
        async (testingPhaseId: string) => {
            const response = await DeleteFormTestingPhase(testingPhaseId);
            return response;
        },
        {
            onSuccess: (response) => {
                message.success(response?.data?.Message || '删除成功');
                queryClient.invalidateQueries(['testingPhaseList']);
                refetchPhaseData();
            },
        },
    );

    const handleDeletePhase = (option: TestingPhaseOption) => {
        const prevOptions = [...testingPhaseOptions];
        const prevSelected = testingPhase;

        setTestingPhaseOptions((prev) => prev.filter((opt) => opt.value !== option.value));
        if (testingPhase === option.value) {
            const remaining = testingPhaseOptions.filter((opt) => opt.value !== option.value);
            setTestingPhase(remaining.length > 0 ? remaining[0].value : '');
        }

        deleteTestingPhaseMutation.mutate(option.value, {
            onError: () => {
                setTestingPhaseOptions(prevOptions);
                setTestingPhase(prevSelected);
                message.error('删除失败');
            },
        });
    };

    const handleMenuClick = (e: any, option: TestingPhaseOption) => {
        e.domEvent.stopPropagation();
        if (e.key === 'edit') {
            handleStartEditing(option);
        } else if (e.key === 'delete') {
            handleDeletePhase(option);
        }
        setHoveredOptionIndex(null);
    };

    const getSettingMenu = (option: TestingPhaseOption) => (
        <Menu onClick={(e) => handleMenuClick(e, option)} className="testing-phase-menu">
            <Menu.Item key="edit">Edit</Menu.Item>
            <Menu.Item key="delete">Delete</Menu.Item>
        </Menu>
    );

    const handleSettingIconClick = (e: React.MouseEvent) => {
        e.stopPropagation();
        e.preventDefault();
    };

    useEffect(() => {
        if ((isAddingNewPhase || editingOptionValue) && (newPhaseInputRef.current || editingInputRef.current)) {
            setTimeout(() => {
                if (isAddingNewPhase && newPhaseInputRef.current) {
                    newPhaseInputRef.current.focus();
                } else if (editingOptionValue && editingInputRef.current) {
                    editingInputRef.current.focus();
                }
            }, 100);
        }
    }, [isAddingNewPhase, editingOptionValue]);

    const handleInputKeyDown = (e: React.KeyboardEvent, isNewPhase: boolean = false) => {
        if (e.key === 'Enter') {
            e.preventDefault();
            e.stopPropagation();
            if (isNewPhase) {
                handleSaveNewPhase();
            } else {
                handleSaveEdit();
            }
        } else if (e.key === 'Escape') {
            e.preventDefault();
            e.stopPropagation();
            if (isNewPhase) {
                handleCancelNewPhase();
            } else {
                handleCancelEdit();
            }
        }
    };

    const handleCheckIconClick = (e: React.MouseEvent, isNewPhase: boolean = false) => {
        e.stopPropagation();
        if (isNewPhase || editingOptionValue) {
            if (editingOptionText.trim()) {
                isNewPhase ? handleSaveNewPhase() : handleSaveEdit();
            } else {
                message.warning('请输入测试阶段名称');
            }
        }
    };

    const handleOptionClick = (value: string) => {
        if (editingOptionValue) {
            return;
        }
        setTestingPhase(value);
        setSelectOpen(false);
    };

    return (
        <div className="container">
            <h2>Configuration</h2>
            <div className="configuration-container">
                <Card className="configuration-card">
                    <div className="config-form">
                        <div className="config-item">
                            <label className="config-label">Parallel Runtime Environment</label>
                            <Select
                                className="config-select"
                                value={parallelRuntime}
                                onChange={setParallelRuntime}
                                placeholder="Select"
                                size="large"
                                disabled={isDetailLoading}
                            >
                                <Option value="1">1</Option>
                                <Option value="2">2</Option>
                                <Option value="3">3 (Recommend)</Option>
                                <Option value="4">4</Option>
                                <Option value="5">5</Option>
                            </Select>
                        </div>

                        <div className="config-item">
                            <label className="config-label">Retention Time</label>
                            <Select
                                className="config-select"
                                value={retentionTime}
                                onChange={setRetentionTime}
                                placeholder="Select"
                                size="large"
                                disabled={isDetailLoading}
                            >
                                <Option value="1">1 Day</Option>
                                <Option value="2">2 Days</Option>
                                <Option value="3">3 Days</Option>
                                <Option value="7">7 Days</Option>
                                <Option value="14">14 Days</Option>
                            </Select>
                        </div>
{/* 
                        <div className="config-item">
                            <label className="config-label">Testing Environment</label>
                            <Select
                                className="config-select"
                                value={testingEnvironment}
                                onChange={setTestingEnvironment}
                                placeholder={isEnvLoading ? 'Loading environments...' : 'Select environment'}
                                size="large"
                                loading={isEnvLoading}
                                disabled={isDetailLoading}
                                optionLabelProp="label" // 保留，使选中项显示 label 属性
                            >
                                {envData?.Data?.map((env: EnvironmentData) => (
                                    <Option key={env.Id} value={env.Id} label={`${env.EnvironmentName} - ${env.HomePageURL || env.TargetServerURL}`}>
                                        <div className="environment-option">
                                            <div className="environment-name">{env.EnvironmentName}</div>
                                            <div className="environment-url">{env.HomePageURL || env.TargetServerURL}</div>
                                        </div>
                                    </Option>
                                ))}
                            </Select>
                        </div> */}
                        <div className="config-item">
                            <label className="config-label">Testing Environment</label>
                            <Select
                                className="config-select"
                                value={testingEnvironment}
                                onChange={setTestingEnvironment}
                                placeholder={isEnvLoading ? "Loading environments..." : "Select environment"}
                                size="large"
                                loading={isEnvLoading}
                            >
                                {envData?.Data?.map((env: EnvironmentData) => (
                                    <Option key={env.Id} value={env.Id}>
                                        <div className="environment-option">
                                            <div className="environment-name">{env.EnvironmentName}</div>
                                            <div className="environment-url">{env.HomePageURL || env.TargetServerURL}</div>
                                        </div>
                                    </Option>
                                ))}
                            </Select>
                        </div>

                        <div className="config-item">
                            <label className="config-label">Testing Phase</label>
                            <Select
                                className="config-select testing-phase-select"
                                value={testingPhase}
                                onChange={handleOptionClick}
                                placeholder={isPhaseLoading ? 'Loading testing phases...' : 'Please Select'}
                                size="large"
                                optionLabelProp="label"
                                loading={isPhaseLoading || saveTestingPhaseMutation.isLoading}
                                dropdownRender={(menu) => (
                                    <div>
                                        {React.Children.toArray(menu).filter(Boolean)}
                                        <div className="add-new-phase" onClick={handleAddNewPhase}>
                                            <PlusCircleOutlined /> Add New Testing Phase
                                        </div>
                                    </div>
                                )}
                                open={selectOpen}
                                onDropdownVisibleChange={(open) => {
                                    if (editingOptionValue) {
                                        setSelectOpen(true);
                                        return;
                                    }
                                    setSelectOpen(open);
                                    if (!open) {
                                        setHoveredOptionIndex(null);
                                    }
                                }}
                                disabled={isDetailLoading}
                            >
                                {testingPhaseOptions.map((option, index) => {
                                    const isSelected = testingPhase === option.value;
                                    const isCurrentlyEditing = editingOptionValue === option.value && option.isEditing;
                                    const isNewPhase = option.isNew;
                                    const showSettingIcon = (hoveredOptionIndex === index || isSelected) && !isCurrentlyEditing;

                                    if (isCurrentlyEditing) {
                                        return (
                                            <Option
                                                key={option.value}
                                                value={option.value}
                                                label={editingOptionText || option.label}
                                                disabled={saveTestingPhaseMutation.isLoading}
                                            >
                                                <div className="testing-phase-option new-phase-option selected editing-option">
                                                    <div className="radio-container">
                                                        <div className="radio-circle selected">
                                                            <div className="radio-inner" />
                                                        </div>
                                                        <div className="new-phase-input-container">
                                                            <Input
                                                                ref={isNewPhase ? newPhaseInputRef : editingInputRef}
                                                                className="new-phase-input"
                                                                value={editingOptionText}
                                                                onChange={(e) => setEditingOptionText(e.target.value)}
                                                                onKeyDown={(e) => handleInputKeyDown(e, isNewPhase)}
                                                                placeholder="Please input test phase"
                                                                bordered={false}
                                                                disabled={saveTestingPhaseMutation.isLoading}
                                                            />
                                                        </div>
                                                    </div>
                                                    <div
                                                        className="save-new-phase-icon"
                                                        onClick={(e) => handleCheckIconClick(e, isNewPhase)}
                                                    >
                                                        <div
                                                            className={`check-circle ${editingOptionText.trim() ? 'valid' : 'invalid'}`}
                                                        >
                                                            {saveTestingPhaseMutation.isLoading ? (
                                                                <div className="loading-spinner" />
                                                            ) : (
                                                                <CheckOutlined />
                                                            )}
                                                        </div>
                                                    </div>
                                                </div>
                                            </Option>
                                        );
                                    }

                                    return (
                                        <Option key={option.value} value={option.value} label={option.label}>
                                            <div
                                                className={`testing-phase-option ${isSelected ? 'selected' : ''}`}
                                                onMouseEnter={() => setHoveredOptionIndex(index)}
                                                onMouseLeave={() => setHoveredOptionIndex(null)}
                                            >
                                                <div className="radio-container">
                                                    <div className={`radio-circle ${isSelected ? 'selected' : ''}`}>
                                                        {isSelected && <div className="radio-inner" />}
                                                    </div>
                                                    <span className={`option-label ${isSelected ? 'selected' : ''}`}>
                                                        {option.label}
                                                    </span>
                                                </div>
                                                {showSettingIcon && (
                                                    <Dropdown
                                                        overlay={getSettingMenu(option)}
                                                        trigger={['click']}
                                                        placement="bottomRight"
                                                    >
                                                        <div className="setting-icon-container" onClick={(e) => handleSettingIconClick(e)}>
                                                            <SettingOutlined className="setting-icon" />
                                                        </div>
                                                    </Dropdown>
                                                )}
                                            </div>
                                        </Option>
                                    );
                                })}
                            </Select>
                        </div>

                        <div className="config-item">
                            <label className="config-label">Site Release Version</label>
                            <Input
                                className="config-input"
                                value={siteReleaseVersion}
                                onChange={(e) => setSiteReleaseVersion(e.target.value)}
                                placeholder="Please input"
                                size="large"
                                disabled={isDetailLoading}
                            />
                        </div>
                    </div>
                </Card>
            </div>
        </div>
    );
};

export default ConfigurationStep;