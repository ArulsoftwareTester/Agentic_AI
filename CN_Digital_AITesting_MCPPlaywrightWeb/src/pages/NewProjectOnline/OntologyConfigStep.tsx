import React, { useEffect, useState } from 'react';
import {
  Alert,
  Button,
  Card,
  Checkbox,
  Collapse,
  Form,
  Input,
  message,
  Progress,
  Radio,
  Select,
  Space,
  Steps,
  Table,
  Tag,
  Tooltip,
  Typography,
  Upload,
} from 'antd';
import {
  ArrowDownOutlined,
  ArrowUpOutlined,
  CheckCircleOutlined,
  CloseOutlined,
  DatabaseOutlined,
  InboxOutlined,
  ProjectOutlined,
  SaveOutlined,
  SettingOutlined,
  ThunderboltOutlined,
} from '@ant-design/icons';
import type {
  AnalyzeTestDataResult,
  CoreFlow,
  EntityDefinition,
  GenerateCasesResult,
  GenerationProfile,
  Ontology,
  PageDependency,
} from '@/api/ontology';
import {
  analyzeTestData,
  generateCasesFromData,
  inferOntology,
  loadOntology,
  saveOntology,
  uploadOntologyDocuments,
} from '@/api/ontology';

const { Paragraph, Text } = Typography;

/**
 * OntologyConfigStep — Step 2 of the 7-step New Project Onboarding flow.
 *
 * Per spec §0 (Ontology Input Design): 4-section guided UI where every field is
 * pre-filled with inferred values; user only confirms or corrects. Designed for
 * 5-10 min user investment (3-5 min if documents uploaded).
 *
 * 4 sub-steps:
 *   2.1 Page Dependencies (reorderable list — drag-to-reorder simulated via up/down)
 *   2.2 Entity Relationships (editable table — name/parent/id_field/label_field)
 *   2.3 Test Data Naming (form + LIVE PREVIEW)
 *   2.4 Core Flows Priority (checkbox + reorderable ranking)
 *
 * Top-level actions:
 *   - "Upload documents (optional)" — feeds inference accuracy (3-5 min mode)
 *   - "Skip" on each step — degrades to inferred defaults (no failure, just less coverage)
 *   - "Save" on final step — POST /api/ontology/save → persists YAML
 *
 * Pre-fill: tries GET /api/ontology/load first; if absent, calls GET /api/ontology/infer.
 */
interface OntologyConfigStepProps {
  /** Project identifier (e.g., oneforma, flow, testing_coworker). */
  project: string;
}

const ONTOLOGY_SUB_STEPS = [
  { title: 'Page Dependencies', description: 'drag-to-reorder graph' },
  { title: 'Entity Relationships', description: 'dropdown + auto-complete' },
  { title: 'Test Data Naming', description: 'live preview' },
  { title: 'Core Flows Priority', description: 'checkbox + drag-to-rank' },
];

const OntologyConfigStep: React.FC<OntologyConfigStepProps> = ({ project }) => {
  const [current, setCurrent] = useState(0);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [inferredSource, setInferredSource] = useState<string>('');
  const [warnings, setWarnings] = useState<string[]>([]);

  // 4 ontology sections (editable in place)
  const [pageDependencies, setPageDependencies] = useState<PageDependency[]>([]);
  const [entities, setEntities] = useState<EntityDefinition[]>([]);
  const [naming, setNaming] = useState<{ prefix: string; unique_strategy: string; format: string }>({
    prefix: 'AutoTest',
    unique_strategy: 'timestamp',
    format: '{prefix}-{timestamp}',
  });
  const [coreFlows, setCoreFlows] = useState<CoreFlow[]>([]);
  // Permission-matrix P0: the persisted matrix reference must survive a save
  // (the inline write_permissions section is stripped by the save API itself).
  const [writePermissionsRef, setWritePermissionsRef] = useState<string | undefined>(undefined);

  // ─── Import Test Data state (spec §6-7: delta case generation) ──────
  const [testDataFiles, setTestDataFiles] = useState<string[]>([]);
  const [analyzing, setAnalyzing] = useState(false);
  const [generating, setGenerating] = useState(false);
  const [analyzeResult, setAnalyzeResult] = useState<AnalyzeTestDataResult | null>(null);
  const [fullRegen, setFullRegen] = useState(false);
  // Generation Profile (spec: generation-profile-ui-selection): scope of the
  // generated case set. Default 'full' preserves legacy behavior.
  const [generationProfile, setGenerationProfile] = useState<GenerationProfile>('full');

  // Load ontology on mount: try load() first, fall back to infer().
  useEffect(() => {
    let cancelled = false;
    (async () => {
      setLoading(true);
      try {
        const loaded = await loadOntology(project);
        if (loaded?.Tag === 1 && loaded?.Data) {
          hydrateFromOntology(loaded.Data, 'load');
        } else {
          // Not yet configured — infer fresh.
          const inferred = await inferOntology(project);
          if (inferred?.Tag === 1 && inferred?.Data) {
            hydrateFromOntology(inferred.Data, inferred?.Message?.includes('fallback') ? 'fallback' : 'infer');
          }
        }
      } catch (err) {
        // Silent: backend may be down — UI still works with empty defaults.
        console.warn('[OntologyConfigStep] load/infer failed, using empty defaults:', err);
        setInferredSource('default');
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [project]);

  const hydrateFromOntology = (data: Ontology, source: string) => {
    setInferredSource(source);
    setWarnings(data?.warnings || []);
    setWritePermissionsRef(data?.write_permissions_ref || undefined);
    setPageDependencies(data?.entity_hierarchy?.page_dependencies || []);
    setEntities(data?.entity_hierarchy?.entities || []);
    if (data?.test_data_naming) {
      setNaming({
        prefix: data.test_data_naming.prefix || 'AutoTest',
        unique_strategy: data.test_data_naming.unique_strategy || 'timestamp',
        format: data.test_data_naming.format || '{prefix}-{timestamp}',
      });
    }
    setCoreFlows(data?.core_flows || []);
  };

  // ─── Upload handler ───────────────────────────────────────────────────
  const handleUpload = async (file: File) => {
    try {
      const result = await uploadOntologyDocuments(project, [file]);
      message.success(`Uploaded ${result.fileCount} file(s). Re-inferring ontology...`);
      // Re-infer with the uploaded documents.
      const inferred = await inferOntology(project);
      if (inferred?.Tag === 1 && inferred?.Data) {
        hydrateFromOntology(inferred.Data, 'infer-with-docs');
        message.success('Ontology re-inferred with uploaded documents.');
      }
    } catch (err: any) {
      message.error(`Upload failed: ${err.message || err}`);
    }
    return false; // prevent antd default upload behavior
  };

  // ─── Import Test Data handlers (spec §6-7) ──────────────────────────
  const handleTestDataUpload = async (file: File) => {
    try {
      const result = await uploadOntologyDocuments(project, [file]);
      if (result?.savedFiles?.length) {
        setTestDataFiles((prev) => [...prev, ...result.savedFiles]);
      } else {
        setTestDataFiles((prev) => [...prev, file.name]);
      }
      message.success(`Uploaded test data file: ${file.name}`);
    } catch (err: any) {
      message.error(`Test data upload failed: ${err.message || err}`);
    }
    return false;
  };

  const handleAnalyze = async () => {
    if (testDataFiles.length === 0) {
      message.warning('Please upload at least one test data file first.');
      return;
    }
    setAnalyzing(true);
    setAnalyzeResult(null);
    try {
      const result = await analyzeTestData(project, testDataFiles);
      setAnalyzeResult(result);
      if (result.relationships.length === 0) {
        message.info('No relationships discovered. Check if Excel sheets use {entity}_id naming.');
      } else {
        message.success(`Discovered ${result.relationships.length} relationship(s).`);
      }
    } catch (err: any) {
      message.error(`Analyze failed: ${err.message || err}`);
    } finally {
      setAnalyzing(false);
    }
  };

  const handleGenerateCases = async () => {
    if (testDataFiles.length === 0) {
      message.warning('Please upload test data files first.');
      return;
    }
    setGenerating(true);
    try {
      const result: GenerateCasesResult = await generateCasesFromData(
        project,
        testDataFiles,
        fullRegen,
        generationProfile,
      );
      message.success(
        `Generated ${result.newCases} new case(s) (${result.preservedCases} existing preserved).`,
      );
      // Navigate to test case list page.
      window.location.href = `/suite?projectId=${encodeURIComponent(project)}`;
    } catch (err: any) {
      message.error(`Generate failed: ${err.message || err}`);
    } finally {
      setGenerating(false);
    }
  };

  // ─── Save handler ────────────────────────────────────────────────────
  const handleSave = async () => {
    setSaving(true);
    try {
      const ontology: Ontology = {
        project,
        entity_hierarchy: {
          page_dependencies: pageDependencies,
          entities,
        },
        test_data_naming: {
          prefix: naming.prefix,
          unique_strategy: naming.unique_strategy as any,
          format: naming.format,
        },
        core_flows: coreFlows,
        // Permission-matrix P0: keep the matrix reference in the YAML — the
        // inline write_permissions section is stripped by saveOntology().
        ...(writePermissionsRef ? { write_permissions_ref: writePermissionsRef } : {}),
      };
      const result = await saveOntology(project, ontology);
      if (result?.Tag === 1) {
        message.success(`Ontology saved: ${result.Message || 'OK'}`);
      } else {
        message.error(result?.Message || 'Save failed');
      }
    } catch (err: any) {
      message.error(`Save failed: ${err.message || err}`);
    } finally {
      setSaving(false);
    }
  };

  // ─── Page Dependencies reorder handlers ──────────────────────────────
  const movePage = (index: number, direction: -1 | 1) => {
    const newIndex = index + direction;
    if (newIndex < 0 || newIndex >= pageDependencies.length) return;
    const next = [...pageDependencies];
    [next[index], next[newIndex]] = [next[newIndex], next[index]];
    setPageDependencies(next);
  };
  const removePage = (index: number) => {
    setPageDependencies(pageDependencies.filter((_, i) => i !== index));
  };
  const addPage = () => {
    setPageDependencies([...pageDependencies, { page: 'new-page', depends_on: [] }]);
  };

  // ─── Entity handlers ─────────────────────────────────────────────────
  const updateEntity = (index: number, field: keyof EntityDefinition, value: string) => {
    const next = [...entities];
    next[index] = { ...next[index], [field]: value };
    setEntities(next);
  };
  const addEntity = () => {
    setEntities([...entities, { name: 'NewEntity', parent: '', id_field: 'Id', label_field: 'Name' }]);
  };
  const removeEntity = (index: number) => {
    setEntities(entities.filter((_, i) => i !== index));
  };

  // ─── Core Flows reorder handlers ─────────────────────────────────────
  const moveFlow = (index: number, direction: -1 | 1) => {
    const newIndex = index + direction;
    if (newIndex < 0 || newIndex >= coreFlows.length) return;
    const next = [...coreFlows];
    [next[index], next[newIndex]] = [next[newIndex], next[index]];
    setCoreFlows(next);
  };
  const toggleFlow = (index: number, checked: boolean) => {
    const next = [...coreFlows];
    if (!next[index]) return;
    // If user checks an unchecked flow, default to P1; unchecking demotes to P5.
    next[index] = {
      ...next[index],
      priority: checked ? 'P1' : 'P5',
      // Use existing pages or empty array.
      pages: next[index].pages || [],
    };
    setCoreFlows(next);
  };
  const updateFlowPriority = (index: number, priority: CoreFlow['priority']) => {
    const next = [...coreFlows];
    next[index] = { ...next[index], priority };
    setCoreFlows(next);
  };

  // ─── Live preview for test data naming ───────────────────────────────
  const computePreview = (): string => {
    const ts = new Date().toISOString().replace(/[-:T]/g, '').slice(0, 14);
    const rand = Math.random().toString(36).slice(2, 8);
    const seq = String(Math.floor(Math.random() * 1000) + 1).padStart(4, '0');
    const substitutions: Record<string, string> = {
      '{prefix}': naming.prefix || 'AutoTest',
      '{timestamp}': ts,
      '{random}': rand,
      '{sequential}': seq,
    };
    return naming.format.replace(/\{\w+\}/g, (m) => substitutions[m] ?? m);
  };

  // ─── Render helpers ──────────────────────────────────────────────────
  const sourceTag = () => {
    if (inferredSource === 'load') return <Tag color="green">Loaded from saved ontology</Tag>;
    if (inferredSource === 'infer') return <Tag color="blue">Pre-filled from inference</Tag>;
    if (inferredSource === 'infer-with-docs')
      return <Tag color="purple">Pre-filled from inference + uploaded docs</Tag>;
    if (inferredSource === 'fallback')
      return <Tag color="orange">Fallback inferred (Python module not available)</Tag>;
    return <Tag>Default values</Tag>;
  };

  // ─── Render ──────────────────────────────────────────────────────────
  if (loading) {
    return (
      <Card loading bordered={false}>
        <Text type="secondary">Loading ontology (try load → fallback to infer)...</Text>
      </Card>
    );
  }

  return (
    <div>
      {/* Top bar: upload docs + source badge */}
      <Space style={{ marginBottom: 12, width: '100%', justifyContent: 'space-between' }}>
        <Space>
          <ProjectOutlined style={{ color: '#0891b2' }} />
          <Text strong>Project:</Text> <Text code>{project}</Text>
          {sourceTag()}
        </Space>
        <Upload
          accept=".md,.docx,.yaml,.yml,.json,.xlsx,.csv,.png,.drawio,.txt"
          beforeUpload={handleUpload}
          showUploadList={false}
          multiple
        >
          <Button icon={<InboxOutlined />}>Upload documents (optional, 3-5 min mode)</Button>
        </Upload>
      </Space>

      {/* Warnings (from fallback inference) */}
      {warnings.length > 0 && (
        <Alert
          type="warning"
          showIcon
          style={{ marginBottom: 12 }}
          message="Inferred ontology is in degraded mode (some fields defaulted)"
          description={
            <ul style={{ margin: 0, paddingLeft: 18 }}>
              {warnings.map((w, i) => (
                <li key={i}>{w}</li>
              ))}
            </ul>
          }
        />
      )}

      {/* Progress bar (0/4 → 4/4) */}
      <Progress
        percent={Math.round(((current + 1) / ONTOLOGY_SUB_STEPS.length) * 100)}
        format={() => `${current + 1}/${ONTOLOGY_SUB_STEPS.length}`}
        style={{ marginBottom: 12 }}
      />

      {/* Steps */}
      <Steps
        size="small"
        current={current}
        onChange={setCurrent}
        items={ONTOLOGY_SUB_STEPS}
        style={{ marginBottom: 16 }}
      />

      {/* ─── Sub-step 2.1: Page Dependencies ─── */}
      {current === 0 && (
        <Card
          title="2.1 Page Dependencies"
          size="small"
          extra={
            <Space>
              <Button size="small" onClick={addPage}>+ Add Page</Button>
              <Button size="small" type="link" onClick={() => setCurrent(1)}>
                Skip →
              </Button>
            </Space>
          }
        >
          <Paragraph type="secondary" style={{ marginBottom: 8 }}>
            Drag-to-reorder dependency graph (e.g., <Text code>[Suite List] → [Suite Detail] → [Case List]</Text>).
            Top-to-bottom order = navigation sequence the case_generator will follow.
          </Paragraph>
          {pageDependencies.length === 0 ? (
            <Alert
              type="info"
              showIcon
              message="No page dependencies inferred. Add them manually, or skip to keep all pages equal-weight."
            />
          ) : (
            <Space direction="vertical" style={{ width: '100%' }}>
              {pageDependencies.map((dep, idx) => (
                <div
                  key={idx}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 8,
                    padding: '6px 8px',
                    border: '1px solid #e8e8e8',
                    borderRadius: 6,
                    background: idx === 0 ? '#f6ffed' : '#fff',
                  }}
                >
                  <Text type="secondary" style={{ width: 24, textAlign: 'center' }}>{idx + 1}.</Text>
                  <Input
                    value={dep.page}
                    onChange={(e) => {
                      const next = [...pageDependencies];
                      next[idx] = { ...next[idx], page: e.target.value };
                      setPageDependencies(next);
                    }}
                    style={{ flex: 1 }}
                  />
                  <Text type="secondary">depends_on:</Text>
                  <Input
                    value={(dep.depends_on || []).join(', ')}
                    placeholder="comma-separated parent pages"
                    onChange={(e) => {
                      const next = [...pageDependencies];
                      next[idx] = {
                        ...next[idx],
                        depends_on: e.target.value
                          .split(',')
                          .map((s) => s.trim())
                          .filter(Boolean),
                      };
                      setPageDependencies(next);
                    }}
                    style={{ flex: 1 }}
                  />
                  <Space size="small">
                    <Button
                      size="small"
                      icon={<ArrowUpOutlined />}
                      disabled={idx === 0}
                      onClick={() => movePage(idx, -1)}
                    />
                    <Button
                      size="small"
                      icon={<ArrowDownOutlined />}
                      disabled={idx === pageDependencies.length - 1}
                      onClick={() => movePage(idx, 1)}
                    />
                    <Button size="small" danger icon={<CloseOutlined />} onClick={() => removePage(idx)} />
                  </Space>
                </div>
              ))}
            </Space>
          )}
          <div style={{ marginTop: 12, textAlign: 'right' }}>
            <Button type="primary" onClick={() => setCurrent(1)}>Next →</Button>
          </div>
        </Card>
      )}

      {/* ─── Sub-step 2.2: Entity Relationships ─── */}
      {current === 1 && (
        <Card
          title="2.2 Entity Relationships"
          size="small"
          extra={
            <Space>
              <Button size="small" onClick={addEntity}>+ Add Entity</Button>
              <Button size="small" type="link" onClick={() => setCurrent(2)}>
                Skip →
              </Button>
            </Space>
          }
        >
          <Paragraph type="secondary" style={{ marginBottom: 8 }}>
            Entity relationships (parent / id_field / label_field). Pre-filled from BLL entities.
            <Text code> e.g., Case (parent: Suite, id_field: CaseId, label_field: CaseName)</Text>.
          </Paragraph>
          <Table
            size="small"
            rowKey={(_, i) => String(i)}
            pagination={false}
            dataSource={entities.map((e, i) => ({ ...e, _key: i }))}
            columns={[
              {
                title: 'Name',
                dataIndex: 'name',
                render: (v: string, _: any, i: number) => (
                  <Input value={v} onChange={(e) => updateEntity(i, 'name', e.target.value)} size="small" />
                ),
              },
              {
                title: 'Parent',
                dataIndex: 'parent',
                render: (v: string, _: any, i: number) => (
                  <Input
                    value={v}
                    placeholder="e.g., Suite"
                    onChange={(e) => updateEntity(i, 'parent', e.target.value)}
                    size="small"
                  />
                ),
              },
              {
                title: 'id_field',
                dataIndex: 'id_field',
                render: (v: string, _: any, i: number) => (
                  <Input
                    value={v}
                    placeholder="e.g., CaseId"
                    onChange={(e) => updateEntity(i, 'id_field', e.target.value)}
                    size="small"
                  />
                ),
              },
              {
                title: 'label_field',
                dataIndex: 'label_field',
                render: (v: string, _: any, i: number) => (
                  <Input
                    value={v}
                    placeholder="e.g., CaseName"
                    onChange={(e) => updateEntity(i, 'label_field', e.target.value)}
                    size="small"
                  />
                ),
              },
              {
                title: '',
                key: 'actions',
                width: 50,
                render: (_: any, __: any, i: number) => (
                  <Button size="small" danger icon={<CloseOutlined />} onClick={() => removeEntity(i)} />
                ),
              },
            ]}
          />
          <div style={{ marginTop: 12, textAlign: 'right' }}>
            <Button onClick={() => setCurrent(0)} style={{ marginRight: 8 }}>← Back</Button>
            <Button type="primary" onClick={() => setCurrent(2)}>Next →</Button>
          </div>
        </Card>
      )}

      {/* ─── Sub-step 2.3: Test Data Naming (LIVE PREVIEW) ─── */}
      {current === 2 && (
        <Card
          title="2.3 Test Data Naming (LIVE PREVIEW)"
          size="small"
          extra={
            <Button size="small" type="link" onClick={() => setCurrent(3)}>
              Skip →
            </Button>
          }
        >
          <Paragraph type="secondary" style={{ marginBottom: 8 }}>
            Naming convention for generated test data. <Text code>{'{prefix}'}</Text>,
            <Text code>{'{timestamp}'}</Text>, <Text code>{'{random}'}</Text>,
            <Text code>{'{sequential}'}</Text> are substituted in real-time.
          </Paragraph>
          <Form layout="vertical" size="small">
            <Form.Item label="Prefix (e.g., AutoTest, TC)">
              <Input
                value={naming.prefix}
                onChange={(e) => setNaming({ ...naming, prefix: e.target.value })}
                placeholder="AutoTest"
              />
            </Form.Item>
            <Form.Item label="Unique Strategy">
              <Select
                value={naming.unique_strategy}
                onChange={(v) => setNaming({ ...naming, unique_strategy: v })}
                options={[
                  { value: 'timestamp', label: 'timestamp — yyyyMMddHHmmss (recommended)' },
                  { value: 'random', label: 'random — 6-char base36' },
                  { value: 'sequential', label: 'sequential — 4-digit zero-padded' },
                ]}
              />
            </Form.Item>
            <Form.Item label="Format (substituted at runtime)">
              <Input
                value={naming.format}
                onChange={(e) => setNaming({ ...naming, format: e.target.value })}
                placeholder="{prefix}-{timestamp}"
              />
            </Form.Item>
          </Form>
          {/* LIVE PREVIEW */}
          <Card
            size="small"
            style={{ background: '#f6ffed', borderColor: '#b7eb8f' }}
            title={
              <Space>
                <CheckCircleOutlined style={{ color: '#389e0d' }} />
                <Text strong>LIVE PREVIEW</Text>
              </Space>
            }
          >
            <Text code style={{ fontSize: 14, fontWeight: 600 }}>
              {computePreview()}
            </Text>
            <br />
            <Text type="secondary" style={{ fontSize: 11 }}>
              This is what your test data will look like. Updates as you type.
            </Text>
          </Card>
          <div style={{ marginTop: 12, textAlign: 'right' }}>
            <Button onClick={() => setCurrent(1)} style={{ marginRight: 8 }}>← Back</Button>
            <Button type="primary" onClick={() => setCurrent(3)}>Next →</Button>
          </div>
        </Card>
      )}

      {/* ─── Sub-step 2.4: Core Flows Priority ─── */}
      {current === 3 && (
        <Card
          title="2.4 Core Flows Priority"
          size="small"
          extra={
            <Button size="small" type="link" onClick={() => setCurrent(4)}>
              Skip →
            </Button>
          }
        >
          <Paragraph type="secondary" style={{ marginBottom: 8 }}>
            Check top-3 most-used flows; drag-to-rank priority (P1 top → P5 bottom).
            Pareto ranking feeds <Text code>gap_aggregator</Text> — P1 flow failures get fixed first.
          </Paragraph>
          {coreFlows.length === 0 ? (
            <Alert
              type="info"
              showIcon
              message="No core flows inferred. All pages treated as equal priority (no Pareto weighting)."
            />
          ) : (
            <Space direction="vertical" style={{ width: '100%' }}>
              {coreFlows.map((flow, idx) => (
                <div
                  key={idx}
                  style={{
                    display: 'flex',
                    alignItems: 'center',
                    gap: 8,
                    padding: '6px 8px',
                    border: '1px solid #e8e8e8',
                    borderRadius: 6,
                    background: flow.priority === 'P1' ? '#fff7e6' : '#fff',
                  }}
                >
                  <Checkbox
                    checked={flow.priority !== 'P5'}
                    onChange={(e) => toggleFlow(idx, e.target.checked)}
                  />
                  <Text strong style={{ flex: 1 }}>
                    {flow.name}
                  </Text>
                  <Text type="secondary">{(flow.pages || []).length} pages</Text>
                  <Select
                    size="small"
                    value={flow.priority}
                    onChange={(v) => updateFlowPriority(idx, v as CoreFlow['priority'])}
                    style={{ width: 70 }}
                    options={[
                      { value: 'P1', label: 'P1' },
                      { value: 'P2', label: 'P2' },
                      { value: 'P3', label: 'P3' },
                      { value: 'P4', label: 'P4' },
                      { value: 'P5', label: 'P5' },
                    ]}
                  />
                  <Space size="small">
                    <Button
                      size="small"
                      icon={<ArrowUpOutlined />}
                      disabled={idx === 0}
                      onClick={() => moveFlow(idx, -1)}
                    />
                    <Button
                      size="small"
                      icon={<ArrowDownOutlined />}
                      disabled={idx === coreFlows.length - 1}
                      onClick={() => moveFlow(idx, 1)}
                    />
                  </Space>
                </div>
              ))}
            </Space>
          )}
          <div style={{ marginTop: 16, textAlign: 'right' }}>
            <Button onClick={() => setCurrent(2)} style={{ marginRight: 8 }}>← Back</Button>
            <Button type="primary" icon={<SaveOutlined />} loading={saving} onClick={handleSave}>
              Save Ontology
            </Button>
          </div>
        </Card>
      )}

      {/* ─── Import Test Data (spec §6-7: delta case generation) ─── */}
      <Card
        title={
          <Space>
            <DatabaseOutlined style={{ color: '#0891b2' }} />
            <span>Import Test Data</span>
            <Tag color="blue">xlsx</Tag>
            <Tag color="purple">docx</Tag>
            <Tag>csv</Tag>
          </Space>
        }
        size="small"
        style={{ marginTop: 16, borderColor: '#0891b2' }}
      >
        <Paragraph type="secondary" style={{ marginBottom: 8 }}>
          Upload Excel/Word test-data files. The system discovers foreign-key relationships
          (e.g., <Text code>Project.Id → Suite.ProjectId</Text>) and generates targeted test
          cases using <Text strong>actual data values</Text> — not generic placeholders.
          Default mode = <Text strong>auto-detect</Text> (first time = full; subsequent uploads
          = delta, only new entities generate cases; existing cases preserved with run history).
        </Paragraph>

        {/* Upload + Analyze row */}
        <Space style={{ marginBottom: 12, width: '100%' }}>
          <Upload
            accept=".xlsx,.docx,.csv"
            beforeUpload={handleTestDataUpload}
            showUploadList
            multiple
          >
            <Button icon={<InboxOutlined />}>Upload Test Data (.xlsx / .docx / .csv)</Button>
          </Upload>
          <Button
            icon={<DatabaseOutlined />}
            loading={analyzing}
            onClick={handleAnalyze}
            disabled={testDataFiles.length === 0}
          >
            Analyze Relationships
          </Button>
        </Space>

        {/* Uploaded files list */}
        {testDataFiles.length > 0 && (
          <div style={{ marginBottom: 12 }}>
            <Text type="secondary">Uploaded files:</Text>{' '}
            {testDataFiles.map((f, i) => (
              <Tag key={i} closable onClose={() => setTestDataFiles(testDataFiles.filter((_, idx) => idx !== i))}>
                {f}
              </Tag>
            ))}
          </div>
        )}

        {/* Discovered Relationships panel */}
        {analyzeResult && (
          <Card
            size="small"
            style={{ background: '#f0f5ff', borderColor: '#adc6ff', marginBottom: 12 }}
            title={
              <Space>
                <CheckCircleOutlined style={{ color: '#2f54eb' }} />
                <Text strong>Discovered Relationships</Text>
              </Space>
            }
          >
            {analyzeResult.relationships.length === 0 ? (
              <Text type="secondary">No FK relationships found. Ensure sheets use {`{entity}_id`} naming.</Text>
            ) : (
              <Space direction="vertical" style={{ width: '100%' }} size="small">
                {analyzeResult.relationships.map((rel, i) => (
                  <div key={i} style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                    <Tag color="green">{rel.pk_entity}.{rel.pk_column}</Tag>
                    <Text type="secondary">→</Text>
                    <Tag color="orange">{rel.fk_entity}.{rel.fk_column}</Tag>
                    <Tag color={rel.verified ? 'blue' : 'default'}>
                      {rel.verified ? 'verified' : 'naming-only'}
                    </Tag>
                    <Text type="secondary" style={{ fontSize: 11 }}>
                      confidence: {(rel.confidence * 100).toFixed(0)}%
                    </Text>
                  </div>
                ))}
              </Space>
            )}
            {Object.keys(analyzeResult.dataInstances || {}).length > 0 && (
              <div style={{ marginTop: 8, paddingTop: 8, borderTop: '1px dashed #d9d9d9' }}>
                <Text type="secondary" strong>Data instances:</Text>{' '}
                {Object.entries(analyzeResult.dataInstances).map(([entity, count]) => (
                  <Tag key={entity}>
                    {entity}: {count} rows
                  </Tag>
                ))}
              </div>
            )}
          </Card>
        )}

        {/* Advanced settings (collapsed by default — spec §"Force full regeneration") */}
        <Collapse
          ghost
          style={{ marginBottom: 8 }}
          items={[{
            key: 'advanced',
            label: (
              <Space>
                <SettingOutlined />
                <Text type="secondary">Advanced settings</Text>
              </Space>
            ),
            children: (
              <>
                <Tooltip title="ON: regenerate ALL cases, clears existing run history. OFF (default): auto-detect mode — only new/changed entities generate cases.">
                  <Checkbox checked={fullRegen} onChange={(e) => setFullRegen(e.target.checked)}>
                    Force Full Regeneration
                  </Checkbox>
                </Tooltip>
                {/* Generation Profile (spec: generation-profile-ui-selection) */}
                <div style={{ marginTop: 12 }}>
                  <Text type="secondary" style={{ fontSize: 12, display: 'block', marginBottom: 6 }}>
                    Generation Profile (生成配置) — case complexity scope
                  </Text>
                  <Radio.Group
                    value={generationProfile}
                    onChange={(e) => setGenerationProfile(e.target.value as GenerationProfile)}
                  >
                    <Space direction="vertical" size={4}>
                      <Radio value="debug">
                        <Tooltip title="Simple single-page cases only — for the new-project debugging phase. 仅生成简单单页用例，适用于新项目调试阶段。">
                          Debug (调试)
                        </Tooltip>
                      </Radio>
                      <Radio value="standard">
                        <Tooltip title="Rule-based full coverage, no LLM augmentation. 规则全量覆盖，不使用 LLM 增强。">
                          Standard (标准)
                        </Tooltip>
                      </Radio>
                      <Radio value="full">
                        <Tooltip title="All scenarios incl. cross-page journeys + LLM augmentation (default). 全部场景（含跨页用户旅程 + LLM 增强），默认。">
                          Full (完整)
                        </Tooltip>
                      </Radio>
                    </Space>
                  </Radio.Group>
                </div>
              </>
            ),
          }]}
        />

        {/* Generate button — label is dynamic based on fullRegen */}
        <Button
          type="primary"
          icon={<ThunderboltOutlined />}
          loading={generating}
          onClick={handleGenerateCases}
          disabled={testDataFiles.length === 0}
          block
          size="large"
        >
          {fullRegen ? 'Generate All Cases (Full Regeneration)' : 'Generate Cases from Data'}
        </Button>
        <Text type="secondary" style={{ fontSize: 11, display: 'block', marginTop: 4, textAlign: 'center' }}>
          {fullRegen
            ? 'Full mode: regenerates ALL cases, clears existing run history.'
            : 'Auto-detect: first time = full generation; subsequent uploads = delta (new entities only, existing preserved).'}
        </Text>
      </Card>
    </div>
  );
};

export default OntologyConfigStep;
