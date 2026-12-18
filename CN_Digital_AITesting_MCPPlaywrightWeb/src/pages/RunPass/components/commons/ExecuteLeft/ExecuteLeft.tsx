import React, { useState, useEffect, useRef } from 'react';
import { Button, Spin, Empty } from 'antd';
import { PlusCircleOutlined, UserOutlined } from '@ant-design/icons';
import './ExecuteLeft.less';

// 定义项目接口
interface ProjectItem {
    id: string;
    title: string;
    userName: string;
    passCount: number;
    failCount: number;
    totalCount: number;
    testPhase?: string;
    role?: string;
}

interface IProps {
    projects?: ProjectItem[];
    loading?: boolean;
    onNavClick?: (item: ProjectItem) => void;
    onDeleteClick?: (item: ProjectItem) => void;
    onOpenCreateModal?: () => void;
    onSelectionChange?: (selectedIds: string[]) => void;
    defaultSelectedId?: string;
}

const ThemeTest: React.FC<IProps> = ({
    projects = [],
    loading = false,
    onNavClick,
    onOpenCreateModal,
    onSelectionChange
}) => {
    // 使用数组来存储选中的ID，这样更容易理解和操作
    const [selectedIds, setSelectedIds] = useState<string[]>([]);
    const [activeId, setActiveId] = useState<string>('all');
    const hasInitialized = useRef(false);

    // 初始化：默认全部选中
    useEffect(() => {
        if (projects && projects.length > 0) {
            if (!hasInitialized.current) {
                const allIds = projects.map(p => p.id);
                setSelectedIds(allIds);
                setActiveId('all');
                onNavClick?.(projects[0]);
                onSelectionChange?.(allIds);
                hasInitialized.current = true;
            }
        } else {
            setSelectedIds([]);
            setActiveId('');
            onSelectionChange?.([]);
            hasInitialized.current = false;
        }
    }, [projects, onNavClick, onSelectionChange]);

    // 通知父组件选中状态变化
    useEffect(() => {
        onSelectionChange?.(selectedIds);
    }, [selectedIds, onSelectionChange]);

    // 检查是否选中
    const isSelected = (item: ProjectItem) => {
        return selectedIds.includes(item.id);
    };

    // 检查是否激活
    const isActive = (item: ProjectItem) => {
        return activeId === 'all' || activeId === item.id;
    };

    // 处理复选框点击 - 使用 setTimeout 确保状态更新
    const handleCheckboxClick = (e: React.MouseEvent, item: ProjectItem) => {
        e.stopPropagation();

        // 使用 setTimeout 来确保事件处理完成后再更新状态
        setTimeout(() => {
            const isCurrentlySelected = selectedIds.includes(item.id);

            if (isCurrentlySelected) {
                // 取消选中
                setSelectedIds(prev => prev.filter(id => id !== item.id));
                if (activeId === item.id) {
                    setActiveId('');
                }
            } else {
                // 选中
                setSelectedIds(prev => [...prev, item.id]);
                setActiveId(item.id);
            }
        }, 0);
    };

    // 处理项目点击
    const handleItemClick = (item: ProjectItem) => {
        // 使用 setTimeout 来确保事件处理完成后再更新状态
        setTimeout(() => {
            if (activeId === item.id) {
                // 取消激活和选中
                setActiveId('');
                setSelectedIds(prev => prev.filter(id => id !== item.id));
            } else {
                // 激活并选中
                setActiveId(item.id);
                if (!selectedIds.includes(item.id)) {
                    setSelectedIds(prev => [...prev, item.id]);
                }
                onNavClick?.(item);
            }
        }, 0);
    };

    // 计算通过率
    const calculatePassRate = (item: ProjectItem) => {
        if (!item.totalCount || item.totalCount === 0) return 0;
        return Math.round((item.passCount / item.totalCount) * 100);
    };

    // 计算完成率
    const calculateCompletedRate = (item: ProjectItem) => {
        if (!item.totalCount || item.totalCount === 0) return 0;
        return Math.round(((item.passCount + item.failCount) / item.totalCount) * 100);
    };

    const handleCreateNewSuite = () => {
        onOpenCreateModal?.();
    };

    // 渲染加载状态
    if (loading) {
        return (
            <div className="themeTest">
                <div className="buttonContainer">
                    <Button
                        type="default"
                        style={{ width: '100%', color: '#006BD3', fontWeight: 'bold' }}
                        onClick={handleCreateNewSuite}
                    >
                        <PlusCircleOutlined /> Add More Suites
                    </Button>
                </div>
                <div className="scrollContainer" style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', minHeight: '300px' }}>
                    <Spin tip="加载中..." />
                </div>
            </div>
        );
    }

    // 渲染空状态
    if (!projects || projects.length === 0) {
        return (
            <div className="themeTest">
                <div className="buttonContainer">
                    <Button
                        type="default"
                        style={{ width: '100%', color: '#006BD3', fontWeight: 'bold' }}
                        onClick={handleCreateNewSuite}
                    >
                        <PlusCircleOutlined /> Add More Suites
                    </Button>
                </div>
                <div className="scrollContainer" style={{ display: 'flex', justifyContent: 'center', alignItems: 'center', minHeight: '300px' }}>
                    <Empty description="暂无套件数据" />
                </div>
            </div>
        );
    }

    return (
        <div className="themeTest">
            <div className="buttonContainer">
                <Button
                    type="default"
                    style={{ width: '100%', color: '#006BD3', fontWeight: 'bold', height: 40 }}
                    onClick={handleCreateNewSuite}
                >
                    <PlusCircleOutlined /> Add More Suites
                </Button>
            </div>

            <div className="scrollContainer">
                {projects.map((item) => {
                    const selected = isSelected(item);
                    const active = isActive(item);
                    const passRate = calculatePassRate(item);
                    const completedRate = calculateCompletedRate(item);

                    return (
                        <div
                            key={item.id}
                            className={`themeItem ${active ? 'active' : ''}`}
                            onClick={() => handleItemClick(item)}
                            style={{
                                cursor: 'pointer',
                                borderLeft: active ? '3px solid #1890ff' : '3px solid transparent',
                                transition: 'all 0.3s',
                            }}
                        >
                            {/* 第一行：Checkbox和Title */}
                            <div className="themeFirstRow">
                                <div
                                    className={`themeCheckbox ${selected ? 'checked' : ''}`}
                                    onClick={(e) => handleCheckboxClick(e, item)}
                                >
                                    {selected && (
                                        <svg width="10" height="8" viewBox="0 0 10 8" fill="none">
                                            <path d="M1 4L3.5 6.5L9 1" stroke="#fff" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
                                        </svg>
                                    )}
                                </div>
                                <div className="themeTitle" style={{ fontWeight: active ? 'bold' : 'normal' }}>
                                    {item.title}
                                </div>
                            </div>

                            {/* 第二行：统计信息 */}
                            <div className="themeSecondRow">
                                <div className="statSection">
                                    <div className="statValue">{passRate}%</div>
                                    <div className="statLabel">Pass rate</div>
                                </div>

                                <div className="verticalDivider"></div>

                                <div className="statSection">
                                    <div className="statValue">{item.passCount}</div>
                                    <div className="statLabel">Pass</div>
                                </div>

                                <div className="verticalDivider"></div>

                                <div className="statSection">
                                    <div className="statValue">{item.failCount}</div>
                                    <div className="statLabel">Fail</div>
                                </div>
                            </div>

                            {/* 第三行：进度条 */}
                            <div className="themeThirdRow">
                                <div className="progressBarContainer">
                                    <div className="progressBar">
                                        <div
                                            className="progressBarFill"
                                            style={{ width: `${completedRate}%`, backgroundColor: '#4FC2B0' }}
                                        ></div>
                                    </div>
                                    <div className="progressBarLabel">{completedRate}% Execute Completed</div>
                                </div>
                            </div>

                            {/* 第四行：用户信息 */}
                            <div className="themeFourthRow">
                                <div className="userInfo">
                                    <div> <UserOutlined style={{ marginRight: 4, color: '#D3DCE5' }} /></div>
                                    <span>{item.userName}</span>
                                </div>
                            </div>
                        </div>
                    );
                })}
            </div>
        </div>
    );
};

export default ThemeTest; 