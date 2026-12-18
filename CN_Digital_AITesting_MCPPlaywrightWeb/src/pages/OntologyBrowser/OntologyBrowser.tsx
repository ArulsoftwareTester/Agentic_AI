import React, { useEffect, useState, useMemo } from 'react';
import { useSearchParams } from 'react-router-dom';
import {
  Alert,
  Button,
  Card,
  Col,
  Empty,
  message,
  Row,
  Select,
  Space,
  Spin,
  Statistic,
  Table,
  Tabs,
  Tag,
  Typography,
  type TableProps,
} from 'antd';
import {
  ApartmentOutlined,
  AppstoreOutlined,
  ArrowLeftOutlined,
  BookOutlined,
  CloudUploadOutlined,
  DatabaseOutlined,
  EditOutlined,
  FileTextOutlined,
  HeartOutlined,
  LockOutlined,
  NodeIndexOutlined,
  ProjectOutlined,
  QuestionCircleOutlined,
  ReloadOutlined,
  ShareAltOutlined,
  TableOutlined,
  ThunderboltOutlined,
} from '@ant-design/icons';
import type {
  CoreFlow,
  CrossObjectFlow,
  EntityDefinition,
  Ontology,
  Triple,
} from '@/api/ontology';
import {
  getOntologyRawYaml,
  getOntologyTriples,
  inferOntology,
  loadOntology,
  uploadOntologyDocuments,
} from '@/api/ontology';
import { getLibraryTable, getProjectList } from '@/api/projectApi';
import { getProjectIdFromUrlOrStorage } from '@/utils/routeContext';
import OntologyConfigStep from '@/pages/NewProjectOnline/OntologyConfigStep';
// P-OntologyMerge: Terminology CRUD is embedded as the "Glossary" tab so the
// legacy /terminology top-level entry can be removed. Terminology accepts an
// optional projectId prop (falls back to localStorage when used standalone).
import Terminology from '@/pages/Terminology/Terminology';
// CQ Inventory embedded as a tab (parallel to Core Flows / Entities).
// Spec: harness-runtime-executability-precheck §15.3 + §15.4 (Task 33).
import CqInventory from '@/pages/CqInventory/CqInventory';
import OntologyGraph from './OntologyGraph';
// Task 6 (harness-pipeline-deep-audit-and-clean-restart): read-only modal that
// documents the 4-layer entity classification standard (heuristic → LLM →
// override → cache). Opened via the "Entity Classification Standard" button in
// the OntologyBrowser header.
import EntityClassificationStandardModal from './EntityClassificationStandardModal';
// reflect-ontology-ai-first-dimensions: Health evaluation report + element-level
// registry tabs (the tab registration below was merged before these imports landed).
import OntologyHealthTab from './health/OntologyHealthTab';
import ElementsTab from './elements/ElementsTab';
// Permission-matrix P0: write-permission display layer (health card / badges /
// matrix tab + pure matching helpers). Read-only — never a gate input here.
import PermissionHealthCard from './components/PermissionHealthCard';
import PermissionMatrixTab from './components/PermissionMatrixTab';
import { FlowVerdictBadge, PermissionBadgeWithEvidence } from './components/PermissionBadge';
import {
  findMatrixPage,
  matchCasesByPage,
  matchCrossFlowVerdict,
  matchEntityPageStates,
  matchFlowVerdict,
  type LinkedCase,
} from './components/permissionUtils';

const { Paragraph, Text, Title } = Typography;

/**
 * OntologyBrowser — standalone ontology configuration + browsing page.
 *
 * Route: /wizard/ontology?project={name}
 *
 * This page decouples OntologyConfigStep from the NewProjectOnline wizard,
 * making it accessible standalone. It provides a closed-loop browsing UI
 * where users can SEE the generated ontology content:
 *   - Overview tab: stats (entity count, triple count, core flow count)
 *   - Entities tab: object/entity table
 *   - Triples tab: subject-predicate-object relationship table
 *   - Graph tab: SVG knowledge graph visualization
 *   - YAML tab: raw ontology.yaml file content
 *   - Edit tab: full OntologyConfigStep editor (inline)
 *
 * Inspired by jingw2/nano-ontoprompt: Entity/Relation/Triple visualization.
 * Extended with source-code + *.md analysis (our infer_ontology_with_documents).
 *
 * Future: this page will be embedded into the unified /wizard flow.
 */

// Known default projects (fallback when project list API fails).
// P-OntologyMerge: id "0" = not resolvable, terminology tab will fall back
// to the global localStorage project selector in that case.
const DEFAULT_PROJECTS: { id: string; name: string }[] = [
  { id: '0', name: 'testing_coworker' },
  { id: '0', name: 'oneforma' },
  { id: '0', name: 'flow' },
  { id: '0', name: 'ups' },
  { id: '0', name: 'centrifuge_pricing' },
  { id: '0', name: 'intune' },
];

const PREDICATE_COLORS: Record<string, string> = {
  has_parent: 'blue',
  depends_on: 'green',
  navigates_to: 'purple',
  owns: 'orange',
  contains: 'orange',
  references: 'default',
  has_many: 'default',
  belongs_to: 'magenta',
};

const OntologyBrowser: React.FC = () => {
  const [searchParams, setSearchParams] = useSearchParams();
  const urlProject = searchParams.get('project') || '';

  // Isolation fix: start empty — the project is resolved from the globally
  // selected project (URL ?projectId= / localStorage selectedProject) once the
  // project list loads, instead of always defaulting to DEFAULT_PROJECTS[0].
  // Deep links (?project={name}) still win over the global selection.
  const [project, setProject] = useState<string>(urlProject || '');
  const [projectOptions, setProjectOptions] = useState<{ id: string; name: string }[]>(DEFAULT_PROJECTS);

  const [loading, setLoading] = useState(false);
  const [inferring, setInferring] = useState(false);
  const [ontology, setOntology] = useState<Ontology | null>(null);
  const [ontologySource, setOntologySource] = useState<string>(''); // 'load' | 'infer' | 'fallback' | 'missing'
  const [triples, setTriples] = useState<Triple[]>([]);
  const [rawYaml, setRawYaml] = useState<string>('');
  const [activeTab, setActiveTab] = useState('overview');
  // Task 6: visibility state for the entity classification standard modal.
  const [classificationModalOpen, setClassificationModalOpen] = useState(false);

  // Load project list for the selector.
  useEffect(() => {
    (async () => {
      try {
        const res = await getProjectList();
        const data = (res as any)?.Data || (res as any)?.data?.Data;
        if (Array.isArray(data) && data.length > 0) {
          // P-OntologyMerge: capture both Id and Name so the Glossary tab
          // can pass a real projectId to the embedded Terminology component.
          const projects = data
            .map((p: any) => ({
              id: String(p.Id ?? p.id ?? '0'),
              name: String(p.Name || p.name || p.ProjectName || p.projectName || ''),
            }))
            .filter((p: { id: string; name: string }) => p.name);
          if (projects.length > 0) {
            setProjectOptions(projects);
            // Isolation fix: default to the globally selected project. Order:
            // URL ?project= (deep link) > project matching URL ?projectId= /
            // localStorage selectedProject > first listed project.
            if (!urlProject) {
              const selectedId = getProjectIdFromUrlOrStorage(window.location.search);
              const matched = selectedId
                ? projects.find((p: { id: string; name: string }) => p.id === selectedId)
                : null;
              const fallbackName = matched?.name || projects[0].name;
              setProject((prev) => prev || fallbackName);
            }
          }
        }
      } catch {
        // Fallback to defaults — silently. Keep the page functional when the
        // project list is unavailable (same resilience as before the fix).
        setProject((prev) => prev || DEFAULT_PROJECTS[0].name);
      }
    })();
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // Sync URL when project changes.
  useEffect(() => {
    if (project && project !== urlProject) {
      setSearchParams({ project }, { replace: true });
    }
  }, [project]); // eslint-disable-line react-hooks/exhaustive-deps

  // Load ontology + triples + raw YAML when project changes.
  const loadAll = async (projectName: string) => {
    if (!projectName) return;
    setLoading(true);
    try {
      // 1. Try load first; fall back to infer.
      const loaded = await loadOntology(projectName);
      let onto: Ontology | null = null;
      let source = '';

      if (loaded?.Tag === 1 && loaded?.Data) {
        onto = loaded.Data as Ontology;
        source = 'load';
      } else {
        // Not configured — infer fresh.
        const inferred = await inferOntology(projectName);
        if (inferred?.Tag === 1 && inferred?.Data) {
          onto = inferred.Data as Ontology;
          source = inferred?.Message?.includes('fallback') ? 'fallback' : 'infer';
        }
      }

      setOntology(onto);
      setOntologySource(source || 'missing');

      // 2. Load triples (independent try-catch — must not clobber ontology state).
      try {
        const triplesData = await getOntologyTriples(projectName);
        setTriples(triplesData);
      } catch (triplesErr: any) {
        console.warn('[OntologyBrowser] triples load failed (non-fatal):', triplesErr?.message);
        setTriples([]);
      }

      // 3. Load raw YAML (independent try-catch — must not clobber ontology state).
      try {
        const yamlText = await getOntologyRawYaml(projectName);
        setRawYaml(yamlText);
      } catch (yamlErr: any) {
        console.warn('[OntologyBrowser] raw YAML load failed (non-fatal):', yamlErr?.message);
        setRawYaml('');
      }
    } catch (err: any) {
      message.error(`Load failed: ${err.message || err}`);
      setOntology(null);
      setOntologySource('missing');
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    loadAll(project);
  }, [project]); // eslint-disable-line react-hooks/exhaustive-deps

  // Re-infer ontology.
  const handleInfer = async () => {
    setInferring(true);
    try {
      const inferred = await inferOntology(project);
      if (inferred?.Tag === 1 && inferred?.Data) {
        setOntology(inferred.Data as Ontology);
        setOntologySource(inferred?.Message?.includes('fallback') ? 'fallback' : 'infer');
        message.success('Ontology re-inferred from source code.');
        // Refresh triples too — inferred ontology may have different relationships.
        const triplesData = await getOntologyTriples(project);
        setTriples(triplesData);
      } else {
        message.error(inferred?.Message || 'Infer failed');
      }
    } catch (err: any) {
      message.error(`Infer failed: ${err.message || err}`);
    } finally {
      setInferring(false);
    }
  };

  // Upload documents handler.
  const handleUpload = async (file: File) => {
    try {
      const result = await uploadOntologyDocuments(project, [file]);
      message.success(`Uploaded ${result.fileCount} file(s). Re-inferring...`);
      await handleInfer();
    } catch (err: any) {
      message.error(`Upload failed: ${err.message || err}`);
    }
    return false; // prevent antd default upload
  };

  // Derived stats.
  const stats = useMemo(() => {
    const entities = ontology?.entity_hierarchy?.entities || [];
    const pageDeps = ontology?.entity_hierarchy?.page_dependencies || [];
    const flows = ontology?.core_flows || [];
    const crossFlows = ontology?.cross_object_flows || [];
    return {
      entityCount: entities.length,
      pageDepCount: pageDeps.length,
      flowCount: flows.length,
      crossFlowCount: crossFlows.length,
      tripleCount: triples.length,
    };
  }, [ontology, triples]);

  // P-OntologyMerge: resolve the real project Id for the current project name
  // so the Glossary tab can pass it to the embedded Terminology component.
  // Falls back to '0' (Terminology will then use the global localStorage selector).
  const currentProjectId = useMemo(() => {
    const found = projectOptions.find((p) => p.name === project);
    return found?.id || '0';
  }, [projectOptions, project]);

  // Permission-matrix P0: shorthand for the inline write_permissions section.
  // Absent for projects without a mounted matrix → every permission UI hides.
  const wp = ontology?.write_permissions;

  // Permission-matrix P0: project case list (fetched ONCE) for the Core Flows
  // tab's flow → case linking (cases matched client-side by page/module).
  const [projectCases, setProjectCases] = useState<LinkedCase[] | null>(null);

  useEffect(() => {
    // Linking needs both a mounted matrix and a resolvable project id
    // ('0' = unresolved in this project selector).
    if (!wp || !currentProjectId || currentProjectId === '0') {
      setProjectCases(null);
      return;
    }
    let cancelled = false;
    (async () => {
      try {
        const res: any = await getLibraryTable({
          projectId: currentProjectId,
          pageIndex: 1,
          pageSize: 1000,
        });
        const payload = res?.data ?? res;
        const rows = Array.isArray(payload)
          ? payload
          : Array.isArray(payload?.Data)
            ? payload.Data
            : [];
        if (!cancelled) {
          setProjectCases(
            rows.map((r: any) => ({
              id: String(r?.TestId ?? r?.Id ?? ''),
              name: String(r?.TestName ?? r?.Name ?? ''),
              module: String(r?.Module ?? ''),
            })),
          );
        }
      } catch {
        // Case linking is best-effort display — never fail the page.
        if (!cancelled) setProjectCases([]);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [wp, currentProjectId]);

  const sourceBadge = () => {
    if (ontologySource === 'load') return <Tag color="green">Saved ontology loaded</Tag>;
    if (ontologySource === 'infer') return <Tag color="blue">Inferred from source</Tag>;
    if (ontologySource === 'fallback') return <Tag color="orange">Fallback (Python not available)</Tag>;
    return <Tag color="red">Not configured</Tag>;
  };

  const entityColumns = [
    { title: 'Name', dataIndex: 'name', key: 'name', render: (v: string) => <Text strong>{v}</Text> },
    { title: 'Parent', dataIndex: 'parent', key: 'parent', render: (v?: string) => v ? <Tag color="blue">{v}</Tag> : <Text type="secondary">—</Text> },
    { title: 'ID Field', dataIndex: 'id_field', key: 'id_field', render: (v?: string) => <Text code>{v || 'Id'}</Text> },
    { title: 'Label Field', dataIndex: 'label_field', key: 'label_field', render: (v?: string) => <Text code>{v || 'Name'}</Text> },
    // Permission P0: per-page capability badge from the entity's own page refs
    // (case-insensitive match against matrix pages; unmatched → unknown).
    // Click a badge to expand the probe evidence. Column hidden without a matrix.
    ...(wp
      ? [
          {
            title: 'Permission',
            key: 'permission',
            render: (_: unknown, record: EntityDefinition) => {
              const states = matchEntityPageStates(record.pages, wp?.pages);
              return (
                <Space size={4} wrap>
                  {states.map((s, i) => (
                    <PermissionBadgeWithEvidence
                      key={`${s.pageName}-${i}`}
                      pageName={s.pageName}
                      state={s.state}
                      evidence={s.evidence}
                    />
                  ))}
                </Space>
              );
            },
          },
        ]
      : []),
  ];

  const tripleColumns = [
    {
      title: 'Subject',
      dataIndex: 'subject',
      key: 'subject',
      render: (v: string) => <Text strong>{v}</Text>,
    },
    {
      title: 'Predicate',
      dataIndex: 'predicate',
      key: 'predicate',
      render: (v: string) => <Tag color={PREDICATE_COLORS[v] || 'default'}>{v}</Tag>,
    },
    {
      title: 'Object',
      dataIndex: 'object',
      key: 'object',
      render: (v: string) => <Text strong>{v}</Text>,
    },
    {
      title: 'Attributes',
      dataIndex: 'attributes',
      key: 'attributes',
      render: (v?: Record<string, unknown>) => {
        if (!v || Object.keys(v).length === 0) return <Text type="secondary">—</Text>;
        return (
          <Space size={4} wrap>
            {Object.entries(v).map(([k, val]) => (
              <Tag key={k} style={{ fontSize: 11 }}>
                {k}: {String(val)}
              </Tag>
            ))}
          </Space>
        );
      },
    },
  ];

  // G1/G6: Priority color mapping for Core Flows (P1=red critical → P5=gray low)
  const PRIORITY_COLORS: Record<string, string> = {
    P1: 'red',
    P2: 'orange',
    P3: 'gold',
    P4: 'blue',
    P5: 'default',
  };

  const coreFlowColumns = [
    {
      title: 'Priority',
      dataIndex: 'priority',
      key: 'priority',
      width: 90,
      render: (v: string) => <Tag color={PRIORITY_COLORS[v] || 'default'}>{v}</Tag>,
    },
    {
      title: 'Flow Name',
      dataIndex: 'name',
      key: 'name',
      render: (v: string) => <Text strong>{v}</Text>,
    },
    {
      title: 'Pages',
      dataIndex: 'pages',
      key: 'pages',
      render: (pages: string[]) => (
        <Space size={[4, 4]} wrap>
          {(pages || []).map((p, i) => (
            <Tag key={i} color="purple" style={{ fontSize: 11 }}>{p}</Tag>
          ))}
        </Space>
      ),
    },
    // Permission P0: derived write verdict for this flow (denied_403/noop/
    // unknown/allowed; "n/a" hides). Column hidden without a matrix.
    ...(wp
      ? [
          {
            title: 'Permission',
            key: 'permission',
            width: 170,
            render: (_: unknown, record: CoreFlow) => {
              const entry = matchFlowVerdict(wp, record);
              return entry ? (
                <FlowVerdictBadge verdict={entry.verdict} />
              ) : (
                <Text type="secondary">—</Text>
              );
            },
          },
        ]
      : []),
  ];

  // Permission P0: core-flow row expansion — gate-drop reason (with probe
  // evidence) for blocked write flows + page-linked case list/count.
  const renderCoreFlowExpansion = (record: CoreFlow) => {
    const entry = matchFlowVerdict(wp, record);
    const pageNames = [...(record.pages || [])];
    if (entry?.page && !pageNames.includes(entry.page)) {
      pageNames.unshift(entry.page);
    }
    const evidence = entry ? findMatrixPage(wp, entry.page) : undefined;
    const linked = matchCasesByPage(projectCases || [], pageNames);
    return (
      <Space direction="vertical" size={8} style={{ width: '100%' }}>
        {entry && (entry.verdict === 'denied_403' || entry.verdict === 'noop') && (
          <Alert
            type={entry.verdict === 'denied_403' ? 'error' : 'warning'}
            showIcon
            message={
              entry.verdict === 'denied_403'
                ? 'Write blocked — account is 403 read-only on this page'
                : 'Write is a silent no-op — request succeeds but no data changes (product defect)'
            }
            description={
              <Space direction="vertical" size={2}>
                <Text type="secondary" style={{ fontSize: 12 }}>
                  Page: <Text code style={{ fontSize: 11 }}>{entry.page || '—'}</Text>
                  {' · '}Capability:{' '}
                  <Text code style={{ fontSize: 11 }}>{entry.capability || 'unknown'}</Text>
                  {' · '}Action:{' '}
                  <Text code style={{ fontSize: 11 }}>{entry.action || '—'}</Text>
                </Text>
                {evidence?.evidence?.artifact && (
                  <Text type="secondary" style={{ fontSize: 12 }}>
                    Evidence:{' '}
                    <Text code style={{ fontSize: 11 }}>{evidence.evidence.artifact}</Text>
                    {evidence.evidence?.timestamp
                      ? ` · ${evidence.evidence.timestamp}`
                      : ''}
                  </Text>
                )}
                {entry.notes && (
                  <Text type="secondary" style={{ fontSize: 12 }}>Notes: {entry.notes}</Text>
                )}
              </Space>
            }
          />
        )}
        <div>
          <Text strong style={{ fontSize: 12 }}>
            Linked cases{pageNames.length > 0 ? ` (page: ${pageNames.join(', ')})` : ''}
          </Text>
          <div style={{ marginTop: 4 }}>
            {linked.length > 0 ? (
              <Space direction="vertical" size={2}>
                {linked.slice(0, 10).map((c, i) => (
                  <Text key={`${c.id}-${i}`} style={{ fontSize: 12 }}>
                    <Tag color="cyan" style={{ fontSize: 11 }}>{c.id || '#'}</Tag>
                    {c.name || '(unnamed)'}
                    {c.module ? ` · ${c.module}` : ''}
                  </Text>
                ))}
                {linked.length > 10 && (
                  <Text type="secondary" style={{ fontSize: 12 }}>
                    +{linked.length - 10} more…
                  </Text>
                )}
              </Space>
            ) : (
              <Text type="secondary" style={{ fontSize: 12 }}>
                0 cases linked
                {projectCases === null ? ' (project case data unavailable)' : ''}
              </Text>
            )}
          </div>
        </div>
      </Space>
    );
  };

  const crossFlowColumns = [
    {
      title: 'Parent Entity',
      dataIndex: 'parent_entity',
      key: 'parent_entity',
      render: (v: string) => <Tag color="blue">{v}</Tag>,
    },
    {
      title: 'Child Entity',
      dataIndex: 'child_entity',
      key: 'child_entity',
      render: (v: string) => <Tag color="cyan">{v}</Tag>,
    },
    {
      title: 'Relationship',
      dataIndex: 'relationship_type',
      key: 'relationship_type',
      width: 120,
      render: (v?: string) => v ? <Tag color="geekblue">{v}</Tag> : <Text type="secondary">—</Text>,
    },
    {
      title: 'Parent Page',
      dataIndex: 'parent_page',
      key: 'parent_page',
      render: (v?: string) => v ? <Text code>{v}</Text> : <Text type="secondary">—</Text>,
    },
    {
      title: 'Child Page',
      dataIndex: 'child_page',
      key: 'child_page',
      render: (v?: string) => v ? <Text code>{v}</Text> : <Text type="secondary">—</Text>,
    },
    {
      title: 'Detection',
      dataIndex: 'detection_source',
      key: 'detection_source',
      render: (v?: string | string[]) => {
        if (!v) return <Text type="secondary">—</Text>;
        const arr = Array.isArray(v) ? v : [v];
        return (
          <Space size={[4, 4]} wrap>
            {arr.map((s, i) => <Tag key={i} style={{ fontSize: 11 }}>{s}</Tag>)}
          </Space>
        );
      },
    },
    {
      title: 'Detail',
      dataIndex: 'detection_detail',
      key: 'detection_detail',
      ellipsis: true,
      render: (v?: string) => v ? <Text type="secondary" style={{ fontSize: 11 }}>{v}</Text> : <Text type="secondary">—</Text>,
    },
    // Permission P0: aggregate verdict (most severe step wins) + per-step
    // verdict chips in the expanded row. Column hidden without a matrix.
    ...(wp
      ? [
          {
            title: 'Permission',
            key: 'permission',
            width: 170,
            render: (_: unknown, record: CrossObjectFlow) => {
              const cf = matchCrossFlowVerdict(wp, record.id);
              return cf ? (
                <FlowVerdictBadge verdict={cf.aggregate} />
              ) : (
                <Text type="secondary">—</Text>
              );
            },
          },
        ]
      : []),
  ];

  // Permission P0: cross-object flow row expansion — one verdict chip per
  // write step (page × action × verdict).
  const renderCrossFlowExpansion = (record: CrossObjectFlow) => {
    const cf = matchCrossFlowVerdict(wp, record.id);
    if (!cf) {
      return (
        <Text type="secondary" style={{ fontSize: 12 }}>
          No derivable write steps for this flow.
        </Text>
      );
    }
    return (
      <Space direction="vertical" size={4}>
        {cf.steps.map((s, i) => (
          <Space key={`${s.page}-${i}`} size={8} wrap>
            <Text code style={{ fontSize: 11 }}>{s.page}</Text>
            <Text type="secondary" style={{ fontSize: 12 }}>{s.action || '—'}</Text>
            {s.verdict === 'n/a' ? (
              <Tag style={{ fontSize: 11 }}>n/a</Tag>
            ) : (
              <FlowVerdictBadge verdict={s.verdict} />
            )}
            {s.notes && (
              <Text type="secondary" style={{ fontSize: 11 }}>{s.notes}</Text>
            )}
          </Space>
        ))}
      </Space>
    );
  };

  const tabItems = [
    {
      key: 'overview',
      label: (
        <span>
          <ApartmentOutlined /> Overview
        </span>
      ),
      children: (
        <div>
          <Row gutter={16} style={{ marginBottom: 16 }}>
            <Col span={6}>
              <Card size="small">
                <Statistic
                  title="Entities"
                  value={stats.entityCount}
                  prefix={<DatabaseOutlined style={{ color: '#1677ff' }} />}
                />
              </Card>
            </Col>
            <Col span={6}>
              <Card size="small">
                <Statistic
                  title="Triples"
                  value={stats.tripleCount}
                  prefix={<ShareAltOutlined style={{ color: '#52c41a' }} />}
                />
              </Card>
            </Col>
            <Col span={6}>
              <Card size="small">
                <Statistic
                  title="Page Dependencies"
                  value={stats.pageDepCount}
                  prefix={<NodeIndexOutlined style={{ color: '#722ed1' }} />}
                />
              </Card>
            </Col>
            <Col span={6}>
              <Card size="small">
                <Statistic
                  title="Core Flows"
                  value={stats.flowCount}
                  prefix={<ThunderboltOutlined style={{ color: '#fa8c16' }} />}
                />
              </Card>
            </Col>
          </Row>

          <Row gutter={16} style={{ marginBottom: 16 }}>
            <Col span={6}>
              <Card size="small">
                <Statistic
                  title="Cross-Object Flows"
                  value={stats.crossFlowCount}
                  prefix={<ProjectOutlined style={{ color: '#13c2c2' }} />}
                />
              </Card>
            </Col>
          </Row>

          {/* Permission P0: matrix health summary — four-state counts + matrix
              version + last probe time. Renders nothing without a matrix. */}
          <PermissionHealthCard writePermissions={wp} />

          {ontology?.warnings && ontology.warnings.length > 0 && (
            <Alert
              type="warning"
              showIcon
              style={{ marginBottom: 16 }}
              message="Inferred ontology is in degraded mode"
              description={
                <ul style={{ margin: 0, paddingLeft: 18 }}>
                  {ontology.warnings.map((w, i) => (
                    <li key={i}>{w}</li>
                  ))}
                </ul>
              }
            />
          )}

          <Card size="small" title="Test Data Naming" style={{ marginBottom: 16 }}>
            {ontology?.test_data_naming ? (
              <Space direction="vertical">
                <Text>
                  Prefix: <Text code>{ontology.test_data_naming.prefix}</Text>
                </Text>
                <Text>
                  Unique Strategy: <Text code>{ontology.test_data_naming.unique_strategy}</Text>
                </Text>
                <Text>
                  Format: <Text code>{ontology.test_data_naming.format}</Text>
                </Text>
              </Space>
            ) : (
              <Text type="secondary">Not configured</Text>
            )}
          </Card>

          <Paragraph type="secondary">
            This page provides a closed-loop browsing view of the generated ontology.
            Use the tabs above to explore entities, triples, the knowledge graph, and the raw YAML file.
            The <Text strong>Edit</Text> tab lets you modify the ontology configuration inline.
          </Paragraph>
        </div>
      ),
    },
    // reflect-ontology-ai-first-dimensions: Ontology Health evaluation report
    // (regenerated per harness iteration) + element-level registry browser.
    {
      key: 'ontology-health',
      label: (
        <span>
          <HeartOutlined /> Ontology Health
        </span>
      ),
      children: <OntologyHealthTab project={project} />,
    },
    {
      key: 'elements',
      label: (
        <span>
          <TableOutlined /> Elements
        </span>
      ),
      children: <ElementsTab project={project} />,
    },
    {
      key: 'entities',
      label: (
        <span>
          <DatabaseOutlined /> Entities ({stats.entityCount})
        </span>
      ),
      children: ontology?.entity_hierarchy?.entities && ontology.entity_hierarchy.entities.length > 0 ? (
        <TableRender columns={entityColumns} data={ontology.entity_hierarchy.entities} rowKey="name" />
      ) : (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No entities. Infer or configure ontology first." />
      ),
    },
    {
      key: 'core-flows',
      label: (
        <span>
          <ThunderboltOutlined /> Core Flows ({stats.flowCount})
        </span>
      ),
      children: ontology?.core_flows && ontology.core_flows.length > 0 ? (
        <div>
          <Alert
            type="info"
            showIcon
            style={{ marginBottom: 12 }}
            message="Core Flows — Business Flow Priorities"
            description="P1 (critical) flows get the most case variants; P5 (low) flows get the fewest. When failures occur, P1 flows are fixed first, P5 last."
          />
          <TableRender
            columns={coreFlowColumns}
            data={ontology.core_flows}
            rowKey="name"
            expandable={wp ? { expandedRowRender: renderCoreFlowExpansion } : undefined}
          />
        </div>
      ) : (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No core flows. Infer or configure ontology first." />
      ),
    },
    {
      key: 'cross-object-flows',
      label: (
        <span>
          <ProjectOutlined /> Cross-Object Flows ({stats.crossFlowCount})
        </span>
      ),
      children: ontology?.cross_object_flows && ontology.cross_object_flows.length > 0 ? (
        <div>
          <Alert
            type="info"
            showIcon
            style={{ marginBottom: 12 }}
            message="Cross-Object Flows — Parent-Child Entity Relationships"
            description="Each flow links a parent entity to a child entity (e.g., Suite → TestCase). These drive P50/P51/P52 cross-object scenario generation, producing multi-page test cases that exercise parent-child dependencies."
          />
          <TableRender
            columns={crossFlowColumns}
            data={ontology.cross_object_flows}
            rowKey="id"
            expandable={wp ? { expandedRowRender: renderCrossFlowExpansion } : undefined}
          />
        </div>
      ) : (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No cross-object flows. Run ontology analysis to detect parent-child relationships from source code." />
      ),
    },
    // Permission P0: read-only write-permission matrix tab — page × state ×
    // evidence table + CQ-style permission questions. Only mounted when the
    // payload carries the write_permissions section (degrades silently).
    ...(wp
      ? [
          {
            key: 'write-permissions',
            label: (
              <span>
                <LockOutlined /> Write Permissions
              </span>
            ),
            children: <PermissionMatrixTab writePermissions={wp} />,
          },
        ]
      : []),
    {
      key: 'cq-inventory',
      label: (
        <span>
          <QuestionCircleOutlined /> CQ Inventory
        </span>
      ),
      // CQ (Competency Question) inventory + coverage report.
      // Parallel to Core Flows / Entities — surfaces the L-2 business
      // coverage map produced by the harness pipeline.
      children: <CqInventory project={project} />,
    },
    {
      key: 'triples',
      label: (
        <span>
          <ShareAltOutlined /> Triples ({stats.tripleCount})
        </span>
      ),
      children: triples.length > 0 ? (
        <TableRender columns={tripleColumns} data={triples} rowKey={(t) => `${t.subject}-${t.predicate}-${t.object}`} />
      ) : (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No triples. Configure ontology first." />
      ),
    },
    {
      key: 'graph',
      label: (
        <span>
          <NodeIndexOutlined /> Graph
        </span>
      ),
      children: <OntologyGraph triples={triples} />,
    },
    {
      key: 'yaml',
      label: (
        <span>
          <FileTextOutlined /> YAML
        </span>
      ),
      children: rawYaml ? (
        <Card size="small">
          <pre
            style={{
              background: '#f5f5f5',
              padding: 12,
              borderRadius: 6,
              fontSize: 12,
              maxHeight: 600,
              overflow: 'auto',
              margin: 0,
            }}
          >
            {rawYaml}
          </pre>
        </Card>
      ) : (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description="No saved ontology.yaml. Save the ontology first (Edit tab)." />
      ),
    },
    {
      key: 'glossary',
      label: (
        <span>
          <BookOutlined /> Glossary
        </span>
      ),
      // P-OntologyMerge: embed Terminology CRUD (formerly the standalone
      // /terminology page) as a tab here. Pass the resolved projectId so the
      // term list follows the OntologyBrowser project selector. When the id
      // can't be resolved ('0'), Terminology falls back to localStorage.
      children: <Terminology projectId={currentProjectId} />,
    },
    {
      key: 'edit',
      label: (
        <span>
          <EditOutlined /> Edit
        </span>
      ),
      children: <OntologyConfigStep project={project} />,
    },
  ];

  return (
    <div style={{ padding: 24 }}>
      {/* Header */}
      <Card size="small" style={{ marginBottom: 16 }}>
        <Space style={{ width: '100%', justifyContent: 'space-between' }} wrap>
          <Space wrap>
            <Button
              icon={<ArrowLeftOutlined />}
              onClick={() => window.history.back()}
              type="text"
            />
            <ProjectOutlined style={{ color: '#0891b2', fontSize: 18 }} />
            <Title level={5} style={{ margin: 0 }}>
              Ontology Browser
            </Title>
            {sourceBadge()}
          </Space>
          <Space wrap>
            <Text type="secondary">Project:</Text>
            <Select
              value={project}
              onChange={setProject}
              style={{ width: 220 }}
              showSearch
              placeholder="Select project"
              options={projectOptions.map((p) => ({ value: p.name, label: p.name }))}
            />
            <Button
              icon={<CloudUploadOutlined />}
              onClick={() => {
                const input = document.createElement('input');
                input.type = 'file';
                input.accept = '.md,.docx,.yaml,.yml,.json,.xlsx,.csv,.txt';
                input.onchange = (e: any) => {
                  if (e.target.files?.[0]) handleUpload(e.target.files[0]);
                };
                input.click();
              }}
            >
              Upload Docs
            </Button>
            <Button
              icon={<ReloadOutlined />}
              loading={inferring}
              onClick={handleInfer}
              type="primary"
            >
              Re-infer
            </Button>
            {/* Task 6: opens the 4-layer entity classification standard doc modal. */}
            <Button
              icon={<AppstoreOutlined />}
              onClick={() => setClassificationModalOpen(true)}
            >
              Entity Classification Standard
            </Button>
          </Space>
        </Space>
      </Card>

      {/* Task 6: read-only documentation modal for the entity classification standard. */}
      <EntityClassificationStandardModal
        open={classificationModalOpen}
        onClose={() => setClassificationModalOpen(false)}
      />

      {/* Main content */}
      <Spin spinning={loading}>
        <Tabs
          activeKey={activeTab}
          onChange={setActiveTab}
          items={tabItems}
          size="small"
        />
      </Spin>
    </div>
  );
};

// Lightweight table render wrapper (``expandable`` powers the permission-P0
// row expansions on Core Flows / Cross-Object Flows).
const TableRender: React.FC<{
  columns: any[];
  data: any[];
  rowKey: string | ((record: any) => string);
  expandable?: TableProps<any>['expandable'];
}> = ({ columns, data, rowKey, expandable }) => (
  <Table
    size="small"
    columns={columns}
    dataSource={data}
    rowKey={rowKey}
    pagination={{ pageSize: 20, showSizeChanger: true }}
    scroll={{ x: 'max-content' }}
    expandable={expandable}
  />
);

export default OntologyBrowser;
