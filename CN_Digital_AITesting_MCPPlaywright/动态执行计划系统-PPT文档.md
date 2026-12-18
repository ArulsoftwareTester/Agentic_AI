# 动态执行计划系统 - PPT 文档

---

## 第一部分：系统概述

### 1.1 什么是动态执行计划？

动态执行计划系统是一个智能化的测试用例执行框架，能够：

1. **自动解析依赖关系**：根据变量契约自动识别测试步骤之间的依赖关系
2. **生成最优执行顺序**：确保每个步骤在正确的时机执行
3. **变量自动传递**：输出变量自动写入变量池，输入变量自动从变量池读取
4. **支持多种执行模式**：RunFromStart、RunFromStandard、Lock

### 1.2 核心设计原则

> **TestStepComplete 是最新的标准化步骤，是所有执行的唯一数据源**

这句话的含义：

1. **唯一性**：TestStepComplete 是标准化后的步骤，包含最新的步骤定义
2. **权威性**：所有执行模式都应该基于 TestStepComplete
3. **一致性**：确保所有执行场景使用相同的数据源，避免数据不一致

---

## 第二部分：执行模式详解

### 2.1 三种执行模式

| 执行模式 | 数据源 | 变量替换策略 | 适用场景 |
|---------|--------|------------|---------|
| RunFromStart | TestStepComplete（先标准化） | ReplaceVariablesInJson | 首次执行、步骤变更后 |
| RunFromStandard | TestStepComplete | ReplaceVariablesInJson | 标准化后重复执行 |
| Lock | GenPhase_TestScript | ReplaceVariables | 脚本已锁定，直接执行 |

### 2.2 核心公式

```
RunFromStart = 标准化 + RunFromStandard
```

**解释**：
- RunFromStart 不是直接使用原始 TestCaseDetail
- 而是先执行标准化流程，生成 TestStepComplete
- 然后以 RunFromStandard 模式执行

### 2.3 执行模式流程图

```
┌─────────────────────────────────────────────────────────────────┐
│                        用户选择执行模式                           │
└─────────────────────────────────────────────────────────────────┘
                                │
                                ▼
                    ┌───────────────────────┐
                    │   判断执行模式类型      │
                    └───────────────────────┘
                                │
          ┌─────────────────────┼─────────────────────┐
          │                     │                     │
          ▼                     ▼                     ▼
    ┌───────────┐        ┌───────────┐        ┌───────────┐
    │RunFromStart│        │RunFromStandard│     │   Lock    │
    └───────────┘        └───────────┘        └───────────┘
          │                     │                     │
          ▼                     │                     │
    ┌───────────┐               │                     │
    │ 先标准化   │               │                     │
    │ 生成      │               │                     │
    │TestStep   │               │                     │
    │ Complete  │               │                     │
    └───────────┘               │                     │
          │                     │                     │
          ▼                     ▼                     ▼
    ┌─────────────────────────────────────────────────────────┐
    │              使用 TestStepComplete 执行                  │
    │                                                         │
    │  RunFromStandard: ReplaceVariablesInJson 替换变量值      │
    │  Lock: 从 GenPhase_TestScript 获取模板                   │
    └─────────────────────────────────────────────────────────┘
                                │
                                ▼
                    ┌───────────────────────┐
                    │      执行测试步骤       │
                    └───────────────────────┘
```

---

## 第三部分：变量替换机制

### 3.1 三种脚本数据源的区别

| 数据源 | 格式 | 内容 | 层级 | 说明 |
|--------|------|------|------|------|
| TestStepComplete | JSON | 标准化后的步骤列表（自然语言） | 步骤列表 | 标准化后的步骤定义，是所有执行的唯一数据源 |
| GenPhase_TestScript | Python | 每个步骤的脚本模板（含占位符） | 单步脚本 | 生成阶段的模板，包含 `{uservarname}` 占位符 |
| TestScript | Python | 每个步骤的实际执行脚本 | 单步脚本 | 真正执行的脚本，占位符已被替换为真实值 |

**关键理解**：
- TestStepComplete 是"步骤列表"，包含多个步骤的自然语言描述
- GenPhase_TestScript 和 TestScript 是"单步脚本"，每个步骤对应一条记录
- GenPhase_TestScript 是模板，TestScript 是执行结果
- 三者是**不同层级**的数据，各有用途

**数据流转关系**：

```
TestStepComplete（步骤列表 - JSON）
    │
    ├──[RunFromStandard]──→ Post to AI → TestScript（执行脚本）
    │                                    │
    │                                    └──[逆向替换]──→ GenPhase_TestScript（模板）
    │
    └──[Lock模式]──→ GenPhase_TestScript → 替换占位符 → TestScript
```

### 3.2 变量替换策略

#### RunFromStandard 模式

```
TestStepComplete（JSON）
    │
    ├── 获取最新变量值（从 TestCaseVariableEntity）
    │
    ├── ReplaceVariablesInJson 替换 JSON 中的变量值
    │
    └── Post to AI → 生成可执行脚本
```

**为什么需要替换？**
- 用户可能在界面修改变量值
- TestStepComplete 中的值是标准化时的值，不会自动更新
- 需要用最新变量值替换，确保执行正确

#### Lock 模式

```
GenPhase_TestScript（Python 模板）
    │
    ├── 包含 {uservarname} 占位符
    │
    ├── 获取最新变量值
    │
    └── ReplaceVariables 替换占位符 → 可执行脚本
```

### 3.3 变量替换代码逻辑

```csharp
// VariableReplacementHelper.ProcessTestCaseVariables

if (executionType == TestCaseExecutionType.Lock)
{
    // Lock 模式：替换 Python 脚本中的占位符
    replacedContent = ReplaceVariables(testStepContent, inputVariables);
}
else
{
    // RunFromStandard 模式：替换 JSON 中的变量值
    replacedContent = ReplaceVariablesInJson(testStepContent, inputVariables);
}
```

---

## 第四部分：5大执行场景

### 4.1 场景总览

| 场景 | 执行模式 | 数据源 | 变量替换 |
|------|---------|--------|---------|
| Suite Batch Run - Lock | Lock | GenPhase_TestScript | ReplaceVariables |
| Suite Batch Run - Standard | RunFromStandard | TestStepComplete | ReplaceVariablesInJson |
| Suite Batch Run - Start | RunFromStandard | TestStepComplete | ReplaceVariablesInJson |
| Detail 页面 - Run From Start | RunFromStandard | TestStepComplete | ReplaceVariablesInJson |
| Detail 页面 - Run From Standard | RunFromStandard | TestStepComplete | ReplaceVariablesInJson |

### 4.2 场景详解

#### 场景1：Suite Batch Run - Lock Case

```
用户操作：在 Suite 页面批量执行已锁定的测试用例

执行流程：
1. 获取 LockTestCaseQueryEntity.GenPhase_TestScript
2. 获取最新变量值（从 TestCaseVariableEntity）
3. ReplaceVariables 替换 {uservarname} 占位符
4. 生成 test_script
5. 执行 test_script

数据流：
LockTestCaseQueryEntity → GenPhase_TestScript → ReplaceVariables → test_script → 执行
```

#### 场景2：Suite Batch Run - RunFromStandard Case

```
用户操作：在 Suite 页面批量执行标准化后的测试用例

执行流程：
1. 获取 TestCaseEntity.TestStepComplete
2. 获取最新变量值
3. ReplaceVariablesInJson 替换 JSON 中的变量值
4. Post to AI → 生成可执行脚本
5. 执行脚本

数据流：
TestCaseEntity → TestStepComplete → ReplaceVariablesInJson → Post to AI → 执行
```

#### 场景3：Suite Batch Run - RunFromStart Case

```
用户操作：在 Suite 页面批量执行，选择 Run From Start

执行流程：
1. 检查 TestStepComplete 是否为空
2. 如果为空，先执行标准化
3. 标准化完成后，TestStepComplete 有值
4. 转换为 RunFromStandard 模式
5. 同场景2

数据流：
TestCaseDetail → 标准化 → TestStepComplete → ReplaceVariablesInJson → 执行
```

#### 场景4：Detail 页面 - Run From Start

```
用户操作：在测试用例详情页面点击 "Run From Start"

执行流程：
1. 先执行标准化
2. 标准化完成后，TestStepComplete 有值
3. 转换为 RunFromStandard 模式
4. 同场景5

数据流：
TestCaseDetail → 标准化 → TestStepComplete → ReplaceVariablesInJson → 执行
```

#### 场景5：Detail 页面 - Run From Standard

```
用户操作：在测试用例详情页面点击 "Run From Standard"

执行流程：
1. 获取 TestStepComplete
2. 获取最新变量值
3. ReplaceVariablesInJson 替换
4. Post to AI → 执行

数据流：
TestStepComplete → ReplaceVariablesInJson → Post to AI → 执行
```

---

## 第五部分：重要业务场景

### 5.1 场景总览

| # | 场景 | 入口 | 执行模式 | 数据源 | 变量替换 |
|---|------|------|---------|--------|---------|
| 1 | Suite Batch Run - Locked | CreateTestCaseRunBatch | Lock | GenPhase_TestScript | ReplaceVariables |
| 2 | Suite Batch Run - Run From Start | CreateTestCaseRunBatch | RunFromStandard | TestStepComplete | ReplaceVariablesInJson |
| 3 | Suite Batch Run - Run From Standard | CreateTestCaseRunBatch | RunFromStandard | TestStepComplete | ReplaceVariablesInJson |
| 4 | Detail 页面 - Run From Start | CreateTestCaseMonitorRun | RunFromStandard | TestStepComplete | ReplaceVariablesInJson |
| 5 | Detail 页面 - Run From Standard | CreateTestCaseStandardRun | RunFromStandard | TestStepComplete | ReplaceVariablesInJson |

### 5.2 场景1：Suite Batch Run - Locked Case

**用户操作**：在 Suite 页面批量执行已锁定的测试用例

**执行流程**：
```
1. CreateTestCaseRunBatch 入口
2. 遍历 testCases，判断 IsLockQuery = true
3. 从 LockTestCaseQueryEntity 获取 GenPhase_TestScript
4. VariableReplacementHelper.ProcessTestCaseVariables(Lock, ...)
5. ReplaceVariables 替换 {uservarname} 占位符
6. 生成 test_script，执行
```

**数据流**：
```
LockTestCaseQueryEntity → GenPhase_TestScript → ReplaceVariables → test_script → 执行
```

**关键点**：
- Lock 模式使用 GenPhase_TestScript 作为模板
- ReplaceVariables 替换所有位置的占位符
- GenPhase_TestScript 本身不被修改，仅作为模板使用

### 5.3 场景2：Suite Batch Run - Run From Start

**用户操作**：在 Suite 页面批量执行，选择 Run From Start

**执行流程**：
```
1. CreateTestCaseRunBatch 入口
2. 检查 TestStepComplete 是否为空
3. 如果为空，先执行标准化 CreateStandardTestCaseBatch
4. 标准化完成后，TestStepComplete 有值
5. 转换为 RunFromStandard 模式执行
```

**数据流**：
```
TestCaseDetail → 标准化 → TestStepComplete → ReplaceVariablesInJson → 执行
```

**关键点**：
- RunFromStart 会先标准化，然后变为 RunFromStandard
- 标准化确保所有 Case 都有 TestStepComplete

### 5.4 场景3：Suite Batch Run - Run From Standard

**用户操作**：在 Suite 页面批量执行标准化后的测试用例

**执行流程**：
```
1. CreateTestCaseRunBatch 入口
2. 遍历 testCases，判断 TestStepComplete 非空
3. executionType = RunFromStandard
4. VariableReplacementHelper.ProcessTestCaseVariables(RunFromStandard, ...)
5. ReplaceVariablesInJson 替换 JSON 中的变量值
6. Post to AI → 执行
```

**数据流**：
```
TestCaseEntity → TestStepComplete → ReplaceVariablesInJson → Post to AI → 执行
```

**关键点**：
- 使用最新变量值替换 TestStepComplete 中的变量
- 确保用户修改变量值后执行使用新值

### 5.5 场景4：Detail 页面 - Run From Start

**用户操作**：在测试用例详情页面点击 "Run From Start"

**执行流程**：
```
1. CreateTestCaseMonitorRun 入口
2. 先执行标准化
3. 标准化完成后，TestStepComplete 有值
4. 转换为 RunFromStandard 模式执行
```

**数据流**：
```
TestCaseDetail → 标准化 → TestStepComplete → ReplaceVariablesInJson → 执行
```

**关键点**：
- RunFromStart = 标准化 + RunFromStandard
- 确保所有执行都基于标准化后的步骤

### 5.6 场景5：Detail 页面 - Run From Standard

**用户操作**：在测试用例详情页面点击 "Run From Standard"

**执行流程**：
```
1. CreateTestCaseStandardRun 入口
2. 保存变量契约 SaveVariableContracts
3. 获取 TestStepComplete
4. 获取 In 参数变量，从全局变量池获取值
5. ReplaceVariablesInJson 替换变量值
6. 同步更新 TestCaseEntity.TestStepComplete
7. Post to AI → 执行
```

**数据流**：
```
TestStepComplete → ReplaceVariablesInJson → Post to AI → 执行
```

**关键点**：
- 同步更新 TestCaseEntity.TestStepComplete，确保 batch run 获取最新
- 使用最新变量值替换

### 5.7 场景对比矩阵

| 对比维度 | 场景1: Batch-Lock | 场景2: Batch-Start | 场景3: Batch-Standard | 场景4: Detail-Start | 场景5: Detail-Standard |
|---------|-------------------|--------------------|-----------------------|---------------------|----------------------|
| 入口方法 | CreateTestCaseRunBatch | CreateTestCaseRunBatch | CreateTestCaseRunBatch | CreateTestCaseMonitorRun | CreateTestCaseStandardRun |
| 是否标准化 | 否 | 是（先标准化） | 否（已标准化） | 是（先标准化） | 否（已标准化） |
| 执行模式 | Lock | RunFromStandard | RunFromStandard | RunFromStandard | RunFromStandard |
| 数据源 | GenPhase_TestScript | TestStepComplete | TestStepComplete | TestStepComplete | TestStepComplete |
| 变量替换方法 | ReplaceVariables | ReplaceVariablesInJson | ReplaceVariablesInJson | ReplaceVariablesInJson | ReplaceVariablesInJson |
| 是否更新 TestCaseEntity | 否 | 否 | 否 | 否 | **是** |

### 5.8 核心技术实现

```csharp
// 变量替换核心逻辑
if (executionType == TestCaseExecutionType.Lock)
{
    // Lock 模式：替换 Python 脚本中的占位符
    replacedContent = ReplaceVariables(testStepContent, inputVariables);
}
else
{
    // RunFromStandard 模式：替换 JSON 中的变量值
    replacedContent = ReplaceVariablesInJson(testStepContent, inputVariables);
}
```

---

## 第六部分：核心原则总结

### 6.1 唯一数据源原则

> **TestStepComplete 是最新的标准化步骤，是所有执行的唯一数据源**

**具体含义**：

1. **RunFromStart**：先标准化生成 TestStepComplete，然后使用它执行
2. **RunFromStandard**：直接使用 TestStepComplete 执行
3. **Lock**：GenPhase_TestScript 是从 TestScript 逆向生成的模板

### 6.2 GenPhase_TestScript 生成机制

> **GenPhase_TestScript 是智能逆向生成的脚本模板**

**生成时机**：
- **第1次 Run From Standard**：用户还没有添加用户变量，不会生成 GenPhase_TestScript
- **第2次 Run From Standard**：用户已添加用户变量，有变量契约，才会生成 GenPhase_TestScript

**智能生成算法**：
```
1. 获取当前 TestScript（执行后的脚本）
2. 获取上一次的 TestScript（用于比较变化）
3. 比较两次 TestScript，找出变化点
4. 结合变量契约（TestCaseVariableEntity）进行逆向替换
5. 使用智能算法：
   - SmartReplaceWithCache：智能替换，考虑引号和大小写
   - HeuristicReplaceWithCache：启发式匹配
   - TestScriptComparer：比较脚本变化
6. 生成 GenPhase_TestScript（包含 {uservarname} 占位符）
```

**数据流**：
```
第1次执行：
TestStepComplete → Post to AI → TestScript（无变量契约，不生成模板）

第2次执行（用户已添加变量）：
TestStepComplete → Post to AI → TestScript
                                    │
                                    ├── 比较：当前 TestScript vs 上一次 TestScript
                                    │
                                    └── 逆向替换：真实值 → {uservarname}
                                            │
                                            └── GenPhase_TestScript（模板）
```

### 6.3 GenPhase_TestScript 生成规则

> **只有满足以下条件的步骤才会生成 GenPhase_TestScript**

| 条件 | 说明 |
|------|------|
| 非 Lock 状态 | Lock 状态下不生成，保持模板状态 |
| 有变量契约 | TestCaseVariableEntity 中有该步骤的变量记录 |
| TestScript 包含变量值 | TestScript 中包含变量的 OriginalValue |
| 非特殊步骤 | 不是 login、start、end、Workflow formatted prompt words |

**过滤规则**：
```csharp
// 过滤掉特殊记录（start、end、Workflow formatted prompt words、login 等）
// login 是第0步，不需要插入 genphase_testscript
var actualTestSteps = runResultList.Data
    .Where(r => !string.IsNullOrEmpty(r.TestScript) && 
                !r.TestSteps.Contains("Workflow formatted prompt words") && 
                !r.TestSteps.StartsWith("start") && 
                !r.TestSteps.StartsWith("end") &&
                !r.TestSteps.ToLower().Contains("login"))
    .OrderBy(r => r.BaseCreateTime)
    .ToList();
```

### 6.4 变量替换原则

> **所有执行模式都应该在执行时进行变量替换，确保使用最新值**

**具体含义**：

1. **RunFromStandard**：用户可能修改变量值，需要用最新值替换
2. **Lock**：GenPhase_TestScript 是模板，需要用最新值替换占位符

### 6.5 数据一致性原则

> **Unlock → Lock 流程会自动同步 LockTestCaseQueryEntity**

**具体含义**：

1. 删除步骤后，TestStepComplete 更新
2. 执行 Run From Standard，TestCaseRunResultEntity 更新
3. Unlock 删除旧的 LockTestCaseQueryEntity
4. Lock 从最新的 TestCaseRunResultEntity 复制数据

### 6.6 Lock 状态下的特殊原则

> **Lock 状态下不生成/不修改 GenPhase_TestScript**

**原因**：
1. GenPhase_TestScript 是模板，应始终保持 `{uservarname}` 占位符状态
2. Lock 状态下，模板已被"锁定"，不应被逆向替换修改
3. Lock 模式执行时，只是用最新变量值替换占位符生成 test_script，模板本身不变

**生成规则**：

| 状态 | 是否生成 GenPhase_TestScript | 原因 |
|------|------------------------------|------|
| 非 Lock 状态 + 有变量契约 | ✅ 生成 | 需要从 TestScript 逆向生成模板 |
| 非 Lock 状态 + 无变量契约 | ❌ 不生成 | 第1次执行，用户未添加变量 |
| **Lock 状态** | **❌ 不生成** | **模板已存在，不应被修改** |

**Lock 模式下的变量值获取**：

> **Lock 模式下优先使用当前测试用例的变量值**

**原因**：用户可能在 Lock 后修改变量值，需要使用最新值

**数据流**：
```
Lock 模式执行：
GenPhase_TestScript（模板，含 {uservarname}）
    │
    ├── 获取最新变量值（优先当前测试用例）
    │
    └── ReplaceVariables 替换占位符 → test_script（执行脚本）
    
注意：GenPhase_TestScript 本身不被修改
```

---

## 第七部分：Lock 模式变量替换机制

### 7.1 SuiteId 传递机制

> **SuiteId 直接传递到 TestCaseRunHistoryEntity，不再查询 SuitTestCaseMapEntity 表**

**原因**：
1. SuitTestCaseMapEntity 表是空的
2. Suite 表中有 testcaseids 字段存储测试用例ID列表
3. 直接传递更高效，避免额外查询

**实现方式**：
```csharp
// TestCaseHistoryEntity.cs
public long SuiteId { get; set; }

// TestCaseBLL.cs
public static TestCaseRunHistoryEntity MapToTestCaseRunHistoryEntity(TestCaseEntity testCaseEntity, string environmentId, long suiteId = 0)
{
    TestCaseRunHistoryEntity testCaseRunHistoryEntity = new()
    {
        // ... 其他字段
        SuiteId = suiteId
    };
    return testCaseRunHistoryEntity;
}
```

### 7.2 Lock 模式变量替换流程

```
Lock 模式执行
    │
    ├── PostTestCaseToAIAgentJob
    │   │
    │   ├── IsLockQuery?
    │   │   ├── 是 → 调用 UpdateLockTestCaseScriptWithVariables
    │   │   │           │
    │   │   │           ├── 从 LockTestCaseQueryEntity 获取所有步骤
    │   │   │           │
    │   │   │           ├── 获取全局变量
    │   │   │           │
    │   │   │           ├── 遍历每个步骤
    │   │   │           │   │
    │   │   │           │   ├── 用全局变量替换 GenPhase_TestScript 中的占位符
    │   │   │           │   │
    │   │   │           │   └── 更新 TestScript = 替换后的脚本
    │   │   │           │
    │   │   │           └── 执行 TestScript
    │   │   │
    │   │   └── 否 → 正常执行流程
```

### 7.3 关键代码位置

| 操作 | 文件 | 方法 |
|------|------|------|
| 更新 Lock 测试用例脚本 | `PostTestCaseToAIAgentJob.cs` | `UpdateLockTestCaseScriptWithVariables` |
| 获取 SuiteId | `TestCaseBLL.cs` | `MapToTestCaseRunHistoryEntity` |
| SuiteId 字段定义 | `TestCaseHistoryEntity.cs` | `SuiteId` 属性 |

---

## 第八部分：最佳实践

### 8.1 推荐操作流程

```
1. 创建/编辑测试用例
   │
   ▼
2. Run From Start（首次执行，标准化）
   │
   ▼
3. 检查结果，修改变量值（如需要）
   │
   ▼
4. Run From Standard（重复执行，使用最新变量值）
   │
   ▼
5. 如果需要锁定脚本：
   - 先执行 Run From Standard（确保数据最新）
   - 点击 Lock（锁定当前脚本）
```

### 8.2 注意事项

1. **修改变量值后**：需要重新执行才能生效
2. **删除步骤后**：先执行 Run From Standard，再 Lock
3. **Lock 模式**：不会自动更新，需要手动 Unlock → Lock

---

## 第九部分：技术实现要点

### 9.1 核心类说明

| 类名 | 职责 |
|------|------|
| VariableReplacementHelper | 变量替换核心逻辑 |
| TestCaseExecutionService | 执行模式判断和数据源获取 |
| LockTestCaseQueryService | Lock 模式数据管理 |
| PostTestCaseToAIAgentJob | Lock 模式变量替换执行 |

### 9.2 关键方法

#### VariableReplacementHelper.ProcessTestCaseVariables

```csharp
/// 【执行模式数据源】
/// - Lock 模式：使用 GenPhase_TestScript（Python 脚本模板）
/// - RunFromStandard 模式：使用 TestStepComplete（JSON 格式）

/// 【执行模式替换策略】
/// - Lock 模式：ReplaceVariables 替换 {uservarname} 占位符
/// - RunFromStandard 模式：ReplaceVariablesInJson 替换 JSON 中的变量值
```

#### TestCaseExecutionService.ProcessVariableReplacement

```csharp
/// 【执行模式数据源】
/// - Lock 模式：不在这里进行变量替换，在 PostTestCaseToAIAgentJob 中处理
/// - RunFromStandard/RunFromStart：使用 TestStepComplete

/// 【调用 VariableReplacementHelper 逻辑】
/// - Lock 模式：跳过变量替换，使用原始 TestStepComplete
/// - RunFromStandard/RunFromStart：传入 TestCaseExecutionType.RunFromStandard + testStepComplete
```

#### PostTestCaseToAIAgentJob.UpdateLockTestCaseScriptWithVariables

```csharp
/// 【场景说明】
/// 用户修改全局变量后，batch run时应该用新的变量值替换 GenPhase_TestScript 中的占位符
/// 替换后的结果存入 TestScript，然后执行 TestScript

/// 【执行流程】
/// 1. 从 LockTestCaseQueryEntity 获取所有步骤
/// 2. 直接使用传递的 SuiteId
/// 3. 获取全局变量（从 TestCaseVariableEntity 表）
/// 4. 遍历每个步骤，用全局变量替换 GenPhase_TestScript 中的 {uservarname} 占位符
/// 5. 更新每个步骤的 TestScript = 替换后的脚本
```

---

## 总结

### 核心要点

1. **RunFromStart = 标准化 + RunFromStandard**
2. **TestStepComplete 是唯一数据源**
3. **所有模式都需要变量替换**
4. **Unlock → Lock 自动同步数据**
5. **GenPhase_TestScript 只对有变量的步骤生成**
6. **Lock 模式下变量替换在 PostTestCaseToAIAgentJob 中处理**
7. **SuiteId 直接传递，不再查询 SuitTestCaseMapEntity 表**

### 架构优势

1. **一致性**：所有执行模式使用统一的数据源和替换策略
2. **可维护性**：清晰的分层架构，职责明确
3. **可扩展性**：易于添加新的执行模式或变量替换策略
4. **高效性**：直接传递 SuiteId，避免额外查询
