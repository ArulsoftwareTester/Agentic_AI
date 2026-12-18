import React, { useState, useEffect, useMemo } from 'react';
import { Modal, Input, Button, message, Tag } from 'antd';
import {
  getElementAlias,
  createOrUpdateElementAlias,
  smartMatchElementAlias,
  type ElementAliasDictionaryEntity,
  type ElementAliasSmartMatchParam,
} from '@/api/elementAliasApi';
import styles from './index.module.less';

const { TextArea } = Input;

interface IProps {
  visible: boolean;
  projectId: string;
  editId?: string | null; // null=新建, string=编辑
  onCancel: () => void;
  onSuccess: () => void;
}

/**
 * ElementAliasDialog — 元素别名字典编辑/查看弹窗 (P2)
 *
 * 功能：
 *   1. 人工录入/编辑 EAD 记录（IsManual=1，高置信度）
 *   2. 输入 Alias 时实时调用 SmartMatch 接口，提示已有候选 (P2.5)
 *   3. 查看模式：editId 存在但只读
 */
const ElementAliasDialog: React.FC<IProps> = ({
  visible,
  projectId,
  editId,
  onCancel,
  onSuccess,
}) => {
  const [loading, setLoading] = useState(false);
  const [form, setForm] = useState<ElementAliasDictionaryEntity>({
    ProjectId: projectId,
    Alias: '',
    ActualLabel: '',
    Context: '',
    DomSignature: '',
    Remark: '',
  });
  const [smartMatches, setSmartMatches] = useState<ElementAliasDictionaryEntity[]>([]);
  const [smartMatchLoading, setSmartMatchLoading] = useState(false);

  const isView = useMemo(() => {
    // 查看模式：editId 存在且 visible 但无编辑权限（简化：暂不区分，统一可编辑）
    return false;
  }, []);

  // 加载编辑数据
  useEffect(() => {
    if (!visible) return;
    if (editId) {
      getElementAlias(editId).then((res: any) => {
        if (res?.Tag === 1 && res?.Data) {
          setForm({
            ...res.Data,
            ProjectId: projectId,
          });
        }
      });
    } else {
      setForm({
        ProjectId: projectId,
        Alias: '',
        ActualLabel: '',
        Context: '',
        DomSignature: '',
        Remark: '',
      });
    }
    setSmartMatches([]);
  }, [visible, editId, projectId]);

  // SmartMatch 实时建议（P2.5）：Alias 输入变化时触发
  useEffect(() => {
    if (!visible || !form.Alias || form.Alias.length < 2) {
      setSmartMatches([]);
      return;
    }
    const timer = setTimeout(() => {
      setSmartMatchLoading(true);
      const param: ElementAliasSmartMatchParam = {
        ProjectId: projectId,
        Alias: form.Alias,
        Context: form.Context,
      };
      smartMatchElementAlias(param)
        .then((res: any) => {
          if (res?.Tag === 1 && Array.isArray(res.Data)) {
            // 过滤掉当前编辑的记录
            setSmartMatches(res.Data.filter((m: any) => m.Id !== editId));
          } else {
            setSmartMatches([]);
          }
        })
        .catch(() => setSmartMatches([]))
        .finally(() => setSmartMatchLoading(false));
    }, 400); // 防抖 400ms
    return () => clearTimeout(timer);
  }, [form.Alias, form.Context, visible, projectId, editId]);

  const handleSave = async () => {
    if (!form.Alias?.trim()) {
      message.warning('Alias 不能为空');
      return;
    }
    if (!form.ActualLabel?.trim()) {
      message.warning('ActualLabel 不能为空');
      return;
    }
    setLoading(true);
    try {
      const res: any = await createOrUpdateElementAlias({
        ...form,
        ProjectId: projectId,
      });
      if (res?.Tag === 1) {
        message.success(res.Message || '保存成功');
        onSuccess();
      } else {
        message.error(res?.Message || '保存失败');
      }
    } catch (e: any) {
      message.error(e?.message || '保存异常');
    } finally {
      setLoading(false);
    }
  };

  const applyMatch = (m: ElementAliasDictionaryEntity) => {
    setForm((prev) => ({
      ...prev,
      Alias: m.Alias,
      ActualLabel: m.ActualLabel,
      Context: m.Context || '',
      DomSignature: m.DomSignature || '',
    }));
    setSmartMatches([]);
  };

  return (
    <Modal
      title={editId ? '编辑元素别名' : '新增元素别名'}
      open={visible}
      onCancel={onCancel}
      width={560}
      footer={null}
      destroyOnHidden
      className={styles.elementAliasDialog}
    >
      <div className={styles.formRow}>
        <div className={styles.formLabel}>
          Alias（测试人员输入的术语）<span className={styles.required}>*</span>
        </div>
        <Input
          value={form.Alias}
          onChange={(e) => setForm({ ...form, Alias: e.target.value })}
          placeholder="例如：Templates"
          disabled={isView}
        />
      </div>

      {/* P2.5: SmartMatch 实时建议 */}
      <div className={styles.smartMatchHint}>
        {smartMatchLoading && '正在检索已有映射...'}
        {!smartMatchLoading && smartMatches.length > 0 && (
          <>
            <span>已有相似映射（点击应用）：</span>
            {smartMatches.slice(0, 3).map((m) => (
              <span
                key={m.Id}
                className={styles.matchItem}
                onClick={() => applyMatch(m)}
                title={`ActualLabel: ${m.ActualLabel}`}
              >
                {m.Alias} → {m.ActualLabel}
              </span>
            ))}
          </>
        )}
        {!smartMatchLoading && smartMatches.length === 0 && form.Alias && form.Alias.length >= 2 && (
          <span>无相似映射，可新建</span>
        )}
      </div>

      <div className={styles.formRow}>
        <div className={styles.formLabel}>
          ActualLabel（实际 UI 标签）<span className={styles.required}>*</span>
        </div>
        <Input
          value={form.ActualLabel}
          onChange={(e) => setForm({ ...form, ActualLabel: e.target.value })}
          placeholder="例如：Select profile type"
          disabled={isView}
        />
      </div>

      <div className={styles.formRow}>
        <div className={styles.formLabel}>Context（上下文，如 Blade 名称，可空）</div>
        <Input
          value={form.Context}
          onChange={(e) => setForm({ ...form, Context: e.target.value })}
          placeholder="例如：Create profile blade"
          disabled={isView}
        />
      </div>

      <div className={styles.formRow}>
        <div className={styles.formLabel}>DomSignature（DOM 签名，JSON，可空）</div>
        <TextArea
          value={form.DomSignature}
          onChange={(e) => setForm({ ...form, DomSignature: e.target.value })}
          placeholder='{"role":"combobox","classes":"ms-Dropdown","aria_pattern":"aria-labelledby,aria-controls"}'
          rows={2}
          disabled={isView}
        />
      </div>

      <div className={styles.formRow}>
        <div className={styles.formLabel}>Remark（备注）</div>
        <Input
          value={form.Remark}
          onChange={(e) => setForm({ ...form, Remark: e.target.value })}
          placeholder="可选备注"
          disabled={isView}
        />
      </div>

      {/* 统计信息（仅编辑时显示） */}
      {editId && (
        <div className={styles.statsRow}>
          <div className={styles.statItem}>命中: <span>{form.HitCount ?? 0}</span></div>
          <div className={styles.statItem}>成功: <span>{form.SuccessCount ?? 0}</span></div>
          <div className={styles.statItem}>失败: <span>{form.FailureCount ?? 0}</span></div>
          <div className={styles.statItem}>
            来源: <span>{form.Source === 'manual' ? '人工录入' : form.Source === 'auto_learn' ? '自动学习' : (form.Source || '-')}</span>
          </div>
          <div className={styles.statItem}>
            类型: <span>{form.IsManual === 1 ? <Tag color="green">高置信</Tag> : <Tag color="orange">待验证</Tag>}</span>
          </div>
        </div>
      )}

      <div className={styles.footer}>
        <Button onClick={onCancel}>取消</Button>
        <Button type="primary" loading={loading} onClick={handleSave}>
          保存
        </Button>
      </div>
    </Modal>
  );
};

export default ElementAliasDialog;
