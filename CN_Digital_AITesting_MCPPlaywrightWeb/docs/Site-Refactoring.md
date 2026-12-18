# Site 页面模块化重构 — 功能文档

> 版本：1.0  
> 日期：2026-03-25  
> 范围：`src/pages/Site/` 目录

---

## 1. 重构背景与目标

### 1.1 原始痛点

`Site.tsx` 是项目中最大的单一组件文件，重构前共 **3 947 行**，存在以下问题：

| 问题 | 量化 |
|------|------|
| 状态声明散乱 | 40 个 `useState`，无逻辑分组 |
| 副作用耦合 | 8 个 `useEffect`，其中 2 个因同一依赖 `searchFilters` 以不同延迟触发，导致**双重 API 请求** |
| 业务函数堆积 | 28+ 个顶层 `handle*` 函数混在同一作用域 |
| UI 逻辑混杂 | 弹框、抽屉、手风琴、标签编辑器全部内联在 JSX 中 |
| 表格列臃肿 | 主表格列定义 + 运行队列列定义占 600+ 行 |
| 伪状态 | `selectedVersion` 始终为 `'V1.0.1'`，以 `useState` 声明但从不变更 |

### 1.2 重构目标

1. **单文件行数 < 400 行**：主组件只负责组合与渲染。
2. **状态按业务域分组**：通过自定义 Hook 实现"一个域一个 Hook"。
3. **消除已知 Bug**：合并双重 `useEffect`，统一 300ms 防抖。
4. **提高可维护性**：新增状态、弹框、操作按钮时只需修改对应模块。
5. **保持样式方案不变**：`createStyles` 语法原样保留在 `Site.tsx` 中。

---

## 2. 重构前后对比

### 2.1 代码量

| 指标 | 重构前 | 重构后 |
|------|--------|--------|
| `Site.tsx` 行数 | 3 947 | **353** (↓ 91%) |
| 文件总数 | 1 | **13** |
| 总行数 | 3 947 | **2 339** (↓ 41%，因删除大量注释和死代码) |

### 2.2 状态管理

| 重构前 | 重构后 |
|--------|--------|
| 40 个零散 `useState` | 6 个自定义 Hook，各 Hook 内部管理 2-8 个状态 |
| `selectedVersion` 伪状态 | 改为常量 `SELECTED_VERSION` |

### 2.3 副作用

| 重构前 | 重构后 |
|--------|--------|
| 8 个 `useEffect`，2 个重复触发 `fetchTestCases` | 合并为 `useTestCaseList` 内 **1 个统一 Effect**，300ms 防抖 |

---

## 3. 新文件结构

```
src/pages/Site/
├── Site.tsx                         # 主组件 (353 行) — 组合 Hook + 渲染
├── types.ts                         # 共享类型、常量、工具函数 (181 行)
├── columns.tsx                      # 表格列定义 (376 行)
├── index.less                       # 样式文件 (未改动)
├── hooks/
│   ├── useEnvironment.ts            # 环境 & 账号初始化 (60 行)
│   ├── useSuiteNavigation.ts        # Suite 列表 & 导航 (161 行)
│   ├── useTestCaseList.ts           # 测试用例数据 & 搜索 (167 行)
│   ├── useTestCaseActions.ts        # 用例操作 (326 行)
│   ├── useRunningQueue.ts           # 运行队列 (163 行)
│   └── useModals.ts                 # 弹框 / 抽屉统一管理 (273 行)
└── components/
    ├── RunningQueueAccordion.tsx     # 运行队列手风琴 (96 行)
    ├── BottomDetailDrawer.tsx        # 底部详情抽屉 (22 行)
    ├── TagNameEditor.tsx             # 标签编辑浮层 (41 行)
    ├── ModalGroup.tsx               # Modal/Drawer 集中渲染 (120 行)
    ├── themeTest/                   # (已有，未改动)
    ├── topHead/                     # (已有，未改动)
    ├── SearchPanel/                 # (已有，未改动)
    ├── settingDrawer/               # (已有，未改动)
    ├── StatusModal/                 # (已有，未改动)
    └── CreateTestCaseDrawer/        # (已有，未改动)
```

---

## 4. 各模块职责说明

### 4.1 `types.ts` — 共享类型与常量

| 导出项 | 说明 |
|--------|------|
| `TestCase` | 测试用例数据结构 |
| `SuiteItem` | Suite 列表项 |
| `StatsInfo` | 统计信息 |
| `RunningQueueItem` | 运行队列项 |
| `SearchFilters` | 搜索参数 |
| `PaginationState` | 分页状态 |
| `DrawerFormValues` | 设置抽屉表单值 |
| `FieldConfig` | ActionModal 字段配置 |
| `DEFAULT_SEARCH_FILTERS` | 搜索参数默认值 |
| `SELECTED_VERSION` | 固定版本号常量（原伪状态） |
| `getSelectedProject()` | 从 localStorage 读取当前项目 ID |

### 4.2 `hooks/useEnvironment.ts`

**职责**：在组件挂载时初始化环境 ID 与账号数量。

| 返回值 | 类型 | 说明 |
|--------|------|------|
| `environmentId` | `string` | 当前环境 ID |
| `setEnvironmentId` | setter | 由 TopHead 组件回调设置 |
| `accountCount` | `number` | 当前环境下的账号数 |

**内部逻辑**：
1. 优先从 `sessionStorage` 读取缓存的环境 ID。
2. 无缓存时调用 `GetListJsonEnvironment` 获取环境列表，选择默认/首个。
3. 用环境 ID 调用 `GetPageListJsonAgentAccountSecret` 获取账号数量。

### 4.3 `hooks/useSuiteNavigation.ts`

**职责**：管理 Suite 列表查询、左侧导航交互、URL 参数同步。

| 返回值 | 说明 |
|--------|------|
| `navList` | Suite 列表数据（`useQuery('suiteList')`） |
| `activeKey` | 当前选中的 Suite |
| `currentSuiteName` | 当前 Suite 名称 |
| `statsInfo` | 统计信息 |
| `suiteOptions` | Suite 下拉选项（供 Associate Suite 弹框使用） |
| `handleNavClick()` | 左侧导航点击处理（重置搜索、分页、选中行） |
| `restorePageState()` | 从详情页返回时恢复搜索 / 分页 / mapType 状态 |
| `refetch()` | 手动刷新 Suite 列表 |

**关键 Effect**：
- 监听 `navList` 和 `urlSuiteId` 变化，自动选中对应 Suite 并同步 URL。
- 检测路由状态中的 `showCreateModal` 标志，自动弹出创建弹框。

### 4.4 `hooks/useTestCaseList.ts`

**职责**：管理测试用例数据、搜索筛选、排序、分页。

| 返回值 | 说明 |
|--------|------|
| `testCases` | 当前页测试用例数组 |
| `searchFilters` | 当前搜索条件 |
| `sortInfo` | 排序字段和方向 |
| `pagination` | 分页状态 |
| `searchLoading` | 搜索加载中标志 |
| `fetchTestCases(suiteId)` | 手动触发数据加载 |
| `refreshTestCaseList()` | 用当前 suiteId 刷新 |
| `handleSearch()` | SearchPanel 搜索回调 |
| `handleReset()` | 重置所有搜索条件 |
| `handleLockedSearch()` | 锁定脚本筛选 |
| `handlePageChange()` | 分页变化 + URL 同步 |
| `handleTableChange()` | 服务端排序 |
| `handleStatClick()` | 点击统计项（Pass/Fail/Total）筛选 |
| `updateTestCaseAutomationLocally()` | 乐观更新 Automation 状态 |

**Bug 修复**：将原第 1217 行（2000ms 延迟）和第 3275 行（300ms 延迟）两个监听 `searchFilters` 的 `useEffect` 合并为单一 Effect，统一 300ms 防抖，消除双重请求。

### 4.5 `hooks/useTestCaseActions.ts`

**职责**：封装对测试用例的所有操作。

| 返回值 | 说明 |
|--------|------|
| `selectedRowKeys` | 表格选中行的 Key 数组 |
| `rowSelection` | Ant Design Table 行选择配置 |
| `handleRowClick()` | 点击行切换选中 |
| `handleRunSingle()` | 运行单个用例 |
| `handleRunBatch()` | 批量运行（含 Manual 校验） |
| `handleLockScript()` | 锁定/解锁单个脚本 |
| `handleLockScripts()` | 锁定选中脚本 |
| `handleDeleteScript()` | 删除选中用例 |
| `handleBatchAddToSuite()` | 关联到其他 Suite |
| `handleCreateTestCase()` | 创建新用例并跳转详情页 |
| `handleExcel()` | 导出 Excel（调用 `GetSuiteTestCasePageListWithTestStep`） |
| `getRowClassName()` | 新建行的 CSS 类名 |

### 4.6 `hooks/useRunningQueue.ts`

**职责**：管理底部运行队列的数据和交互。

| 返回值 | 说明 |
|--------|------|
| `runningQueueData` | 映射后的队列数据 |
| `isAccordionExpanded` | 手风琴展开状态 |
| `isLoading` / `isError` | 加载 / 错误状态 |
| `getRunningCount()` | 正在运行的数量 |
| `getTotalCount()` | 队列总数 |
| `runningQueueRowSelection` | 队列表格行选择配置 |
| `handleForceRunQueue()` | 强制运行选中项 |
| `handleCancelQueueRun()` | 取消运行选中项 |
| `handleRefresh()` | 手动刷新队列 |

**自动刷新**：使用 `useQuery` 的 `refetchInterval: 5000` 实现 5 秒轮询。

### 4.7 `hooks/useModals.ts`

**职责**：集中管理所有弹框 / 抽屉的可见性、关联数据和操作函数。

管理的弹框/抽屉：

| 弹框 | 状态键 | 触发场景 |
|------|--------|----------|
| 删除 Suite 确认框 | `deleteModal` | 左侧导航删除按钮 |
| 状态详情弹框 | `statusModal` | 点击 Run Result 列 |
| 创建 Suite 弹框 | 由 `suiteNav.isCreateModalOpen` 控制 | ThemeTest 组件 |
| 关联 Suite 弹框 | `isBatchModalVisible` | Associate Suite 按钮 |
| Breaking Change 确认框 | `confirmModal` | Operation 列 Confirm 按钮 |
| 底部详情抽屉 | `bottomDrawer` | Test Steps 列展开按钮 |
| 标签编辑浮层 | `tagEditor` | Tag 列点击 |
| 设置抽屉 | `isDrawerVisible` | Edit 按钮 |
| 创建用例抽屉 | `isCreateDrawerVisible` | Create New 按钮 |

### 4.8 `columns.tsx` — 表格列定义

| 导出函数 | 说明 |
|----------|------|
| `getTestCaseColumns(deps)` | 主表格 12 列配置，通过 `deps` 注入所有回调和状态 |
| `getRunningQueueColumns()` | 运行队列表格 5 列配置（无外部依赖） |

### 4.9 子组件

| 组件 | 文件 | 说明 |
|------|------|------|
| `RunningQueueAccordion` | `components/RunningQueueAccordion.tsx` | 底部固定的运行队列手风琴，含展开/折叠、Force Run/Cancel/Refresh 按钮 |
| `BottomDetailDrawer` | `components/BottomDetailDrawer.tsx` | 底部弹出的 HTML 内容详情抽屉 |
| `TagNameEditor` | `components/TagNameEditor.tsx` | 绝对定位的标签编辑浮层 |
| `ModalGroup` | `components/ModalGroup.tsx` | 集中渲染所有 Modal 和 Drawer 实例，减少主组件 JSX 嵌套 |

---

## 5. 数据流图

```mermaid
flowchart TB
    subgraph SiteTSX ["Site.tsx (主组件)"]
        Render["渲染层：JSX 组合"]
    end

    subgraph Hooks ["自定义 Hooks"]
        useEnv["useEnvironment"]
        useNav["useSuiteNavigation"]
        useList["useTestCaseList"]
        useActions["useTestCaseActions"]
        useQueue["useRunningQueue"]
        useModals["useModals"]
    end

    subgraph SubComponents ["子组件"]
        Accordion["RunningQueueAccordion"]
        BottomDrawer["BottomDetailDrawer"]
        TagEditor["TagNameEditor"]
        ModalGroup["ModalGroup"]
    end

    subgraph Existing ["已有组件"]
        ThemeTest["ThemeTest"]
        TopHead["TopHead"]
        SearchPanel["SearchPanel"]
        StatisticsInfo["StatisticsInfo"]
    end

    Columns["columns.tsx"]
    Types["types.ts"]

    Types -->|"类型 & 常量"| Hooks
    Types -->|"类型"| Columns

    useEnv -->|"environmentId"| useList
    useEnv -->|"environmentId"| useQueue
    useEnv -->|"environmentId"| useActions

    useNav -->|"activeKey, urlSuiteId"| useList
    useNav -->|"activeKey"| useQueue
    useNav -->|"activeKey, urlSuiteId"| useActions
    useNav -->|"activeKey, refetch"| useModals

    useList -->|"testCases, searchFilters, pagination"| useActions
    useList -->|"handleSearch"| useModals

    useQueue -->|"setIsAccordionExpanded, refetchQueueData"| useActions

    Hooks -->|"状态 & 回调"| Render

    Render --> ThemeTest
    Render --> TopHead
    Render --> SearchPanel
    Render --> StatisticsInfo
    Render --> Accordion
    Render --> BottomDrawer
    Render --> TagEditor
    Render --> ModalGroup

    Columns -->|"列配置"| Render
```

---

## 6. Bug 修复记录

### 6.1 双重 `fetchTestCases` 请求

**原因**：原代码中存在两个 `useEffect` 均监听 `searchFilters` 变化：

- **第 1217 行**：延迟 **2000ms** 调用 `fetchTestCases`，依赖 `[activeKey, pagination, searchFilters, urlSuiteId, sortInfo]`
- **第 3275 行**：延迟 **300ms** 调用 `fetchTestCases`，依赖 `[searchFilters]`

当 `searchFilters` 变化时，两个 Effect 均触发，300ms 的先执行、2000ms 的后执行，导致同一数据被请求两次。

**修复**：在 `useTestCaseList.ts` 中合并为 **单一 Effect**，统一 300ms 防抖：

```typescript
useEffect(() => {
    const suiteId = getEffectiveSuiteId();
    if (suiteId) {
        const timer = setTimeout(() => fetchTestCases(suiteId), 300);
        return () => clearTimeout(timer);
    } else {
        setTestCases([]);
    }
}, [activeKey, pagination.current, pagination.pageSize, searchFilters,
    urlSuiteId, sortInfo, selectedMapType, environmentId]);
```

### 6.2 `selectedVersion` 伪状态

**原因**：`const [selectedVersion] = useState<string>('V1.0.1')` 声明为状态但从未调用 setter。

**修复**：改为 `types.ts` 中导出的常量：

```typescript
export const SELECTED_VERSION = 'V1.0.1';
```

---

## 7. 开发指引

### 7.1 新增一个状态

1. 确定该状态属于哪个业务域（Suite 导航 / 用例列表 / 用例操作 / 运行队列 / 弹框 / 环境）。
2. 在对应的 Hook 文件内添加 `useState`。
3. 在 Hook 的返回对象中暴露状态和 setter。
4. 在 `Site.tsx` 中通过 `hookName.stateName` 访问。

### 7.2 新增一个弹框 / 抽屉

1. 在 `hooks/useModals.ts` 中添加可见性状态和关联数据。
2. 在 `useModals` 返回值中暴露状态和操作函数。
3. 在 `components/ModalGroup.tsx` 中添加对应的 Modal/Drawer 组件渲染。
4. 在 `Site.tsx` 的 `<ModalGroup>` 中传入新的 props。

### 7.3 新增一个操作按钮

1. 在 `hooks/useTestCaseActions.ts` 中添加 handler 函数。
2. 在 `useTestCaseActions` 返回值中暴露该函数。
3. 在 `Site.tsx` 的按钮区域添加 `<Button>` 并绑定 `testCaseActions.handleXxx`。

### 7.4 修改表格列

1. 编辑 `columns.tsx` 中的 `getTestCaseColumns()` 函数。
2. 如需新的回调依赖，在 `ColumnDeps` 接口中添加，并在 `Site.tsx` 的 `useMemo` 中传入。

### 7.5 新增一个共享类型

1. 在 `types.ts` 中定义接口并 `export`。
2. 在需要使用的文件中 `import type { XxxType } from '../types'`。

---

## 8. 文件行数汇总

| 文件 | 行数 | 职责 |
|------|------|------|
| `Site.tsx` | 353 | 主组件，组合 + 渲染 |
| `types.ts` | 181 | 类型定义、常量、工具函数 |
| `columns.tsx` | 376 | 表格列配置 |
| `hooks/useEnvironment.ts` | 60 | 环境初始化 |
| `hooks/useSuiteNavigation.ts` | 161 | Suite 导航 |
| `hooks/useTestCaseList.ts` | 167 | 用例数据 & 搜索 |
| `hooks/useTestCaseActions.ts` | 326 | 用例操作 |
| `hooks/useRunningQueue.ts` | 163 | 运行队列 |
| `hooks/useModals.ts` | 273 | 弹框管理 |
| `components/RunningQueueAccordion.tsx` | 96 | 手风琴组件 |
| `components/BottomDetailDrawer.tsx` | 22 | 详情抽屉 |
| `components/TagNameEditor.tsx` | 41 | 标签编辑器 |
| `components/ModalGroup.tsx` | 120 | Modal 集中渲染 |
| **合计** | **2 339** | — |
