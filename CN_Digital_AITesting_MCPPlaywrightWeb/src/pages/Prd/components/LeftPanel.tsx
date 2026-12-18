import React, { useState, useEffect } from 'react';
import { Card, Input, List, Typography, Button, message } from 'antd';
import { SearchOutlined, PlusCircleOutlined } from '@ant-design/icons';
import { Link } from 'react-router-dom';
import { EditOutlined, VerticalAlignTopOutlined, DeleteOutlined } from '@ant-design/icons';

const { Text } = Typography;

interface TestSuite {
  id: string;
  name: string;
  description: string;
  caseCount: number;
  lastUpdated: string;
  accountId: string;
}

interface SidebarPanelProps {
  testSuites?: TestSuite[] | null;
  loading?: boolean;
  onTestSuiteClick?: (testSuite: TestSuite) => void;
  selectedId?: string | null;
  onOpenCreateModal?: () => void;
  onDeleteClick?: (testSuite: TestSuite) => void;
  onOpenEditDrawer?: (testSuite: TestSuite) => void;
  onPinTestSuite?: (testSuite: TestSuite) => void;
}

const SidebarPanel: React.FC<SidebarPanelProps> = ({
  testSuites = [],
  loading = false,
  onTestSuiteClick,
  selectedId = null,
  onOpenCreateModal,
  onDeleteClick,
  onOpenEditDrawer,
  onPinTestSuite, // 新增：置顶功能回调

}) => {
  const [searchValue, setSearchValue] = useState('');

  const filteredTestSuites = Array.isArray(testSuites)
    ? testSuites.filter((suite) =>
      suite.name.toLowerCase().includes(searchValue.toLowerCase())
    )
    : [];

  const handleCreateNewSuite = () => {
    if (onOpenCreateModal) {
      onOpenCreateModal();
    } else {
      message.info('创建新测试套件功能待实现');
    }
  };

  useEffect(() => {
    if (selectedId) {
      const element = document.getElementById(`suite-${selectedId}`);
      if (element) {
        element.scrollIntoView({ behavior: 'smooth', block: 'center' });
      }
    }
  }, [selectedId]);

  if (loading) {
    return <div>Loading...</div>;
  }

  // 点击列表项时仅触发数据切换
  const handleItemSelect = (item: TestSuite) => {
    onTestSuiteClick?.(item);
  };

  // 编辑图标点击时打开Drawer
  const handleEditClick = (e: React.MouseEvent, item: TestSuite) => {
    e.stopPropagation();
    onOpenEditDrawer?.(item);
  };

  // 删除图标点击
  const handleDeleteClick = (e: React.MouseEvent, item: TestSuite) => {
    e.stopPropagation();
    onDeleteClick?.(item);
  };

  // 置顶图标点击
  const handlePinClick = (e: React.MouseEvent, item: TestSuite) => {
  e.stopPropagation();
  onPinTestSuite?.(item);
};

  return (
    <div className="sidebar">
      <Card style={{ width: '100%' }}>
        <Input
          prefix={<SearchOutlined />}
          placeholder="Search"
          value={searchValue}
          onChange={(e) => setSearchValue(e.target.value)}
          style={{ marginBottom: 16 }}
        />
        <Button
          type="default"
          style={{ width: '100%', marginBottom: 16 }}
          onClick={handleCreateNewSuite}
        >
          <PlusCircleOutlined /> New Library
        </Button>
        
        <List
          dataSource={filteredTestSuites}
          renderItem={(item) => (
            <List.Item
              onClick={() => handleItemSelect(item)}
              style={{ cursor: 'pointer', padding: 4 }}
            >
              <List.Item.Meta
                className={`ai-testing-list-item-meta ${(item.id === selectedId) ? 'highlighted' : ''} ellipsis-text`}
                title={
                  <Link to="#" id={`suite-${item.id}`}>
                    {item.name}
                  </Link>
                }
                description={
                  <>
                    <Text ellipsis>{item.description}</Text>
                    <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: 4 }}>
                      <div>
                        <Text type="secondary">{`${item.caseCount} Cases`}</Text>
                        <Text type="secondary" style={{ marginLeft: 8 }}>{item.lastUpdated}</Text>
                      </div>
                    </div>
                    {item.id === selectedId && (
                      <div
                        className="suite-actions"
                        style={{
                          display: 'flex',
                          justifyContent: 'flex-end',
                          gap: 12,
                          marginTop: 8,
                          paddingTop: 8,
                          borderTop: '1px solid #f0f0f0'
                        }}
                      >
                        <span
                          style={{ cursor: 'pointer' }}
                          onClick={(e) => handleEditClick(e, item)}
                        >
                          <EditOutlined />
                        </span>
                        <span
                          style={{ cursor: 'pointer' }}
                          onClick={(e) => handlePinClick(e, item)}
                        >
                          <VerticalAlignTopOutlined /> {/* 置顶图标 */}
                        </span>
                        <span
                          style={{ cursor: 'pointer', color: 'red' }}
                          onClick={(e) => handleDeleteClick(e, item)}
                        >
                          <DeleteOutlined />
                        </span>
                      </div>
                    )}
                  </>
                }
              />
            </List.Item>
          )}
        />
      </Card>
    </div>
  );
};

export default SidebarPanel;