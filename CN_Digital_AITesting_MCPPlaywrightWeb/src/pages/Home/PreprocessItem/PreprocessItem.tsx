import React, { useState, memo } from 'react';
import { useNavigate } from 'react-router-dom';
import { Dropdown, Button, Radio, Modal, Table, Input, Form } from 'antd';
import type { MenuProps } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import styles from './index.module.less';
import dayjs from 'dayjs';
import {
  CaretDownOutlined,
  SyncOutlined,
  EnterOutlined,
  ClockCircleOutlined,
  EditOutlined,
} from '@ant-design/icons';
import boxIcon from '@/assets/icon/box-arrow-right.png';
import { GetGrabHistoryList } from '@/api/projectApi';

// 定义抓取历史数据接口（根据接口返回的JSON）
interface GrabHistoryItem {
  key: string;
  no: number; // 序号
  environmentName: string;
  account: string | null;
  crawledQuantity: number | null;
  baseCreateTime: string;
  siteAwareRunStatus: number; // 0 = NoStart, 1 = InProgress, 2 = Completed
}

interface EnvironmentOption {
  key: string;
  environmentName: string;
  date: string;
  envType: string;
  url: string;
  selected: boolean;
  siteAwareRunStatus?: number; // 0 = NoStart, 1 = InProgress, 2 = Completed
  lastUpdateTime?: string;
  tagClass?: 'tagGrabbing' | 'tagPreprocessingInProgress' | 'tagPreprocessingCompleted';
  ProjectId?: number;
  environmentId?: string;
}

interface PreprocessItemProps {
  title: string;
  description: string;
  progressText?: string;
  currentCount: number;
  totalCount: number;
  date: string;
  status: 'In progress' | 'Completed' | 'grabbing';
  showLastUpdate?: boolean;
  showDropdown?: boolean;
  showRevoke?: boolean;
  showApply?: boolean;
  itemId?: string | number;
  batchId?: string | number;
  setSelectedProject?: any;
  isFirstItem?: boolean; // 标识是否为第一个固定的item

  // 新增的环境相关props
  environmentOptions?: EnvironmentOption[];
  selectedEnvironmentId?: string;
  onEnvironmentSelect?: (key: string) => void;
  onRefreshEnvironment?: () => void;
  onStartCrawling?: () => void;
  loadingEnvironments?: boolean;

  onRevoke?: () => void;
  onApply?: () => void;
  onClick?: () => void;
  onStart?: (option: string) => void;
  onTitleEdit?: (newTitle: string) => void; // 标题编辑回调
}

interface EditFormValues {
  name: string;
}

const PreprocessItem: React.FC<PreprocessItemProps> = ({
  title,
  batchId,
  currentCount,
  totalCount,
  date,
  status,
  showRevoke = false,
  showApply,
  isFirstItem = false, // 默认为false
  // 环境相关props
  environmentOptions = [],
  selectedEnvironmentId = '',
  onEnvironmentSelect,
  onStartCrawling,
  loadingEnvironments = false,
  onTitleEdit, // 新增
}) => {
  const [dropdownOpen, setDropdownOpen] = useState(false);
  const [modalVisible, setModalVisible] = useState(false);
  const [tableLoading, setTableLoading] = useState(false);
  const [tableData, setTableData] = useState<GrabHistoryItem[]>([]);
  const [pagination, setPagination] = useState({
    current: 1,
    pageSize: 10,
    total: 0,
  });
  const [editModalVisible, setEditModalVisible] = useState(false); // 编辑弹窗可见性
  const [submitting, setSubmitting] = useState(false); // 提交状态
  const [form] = Form.useForm<EditFormValues>();

  const navigate = useNavigate();

  // 处理item点击
  const handleItemClick = () => {
    navigate('/preprocessing', {
      state: {
        batchId: batchId,
        title: title,
        status: status,
        buttonType: 'default'
      }
    });
  };

  // 处理编辑图标点击 - 打开弹窗
  const handleEditClick = (e: React.MouseEvent) => {
    e.stopPropagation();
    // 设置表单初始值
    form.setFieldsValue({
      name: title,
    });
    setEditModalVisible(true);
  };

  // 处理编辑弹窗取消
  const handleEditCancel = () => {
    form.resetFields();
    setEditModalVisible(false);
  };

  // 处理编辑弹窗提交
  const handleEditSubmit = async () => {
    try {
      const values = await form.validateFields();
      setSubmitting(true);

      // 调用编辑回调
      if (onTitleEdit && values.name.trim() && values.name !== title) {
        await onTitleEdit(values.name);
      }

      // 关闭弹窗
      setEditModalVisible(false);
      form.resetFields();
    } catch (error) {
      console.error('Validation failed:', error);
    } finally {
      setSubmitting(false);
    }
  };

  // 处理Revoke Last Application按钮点击
  const handleRevokeClick = (e: React.MouseEvent) => {
    e.stopPropagation();
    navigate('/preprocessing', {
      state: {
        batchId: batchId,
        title: title,
        status: status,
        buttonType: 'revoke'
      }
    });
  };

  // 处理Apply to Library按钮点击
  const handleApplyClick = (e: React.MouseEvent) => {
    e.stopPropagation();
    navigate('/preprocessing', {
      state: {
        batchId: batchId,
        title: title,
        status: status,
        buttonType: 'apply'
      }
    });
  };

  // 处理环境选择
  const handleEnvironmentSelect = (key: string) => {
    if (onEnvironmentSelect) {
      onEnvironmentSelect(key);
    }

    const selectedEnv = environmentOptions.find(opt => opt.key === key);
    if (selectedEnv) {
      // 保存选择到sessionStorage
      sessionStorage.setItem('selectedEnvironmentId', key);
      sessionStorage.setItem('selectedEnvironmentName', selectedEnv.environmentName);
      if (selectedEnv.lastUpdateTime) {
        sessionStorage.setItem('selectedEnvironmentLastUpdateTime', selectedEnv.lastUpdateTime);
      }
    }

    // 选择后关闭下拉菜单
    setDropdownOpen(false);
  };

  // 处理开始抓取
  const handleStart = (e: React.MouseEvent) => {
    e.stopPropagation();
    if (onStartCrawling) {
      onStartCrawling();
    }
  };

  // 获取选中的环境信息
  const getSelectedEnvironmentInfo = () => {
    if (!selectedEnvironmentId || environmentOptions.length === 0) {
      return null;
    }
    const selectedEnv = environmentOptions.find(opt => opt.key === selectedEnvironmentId);
    return selectedEnv;
  };

  // 获取projectId（从localStorage或选中的环境）
  const getProjectId = (): number | null => {
    // 首先尝试从选中的环境获取ProjectId
    const selectedEnv = getSelectedEnvironmentInfo();
    if (selectedEnv?.ProjectId) {
      return selectedEnv.ProjectId;
    }

    // 如果没有，尝试从localStorage获取
    try {
      const projectString = localStorage.getItem('selectedProject');
      if (projectString) {
        const projectData = JSON.parse(projectString);
        return projectData.id || projectData.Id || projectData;
      }
    } catch (error) {
      console.error('Failed to parse project from localStorage:', error);
    }

    return null;
  };

  // 格式化抓取状态显示
  const formatSiteAwareRunStatus = (status: number): string => {
    switch (status) {
      case 0:
        return 'No Start';
      case 1:
        return 'In Progress';
      case 2:
        return 'Completed';
      default:
        return 'Unknown';
    }
  };

  // 获取抓取历史数据
  const fetchGrabHistoryData = async (page: number, pageSize: number, projectId: number, environmentId: string) => {
    setTableLoading(true);
    try {
      console.log('Fetching grab history with:', { projectId, environmentId, page, pageSize });

      const response = await GetGrabHistoryList({
        projectId,
        environmentId,
        page,
        pageSize
      });

      console.log('Grab history response:', response);

      if (response.data && response.data.Data) {
        // 转换数据格式，添加序号
        const formattedData = response.data.Data.map((item: any, index: number) => ({
          key: `${projectId}-${environmentId}-${index}`,
          no: (page - 1) * pageSize + index + 1, // 计算序号
          environmentName: item.EnvironmentName,
          account: item.Account || '',
          crawledQuantity: item.CrawledQuantity || 0,
          baseCreateTime: item.BaseCreateTime,
          siteAwareRunStatus: item.SiteAwareRunStatus,
        }));

        setTableData(formattedData);
        setPagination({
          current: page,
          pageSize,
          total: response.data.Total || 0,
        });
      } else {
        // 如果没有数据，清空表格
        setTableData([]);
        setPagination({
          current: 1,
          pageSize: 10,
          total: 0,
        });
      }
    } catch (error) {
      console.error('Failed to fetch grab history:', error);
      // 出错时清空表格
      setTableData([]);
      setPagination({
        current: 1,
        pageSize: 10,
        total: 0,
      });
    } finally {
      setTableLoading(false);
    }
  };

  // 处理时钟图标点击 - 打开弹窗
  const handleClockClick = async (e: React.MouseEvent) => {
    e.stopPropagation();

    // 获取projectId和environmentId
    const projectId = getProjectId();
    const environmentId = selectedEnvironmentId;

    if (!projectId || !environmentId) {
      console.warn('Missing projectId or environmentId');
      return;
    }

    console.log('Opening crawl history modal with:', { projectId, environmentId });

    setModalVisible(true);
    // 加载第一页数据
    await fetchGrabHistoryData(1, pagination.pageSize, projectId, environmentId);
  };

  // 处理表格分页变化
  const handleTableChange = (newPagination: any) => {
    const projectId = getProjectId();
    const environmentId = selectedEnvironmentId;

    if (projectId && environmentId) {
      fetchGrabHistoryData(newPagination.current, newPagination.pageSize, projectId, environmentId);
    }
  };

  // 表格列定义（根据需求字段）
  const columns: ColumnsType<GrabHistoryItem> = [
    {
      title: 'No',
      dataIndex: 'no',
      key: 'no',
      width: 80,
      render: (text: number) => text.toString(),
    },
    {
      title: 'Environment',
      dataIndex: 'environmentName',
      key: 'environmentName',
      width: 150,
      render: (text: string) => text || '',
    },
    {
      title: 'Account',
      dataIndex: 'account',
      key: 'account',
      width: 150,
      render: (text: string | null) => text || '',
    },
    {
      title: 'Crawled Quantity(segments)',
      dataIndex: 'crawledQuantity',
      key: 'crawledQuantity',
      width: 200,
      render: (quantity: number | null) => {
        if (quantity === null || quantity === undefined) {
          return '';
        }
        return quantity.toLocaleString();
      },
    },
    {
      title: 'Grab Time',
      dataIndex: 'baseCreateTime',
      key: 'baseCreateTime',
      width: 180,
      render: (time: string) => {
        if (!time) return '';
        try {
          return dayjs(time).format('YYYY-MM-DD HH:mm:ss');
        } catch (error) {
          return time;
        }
      },
    },
  ];

  const handleDropdownClick = (e: React.MouseEvent) => {
    e.stopPropagation();
  };

  const formatCount = (count: number) => {
    return count.toLocaleString();
  };

  const getTagText = () => {
    if (status === 'grabbing' && selectedEnvironmentId) {
      const selectedEnv = environmentOptions.find(opt => opt.key === selectedEnvironmentId);
      if (selectedEnv?.siteAwareRunStatus !== undefined) {
        return formatSiteAwareRunStatus(selectedEnv.siteAwareRunStatus);
      }
    }

    switch (status) {
      case 'grabbing':
        return 'Grabbing';
      case 'In progress':
        return 'In Progress';
      case 'Completed':
        return 'Completed';
      default:
        return 'In Progress';
    }
  };

  const getTagClass = () => {
    if (status === 'grabbing' && selectedEnvironmentId) {
      const selectedEnv = environmentOptions.find(opt => opt.key === selectedEnvironmentId);
      if (selectedEnv?.tagClass) {
        return `${styles.tag} ${styles[selectedEnv.tagClass]}`;
      }
    }

    const statusClassMap = {
      'grabbing': 'tagGrabbing',
      'In progress': 'tagPreprocessingInProgress',
      'Completed': 'tagPreprocessingCompleted'
    };

    return `${styles.tag} ${styles[statusClassMap[status]]}`;
  };

  const getSelectedEnvironment = () => {
    if (!selectedEnvironmentId || environmentOptions.length === 0) {
      return null;
    }
    return environmentOptions.find(opt => opt.key === selectedEnvironmentId);
  };

  const getSelectedProjectName = () => {
    const selectedEnv = getSelectedEnvironment();
    return selectedEnv ? selectedEnv.environmentName : 'Select Project';
  };

  const getLastUpdateTime = () => {
    const selectedEnv = getSelectedEnvironment();
    if (selectedEnv?.lastUpdateTime) {
      return `${selectedEnv.lastUpdateTime} `;
    }
    return '';
  };

  // 创建下拉菜单项
  const projectMenuItems: MenuProps['items'] = environmentOptions.map(option => {
    const statusText = formatSiteAwareRunStatus(option.siteAwareRunStatus || 0);
    const tagClass = option.tagClass || (() => {
      switch (option.siteAwareRunStatus) {
        case 0: return 'tagGrabbing';
        case 1: return 'tagPreprocessingInProgress';
        case 2: return 'tagPreprocessingCompleted';
        default: return 'tagGrabbing';
      }
    })();

    return {
      key: option.key,
      label: (
        <div
          className={`${styles.environmentOption} ${option.selected ? styles.selected : ''}`}
          onClick={(e) => {
            e.preventDefault();
            e.stopPropagation();
            handleEnvironmentSelect(option.key);
          }}
        >
          <div className={styles.environmentHeader}>
            <div className={styles.environmentName}>{option.environmentName}</div>
            {option.lastUpdateTime && (
              <div className={styles.environmentDate}>{dayjs(option.lastUpdateTime).format('YYYY-MM-DD HH:mm')} Last Modified</div>
            )}
          </div>

          <div className={styles.environmentDetails}>
            <div className={styles.radioContainer}>
              <Radio
                checked={option.selected}
                onChange={() => {
                  handleEnvironmentSelect(option.key);
                }}
                onClick={(e) => {
                  e.stopPropagation();
                }}
              />
            </div>
            <div className={styles.envTypeContainer}>
              <div className={styles.envType}>{option.envType}</div>
              <div className={`${styles.tag} ${styles[tagClass]}`} style={{ width: '100px' }}>
                {statusText}
              </div>
            </div>
          </div>

          <div className={styles.environmentUrl}>
            {option.url}
          </div>
        </div>
      )
    };
  });

  // 创建下拉菜单
  const projectMenu: MenuProps = {
    items: projectMenuItems,
    onClick: (info) => {
      info.domEvent.stopPropagation();
    },
  };

  // 检查是否是Site Crawler项
  const isSiteCrawler = title.includes('Site Crawler') || title.includes('Site Crawler can crawl');

  return (
    <>
      <div
        className={`${styles.preprocessItem} ${styles[status]} ${status === 'grabbing' ? styles.noTopBorder : ''}`}
        onClick={handleItemClick}
        style={{ cursor: 'pointer' }}
      >
        <div className={styles.header}>
          <div className={getTagClass()}>{getTagText()}</div>

          {/* 只在grabbing状态且是Site Crawler项显示时钟图标 */}
          {status === 'grabbing' && isSiteCrawler && (
            <div
              className={styles.clockIconContainer}
              onClick={handleClockClick}
              title="View crawling progress"
            >
              <ClockCircleOutlined className={styles.clockIcon} />
            </div>
          )}

          <div className={styles.titleRow} >
            <div className={styles.title} >{title}</div>
            {/* 只有在不是第一个item且不是grabbing状态时显示编辑图标 */}
            {!isFirstItem && status !== 'grabbing' && (
              <EditOutlined
                className={styles.editIcon}
                onClick={handleEditClick}
              />
            )}
          </div>

          {status === 'grabbing' && (
            <div className={styles.grabbingControls}>
              <div className={styles.environmentSelectionArea}>
                <Dropdown
                  menu={projectMenu}
                  trigger={['click']}
                  open={dropdownOpen}
                  onOpenChange={setDropdownOpen}
                  overlayClassName={styles.dropdownOverlay}
                >
                  <Button
                    type="text"
                    className={styles.projectSelectBtn}
                    onClick={handleDropdownClick}
                    loading={loadingEnvironments}
                  >
                    {loadingEnvironments ? 'Loading...' : (
                      <div className={styles.projectSelectContent}>
                        <div className={styles.projectName}>
                          {getSelectedProjectName()}
                        </div>
                        <div className={styles.projectDateInfo}>
                          {getLastUpdateTime()}
                        </div>
                        <CaretDownOutlined className={styles.projectSelectArrow} />
                      </div>
                    )}
                  </Button>
                </Dropdown>
              </div>

              <Button
                type="primary"
                shape="round"
                icon={<SyncOutlined />}
                onClick={handleStart}
                disabled={!selectedEnvironmentId}
                style={{
                  height: '40px',
                  fontSize: '14px',
                  background: selectedEnvironmentId
                    ? 'var(--oneforma-gradient)'
                    : '#d9d9d9',
                  cursor: selectedEnvironmentId ? 'pointer' : 'not-allowed'
                }}
              >
                Grab Site Contents
              </Button>
            </div>
          )}
        </div>

        {/* 进度区域 - 只有在非grabbing状态显示 */}
        {status !== 'grabbing' && (
          <div className={styles.progressSection}>
            <div className={styles.progressHeader}>
              <div className={styles.caseCount}>
                <span>{formatCount(currentCount)}</span>/<span>{formatCount(totalCount)}</span>
              </div>
            </div>

            <div className={styles.statusRow}>
              <div className={styles.date}>
                {date} Uploaded
              </div>
            </div>
          </div>
        )}

        {/* 撤销按钮区域 */}
        {showRevoke && (
          <div className={styles.revokeSection} onClick={handleRevokeClick}>
            <div className={styles.revokeText}> <span> <EnterOutlined /></span>Revoke Last Application</div>
          </div>
        )}

        {/* 应用到Library按钮区域 */}
        {showApply && (
          <div className={styles.applySection} onClick={handleApplyClick}>
            <div className={styles.applyText}>
              <img src={boxIcon} alt='' style={{ marginRight: '15px' }} />
              Apply to Library
            </div>
          </div>
        )}
      </div>

      {/* 表格弹窗 */}
      <Modal
        title={<div style={{ fontSize: '20px', fontWeight: 'bold' }}>Grab History</div>}
        open={modalVisible}
        onCancel={() => setModalVisible(false)}
        footer={null}
        width={1200}
        style={{ top: 20, fontSize: '20px', fontWeight: 'bold' }}
      >
        <div className={styles.btns}>
          <div className={styles.cancleBtn} onClick={() => setModalVisible(false)}>cancel</div>
        </div>
        <div className={styles.modalContent}>
          <div className={styles.tableContainer}>
            <Table
              columns={columns}
              dataSource={tableData}
              loading={tableLoading}
              pagination={{
                ...pagination,
                showSizeChanger: true,
                showQuickJumper: true,
                showTotal: (total) => (
                  <span style={{ fontWeight: 'normal' }}>
                    Total {total}
                  </span>
                ),
                pageSizeOptions: ['10', '20', '50', '100'],
                position: ['bottomLeft'],
              }}
              onChange={handleTableChange}
              scroll={{ x: 'max-content' }}
              rowClassName={styles.tableRow}
            />
          </div>
        </div>
      </Modal>

      {/* 编辑标题弹窗 */}
      <Modal
        title={
          <div style={{ display: 'flex', alignItems: 'center', gap: '8px' }}>
            <span style={{ fontSize: '20px', fontWeight: 'bold' }}>Edit</span>
          </div>
        }
        open={editModalVisible}
        onCancel={handleEditCancel}
        footer={[
          <Button
            key="cancel"
            onClick={handleEditCancel}
            style={{ borderRadius: '13px' }}
            disabled={submitting}
          >
            Cancel
          </Button>,
          <Button
            key="submit"
            type="primary"
            onClick={handleEditSubmit}
            style={{
              borderRadius: '13px',
              background: 'var(--oneforma-gradient)',
              border: 'none',
              color: '#fff'
            }}
            loading={submitting}
            disabled={submitting}
          >
            Submit
          </Button>,
        ]}
        width={600}
        destroyOnHidden
      >
        <Form
          form={form}
          layout="vertical"
          style={{ marginTop: '20px' }}
        >
          <Form.Item
            label={
              <span style={{ fontSize: '14px', fontWeight: 'bold' }}>
                Name of the preprocessing <span style={{ color: '#ff4d4f' }}>*</span>
              </span>
            }
            name="name"
            rules={[
              { required: true, message: 'Please enter preprocessing name' },
              { max: 200, message: 'Name cannot exceed 200 characters' }
            ]}
          >
            <Input
              placeholder="Please enter preprocessing name"
              disabled={submitting}
            />
          </Form.Item>
        </Form>
      </Modal>
    </>
  );
};

export default memo(PreprocessItem);