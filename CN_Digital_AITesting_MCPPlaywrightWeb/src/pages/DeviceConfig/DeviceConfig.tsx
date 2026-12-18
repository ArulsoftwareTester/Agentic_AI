/**
 * Appium 设备路由配置页 (spec: appium-device-routing-by-role-design §3.4, Phase 4)。
 *
 * 独立配置页（非塞进现有 Case/Suite 页）：列表（Role/Server/Udid/版本/默认包/
 * 状态/操作）+ 新建/编辑抽屉（三段式：Role 输入 → 设备参数表单 → 连通性测试）
 * + 启停/删除操作。数据走 TestCaseController Device Config CRUD（见
 * src/api/deviceConfigApi.ts）。
 *
 * 硬约束：按钮全部原生 HTML 元素 + module 样式类（蓝底白字主操作/白底深灰
 * 次操作，禁止 antd Button 样式覆盖问题）；表格 rowKey 用 String(index) 格式。
 */
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Drawer, Form, Input, Modal, Switch, Table, Tag, message } from 'antd';
import type { ColumnsType } from 'antd/es/table';
import { PlusOutlined } from '@ant-design/icons';
import {
  deleteDeviceConfig,
  getDeviceConfigList,
  saveDeviceConfig,
  setDeviceConfigActive,
  testDeviceConfigConnectivity,
  type DeviceConfigConnectivityResult,
  type DeviceConfigItem,
} from '@/api/deviceConfigApi';
import styles from './index.module.less';

const { TextArea } = Input;

/** ExtraCapabilitiesJson 上限（与后端 BLL 8KB 校验同口径）。 */
const MAX_EXTRA_JSON_LENGTH = 8 * 1024;

/** 行内连通性测试结果（按 RoleId 缓存展示）。 */
type RowTestState = DeviceConfigConnectivityResult & { testing?: boolean };

const DeviceConfig: React.FC = () => {
  const [list, setList] = useState<DeviceConfigItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [keyword, setKeyword] = useState('');
  // "仅显示启用"勾选 → includeInactive=false；取消勾选 → includeInactive=true
  const [onlyActive, setOnlyActive] = useState(true);
  const [rowTests, setRowTests] = useState<Record<string, RowTestState>>({});

  // 抽屉状态
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [editing, setEditing] = useState<DeviceConfigItem | null>(null);
  const [saving, setSaving] = useState(false);
  // 抽屉内连通性测试（三段式 ③：行内回显 serverAlive/udidBusy）
  const [testRunning, setTestRunning] = useState(false);
  const [testResult, setTestResult] = useState<DeviceConfigConnectivityResult | null>(null);
  const [testError, setTestError] = useState<string | null>(null);

  const [form] = Form.useForm();

  const loadList = useCallback(
    async (searchKeyword: string, showOnlyActive: boolean) => {
      setLoading(true);
      try {
        const res = await getDeviceConfigList({
          keyword: searchKeyword.trim() || undefined,
          includeInactive: !showOnlyActive,
        });
        setList(res.data.Data || []);
      } catch (err) {
        // Tag!==1 / 网络错误由 axiosInstance 统一提示，这里仅兜底清空
        setList([]);
        console.error('加载设备路由配置失败:', err);
      } finally {
        setLoading(false);
      }
    },
    []
  );

  useEffect(() => {
    loadList('', onlyActive);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // 打开新建/编辑抽屉（编辑时回显 ExtraCapabilitiesJson 原文）
  const openDrawer = (record: DeviceConfigItem | null) => {
    setEditing(record);
    setTestResult(null);
    setTestError(null);
    form.resetFields();
    form.setFieldsValue(
      record
        ? {
            RoleId: record.RoleId,
            AppiumServerUrl: record.AppiumServerUrl,
            DeviceUdid: record.DeviceUdid || undefined,
            DeviceName: record.DeviceName || undefined,
            PlatformVersion: record.PlatformVersion || undefined,
            DefaultAppPackage: record.DefaultAppPackage || undefined,
            ExtraCapabilitiesJson: record.ExtraCapabilitiesJson || undefined,
            IsActive: record.IsActive,
          }
        : { IsActive: true }
    );
    setDrawerOpen(true);
  };

  const closeDrawer = () => {
    setDrawerOpen(false);
    setEditing(null);
    setTestResult(null);
    setTestError(null);
  };

  // ExtraCapabilitiesJson 校验：可空；非空时 ≤8KB 且必须为 JSON object（后端同款口径）
  const validateExtraJson = (_rule: unknown, value: string) => {
    const text = (value || '').trim();
    if (!text) {
      return Promise.resolve();
    }
    if (text.length > MAX_EXTRA_JSON_LENGTH) {
      return Promise.reject(new Error(`超出 ${MAX_EXTRA_JSON_LENGTH} 字符上限（8KB）`));
    }
    try {
      const parsed = JSON.parse(text);
      if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) {
        return Promise.reject(new Error('必须是 JSON 对象（{...}），不能是数组或标量'));
      }
      return Promise.resolve();
    } catch {
      return Promise.reject(new Error('JSON 语法错误'));
    }
  };

  // 抽屉内连通性测试：取当前表单值（无需先保存）
  const runDrawerTest = async () => {
    const serverUrl = (form.getFieldValue('AppiumServerUrl') || '').trim();
    if (!serverUrl) {
      setTestError('请先填写 Appium Server URL');
      setTestResult(null);
      return;
    }
    setTestRunning(true);
    setTestResult(null);
    setTestError(null);
    try {
      const res = await testDeviceConfigConnectivity(
        serverUrl,
        (form.getFieldValue('DeviceUdid') || '').trim() || undefined
      );
      setTestResult(res.data.Data);
    } catch (err) {
      setTestError((err as Error).message || '连通性测试失败');
    } finally {
      setTestRunning(false);
    }
  };

  // 保存（新建 Id=0 / 编辑回传字符串 Id）
  const handleSave = async () => {
    try {
      const values = await form.validateFields();
      setSaving(true);
      await saveDeviceConfig({
        Id: editing ? editing.Id : 0,
        RoleId: (values.RoleId || '').trim(),
        AppiumServerUrl: (values.AppiumServerUrl || '').trim(),
        DeviceUdid: values.DeviceUdid?.trim(),
        DeviceName: values.DeviceName?.trim(),
        PlatformVersion: values.PlatformVersion?.trim(),
        DefaultAppPackage: values.DefaultAppPackage?.trim(),
        ExtraCapabilitiesJson: values.ExtraCapabilitiesJson?.trim() || undefined,
        IsActive: !!values.IsActive,
      });
      message.success(editing ? '配置已更新' : '配置已创建');
      closeDrawer();
      loadList(keyword, onlyActive);
    } catch (err) {
      // 表单校验错误由 Form 行内提示；其余（Tag=0 拒绝等）由拦截器统一提示
      if (err && typeof (err as { errorFields?: unknown }).errorFields !== 'undefined') {
        return;
      }
      console.error('保存设备路由配置失败:', err);
    } finally {
      setSaving(false);
    }
  };

  // 启用/停用切换（停用 = 该 Role 路由降级回默认链）
  const handleToggleActive = async (record: DeviceConfigItem) => {
    const next = !record.IsActive;
    try {
      await setDeviceConfigActive(record.Id, next);
      message.success(next ? `Role ${record.RoleId} 已启用` : `Role ${record.RoleId} 已停用（路由回落默认链）`);
      loadList(keyword, onlyActive);
    } catch (err) {
      console.error('切换启用状态失败:', err);
    }
  };

  // 删除（软删，需确认）
  const handleDelete = (record: DeviceConfigItem) => {
    Modal.confirm({
      title: '确认删除该设备路由配置？',
      content: `Role「${record.RoleId}」的配置将被软删，路由随即降级回默认链（同名 Role 可重新创建）。`,
      okText: '删除',
      okType: 'danger',
      cancelText: '取消',
      onOk: async () => {
        try {
          await deleteDeviceConfig(record.Id);
          message.success('已删除');
          loadList(keyword, onlyActive);
        } catch (err) {
          console.error('删除配置失败:', err);
        }
      },
    });
  };

  // 行级连通性测试（列表 [测试连通] 按钮 → 行内回显）
  const runRowTest = async (record: DeviceConfigItem) => {
    setRowTests(prev => ({
      ...prev,
      [record.RoleId]: { reachable: false, version: null, udidBusy: null, detail: null, testing: true },
    }));
    try {
      const res = await testDeviceConfigConnectivity(record.AppiumServerUrl, record.DeviceUdid || undefined);
      setRowTests(prev => ({ ...prev, [record.RoleId]: res.data.Data }));
    } catch (err) {
      setRowTests(prev => ({
        ...prev,
        [record.RoleId]: { reachable: false, version: null, udidBusy: null, detail: (err as Error).message },
      }));
    }
  };

  // 连通性测试结果的行内文案
  const renderTestState = (state?: RowTestState) => {
    if (!state) return <span className={styles.muted}>—</span>;
    if (state.testing) return <span className={styles.muted}>测试中...</span>;
    if (!state.reachable) {
      return <span className={styles.testFail}>✗ 不可达{state.detail ? `（${state.detail}）` : ''}</span>;
    }
    const versionText = state.version ? ` v${state.version}` : '';
    if (state.udidBusy === null) {
      return <span className={styles.testPass}>✓ 可达{versionText}</span>;
    }
    return state.udidBusy ? (
      <span className={styles.testWarn}>⚠ 可达{versionText}，udid 被占用</span>
    ) : (
      <span className={styles.testPass}>✓ 可达{versionText}，udid 空闲</span>
    );
  };

  const columns: ColumnsType<DeviceConfigItem> = useMemo(
    () => [
      {
        title: 'Role',
        dataIndex: 'RoleId',
        key: 'RoleId',
        width: 180,
        render: (text: string) => <span className={styles.roleName}>{text}</span>,
      },
      {
        title: 'Appium Server',
        dataIndex: 'AppiumServerUrl',
        key: 'AppiumServerUrl',
        width: 200,
        render: (text: string) => <span className={styles.mono}>{text}</span>,
      },
      {
        title: 'Device UDID',
        dataIndex: 'DeviceUdid',
        key: 'DeviceUdid',
        width: 150,
        render: (text: string) =>
          text ? <span className={styles.mono}>{text}</span> : <span className={styles.muted}>自动分配</span>,
      },
      {
        title: '设备名',
        dataIndex: 'DeviceName',
        key: 'DeviceName',
        width: 130,
        render: (text: string) => text || <span className={styles.muted}>—</span>,
      },
      {
        title: '版本',
        dataIndex: 'PlatformVersion',
        key: 'PlatformVersion',
        width: 80,
        render: (text: string) => text || <span className={styles.muted}>—</span>,
      },
      {
        title: '默认 App 包名',
        dataIndex: 'DefaultAppPackage',
        key: 'DefaultAppPackage',
        width: 180,
        render: (text: string) =>
          text ? <span className={styles.mono}>{text}</span> : <span className={styles.muted}>—</span>,
      },
      {
        title: '状态',
        dataIndex: 'IsActive',
        key: 'IsActive',
        width: 80,
        render: (active: boolean) => (active ? <Tag color="green">启用</Tag> : <Tag color="default">停用</Tag>),
      },
      {
        title: '连通性',
        key: 'connectivity',
        width: 200,
        render: (_: unknown, record: DeviceConfigItem) => renderTestState(rowTests[record.RoleId]),
      },
      {
        title: '操作',
        key: 'actions',
        width: 230,
        render: (_: unknown, record: DeviceConfigItem) => (
          <div className={styles.actions}>
            <button type="button" className={styles.btnLink} onClick={() => runRowTest(record)}>
              测试连通
            </button>
            <button type="button" className={styles.btnLink} onClick={() => openDrawer(record)}>
              编辑
            </button>
            <button type="button" className={styles.btnLink} onClick={() => handleToggleActive(record)}>
              {record.IsActive ? '停用' : '启用'}
            </button>
            <button
              type="button"
              className={`${styles.btnLink} ${styles.btnLinkDanger}`}
              onClick={() => handleDelete(record)}
            >
              删除
            </button>
          </div>
        ),
      },
    ],
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [rowTests, list, keyword, onlyActive]
  );

  return (
    <div className={styles.page}>
      <div className={styles.card}>
        <div className={styles.header}>
          <div>
            <h3 className={styles.title}>Appium 设备路由配置</h3>
            <p className={styles.subtitle}>
              按测试用例的 Role 字段路由到指定 Appium server / 设备；未配置或停用的 Role 走默认链。
            </p>
          </div>
          <div className={styles.toolbar}>
            <Input
              allowClear
              placeholder="搜索 Role"
              className={styles.searchInput}
              value={keyword}
              onChange={e => setKeyword(e.target.value)}
              onPressEnter={() => loadList(keyword, onlyActive)}
            />
            <button type="button" className={styles.btnSecondary} onClick={() => loadList(keyword, onlyActive)}>
              搜索
            </button>
            <label className={styles.checkboxLabel}>
              <input
                type="checkbox"
                checked={onlyActive}
                onChange={e => {
                  setOnlyActive(e.target.checked);
                  loadList(keyword, e.target.checked);
                }}
              />
              仅显示启用
            </label>
            <button type="button" className={styles.btnPrimary} onClick={() => openDrawer(null)}>
              <PlusOutlined /> 新增配置
            </button>
          </div>
        </div>

        <Table
          columns={columns}
          dataSource={list}
          // 项目硬约束：rowKey 用 String(index) 格式
          rowKey={(_, index) => String(index)}
          loading={loading}
          pagination={false}
          size="middle"
          scroll={{ x: 1200 }}
          locale={{ emptyText: '暂无设备路由配置，点击右上角「新增配置」创建。' }}
        />
      </div>

      <Drawer
        title={editing ? '编辑设备路由配置' : '新增设备路由配置'}
        placement="right"
        width={560}
        open={drawerOpen}
        onClose={closeDrawer}
        destroyOnClose
        footer={
          <div className={styles.drawerFooter}>
            <button type="button" className={styles.btnSecondary} onClick={closeDrawer}>
              取消
            </button>
            <button type="button" className={styles.btnPrimary} onClick={handleSave} disabled={saving}>
              {saving ? '保存中...' : '保存'}
            </button>
          </div>
        }
      >
        <Form form={form} layout="vertical">
          {/* ① Role 输入框（必填, trim, ≤200） */}
          <Form.Item
            label="Role"
            name="RoleId"
            rules={[
              { required: true, message: '请输入 Role' },
              { max: 200, message: 'Role 最长 200 字符' },
              {
                validator: (_rule, value) =>
                  (value || '').trim().length > 0
                    ? Promise.resolve()
                    : Promise.reject(new Error('Role 不能只有空白字符')),
              },
            ]}
            extra="与 TestCase 的 Role 字段精确匹配（区分大小写）"
          >
            <Input placeholder="如 checkout_operator" maxLength={200} />
          </Form.Item>

          {/* ② 设备参数表单 */}
          <Form.Item
            label="Appium Server URL"
            name="AppiumServerUrl"
            rules={[
              { required: true, message: '请输入 Appium Server URL' },
              { max: 500, message: 'URL 最长 500 字符' },
            ]}
            extra="含 scheme，如 http://127.0.0.1:4723"
          >
            <Input placeholder="http://127.0.0.1:4723" maxLength={500} />
          </Form.Item>
          <Form.Item label="Device UDID" name="DeviceUdid" extra="留空 = server 自选空闲设备">
            <Input placeholder="如 emulator-5556" maxLength={100} />
          </Form.Item>
          <Form.Item label="Device Name" name="DeviceName">
            <Input placeholder="如 Pixel_7_API_34" maxLength={100} />
          </Form.Item>
          <Form.Item label="Platform Version" name="PlatformVersion">
            <Input placeholder="如 14" maxLength={50} />
          </Form.Item>
          <Form.Item label="默认 App 包名" name="DefaultAppPackage" extra="被 case 级 StartUrl app://<pkg> 覆盖">
            <Input placeholder="如 com.example.checkout" maxLength={200} />
          </Form.Item>
          <Form.Item
            label="Extra Capabilities JSON"
            name="ExtraCapabilitiesJson"
            rules={[{ validator: validateExtraJson }]}
            extra="可空；JSON object，≤8KB"
          >
            <TextArea rows={4} placeholder='如 {"appium:newCommandTimeout": 300}' />
          </Form.Item>
          <Form.Item label="启用" name="IsActive" valuePropName="checked">
            <Switch />
          </Form.Item>

          {/* ③ 连通性测试（无需先保存，取当前表单值探测） */}
          <div className={styles.testSection}>
            <button
              type="button"
              className={styles.btnSecondary}
              onClick={runDrawerTest}
              disabled={testRunning}
            >
              {testRunning ? '测试中...' : '测试连通性'}
            </button>
            {testRunning && (
              <div className={styles.testResult}>
                <span className={styles.muted}>正在探测 server /status 与 session 占用...</span>
              </div>
            )}
            {!testRunning && testResult && <div className={styles.testResult}>{renderTestState(testResult)}</div>}
            {!testRunning && testError && (
              <div className={styles.testResult}>
                <span className={styles.testFail}>✗ {testError}</span>
              </div>
            )}
          </div>
        </Form>
      </Drawer>
    </div>
  );
};

export default DeviceConfig;
