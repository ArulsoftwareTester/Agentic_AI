import React, { useState } from 'react';
import { Button } from 'antd';
import { PlusCircleOutlined } from '@ant-design/icons';
import './themeTest.less';

interface Item {
  Id?: string;
  id?: string;
  Name?: string;
  name?: string;
  Role?: string;
  role?: string;
  Count?: number;
  Pass?: number;
  Fail?: number;
  Pending?: number;
  TestPhase?: string;
  IsBVT?: boolean;
}

interface IProps {
  activeKey?: string | Item;
  onNavClick?: (item: Item) => void;
  onDeleteClick?: (item: Item) => void;
  dropdownItems?: Item[];
  selectedId?: string | null;
  onOpenCreateModal?: () => void;
}

// 本地存储键名
const ACTIVE_THEME_KEY = 'activeThemeId';

const ThemeTest: React.FC<IProps> = ({
  onNavClick,
  onDeleteClick,
  dropdownItems = [],
  selectedId: _selectedId = null,
  onOpenCreateModal,
}) => {
  // 从 localStorage 获取保存的激活项 ID
  const [activeItemId, setActiveItemId] = useState<string | null>(() => {
    return localStorage.getItem(ACTIVE_THEME_KEY);
  });

  const handleItemClick = (item: Item) => {
    const itemId = item.Id || item.id || '';

    // 保存到状态和本地存储
    setActiveItemId(itemId);
    localStorage.setItem(ACTIVE_THEME_KEY, itemId);

    onNavClick?.(item);
  };

  // 处理删除点击
  const handleDeleteClick = (e: React.MouseEvent, item: Item) => {
    e.stopPropagation();

    const itemId = item.Id || item.id || '';

    // 如果删除的是当前选中的项目，清除高亮状态
    if (activeItemId === itemId) {
      setActiveItemId(null);
      localStorage.removeItem(ACTIVE_THEME_KEY);
    }

    onDeleteClick?.(item);
  };

  // 判断项目是否高亮
  const isItemActive = (item: Item) => {
    const itemId = item.Id || item.id || '';
    return activeItemId === itemId;
  };

  const handleCreateNewSuite = () => {
    onOpenCreateModal?.();
  };

  return (
    <div className="themeTest">
      <Button
        type="default"
        style={{ width: '100%', marginBottom: 16, color: '#00359B', fontWeight: 'bold',marginTop:'10px' }}
        onClick={handleCreateNewSuite}
      >
        <PlusCircleOutlined /> New Test Suite
      </Button>
      {dropdownItems.map((item, index) => {
        const itemId = item.Id || item.id || `item-${index}`;
        const isActive = isItemActive(item);

        return (
          <div
            key={itemId}
            className={`themeItem ${isActive ? 'active' : ''}`}
            onClick={() => handleItemClick(item)}
          >
            {
              item.IsBVT && (
                <div className="themeBVT">BVT</div>
              )
            }
            <div className="themeTitle">{item.Name || item.name || '未知名称'}</div>
            {
              item.TestPhase && (
                <div className='TestPhase'>
                  <span
                    className='phase-indicator'
                    style={{
                      display: 'inline-block',
                      width: '10px',
                      height: '10px',
                      borderRadius: '50%',
                      marginRight: '6px',
                      backgroundColor: (() => {
                        const testPhaseColors = {
                          'Unit Testing': '#5ED895',
                          'Integration Testing': '#F7CD5A',
                          'System Testing': '#B5D15F',
                          'Acceptance Testing': '#5CC4ED'
                        };
                        return testPhaseColors[item.TestPhase as keyof typeof testPhaseColors] || '#ccc';
                      })()
                    }}
                  />
                  {item.TestPhase}
                </div>
              )
            }
            <div className="themeSubTitle">{item.Role || item.role || 'unknown'}</div>
            <div className="themeBtn">
              <div
                className="btn1"
                onClick={(e) => {
                  e.stopPropagation();
                  handleItemClick(item);
                }}
              ></div>
              <div
                className="btn2"
                onClick={(e) => handleDeleteClick(e, item)}
              ></div>
            </div>
          </div>
        );
      })}
    </div>
  );
};

export default ThemeTest;