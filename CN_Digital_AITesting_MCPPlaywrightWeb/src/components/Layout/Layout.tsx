import * as React from 'react';
import { Outlet, useLocation, Link } from 'react-router-dom';
import { Layout as AntdLayout, Typography, Flex } from 'antd';
import { ProjectSelector } from './components/ProjectSelector/ProjectSelector';
import { TopNavigation } from './components/TopNavigation/TopNavigation';
import { useAppContext } from '../../context/AppContext';
import { useNavigate } from 'react-router-dom';
import { EnterpriseUserBadge } from './components/EnterpriseUserBadge/EnterpriseUserBadge';
import { BellOutlined} from '@ant-design/icons';
import styles from './Layout.module.less';
// import homeStyles from '../../pages/Home/index.module.less';
import { LOCALSTORAGE_USER_INFO } from '../../constants';

const { Header, Content } = AntdLayout;

// P-DocsDropdown: docs grouped under "Docs" dropdown to reduce top-level items.
// P-OntologyMerge: Terminology removed from top-level (merged into Ontology Browser Glossary tab).
// Top-level retained: Home, Library, Suite, Environment & Account, CLI, Capability Insights
const navMenuItems = [
  { key: 'home', label: 'Home' },
  { key: 'library', label: 'Test Case Library' },
  { key: 'suite', label: 'Test Suite' },
  { key: 'account', label: 'Environment & Account' },
  {
    key: 'docs',
    label: 'Docs',
    children: [
      { key: 'documentation', label: 'Documentation' },
      { key: 'mcp-guide', label: 'MCP Guide' },
      { key: 'evolve-guide', label: 'Evolution' },
      { key: 'context-capture', label: 'Context Capture' },
      { key: 'new-project-online', label: 'New Project Online' },
      { key: 'wizard/ontology', label: 'Ontology Browser' },
      { key: 'helper-manifest', label: 'Helper Manifest' },
      { key: 'troubleshoot-sop', label: 'Troubleshoot SOP' },
      { key: 'how-it-works', label: '工作原理' },
      { key: 'coach-once', label: 'Coach Once' },
      { key: 'tech-share', label: '技术分享' },
      { key: 'tips', label: 'Tips' },
      { key: 'docs/ai-output-template', label: 'AI Output Template' },
    ],
  },
  {
    // Phase 4 (appium-device-routing-by-role-design §3.4): 设备路由配置
    // 独立页挂 Settings 菜单组（后续系统级设置项也归此组）。
    key: 'settings',
    label: 'Settings',
    children: [
      { key: 'device-config', label: '设备配置' },
    ],
  },
  { key: 'cli', label: 'CLI' },
  { key: 'todo', label: 'TODO' },
  { key: 'capability-insights', label: 'Capability Insights' },
  // Phase P5: project cognition entry (overview of pages / permissions /
  // coverage / real pass-rate composition / page-pairs).
  { key: 'project-overview', label: 'Project Overview' },
];

const Layout: React.FC = () => {
  const { user, setUser, activeNavKey, setActiveNavKey } = useAppContext();
  const navigate = useNavigate();
  const location = useLocation();

  // Sync route and activeNavKey
  React.useEffect(() => {
    const path = location.pathname.split('/')[1];
    const key = path ? path : 'home';
    if (activeNavKey !== key) {
      setActiveNavKey(key as 'home' | 'suite' | 'library' | 'prd' | 'account' | 'terminology' | 'documentation' | 'mcp-guide' | 'context-capture' | 'cli' | 'todo' | 'new-project-online' | 'helper-manifest' | 'evolve-guide' | 'troubleshoot-sop' | 'how-it-works' | 'coach-once' | 'capability-insights' | 'tech-share' | 'tips' | 'project-overview' | 'device-config');
    }
  }, [location.pathname, activeNavKey, setActiveNavKey]);

  // 加载用户信息
  React.useEffect(() => {
    if (user === null) {
      try {
        const storedUser = localStorage.getItem(LOCALSTORAGE_USER_INFO);
        if (storedUser) {
          const parsedUser = JSON.parse(storedUser);
          setUser(parsedUser);
        }
      } catch (error) {
        console.error('Error parsing user info from localStorage:', error);
      }
    }
  }, []);

  const handleNavClick = (key: string) => {
    setActiveNavKey(key as 'home' | 'suite' | 'library' | 'prd' | 'account' | 'terminology' | 'documentation' | 'mcp-guide' | 'context-capture' | 'cli' | 'todo' | 'new-project-online' | 'helper-manifest' | 'evolve-guide' | 'how-it-works' | 'coach-once' | 'capability-insights' | 'tech-share' | 'tips' | 'project-overview' | 'device-config');
    navigate(`/${key}`);
  };

  // const handleLogout = () => {
  //   // 清除本地存储的用户信息
  //   localStorage.removeItem(LOCALSTORAGE_USER_INFO);
  //   // 重置上下文中的用户状态
  //   setUser(null);
  //   // 显示退出成功消息
  //   message.success('Logged out successfully');
  //   // 跳转到登录页面或其他适当页面
  //   navigate('/login');
  // };

  // const userMenuItems = [
  //   { key: '1', label: 'Profile' },
  //   { 
  //     key: '2', 
  //     label: 'Logout',
  //     onClick: handleLogout
  //   },
  // ];

  return (
    <AntdLayout className={styles.aiTestingLayout}>
      {/* Unified Header for all pages with OneForma Style */}
      <Header className={styles.aiTestingHeader}>
        <Flex align="center" justify="space-between" style={{ height: '100%' }}>
          <Flex className={styles.headerLeft} align="center">
            <Link to="/" style={{ textDecoration: 'none', display: 'flex', alignItems: 'center', gap: '12px' }}>
              <div style={{ 
                width: '36px', 
                height: '36px', 
                backgroundImage: 'linear-gradient(270deg, #cd128a -15.37%, #00359b 53.85%, #0452bf)', 
                borderRadius: '10px',
                display: 'flex',
                alignItems: 'center',
                justifyContent: 'center',
                color: '#fff',
                fontSize: '18px',
                fontWeight: 'bold',
                boxShadow: '0 4px 10px rgba(0, 53, 155, 0.2)'
              }}>TC</div>
              <Typography.Title level={4} className={styles.headerTitle}>
                Testing Coworker
              </Typography.Title>
            </Link>
            <div style={{ width: '1px', height: '24px', background: '#e5e7eb', margin: '0 8px' }} />
            <ProjectSelector />
            <TopNavigation
              dropdownItems={navMenuItems}
              activeKey={activeNavKey}
              onNavClick={handleNavClick}
            />
          </Flex>
          <div className={styles.headerRight}>
            <BellOutlined style={{ fontSize: '18px', color: 'var(--oneforma-purple)', cursor: 'pointer' }} />
            <EnterpriseUserBadge />
          </div>
        </Flex>
      </Header>
      <Content className={styles.aiTestingContent}>
        <Outlet />
      </Content>
    </AntdLayout>
  );
};

export { Layout };
