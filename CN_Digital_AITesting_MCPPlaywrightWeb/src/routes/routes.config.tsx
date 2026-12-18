import { lazy, Suspense, useEffect, useState, type ReactNode } from 'react';
import { Layout } from '@/components';
import { Navigate, useLocation } from 'react-router-dom';
import Login from '@/pages/Login';
import { useAppContext } from '@/context/AppContext';
import { LOCALSTORAGE_USER, LOCALSTORAGE_USER_INFO } from '@/constants';
import { Spin } from 'antd';

export interface RouteItem {
  path?: string;
  index?: boolean;
  element: ReactNode;
  children?: RouteItem[];
}

export const withSuspense = (element: ReactNode) => (
  <Suspense fallback={<div>Loading...</div>}>{element}</Suspense>
);

const Home = lazy(
  () => import(/* webpackPrefetch: true */ '../pages/Home/Home'),
);

// Test Case Library
const Library = lazy(
  () => import(/* webpackPrefetch: true */ '../pages/Library/Library'),
);

const Site = lazy(
  () => import(/* webpackPrefetch: true */ '../pages/Site/Site'),
);

const Terminology = lazy(
  () => import(/* webpackPrefetch: true */ '../pages/Terminology/Terminology'),
);

const Account = lazy(
  () => import(/* webpackPrefetch: true */ '../pages/Account/Account'),
);


const Detail = lazy(
  () => import(/* webpackPrefetch: true */ '../pages/SiteDetail/Detail'),
);

const Prd = lazy(
  () => import(/* webpackPrefetch: true */ '../pages/Prd/Prd'),
);

const TableDetail = lazy(
  () => import(/* webpackPrefetch: true */ '../pages/TableDetail/Detail'),
);

const BreakingChanges = lazy(
  () => import(/* webpackPrefetch: true */ '../pages/BreakingChanges/BreakingChanges'),
);

const Preprocessing = lazy(
  () => import(/* webpackPrefetch: true */ '../pages/Preprocessing/Preprocessing'),
);

const RunPass = lazy(
  () => import(/* webpackPrefetch: true */ '../pages/RunPass/RunPass'),
);

const ProblemsSummary = lazy(
  () => import(/* webpackPrefetch: true */ '../pages/ProblemsSummary/Problems'),
);

const Documentation = lazy(
  () => import(/* webpackPrefetch: true */ '../pages/Documentation/Documentation'),
);

const CliShowcase = lazy(
  () => import(/* webpackPrefetch: true */ '../pages/CliShowcase/CliShowcase'),
);

const Todo = lazy(
  () => import(/* webpackPrefetch: true */ '../pages/Todo/Todo'),
);

const GroupPage = lazy(
  () => import(/* webpackPrefetch: true */ '../pages/GroupPage/GroupPage'),
);

const TestSuite = lazy(
  () => import(/* webpackPrefetch: true */ '../pages/TestSuite/TestSuite'),
);

const McpTestSuite = lazy(
  () => import(/* webpackPrefetch: true */ '../pages/McpTestSuite/McpTestSuite'),
);

const Intent = lazy(
  () => import(/* webpackPrefetch: true */ '../pages/Intent/Intent'),
);

const McpGuide = lazy(
  () => import(/* webpackPrefetch: true */ '../pages/McpGuide/McpGuide'),
);

const EvolveGuide = lazy(
  () => import(/* webpackPrefetch: true */ '../pages/McpGuide/EvolveGuide'),
);

const ContextCapture = lazy(
  () => import(/* webpackPrefetch: true */ '../pages/ContextCapture/ContextCapture'),
);

const NewProjectOnline = lazy(
  () => import(/* webpackPrefetch: true */ '../pages/NewProjectOnline/NewProjectOnline'),
);

// P9 (v6 Spec): Helper Manifest visualization page.
// Renders P7 manifest + P8 impact map side-by-side for dev-time review.
const HelperManifest = lazy(
  () => import(/* webpackPrefetch: true */ '../pages/HelperManifest/HelperManifest'),
);

const TroubleShootSOP = lazy(
  () => import(/* webpackPrefetch: true */ '../pages/TroubleShootSOP/TroubleShootSOP'),
);

const HowItWorks = lazy(
  () => import(/* webpackPrefetch: true */ '../pages/HowItWorks/HowItWorks'),
);

const CoachOnce = lazy(
  () => import(/* webpackPrefetch: true */ '../pages/CoachOnce/CoachOnce'),
);

const CapabilityInsights = lazy(
  () => import(/* webpackPrefetch: true */ '../pages/CapabilityInsights/CapabilityInsights'),
);

const TechShare = lazy(
  () => import(/* webpackPrefetch: true */ '../pages/TechShare/TechShare'),
);

const Tips = lazy(
  () => import(/* webpackPrefetch: true */ '../pages/Tips/Tips'),
);

// AI Native Project Host — Wave 1-5 host detail page.
// Spec: rebuild-home-and-add-ai-native-project-host/spec.md §2.2
const ProjectHostDetail = lazy(
  () => import(/* webpackPrefetch: true */ '../pages/ProjectHost/ProjectHostDetail'),
);

// AI Output Template documentation page.
// Spec: rebuild-home-and-add-ai-native-project-host/spec.md §3.4 (Task 3.4)
// Linked from the AIOutputDialog help icon. Route: /docs/ai-output-template
const AIOutputTemplate = lazy(
  () => import(/* webpackPrefetch: true */ '../pages/AIOutputTemplate/AIOutputTemplate'),
);

// Ontology Browser — standalone ontology configuration + browsing page.
// Decouples OntologyConfigStep from NewProjectOnline wizard.
// Route: /wizard/ontology?project={name}
// Spec: unified-input-wizard-and-ontology-first-pipeline/spec.md
const OntologyBrowser = lazy(
  () => import(/* webpackPrefetch: true */ '../pages/OntologyBrowser/OntologyBrowser'),
);

// CQ Inventory — now embedded as a tab inside OntologyBrowser (parallel
// to Core Flows / Entities). The standalone /wizard/cq-inventory route
// has been removed. Spec: harness-runtime-executability-precheck §15.3.

// Harness Console — dedicated operations center for harness pipeline.
// 3-column layout (Entry Selector / Stage Navigator / Live Log) with
// drill-down report + consistency KPIs at the bottom.
// Route: /harness-console?project={projectId}
// Spec: harness-dual-entry-and-home-report-indicators Phase D3
const HarnessConsole = lazy(
  () => import(/* webpackPrefetch: true */ '../pages/HarnessConsole/HarnessConsole'),
);

// Harness Principle — standalone explainer page for the two harness entry
// modes (source-driven / cases-driven). Reached from the info icon on the
// EntrySelector mode cards in Harness Console. Dual tabs + stage-difference
// comparison table reusing PipelineStageMap constants.
// Route: /harness-principle?mode=source-driven|cases-driven
const HarnessPrinciple = lazy(
  () => import(/* webpackPrefetch: true */ '../pages/HarnessPrinciple'),
);

// Project Overview — project cognition entry (Phase P5, spec
// add-journey-e2e-cases-project-overview-verdict-taxonomy). Renders the
// packaged project_overview.json: page inventory + writability, role × page
// permission matrix, coverage map, verdict pass-rate breakdown, and
// writable / permission-blocked page-pairs.
const ProjectOverview = lazy(
  () => import(/* webpackPrefetch: true */ '../pages/ProjectOverview/ProjectOverview'),
);

// Quarantine Review — separate page for tech leads to review L7 closed-loop
// learning suggestions targeting canonical files (ontology.yaml,
// intent_hints.json, templates/*.py.tpl). NOT embedded in stage cards
// (per Task X.6.5). Route: /harness-console/quarantine-review?project={projectId}
// Spec: harness-ai-augmentation-research Task X.6 (§0.6.3)
const QuarantineReviewPage = lazy(
  () => import(/* webpackPrefetch: true */ '../pages/HarnessConsole/QuarantineReviewPage'),
);

// Appium 设备路由配置 — Role 级 Appium server/设备路由管理页（列表 + 新建/编辑
// 抽屉 + 连通性测试）。Route: /device-config
// Spec: appium-device-routing-by-role-design §3.4 (Phase 4)
const DeviceConfig = lazy(
  () => import(/* webpackPrefetch: true */ '../pages/DeviceConfig/DeviceConfig'),
);

const AuthRoute = ({ children }: { children: ReactNode }) => {
  const location = useLocation();
  const { user, setUser } = useAppContext();

  // 直接同步读取 localStorage，避免 useQuery 的异步时序问题
  const [localUserToken] = useState(() => localStorage.getItem(LOCALSTORAGE_USER));

  const urlToken = new URLSearchParams(window.location.search).get('token');
  const hasUrlToken = !!urlToken;

  useEffect(() => {
    if (urlToken && !localUserToken && !user?.ApiToken) {
      localStorage.setItem(LOCALSTORAGE_USER, urlToken);
      const params = new URLSearchParams(window.location.search);
      params.delete('token');
      const newUrl = `${window.location.pathname}${params.toString() ? '?' + params.toString() : ''}`;
      window.history.replaceState({}, '', newUrl);
      window.location.reload();
    }
  }, [urlToken, localUserToken, user?.ApiToken]);

  // 恢复完整用户信息：token + 用户详情（UserName、ProjectIds 等）
  useEffect(() => {
    if (!user?.ApiToken && localUserToken) {
      const userInfoStr = localStorage.getItem(LOCALSTORAGE_USER_INFO);
      if (userInfoStr) {
        try {
          const parsedUser = JSON.parse(userInfoStr);
          setUser({ ...parsedUser, ApiToken: localUserToken });
        } catch {
          setUser({ ApiToken: localUserToken } as any);
        }
      } else {
        setUser({ ApiToken: localUserToken } as any);
      }
    }
  }, [localUserToken, user?.ApiToken, setUser]);

  if (hasUrlToken && !localUserToken && !user?.ApiToken) {
    return <Spin tip="正在验证身份..." size="large" fullscreen />;
  }

  if (!user?.ApiToken && !localUserToken) {
    return (
      <Navigate
        to="/login"
        replace
        state={{ from: location }}
      />
    );
  }

  return children;
};

export const routes: RouteItem[] = [
  {
    path: '/',
    element: (
      <AuthRoute>
        <Layout />
      </AuthRoute>
    ),
    children: [
      {
        index: true,
        element: <Home />,
      },
      {
        path: 'home',
        element: <Home />,
      },
      {
        path: 'library',
        element: <Library />,
      },
      {
        path: 'suite',
        element: <Site />,
      },
      {
        path: 'Terminology',
        element: <Terminology />,
      },
      {
        path: 'account',
        element: <Account />,
      },
      {
        path: 'prd',
        element: <Prd />,
      },
      {
        path: 'suite/Detail/:id',
        element: <Detail />,
      },
      {
        path: 'breaking-changes',
        element: <BreakingChanges />,
      },
      {
        path: 'preprocessing',
        element: <Preprocessing />,
      },
      {
        path: 'runpass',
        element: <RunPass />,
      },
      {
        path: 'problemsSummary',
        element: <ProblemsSummary />,
      },
      {
        path: 'documentation',
        element: <Documentation />,
      },
      {
        path: 'cli',
        element: <CliShowcase />,
      },
      {
        path: 'todo',
        element: <Todo />,
      },
      {
        path: 'intent',
        element: <Intent />,
      },
      {
        path: 'mcp-guide',
        element: <McpGuide />,
      },
      {
        path: 'evolve-guide',
        element: <EvolveGuide />,
      },
      {
        path: 'context-capture',
        element: <ContextCapture />,
      },
      {
        path: 'new-project-online',
        element: <NewProjectOnline />,
      },
      {
        // P9 (v6 Spec): Helper Manifest visualization page.
        // Serves as the dev-time UI companion to the P7+P8 JSON artifacts.
        path: 'helper-manifest',
        element: <HelperManifest />,
      },
      {
        path: 'troubleshoot-sop',
        element: <TroubleShootSOP />,
      },
      {
        path: 'how-it-works',
        element: <HowItWorks />,
      },
      {
        path: 'coach-once',
        element: <CoachOnce />,
      },
      {
        path: 'capability-insights',
        element: <CapabilityInsights />,
      },
      {
        path: 'tech-share',
        element: <TechShare />,
      },
      {
        path: 'tips',
        element: <Tips />,
      },
      {
        // AI Native Project Host — single project Wave 1-5 detail page.
        // Spec: rebuild-home-and-add-ai-native-project-host/spec.md §2.2
        path: 'project-host/:projectId',
        element: <ProjectHostDetail />,
      },
      {
        // AI Output Template documentation.
        // Spec: rebuild-home-and-add-ai-native-project-host/spec.md §3.4 (Task 3.4)
        // Linked from AIOutputDialog help icon (ProjectHost/AIOutputDialog.tsx).
        path: 'docs/ai-output-template',
        element: <AIOutputTemplate />,
      },
      {
        // Ontology Browser — standalone ontology configuration + browsing page.
        // Decouples OntologyConfigStep from NewProjectOnline wizard.
        // Spec: unified-input-wizard-and-ontology-first-pipeline/spec.md
        path: 'wizard/ontology',
        element: <OntologyBrowser />,
      },
      {
        // Harness Console — dedicated operations center for the harness
        // pipeline. Reads `project` from query params (?project={id}).
        // Spec: harness-dual-entry-and-home-report-indicators Phase D3
        path: 'harness-console',
        element: <HarnessConsole />,
      },
      {
        // Harness Principle — standalone explainer for the two harness
        // entry modes. Reads `mode` from query params
        // (?mode=source-driven|cases-driven) to pick the active tab.
        path: 'harness-principle',
        element: <HarnessPrinciple />,
      },
      {
        // Quarantine Review — separate page for reviewing L7 closed-loop
        // learning suggestions targeting canonical files. NOT embedded in
        // stage cards (per Task X.6.5). Reads `project` from query params.
        // Spec: harness-ai-augmentation-research Task X.6 (§0.6.3)
        path: 'harness-console/quarantine-review',
        element: <QuarantineReviewPage />,
      },
      {
        // Project Overview — project cognition entry (Phase P5).
        // Reads the selected project from ?projectId= or localStorage.
        path: 'project-overview',
        element: <ProjectOverview />,
      },
      {
        // Appium 设备路由配置（§3.4 管理 UI）：Role → Appium server/设备
        // 路由 CRUD + 连通性测试。挂 Settings 菜单组。
        // Spec: appium-device-routing-by-role-design (Phase 4)
        path: 'device-config',
        element: <DeviceConfig />,
      },
    ],
  },
  {
    path: '/suite/TableDetail',
    element: (
      <AuthRoute>
        <TableDetail />
      </AuthRoute>
    ),
  },
  {
    path: '/login',
    element: <Login />,
  },
  {
    path: '*',
    element: <Navigate to="/" replace />,
  },
  {
    path: 'groupPage',
    element: <GroupPage />,
  },
  {
    path: 'testSuite',
    element: <TestSuite />,
  },
  {
    path: 'mcpTestSuite',
    element: <McpTestSuite />,
  },
];
