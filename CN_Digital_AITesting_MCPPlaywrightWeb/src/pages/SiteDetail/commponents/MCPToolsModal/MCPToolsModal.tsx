import React, { useEffect, useMemo, useState } from 'react';
import type { UploadProps } from 'antd';
import { Modal, Table, Button, Image, Input, Upload, message } from 'antd';
import { PlusCircleOutlined, EditOutlined, DeleteOutlined, UploadOutlined } from '@ant-design/icons';
import styles from './MCPToolsModal.module.less';
import refIcon from '@/assets/icon/mcp_ref_icon.png';
import zoomIcon from '@/assets/icon/zoom_expand_icon.png';
import CustomModal from '@/components/CustomModal/CustomModal';
import { useNavigate } from 'react-router-dom';
import { useQuery, useQueryClient } from 'react-query';
import { AddMCPToolScreenshot, DeleteMCPToolScreenshot, GetMCPToolListWithCaseCount, GetMCPToolScreenshotList, UpdateMCPToolScreenshot, UploadMCPToolImage } from '@/api/projectApi';

interface MCPToolsModalProps {
  visible: boolean;
  onCancel: () => void;
  /** Render main panel without outer Modal (e.g. inside Project Setting tab) */
  embedded?: boolean;
  /** When opening, auto-select this tool id */
  defaultSelectedToolId?: string;
  /** projectId for MCP tool list */
  projectId?: string;
  /**
   * 接口 allmcptool：1 = 项目下全部 MCP Tool（Project Setting）；0 = 当前用例场景，需传 testcaseid（suite/Detail 等）
   */
  allMcptool?: number;
  /** allMcptool=0 时传入当前用例 id（请求参数 key 为 testcaseid） */
  caseId?: string;
}

interface ScreenshotRow {
  key: string;
  comment: string;
  thumbnail: string;
}

function revokeBlobUrl(url: string) {
  if (url.startsWith('blob:')) URL.revokeObjectURL(url);
}

function normalizeImageUrl(pathOrUrl: string) {
  if (!pathOrUrl) return '';
  if (/^https?:\/\//i.test(pathOrUrl) || pathOrUrl.startsWith('blob:')) return pathOrUrl;
  if (pathOrUrl.startsWith('/')) return `${import.meta.env.VITE_API_BASE_URL}${pathOrUrl}`;
  return pathOrUrl;
}

const MCPToolsModal: React.FC<MCPToolsModalProps> = ({
  visible,
  onCancel,
  embedded = false,
  defaultSelectedToolId,
  projectId: projectIdProp,
  allMcptool = 1,
  caseId: caseIdProp,
}) => {
  const navigate = useNavigate();
  const [selectedToolId, setSelectedToolId] = useState<string>('');
  const [isAddSubModalVisible, setIsAddSubModalVisible] = useState(false);
  const [isEditModalVisible, setIsEditModalVisible] = useState(false);
  const [editForm, setEditForm] = useState<ScreenshotRow>({ key: '', comment: '', thumbnail: '' });
  const [deleteModalVisible, setDeleteModalVisible] = useState(false);
  const [pendingDeleteKey, setPendingDeleteKey] = useState<string | null>(null);
  const [isSavingEdit, setIsSavingEdit] = useState(false);
  const [isDeleting, setIsDeleting] = useState(false);
  const [isUploadingAdd, setIsUploadingAdd] = useState(false);
  const [addForm, setAddForm] = useState<{ thumbnail: string; comment: string }>({ thumbnail: '', comment: '' });

  const showAddSubModal = () => {
    setIsAddSubModalVisible(true);
  };

  const handleSubModalCancel = () => {
    setIsAddSubModalVisible(false);
  };

  useEffect(() => {
    if (!isAddSubModalVisible) return;
    setAddForm({ thumbnail: '', comment: '' });
  }, [isAddSubModalVisible]);

  const handleAddUpload: UploadProps['customRequest'] = async (options) => {
    const file = options.file as File;
    const formData = new FormData();
    formData.append('file', file);
    try {
      setIsUploadingAdd(true);
      const resp = await UploadMCPToolImage(formData);
      const path = resp?.data?.Data || '';
      if (resp?.data?.Tag !== 1 || !path) {
        throw new Error(resp?.data?.Message || 'Upload failed');
      }
      setAddForm((prev) => ({ ...prev, thumbnail: String(path) }));
      options.onSuccess?.(resp.data, file);
      message.success('Upload success');
    } catch (e: any) {
      options.onError?.(e);
      message.error(e?.message || 'Upload failed');
    } finally {
      setIsUploadingAdd(false);
    }
  };

  const queryClient = useQueryClient();

  const handleAddConfirm = async () => {
    if (!addForm.thumbnail?.trim()) {
      message.warning('Please upload a screenshot');
      return;
    }
    if (!addForm.comment?.trim()) {
      message.warning('Please enter comments');
      return;
    }
    try {
      // 与列表 Id 一致（GetMCPToolListWithCaseCount 的 Id）
      const mcpToolId = screenshotMcpToolId;
      if (!mcpToolId) {
        message.error('mcpToolId is missing');
        return;
      }
      const res = await AddMCPToolScreenshot({
        mcpToolId,
        screenshoot: addForm.thumbnail.trim(),
        comments: addForm.comment.trim(),
      });
      if (res?.data?.Tag !== 1) {
        throw new Error(res?.data?.Message || 'Save failed');
      }
      message.success('Saved');
      setIsAddSubModalVisible(false);
      await queryClient.invalidateQueries(['GetMCPToolScreenshotList', mcpToolId]);
    } catch (e: any) {
      message.error(e?.message || 'Save failed');
    }
  };

  type MCPToolItem = {
    Id: string;
    Name: string;
    Description?: string;
    MCPServerId?: string;
    MCPServerName?: string;
    CaseCount?: number;
  };

  type MCPScreenshotItem = {
    id: string;
    mcpToolId: string;
    screenshoot: string;
    comments: string;
    toolName?: string;
    description?: string;
  };

  const effectiveProjectId = useMemo(() => {
    if (projectIdProp) return projectIdProp;
    const raw = localStorage.getItem('selectedProject');
    if (!raw) return '';
    try {
      const parsed = JSON.parse(raw);
      return String(parsed || '');
    } catch {
      return String(raw || '');
    }
  }, [projectIdProp]);

  const listQueryEnabled =
    !!effectiveProjectId &&
    visible &&
    (allMcptool !== 0 || !!caseIdProp?.trim());

  const { data: toolListResp, isLoading: isToolListLoading } = useQuery(
    ['GetMCPToolListWithCaseCount', effectiveProjectId, allMcptool, caseIdProp],
    () =>
      GetMCPToolListWithCaseCount({
        projectId: effectiveProjectId,
        allmcptool: allMcptool,
        ...(caseIdProp?.trim() ? { testcaseid: caseIdProp.trim() } : {}),
      }),
    { enabled: listQueryEnabled },
  );

  const tools: Array<{ id: string; name: string; refCount: number; raw: MCPToolItem }> = useMemo(() => {
    const list = (toolListResp as any)?.data?.Data as MCPToolItem[] | undefined;
    if (!Array.isArray(list)) return [];
    return list.map((t) => ({
      id: String(t.Id),
      name: t.Name,
      refCount: Number(t.CaseCount ?? 0),
      raw: t,
    }));
  }, [toolListResp]);

  // init selection when data arrives / modal opens
  useEffect(() => {
    if (!visible) return;
    if (!tools.length) return;
    const target = defaultSelectedToolId && tools.some((t) => t.id === defaultSelectedToolId)
      ? defaultSelectedToolId
      : tools[0].id;
    setSelectedToolId((prev) => (prev ? prev : target));
  }, [visible, tools, defaultSelectedToolId]);

  useEffect(() => {
    if (!visible) return;
    if (!defaultSelectedToolId) return;
    if (!tools.length) return;
    if (tools.some((t) => t.id === defaultSelectedToolId)) setSelectedToolId(defaultSelectedToolId);
  }, [visible, defaultSelectedToolId, tools]);

  const currentTool = tools.find((t) => t.id === selectedToolId) || tools[0];

  /** 截图相关接口的 mcpToolId：与左侧列表相同，均为 GetMCPToolListWithCaseCount 返回的 Id */
  const screenshotMcpToolId = useMemo(
    () => String(currentTool?.id || ''),
    [currentTool?.id],
  );

  const { data: screenshotResp, isLoading: isScreenshotLoading } = useQuery(
    ['GetMCPToolScreenshotList', screenshotMcpToolId],
    () => GetMCPToolScreenshotList({ mcpToolId: screenshotMcpToolId }),
    { enabled: !!screenshotMcpToolId && visible },
  );

  const handleOpenRefSuite = () => {
    if (!currentTool) return;
    navigate('/mcpTestSuite', {
      state: {
        mcpToolId: currentTool.id,
        mcpToolName: currentTool.name,
      },
    });
  };

  const [dataSource, setDataSource] = useState<ScreenshotRow[]>([]);

  useEffect(() => {
    if (!visible) return;
    const raw = (screenshotResp as any)?.data;
    const list = (raw?.data ?? raw?.Data) as MCPScreenshotItem[] | undefined;
    if (!Array.isArray(list)) {
      setDataSource([]);
      return;
    }
    setDataSource(
      list.map((it) => ({
        key: String((it as any).id ?? (it as any).Id ?? ''),
        comment: String((it as any).comments ?? (it as any).Comments ?? ''),
        thumbnail: String((it as any).screenshoot ?? (it as any).Screenshoot ?? ''),
      })),
    );
  }, [visible, screenshotResp]);

  const openDeleteConfirm = (key: string) => {
    setPendingDeleteKey(key);
    setDeleteModalVisible(true);
  };

  const handleDeleteConfirm = async () => {
    if (!pendingDeleteKey) {
      setDeleteModalVisible(false);
      return;
    }
    try {
      setIsDeleting(true);
      const res = await DeleteMCPToolScreenshot({ ids: pendingDeleteKey });
      if (res?.data?.Tag !== 1) {
        throw new Error(res?.data?.Message || 'Delete failed');
      }
      message.success('Deleted');
      setDeleteModalVisible(false);
      setPendingDeleteKey(null);
      await queryClient.invalidateQueries(['GetMCPToolScreenshotList', screenshotMcpToolId]);
    } catch (e: any) {
      message.error(e?.message || 'Delete failed');
    } finally {
      setIsDeleting(false);
    }
  };

  const handleDeleteCancel = () => {
    setPendingDeleteKey(null);
    setDeleteModalVisible(false);
  };

  const openEditModal = (record: ScreenshotRow) => {
    setEditForm({ ...record });
    setIsEditModalVisible(true);
  };

  const handleEditModalCancel = () => {
    setIsEditModalVisible(false);
  };

  const handleEditScreenshotRemove = () => {
    setEditForm((prev) => {
      revokeBlobUrl(prev.thumbnail);
      return { ...prev, thumbnail: '' };
    });
  };

  const handleEditUpload: UploadProps['beforeUpload'] = (file) => {
    setEditForm((prev) => {
      revokeBlobUrl(prev.thumbnail);
      return { ...prev, thumbnail: URL.createObjectURL(file) };
    });
    return false;
  };

  const handleEditConfirm = async () => {
    if (!editForm.thumbnail?.trim()) {
      message.warning('Please upload a screenshot');
      return;
    }
    if (!editForm.comment?.trim()) {
      message.warning('Please enter comments');
      return;
    }
    if (!editForm.key) {
      message.error('id is missing');
      return;
    }
    if (!screenshotMcpToolId) {
      message.error('mcpToolId is missing');
      return;
    }
    try {
      setIsSavingEdit(true);
      const res = await UpdateMCPToolScreenshot({
        id: editForm.key,
        mcpToolId: screenshotMcpToolId,
        screenshoot: editForm.thumbnail.trim(),
        comments: editForm.comment.trim(),
      });
      if (res?.data?.Tag !== 1) {
        throw new Error(res?.data?.Message || 'Update failed');
      }
      message.success('Updated');
      setIsEditModalVisible(false);
      await queryClient.invalidateQueries(['GetMCPToolScreenshotList', screenshotMcpToolId]);
    } catch (e: any) {
      message.error(e?.message || 'Update failed');
    } finally {
      setIsSavingEdit(false);
    }
  };

  const columns = [
    {
      title: 'Screenshots',
      dataIndex: 'thumbnail',
      key: 'thumbnail',
      width: 280,
      render: (src: string) => (
        <div className={styles.thumbnailContainer}>
          <Image
            src={normalizeImageUrl(src)}
            alt="screenshot"
            className={styles.thumbnail}
            preview={{
              mask: null,
            }}
          />
          <div className={styles.zoomIconAlwaysVisible}>
            <img src={zoomIcon} alt="zoom" className={styles.zoomIconImgSmall} />
          </div>
        </div>
      ),
    },
    {
      title: 'Comments',
      dataIndex: 'comment',
      key: 'comment',
    },
    {
      title: 'Actions',
      key: 'actions',
      width: 150,
      render: (_: unknown, record: ScreenshotRow) => (
        <div className={styles.actions}>
          <Button type="link" icon={<EditOutlined />} onClick={() => openEditModal(record)}>
            Edit
          </Button>
          <Button
            type="link"
            danger
            icon={<DeleteOutlined />}
            onClick={() => openDeleteConfirm(record.key)}
          >
            Delete
          </Button>
        </div>
      ),
    },
  ];

  const mainPanel = (
    <div className={embedded ? styles.embeddedWrap : undefined}>
      <div className={styles.container}>
          {/* Left Sidebar */}
          <div className={styles.sidebar}>
            <div className={styles.sidebarHeader}>
              <span className={styles.sidebarTitle}>MCP Tools</span>
              <span className={styles.totalCount}>
                {isToolListLoading ? 'Loading…' : `Total ${tools.length}`}
              </span>
            </div>
            <div className={styles.toolList}>
              {tools.map(tool => (
                <div
                  key={tool.id}
                  className={`${styles.toolCard} ${selectedToolId === tool.id ? styles.active : ''}`}
                  onClick={() => setSelectedToolId(tool.id)}
                >
                  <div className={styles.toolName}>{tool.name}</div>
                  <div className={styles.toolRefCount}>
                    <img src={refIcon} alt="link" style={{ marginRight: 4, width: 12, height: 12 }} />
                    Ref by {tool.refCount} test cases
                  </div>
                </div>
              ))}
            </div>
          </div>

          {/* Main Content */}
          <div className={styles.mainContent}>
            <div className={styles.contentHeader}>
              <div className={styles.toolHeading}>
                <h2 className={styles.activeToolName}>{currentTool?.name || '-'}</h2>
                <div className={styles.refBadge} onClick={handleOpenRefSuite} role="button" tabIndex={0}>
                  <img src={refIcon} alt="link" style={{ marginRight: 4, width: 12, height: 12 }} />
                  Ref by {currentTool?.refCount ?? 0} test cases
                </div>
              </div>
            </div>

            <div className={styles.descriptionSection}>
              <div className={styles.sectionTitle}>Natural Language Description in Test Case</div>
              <div className={styles.descriptionBox}>
                <div className={styles.exampleText}>
                  示例：<br />
                  1. 点击'Search'按钮<br />
                  2. 点击New Workspace 按钮
                </div>
              </div>
            </div>

            <div className={styles.screenshotSection}>
              <div className={styles.sectionHeader}>
                <span className={styles.sectionTitle}>Screenshots</span>
                <Button 
                  type="default" 
                  icon={<PlusCircleOutlined />} 
                  className={styles.addNewBtn}
                  onClick={showAddSubModal}
                >
                  Add New
                </Button>
              </div>
              <Table
                dataSource={dataSource}
                columns={columns}
                loading={isScreenshotLoading}
                pagination={false}
                className={styles.screenshotTable}
                rowClassName={styles.tableRow}
              />
            </div>
          </div>
        </div>
    </div>
  );

  return (
    <>
      {embedded ? (
        mainPanel
      ) : (
        <Modal
          title="MCP Tools"
          open={visible}
          onCancel={onCancel}
          footer={null}
          width={1600}
          centered
          className={styles.mcpModal}
        >
          {mainPanel}
        </Modal>
      )}

      <CustomModal
        visible={deleteModalVisible}
        title="Really Detele？"
        content="This screenshot record will be deleted."
        onCancel={handleDeleteCancel}
        onConfirm={handleDeleteConfirm}
        confirmLoading={isDeleting}
      />

      <Modal
        title="Edit Screenshot"
        open={isEditModalVisible}
        onCancel={handleEditModalCancel}
        footer={null}
        width={600}
        centered
        className={styles.subModal}
      >
        <div className={styles.subModalContent}>
          <div className={styles.requiredTips}>
            <span className={styles.requiredTipsStar}>*</span>Required
          </div>

          <div className={styles.formItem}>
            <div className={styles.formLabel}>
              <span className={styles.required}>*</span>Screenshot
            </div>
            {editForm.thumbnail ? (
              <div className={styles.editPreviewWrap}>
                <img
                  src={normalizeImageUrl(editForm.thumbnail)}
                  alt="screenshot preview"
                  className={styles.editPreviewImg}
                />
                <button
                  type="button"
                  className={styles.editRemoveScreenshotBtn}
                  onClick={handleEditScreenshotRemove}
                  aria-label="Remove screenshot"
                >
                  <DeleteOutlined style={{ color: '#fff', fontSize: 16 }} />
                </button>
              </div>
            ) : (
              <Upload showUploadList={false} beforeUpload={handleEditUpload} accept="image/*">
                <Button icon={<UploadOutlined />} className={styles.uploadBtn}>
                  Upload
                </Button>
              </Upload>
            )}
          </div>

          <div className={styles.formItem}>
            <div className={styles.formLabel}>
              <span className={styles.required}>*</span>Comments
            </div>
            <Input.TextArea
              rows={4}
              value={editForm.comment}
              onChange={(e) => setEditForm((prev) => ({ ...prev, comment: e.target.value }))}
              className={styles.commentTextArea}
              placeholder="Enter comments"
            />
          </div>

          <div className={styles.subModalFooter}>
            <Button onClick={handleEditModalCancel} className={styles.cancelBtn}>
              Cancel
            </Button>
            <Button type="primary" onClick={handleEditConfirm} className={styles.confirmBtn} loading={isSavingEdit}>
              Confirm
            </Button>
          </div>
        </div>
      </Modal>

      <Modal
        title="Add New Screenshot"
        open={isAddSubModalVisible}
        onCancel={handleSubModalCancel}
        footer={null}
        width={600}
        centered
        className={styles.subModal}
      >
        <div className={styles.subModalContent}>
          <div className={styles.requiredTips}>
            <span className={styles.requiredTipsStar}>*</span>Required
          </div>
          
          <div className={styles.formItem}>
            <div className={styles.formLabel}>
              <span className={styles.required}>*</span>Screenshot
            </div>
            {addForm.thumbnail ? (
              <div className={styles.editPreviewWrap}>
                <img
                  src={normalizeImageUrl(addForm.thumbnail)}
                  alt="screenshot preview"
                  className={styles.editPreviewImg}
                />
                <button
                  type="button"
                  className={styles.editRemoveScreenshotBtn}
                  onClick={() => setAddForm((prev) => ({ ...prev, thumbnail: '' }))}
                  aria-label="Remove screenshot"
                >
                  <DeleteOutlined style={{ color: '#fff', fontSize: 16 }} />
                </button>
              </div>
            ) : (
              <Upload showUploadList={false} accept="image/*" customRequest={handleAddUpload}>
                <Button icon={<UploadOutlined />} className={styles.uploadBtn} loading={isUploadingAdd}>
                  Upload
                </Button>
              </Upload>
            )}
          </div>

          <div className={styles.formItem}>
            <div className={styles.formLabel}>
              <span className={styles.required}>*</span>Comments
            </div>
            <Input.TextArea 
              rows={4} 
              value={addForm.comment}
              onChange={(e) => setAddForm((prev) => ({ ...prev, comment: e.target.value }))}
              className={styles.commentTextArea}
              placeholder="Enter comments"
            />
          </div>

          <div className={styles.subModalFooter}>
            <Button onClick={handleSubModalCancel} className={styles.cancelBtn}>Cancel</Button>
            <Button type="primary" onClick={handleAddConfirm} className={styles.confirmBtn}>Confirm</Button>
          </div>
        </div>
      </Modal>
    </>
  );
};

export default MCPToolsModal;
