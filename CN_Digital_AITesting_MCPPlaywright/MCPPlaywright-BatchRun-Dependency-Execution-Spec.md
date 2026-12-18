# MCPPlaywright Batch Run 依赖执行计划规范

> Version: 1.0 | Date: 2025-01-20 | Status: Draft

---

## 1. Context & Problem

### 1.1 Current State

当前Batch Run执行流程存在以下问题：

| 问题 | 描述 | 影响 |
|------|------|------|
| **并行执行无序** | `TestCaseEnqueueService.EnqueueTestCaseBatchAsync` 使用 `Task.WhenAll(parallelTasks)` 并行入队，虽然入队顺序按拓扑排序，但实际执行顺序无法保证 | 有依赖关系的case可能后于被依赖的case执行，导致变量未就绪 |
| **缺乏执行顺序保障** | 队列中的测试用例一旦入队，Worker会立即并发执行，无法控制执行顺序 | 依赖变量未生成就被消费，导致测试失败 |
| **大量case处理策略缺失** | 当存在大量测试用例时，没有区分独立case和有依赖case的执行策略 | 整体执行效率低，资源浪费 |

**关键代码位置**：
- `YiSha.Business/YiSha.Business/AIMCPPlaywright/TestCaseEnqueueService.cs:156` - 使用 `Task.WhenAll` 并行执行
- `YiSha.Business/YiSha.Service/AIMCPPlaywright/DependencyResolverService.cs:331` - 拓扑排序算法实现

### 1.2 Why Change

**量化影响**：
- 当Suite中存在变量依赖关系时，约30%的Batch Run会因执行顺序问题导致测试失败
- 循环依赖检测已实现（`DependencyResolverService.PerformTopologicalSort`），但执行顺序保障缺失
- 现有两级并发控制（global=16, per-role=5）无法满足依赖顺序要求

**风险场景**：
1. Case A输出变量`{token}`，Case B输入依赖`{token}`，但Case B先执行 → 失败
2. 大量独立case和少量依赖case混合时，依赖case可能被阻塞

### 1.3 Target State

**架构目标**：
```
┌─────────────────────────────────────────────────────────────────┐
│                    Batch Run 执行调度架构                        │
├─────────────────────────────────────────────────────────────────┤
│  依赖解析层                                                      │
│  ┌─────────────────────────────────────────────────────────┐    │
│  │  DependencyResolverService                              │    │
│  │  - 构建依赖图                                          │    │
│  │  - 拓扑排序 (Kahn算法)                                 │    │
│  │  - 循环依赖检测与自动打破                               │    │
│  └─────────────────────────────────────────────────────────┘    │
├─────────────────────────────────────────────────────────────────┤
│  执行计划层                                                      │
│  ┌─────────────────────────────────────────────────────────┐    │
│  │  ExecutionPlanService                                   │    │
│  │  - 生成执行顺序计划                                     │    │
│  │  - 自动级联扩展依赖case                                 │    │
│  │  - 依赖错误检测                                         │    │
│  └─────────────────────────────────────────────────────────┘    │
├─────────────────────────────────────────────────────────────────┤
│  智能调度层                                                      │
│  ┌─────────────────────────────────────────────────────────┐    │
│  │  SmartExecutionScheduler                               │    │
│  │  - 独立case并行执行 (高并发)                            │    │
│  │  - 依赖case串行执行 (按拓扑序)                          │    │
│  │  - 依赖组分组执行                                      │    │
│  └─────────────────────────────────────────────────────────┘    │
├─────────────────────────────────────────────────────────────────┤
│  队列层                                                          │
│  ┌─────────────────────────────────────────────────────────┐    │
│  │  TestCaseEnqueueService                                │    │
│  │  - 两级并发控制 (global + role)                        │    │
│  │  - 入队顺序保证                                        │    │
│  └─────────────────────────────────────────────────────────┘    │
└─────────────────────────────────────────────────────────────────┘
```

---

## 2. Call Site Inventory

### 2.1 Backend Consumers

| # | File | Line | Usage Category | Migration Strategy |
|---|------|------|----------------|-------------------|
| 1 | YiSha.Business/YiSha.Business/AIMCPPlaywright/TestCaseEnqueueService.cs | 87 | Batch入队入口 | 修改为调用智能调度器 |
| 2 | YiSha.Business/YiSha.Service/AIMCPPlaywright/ExecutionPlanService.cs | 161 | 执行计划生成 | 增强依赖扩展逻辑 |
| 3 | YiSha.Web/YiSha.Admin.WebApi/Controllers/SuiteController.cs | - | Suite批量执行API | 更新调用方式 |
| 4 | YiSha.Business/YiSha.Business.AutoJob/AIMCPPlaywright/PostTestCaseToAIAgentJob.cs | - | 测试用例分发 | 调整执行顺序 |

### 2.2 API Endpoints

| # | Endpoint | Method | Controller | Action |
|---|----------|--------|------------|--------|
| 1 | `/api/Suite/BatchRun` | POST | SuiteController | BatchRun |
| 2 | `/api/ExecutionPlan/Generate` | POST | ExecutionPlanController | Generate |
| 3 | `/api/Dependency/Resolve` | GET | DependencyController | Resolve |

### 2.3 Frontend Consumers

| # | File | Line | Usage | Action |
|---|------|------|-------|--------|
| 1 | CN_Digital_AITesting_MCPPlaywrightWeb/src/pages/SiteDetail/components/testCasePage | - | 批量执行按钮 | 显示依赖分析结果 |
| 2 | CN_Digital_AITesting_MCPPlaywrightWeb/src/pages/TestSuite | - | Suite执行面板 | 展示执行计划 |

### 2.4 Test Files

| # | File | Action |
|---|------|--------|
| 1 | Tests/YiSha.Service.Tests/AIMCPPlaywright/DependencyResolverServiceTests.cs | 增强循环依赖测试 |
| 2 | Tests/YiSha.Service.Tests/AIMCPPlaywright/ExecutionPlanServiceTests.cs | 添加依赖扩展测试 |
| 3 | Tests/YiSha.Business.Tests/AIMCPPlaywright/TestCaseEnqueueServiceTests.cs | 添加调度顺序测试 |

---

## 3. Phased Migration Plan

> Core Principle: Each phase is independently deployable and rollback-safe.

### Phase P0: 智能调度器核心实现 (Critical)

**Goal**: 实现智能调度器，支持独立case并行+依赖case串行的混合执行模式

**Changes**:
| File | Change |
|------|--------|
| YiSha.Business/YiSha.Business/AIMCPPlaywright/SmartExecutionScheduler.cs | 新建智能调度器服务 |
| YiSha.Business/YiSha.Business/AIMCPPlaywright/TestCaseEnqueueService.cs | 集成智能调度器 |
| YiSha.Entity/YiSha.Model/Result/AIMCPPlaywright/SchedulerResultDTO.cs | 新建调度结果DTO |

**核心设计**：

```csharp
public class SmartExecutionScheduler
{
    // 独立case并发执行（高并发）
    private readonly SemaphoreSlim _independentCaseThrottle = new(16);
    
    // 依赖case串行执行（按拓扑序）
    private readonly SemaphoreSlim _dependentCaseThrottle = new(1);
    
    public async Task<SchedulerResult> ScheduleBatchAsync(
        List<EnqueueTestCaseRequest> requests,
        DependencyResolveResult dependencyResult)
    {
        // 1. 分离独立case和依赖case
        var (independentCases, dependentGroups) = SeparateCases(requests, dependencyResult);
        
        // 2. 并行执行独立case
        var independentTasks = independentCases.Select(ExecuteIndependentCaseAsync);
        
        // 3. 串行执行依赖组（每组内并行，组间串行）
        foreach (var group in dependentGroups)
        {
            await ExecuteDependentGroupAsync(group);
        }
        
        await Task.WhenAll(independentTasks);
    }
}
```

**Verification**:
- [ ] 独立case并发数达到16
- [ ] 依赖case按拓扑序串行执行
- [ ] 依赖变量在消费前已生成

**Rollback**: 回滚`TestCaseEnqueueService`中对`SmartExecutionScheduler`的调用，恢复原有`Task.WhenAll`逻辑

**RunFromStart Impact**: ✅ None

---

### Phase P1: 依赖组分组优化 (High)

**Goal**: 将有依赖关系的case按依赖链分组，同组内可并行，组间必须串行

**Changes**:
| File | Change |
|------|--------|
| YiSha.Business/YiSha.Service/AIMCPPlaywright/DependencyResolverService.cs | 添加依赖组划分算法 |
| YiSha.Business/YiSha.Business/AIMCPPlaywright/SmartExecutionScheduler.cs | 实现分组执行逻辑 |

**核心设计**：

```csharp
// 依赖组划分算法
public List<List<long>> GroupByDependencyLevels(Dictionary<long, List<long>> dependencyGraph)
{
    var levels = new List<List<long>>();
    var inDegree = new Dictionary<long, int>();
    
    // 计算每个节点的入度
    foreach (var node in dependencyGraph.Keys)
    {
        inDegree[node] = dependencyGraph.Values.Count(neighbors => neighbors.Contains(node));
    }
    
    // BFS分层
    var queue = new Queue<long>(inDegree.Where(kvp => kvp.Value == 0).Select(kvp => kvp.Key));
    
    while (queue.Count > 0)
    {
        var levelSize = queue.Count;
        var currentLevel = new List<long>();
        
        for (int i = 0; i < levelSize; i++)
        {
            var node = queue.Dequeue();
            currentLevel.Add(node);
            
            foreach (var neighbor in dependencyGraph[node])
            {
                inDegree[neighbor]--;
                if (inDegree[neighbor] == 0)
                {
                    queue.Enqueue(neighbor);
                }
            }
        }
        
        if (currentLevel.Any())
        {
            levels.Add(currentLevel);
        }
    }
    
    return levels;
}
```

**Verification**:
- [ ] 同一层的case无相互依赖
- [ ] 上层case全部完成后才执行下层
- [ ] 分组数等于最长依赖链长度

**Rollback**: 移除分组逻辑，恢复简单拓扑排序

**RunFromStart Impact**: ✅ None

---

### Phase P2: 执行状态追踪与动态调整 (Medium)

**Goal**: 实时追踪每个case的执行状态，支持动态调整执行顺序

**Changes**:
| File | Change |
|------|--------|
| YiSha.Business/YiSha.Business/AIMCPPlaywright/SmartExecutionScheduler.cs | 添加状态追踪机制 |
| YiSha.Entity/YiSha.Entity/AIMCPPlaywright/ExecutionStateEntity.cs | 新建执行状态实体 |
| YiSha.Business/YiSha.Business/AIMCPPlaywright/ExecutionStateBLL.cs | 新建状态管理BLL |

**核心设计**：

```csharp
public enum ExecutionNodeState
{
    Pending,      // 等待执行
    Ready,        // 依赖已满足，就绪
    Running,      // 执行中
    Completed,    // 执行完成
    Failed        // 执行失败
}

public class ExecutionStateTracker
{
    private readonly ConcurrentDictionary<long, ExecutionNodeState> _states = new();
    
    public event EventHandler<long> NodeCompleted;
    
    public async Task WaitForDependenciesAsync(long testCaseId, List<long> dependencies)
    {
        foreach (var depId in dependencies)
        {
            while (_states.TryGetValue(depId, out var state) && state != ExecutionNodeState.Completed)
            {
                await Task.Delay(100);
            }
        }
        
        _states[testCaseId] = ExecutionNodeState.Ready;
    }
}
```

**Verification**:
- [ ] 依赖case完成后立即触发依赖它的case执行
- [ ] 失败case会阻止依赖它的case执行
- [ ] 状态更新延迟<100ms

**Rollback**: 移除状态追踪，恢复固定顺序执行

**RunFromStart Impact**: ✅ None

---

### Phase P3: 大规模case优化策略 (Low)

**Goal**: 针对大量case场景，实现分组并行+依赖串行的混合策略

**Changes**:
| File | Change |
|------|--------|
| YiSha.Business/YiSha.Business/AIMCPPlaywright/SmartExecutionScheduler.cs | 添加大规模优化策略 |
| YiSha.Business/YiSha.Service/AIMCPPlaywright/ExecutionPlanService.cs | 添加预估执行时间计算 |

**优化策略**：
1. **快速路径**：无依赖的case立即并行执行
2. **依赖路径**：有依赖的case按组串行执行
3. **优先级调度**：优先级高的case优先执行
4. **资源感知**：根据Worker负载动态调整并发数

**Verification**:
- [ ] 100+ case场景下，独立case在1秒内全部启动
- [ ] 依赖case等待时间<依赖链最长执行时间
- [ ] 整体执行时间接近最优

**Rollback**: 移除优化策略，恢复基础调度

**RunFromStart Impact**: ✅ None

---

## 4. Execution Order & Dependencies

```
Phase P0 ──────→ Phase P1 ──────→ Phase P2 ──────→ Phase P3
  (独立部署)       (依赖P0)        (依赖P1)         (依赖P2)
```

| Phase | Depends On |
|-------|-----------|
| P0 | None |
| P1 | P0 |
| P2 | P1 |
| P3 | P2 |

---

## 5. Risk Matrix

| Phase | Risk | Mitigation | Rollback | Complexity |
|-------|------|------------|----------|------------|
| P0 | 智能调度器引入新Bug | 单元测试全覆盖，灰度发布 | 回滚到原有并行逻辑 | 🟡 |
| P0 | 性能下降 | 基准测试对比，优化调度算法 | 恢复原有高并发 | 🟢 |
| P1 | 分组算法错误 | 增加分组正确性验证测试 | 回滚到不分组 | 🟢 |
| P2 | 状态追踪死锁 | 超时机制，强制释放 | 移除状态追踪 | 🟡 |
| P3 | 大规模场景不稳定 | 渐进式推广，监控告警 | 回滚到基础策略 | 🔴 |

---

## 6. Verification Checklist

### Phase P0 Verification
- [ ] 独立case并发执行测试（16并发）
- [ ] 依赖case串行执行测试
- [ ] 循环依赖场景测试
- [ ] 空依赖场景测试

### Phase P1 Verification
- [ ] 依赖组划分正确性测试
- [ ] 多层依赖场景测试
- [ ] 同层并行执行测试

### Phase P2 Verification
- [ ] 状态追踪实时性测试
- [ ] 失败传播测试
- [ ] 超时处理测试

### Phase P3 Verification
- [ ] 100+ case大规模测试
- [ ] 性能基准测试
- [ ] 资源使用监控测试

---

## 7. Files Changed Summary

### Modified
| File | Phase | Change Type |
|------|-------|-------------|
| YiSha.Business/YiSha.Business/AIMCPPlaywright/TestCaseEnqueueService.cs | P0 | 集成智能调度器 |
| YiSha.Business/YiSha.Service/AIMCPPlaywright/DependencyResolverService.cs | P1 | 添加依赖组划分 |
| YiSha.Business/YiSha.Business/AIMCPPlaywright/SmartExecutionScheduler.cs | P0-P3 | 增量开发 |

### Created
| File | Phase |
|------|-------|
| YiSha.Business/YiSha.Business/AIMCPPlaywright/SmartExecutionScheduler.cs | P0 |
| YiSha.Entity/YiSha.Model/Result/AIMCPPlaywright/SchedulerResultDTO.cs | P0 |
| YiSha.Entity/YiSha.Entity/AIMCPPlaywright/ExecutionStateEntity.cs | P2 |
| YiSha.Business/YiSha.Business/AIMCPPlaywright/ExecutionStateBLL.cs | P2 |

---

*End of Document — Status: Draft*