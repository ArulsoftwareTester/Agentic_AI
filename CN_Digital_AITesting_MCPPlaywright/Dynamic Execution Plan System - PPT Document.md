# Dynamic Execution Plan System - PPT Document

> **V3.0 Update**: This document now reflects the **Unified Three-Phase Architecture** (Edit → PreExec → Exec → PostExec). See the Architecture Spec (§〇-A) for the full phase diagram and boundary rules.

---

## Part 1: System Overview

### 1.1 What is Dynamic Execution Plan?

Dynamic Execution Plan System is an intelligent test case execution framework that can:

1. **Automatically resolve dependencies**: Automatically identify dependencies between test steps based on variable contracts
2. **Generate optimal execution order**: Ensure each step executes at the correct time
3. **Automatic variable passing**: Output variables are resolved in PreExec phase, input variables are replaced from ResolvedValueMap
4. **Support multiple execution modes**: RunFromStart, RunFromStandard, Lock

### 1.2 Core Design Principles

> **TestStepComplete is the latest standardized step and the only data source for all executions**

What this means:

1. **Uniqueness**: TestStepComplete is the standardized step containing the latest step definitions
2. **Authority**: All execution modes should be based on TestStepComplete
3. **Consistency**: Ensure all execution scenarios use the same data source to avoid data inconsistency

### 1.3 V3.0 Unified Three-Phase Architecture

The system operates in four distinct phases with strict data-flow boundaries:

| Phase | Name | Responsibility | Key Constraint |
|-------|------|----------------|----------------|
| Phase 0 | **Edit** | Define variable contracts (UserVarName, In/Out, OriginalValue, ContainsBuiltin) | No value computation, no RunGuid |
| Phase 1 | **PreExec** | Generate RunGuid, resolve variables (Out→In), build ResolvedValueMap, replace variables in step templates | Single writer for ResolvedValue |
| Phase 2 | **Exec** | Execute Dify workflow (login, step parsing, MCP invocation, script generation/execution) | Pure consumer — no variable resolution |
| Phase 3 | **PostExec** | Generate GenPhase_TestScript, auto-lock PASS steps, detect failures, zombie detection | Read-only for variables — no ResolvedValue/LastRunGuid mutation |

**Data flows forward only**: Edit → PreExec → Exec → PostExec. No backward data flow is permitted.

> See Architecture Spec §〇-A for the full diagram, phase boundary rules, and enforcement checklist.

---

## Part 2: Execution Modes Detailed

### 2.1 Three Execution Modes

| Execution Mode | Data Source | Variable Replacement Strategy | Applicable Scenario |
|---------------|------------|------------------------------|--------------------|
| RunFromStart  | TestStepComplete (standardize first) | ReplaceVariablesInJson | First execution, after step changes |
| RunFromStandard | TestStepComplete | ReplaceVariablesInJson | Repeated execution after standardization |
| Lock          | GenPhase_TestScript | ReplaceVariables | Script locked, direct execution |

### 2.2 Core Formula

```
RunFromStart = Standardization + RunFromStandard
```

**Explanation**:
- RunFromStart does not directly use the original TestCaseDetail
- It first executes the standardization process to generate TestStepComplete
- Then executes in RunFromStandard mode

### 2.3 Execution Mode Flowchart

```
┌─────────────────────────────────────────────────────────────────┐
│                    User selects execution mode                  │
└─────────────────────────────────────────────────────────────────┘
                                │
                                ▼
                    ┌───────────────────────┐
                    │  Determine execution mode type │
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
    │ First standardize │               │                     │
    │ Generate         │               │                     │
    │TestStep          │               │                     │
    │ Complete         │               │                     │
    └───────────┘               │                     │
          │                     │                     │
          ▼                     ▼                     ▼
    ┌─────────────────────────────────────────────────────────┐
    │            Execute using TestStepComplete               │
    │                                                       │
    │  RunFromStandard: ReplaceVariablesInJson replace values │
    │  Lock: Get template from GenPhase_TestScript           │
    └─────────────────────────────────────────────────────────┘
                                │
                                ▼
                    ┌───────────────────────┐
                    │      Execute test steps      │
                    └───────────────────────┘
```

---

## Part 3: Variable Replacement Mechanism

### 3.1 Differences Between Three Script Data Sources

| Data Source | Format | Content | Level | Description |
|-------------|--------|---------|-------|-------------|
| TestStepComplete | JSON | Standardized step list (natural language) | Step list | Standardized step definitions, the only data source for all executions |
| GenPhase_TestScript | Python | Script template for each step (with placeholders) | Single step script | Generation phase template, contains `{uservarname}` placeholders |
| TestScript | Python | Actual execution script for each step | Single step script | Real execution script, placeholders replaced with actual values |

**Key understanding**:
- TestStepComplete is a "step list" containing natural language descriptions of multiple steps
- GenPhase_TestScript and TestScript are "single step scripts", each step corresponds to one record
- GenPhase_TestScript is the template, TestScript is the execution result
- They are **different levels** of data, each with its own purpose

**Data flow relationship**:

```
TestStepComplete (Step List - JSON)
    │
    ├──[RunFromStandard]──→ Post to AI → TestScript (Execution script)
    │                                    │
    │                                    └──[Reverse replacement]──→ GenPhase_TestScript (Template)
    │
    └──[Lock mode]──→ GenPhase_TestScript → Replace placeholders → TestScript
```

### 3.2 Variable Replacement Strategies

#### RunFromStandard Mode

```
TestStepComplete (JSON)
    │
    ├── Get latest variable values (from TestCaseVariableEntity)
    │
    ├── ReplaceVariablesInJson replace variable values in JSON
    │
    └── Post to AI → Generate executable script
```

**Why replacement is needed?**
- Users may modify variable values in the interface
- Values in TestStepComplete are from standardization and won't auto-update
- Need to replace with latest variable values to ensure correct execution

#### Lock Mode

```
GenPhase_TestScript (Python template)
    │
    ├── Contains {uservarname} placeholders
    │
    ├── Get latest variable values
    │
    └── ReplaceVariables replace placeholders → Executable script
```

### 3.3 Variable Replacement Code Logic

```csharp
// VariableReplacementHelper.ProcessTestCaseVariables

if (executionType == TestCaseExecutionType.Lock)
{
    // Lock mode: Replace placeholders in Python script
    replacedContent = ReplaceVariables(testStepContent, inputVariables);
}
else
{
    // RunFromStandard mode: Replace variable values in JSON
    replacedContent = ReplaceVariablesInJson(testStepContent, inputVariables);
}
```

---

## Part 4: 5 Major Execution Scenarios

### 4.1 Scenario Overview

| Scenario | Execution Mode | Data Source | Variable Replacement |
|----------|---------------|------------|---------------------|
| Suite Batch Run - Lock | Lock | GenPhase_TestScript | ReplaceVariables |
| Suite Batch Run - Standard | RunFromStandard | TestStepComplete | ReplaceVariablesInJson |
| Suite Batch Run - Start | RunFromStandard | TestStepComplete | ReplaceVariablesInJson |
| Detail Page - Run From Start | RunFromStandard | TestStepComplete | ReplaceVariablesInJson |
| Detail Page - Run From Standard | RunFromStandard | TestStepComplete | ReplaceVariablesInJson |

### 4.2 Scenario Details

#### Scenario 1: Suite Batch Run - Lock Case

```
User operation: Batch execute locked test cases on Suite page

Execution flow:
1. Get LockTestCaseQueryEntity.GenPhase_TestScript
2. Get latest variable values (from TestCaseVariableEntity)
3. ReplaceVariables replace {uservarname} placeholders
4. Generate test_script
5. Execute test_script

Data flow:
LockTestCaseQueryEntity → GenPhase_TestScript → ReplaceVariables → test_script → Execution
```

#### Scenario 2: Suite Batch Run - RunFromStandard Case

```
User operation: Batch execute standardized test cases on Suite page

Execution flow:
1. Get TestCaseEntity.TestStepComplete
2. Get latest variable values
3. ReplaceVariablesInJson replace variable values in JSON
4. Post to AI → Generate executable script
5. Execute script

Data flow:
TestCaseEntity → TestStepComplete → ReplaceVariablesInJson → Post to AI → Execution
```

#### Scenario 3: Suite Batch Run - RunFromStart Case

```
User operation: Batch execute on Suite page, select Run From Start

Execution flow:
1. Check if TestStepComplete is empty
2. If empty, first execute standardization
3. After standardization, TestStepComplete has value
4. Convert to RunFromStandard mode
5. Same as Scenario 2

Data flow:
TestCaseDetail → Standardization → TestStepComplete → ReplaceVariablesInJson → Execution
```

#### Scenario 4: Detail Page - Run From Start

```
User operation: Click "Run From Start" on test case detail page

Execution flow:
1. First execute standardization
2. After standardization, TestStepComplete has value
3. Convert to RunFromStandard mode
4. Same as Scenario 5

Data flow:
TestCaseDetail → Standardization → TestStepComplete → ReplaceVariablesInJson → Execution
```

#### Scenario 5: Detail Page - Run From Standard

```
User operation: Click "Run From Standard" on test case detail page

Execution flow:
1. Get TestStepComplete
2. Get latest variable values
3. ReplaceVariablesInJson replace
4. Post to AI → Execute

Data flow:
TestStepComplete → ReplaceVariablesInJson → Post to AI → Execution
```

---

## Part 5: Important Business Scenarios

### 5.1 Scenario Overview

| # | Scenario | Entry Point | Execution Mode | Data Source | Variable Replacement |
|---|----------|-------------|---------------|------------|---------------------|
| 1 | Suite Batch Run - Locked | CreateTestCaseRunBatch | Lock | GenPhase_TestScript | ReplaceVariables |
| 2 | Suite Batch Run - Run From Start | CreateTestCaseRunBatch | RunFromStandard | TestStepComplete | ReplaceVariablesInJson |
| 3 | Suite Batch Run - Run From Standard | CreateTestCaseRunBatch | RunFromStandard | TestStepComplete | ReplaceVariablesInJson |
| 4 | Detail Page - Run From Start | CreateTestCaseMonitorRun | RunFromStandard | TestStepComplete | ReplaceVariablesInJson |
| 5 | Detail Page - Run From Standard | CreateTestCaseStandardRun | RunFromStandard | TestStepComplete | ReplaceVariablesInJson |

### 5.2 Scenario 1: Suite Batch Run - Locked Case

**User operation**: Batch execute locked test cases on Suite page

**Execution flow**:
```
1. CreateTestCaseRunBatch entry point
2. Iterate testCases, check IsLockQuery = true
3. Get GenPhase_TestScript from LockTestCaseQueryEntity
4. VariableReplacementHelper.ProcessTestCaseVariables(Lock, ...)
5. ReplaceVariables replace {uservarname} placeholders
6. Generate test_script, execute
```

**Data flow**:
```
LockTestCaseQueryEntity → GenPhase_TestScript → ReplaceVariables → test_script → Execution
```

**Key points**:
- Lock mode uses GenPhase_TestScript as template
- ReplaceVariables replaces placeholders in all positions
- GenPhase_TestScript itself is not modified, only used as template

### 5.3 Scenario 2: Suite Batch Run - Run From Start

**User operation**: Batch execute on Suite page, select Run From Start

**Execution flow**:
```
1. CreateTestCaseRunBatch entry point
2. Check if TestStepComplete is empty
3. If empty, first execute standardization CreateStandardTestCaseBatch
4. After standardization, TestStepComplete has value
5. Convert to RunFromStandard mode execution
```

**Data flow**:
```
TestCaseDetail → Standardization → TestStepComplete → ReplaceVariablesInJson → Execution
```

**Key points**:
- RunFromStart will standardize first, then become RunFromStandard
- Standardization ensures all cases have TestStepComplete

### 5.4 Scenario 3: Suite Batch Run - Run From Standard

**User operation**: Batch execute standardized test cases on Suite page

**Execution flow**:
```
1. CreateTestCaseRunBatch entry point
2. Iterate testCases, check TestStepComplete not empty
3. executionType = RunFromStandard
4. VariableReplacementHelper.ProcessTestCaseVariables(RunFromStandard, ...)
5. ReplaceVariablesInJson replace variable values in JSON
6. Post to AI → Execute
```

**Data flow**:
```
TestCaseEntity → TestStepComplete → ReplaceVariablesInJson → Post to AI → Execution
```

**Key points**:
- Use latest variable values to replace variables in TestStepComplete
- Ensure new values are used after user modifies variable values

### 5.5 Scenario 4: Detail Page - Run From Start

**User operation**: Click "Run From Start" on test case detail page

**Execution flow**:
```
1. CreateTestCaseMonitorRun entry point
2. First execute standardization
3. After standardization, TestStepComplete has value
4. Convert to RunFromStandard mode execution
```

**Data flow**:
```
TestCaseDetail → Standardization → TestStepComplete → ReplaceVariablesInJson → Execution
```

**Key points**:
- RunFromStart = Standardization + RunFromStandard
- Ensure all executions are based on standardized steps

### 5.6 Scenario 5: Detail Page - Run From Standard

**User operation**: Click "Run From Standard" on test case detail page

**Execution flow**:
```
1. CreateTestCaseStandardRun entry point
2. Save variable contracts SaveVariableContracts
3. Get TestStepComplete
4. Get In parameter variables, get values from global variable pool
5. ReplaceVariablesInJson replace variable values
6. Synchronously update TestCaseEntity.TestStepComplete
7. Post to AI → Execute
```

**Data flow**:
```
TestStepComplete → ReplaceVariablesInJson → Post to AI → Execution
```

**Key points**:
- Synchronously update TestCaseEntity.TestStepComplete to ensure batch run gets latest
- Use latest variable values for replacement

### 5.7 Scenario Comparison Matrix

| Comparison Dimension | Scenario 1: Batch-Lock | Scenario 2: Batch-Start | Scenario 3: Batch-Standard | Scenario 4: Detail-Start | Scenario 5: Detail-Standard |
|----------------------|------------------------|-------------------------|----------------------------|--------------------------|-----------------------------|
| Entry Method | CreateTestCaseRunBatch | CreateTestCaseRunBatch | CreateTestCaseRunBatch | CreateTestCaseMonitorRun | CreateTestCaseStandardRun |
| Standardization | No | Yes (standardize first) | No (already standardized) | Yes (standardize first) | No (already standardized) |
| Execution Mode | Lock | RunFromStandard | RunFromStandard | RunFromStandard | RunFromStandard |
| Data Source | GenPhase_TestScript | TestStepComplete | TestStepComplete | TestStepComplete | TestStepComplete |
| Variable Replacement Method | ReplaceVariables | ReplaceVariablesInJson | ReplaceVariablesInJson | ReplaceVariablesInJson | ReplaceVariablesInJson |
| Update TestCaseEntity | No | No | No | No | **Yes** |

### 5.8 Core Technical Implementation

```csharp
// Variable replacement core logic
if (executionType == TestCaseExecutionType.Lock)
{
    // Lock mode: Replace placeholders in Python script
    replacedContent = ReplaceVariables(testStepContent, inputVariables);
}
else
{
    // RunFromStandard mode: Replace variable values in JSON
    replacedContent = ReplaceVariablesInJson(testStepContent, inputVariables);
}
```

---

## Part 6: Core Principles Summary

### 6.1 Unique Data Source Principle

> **TestStepComplete is the latest standardized step and the only data source for all executions**

**Specific meaning**:

1. **RunFromStart**: First standardize to generate TestStepComplete, then use it for execution
2. **RunFromStandard**: Directly use TestStepComplete for execution
3. **Lock**: GenPhase_TestScript is a template reverse-generated from TestScript

### 6.2 GenPhase_TestScript Generation Mechanism

> **GenPhase_TestScript is an intelligently reverse-generated script template**

**Generation timing**:
- **1st Run From Standard**: User has not added user variables, GenPhase_TestScript won't be generated
- **2nd Run From Standard**: User has added user variables, has variable contracts, GenPhase_TestScript will be generated

**Intelligent generation algorithm**:
```
1. Get current TestScript (executed script)
2. Get previous TestScript (for comparing changes)
3. Compare two TestScripts to find change points
4. Combine with variable contracts (TestCaseVariableEntity) for reverse replacement
5. Use intelligent algorithms:
   - SmartReplaceWithCache: Intelligent replacement, considering quotes and case
   - HeuristicReplaceWithCache: Heuristic matching
   - TestScriptComparer: Compare script changes
6. Generate GenPhase_TestScript (contains {uservarname} placeholders)
```

**Data flow**:
```
1st execution:
TestStepComplete → Post to AI → TestScript (no variable contracts, no template generation)

2nd execution (user added variables):
TestStepComplete → Post to AI → TestScript
                                    │
                                    ├── Compare: current TestScript vs previous TestScript
                                    │
                                    └── Reverse replacement: actual value → {uservarname}
                                            │
                                            └── GenPhase_TestScript (template)
```

### 6.3 GenPhase_TestScript Generation Rules

> **Only steps that meet the following conditions will generate GenPhase_TestScript**

| Condition | Description |
|-----------|-------------|
| Non-Lock status | Not generated in Lock status, maintain template status |
| Has variable contracts | Has variable records for this step in TestCaseVariableEntity |
| TestScript contains variable values | TestScript contains variable's OriginalValue |
| Non-special steps | Not login, start, end, Workflow formatted prompt words |

**Filtering rules**:
```csharp
// Filter out special records (start, end, Workflow formatted prompt words, login, etc.)
// login is step 0, no need to insert genphase_testscript
var actualTestSteps = runResultList.Data
    .Where(r => !string.IsNullOrEmpty(r.TestScript) && 
                !r.TestSteps.Contains("Workflow formatted prompt words") && 
                !r.TestSteps.StartsWith("start") && 
                !r.TestSteps.StartsWith("end") &&
                !r.TestSteps.ToLower().Contains("login"))
    .OrderBy(r => r.BaseCreateTime)
    .ToList();
```

### 6.4 Variable Replacement Principle

> **All execution modes should perform variable replacement during execution to ensure using latest values**

**Specific meaning**:

1. **RunFromStandard**: Users may modify variable values, need to replace with latest values
2. **Lock**: GenPhase_TestScript is a template, need to replace placeholders with latest values

### 6.5 Data Consistency Principle

> **Unlock → Lock process will automatically synchronize LockTestCaseQueryEntity**

**Specific meaning**:

1. After deleting steps, TestStepComplete updates
2. Execute Run From Standard, TestCaseRunResultEntity updates
3. Unlock deletes old LockTestCaseQueryEntity
4. Lock copies data from latest TestCaseRunResultEntity

### 6.6 Special Principles in Lock Status

> **No GenPhase_TestScript generation/modification in Lock status**

**Reasons**:
1. GenPhase_TestScript is a template and should always maintain `{uservarname}` placeholder status
2. In Lock status, the template is "locked" and should not be modified by reverse replacement
3. In Lock mode execution, only replace placeholders with latest variable values to generate test_script, the template itself remains unchanged

**Generation rules**:

| Status | Generate GenPhase_TestScript | Reason |
|--------|------------------------------|--------|
| Non-Lock + Has variable contracts | ✅ Generate | Need to reverse generate template from TestScript |
| Non-Lock + No variable contracts | ❌ No generation | 1st execution, user hasn't added variables |
| **Lock status** | **❌ No generation** | **Template exists, should not be modified** |

**Variable value retrieval in Lock mode**:

> **In Lock mode, priority is given to using the current test case's variable values**

**Reason**: Users may modify variable values after Lock, need to use latest values

**Data flow**:
```
Lock mode execution:
GenPhase_TestScript (template, contains {uservarname})
    │
    ├── Get latest variable values (priority current test case)
    │
    └── ReplaceVariables replace placeholders → test_script (execution script)
    
Note: GenPhase_TestScript itself is not modified
```

---

## Part 7: Lock Mode Variable Replacement Mechanism

### 7.1 SuiteId Passing Mechanism

> **SuiteId is directly passed to TestCaseRunHistoryEntity, no longer querying SuitTestCaseMapEntity table**

**Reasons**:
1. SuitTestCaseMapEntity table is empty
2. Suite table has testcaseids field storing test case ID list
3. Direct passing is more efficient, avoids additional queries

**Implementation**:
```csharp
// TestCaseHistoryEntity.cs
public long SuiteId { get; set; }

// TestCaseBLL.cs
public static TestCaseRunHistoryEntity MapToTestCaseRunHistoryEntity(TestCaseEntity testCaseEntity, string environmentId, long suiteId = 0)
{
    TestCaseRunHistoryEntity testCaseRunHistoryEntity = new()
    {
        // ... other fields
        SuiteId = suiteId
    };
    return testCaseRunHistoryEntity;
}
```

### 7.2 Lock Mode Variable Replacement Flow

```
Lock mode execution
    │
    ├── PostTestCaseToAIAgentJob
    │   │
    │   ├── IsLockQuery?
    │   │   ├── Yes → Call UpdateLockTestCaseScriptWithVariables
    │   │   │           │
    │   │   │           ├── Get all steps from LockTestCaseQueryEntity
    │   │   │           │
    │   │   │           ├── Get global variables
    │   │   │           │
    │   │   │           ├── Iterate each step
    │   │   │           │   │
    │   │   │           │   ├── Replace placeholders in GenPhase_TestScript with global variables
    │   │   │           │   │
    │   │   │           │   └── Update TestScript = replaced script
    │   │   │           │
    │   │   │           └── Execute TestScript
    │   │   │
    │   │   └── No → Normal execution flow
```

### 7.3 Key Code Locations

| Operation | File | Method |
|-----------|------|--------|
| Update Lock test case script | `PostTestCaseToAIAgentJob.cs` | `UpdateLockTestCaseScriptWithVariables` |
| Get SuiteId | `TestCaseBLL.cs` | `MapToTestCaseRunHistoryEntity` |
| SuiteId field definition | `TestCaseHistoryEntity.cs` | `SuiteId` property |

---

## Part 8: Best Practices

### 8.1 Recommended Operation Flow

```
1. Create/edit test case
   │
   ▼
2. Run From Start (first execution, standardize)
   │
   ▼
3. Check results, modify variable values (if needed)
   │
   ▼
4. Run From Standard (repeated execution, use latest variable values)
   │
   ▼
5. If script locking is needed:
   - First execute Run From Standard (ensure data is latest)
   - Click Lock (lock current script)
```

### 8.2 Notes

1. **After modifying variable values**: Need to re-execute to take effect
2. **After deleting steps**: First execute Run From Standard, then Lock
3. **Lock mode**: Won't auto-update, need manual Unlock → Lock

---

## Part 9: Technical Implementation Points

### 9.1 Core Class Description

| Class Name | Responsibility |
|------------|----------------|
| VariableReplacementHelper | Variable replacement core logic |
| TestCaseExecutionService | Execution mode judgment and data source acquisition |
| LockTestCaseQueryService | Lock mode data management |
| PostTestCaseToAIAgentJob | Lock mode variable replacement execution |

### 9.2 Key Methods

#### VariableReplacementHelper.ProcessTestCaseVariables

```csharp
/// 【Execution mode data source】
/// - Lock mode: Use GenPhase_TestScript (Python script template)
/// - RunFromStandard mode: Use TestStepComplete (JSON format)

/// 【Execution mode replacement strategy】
/// - Lock mode: ReplaceVariables replace {uservarname} placeholders
/// - RunFromStandard mode: ReplaceVariablesInJson replace variable values in JSON
```

#### TestCaseExecutionService.ProcessVariableReplacement

```csharp
/// 【Execution mode data source】
/// - Lock mode: No variable replacement here, handled in PostTestCaseToAIAgentJob
/// - RunFromStandard/RunFromStart: Use TestStepComplete

/// 【Call VariableReplacementHelper logic】
/// - Lock mode: Skip variable replacement, use original TestStepComplete
/// - RunFromStandard/RunFromStart: Pass TestCaseExecutionType.RunFromStandard + testStepComplete
```

#### PostTestCaseToAIAgentJob.UpdateLockTestCaseScriptWithVariables

```csharp
/// 【Scenario description】
/// After user modifies global variables, batch run should replace placeholders in GenPhase_TestScript with new variable values
/// The replaced result is stored in TestScript, then TestScript is executed

/// 【Execution flow】
/// 1. Get all steps from LockTestCaseQueryEntity
/// 2. Directly use passed SuiteId
/// 3. Get global variables (from TestCaseVariableEntity table)
/// 4. Iterate each step, replace {uservarname} placeholders in GenPhase_TestScript with global variables
/// 5. Update each step's TestScript = replaced script
```

---

## Summary

### Core Points

1. **RunFromStart = Standardization + RunFromStandard**
2. **TestStepComplete is the only data source**
3. **All modes need variable replacement**
4. **Unlock → Lock automatically synchronizes data**
5. **GenPhase_TestScript only generates for steps with variables**
6. **Variable replacement in Lock mode is handled in PostTestCaseToAIAgentJob**
7. **SuiteId is directly passed, no longer querying SuitTestCaseMapEntity table**

### Architecture Advantages

1. **Consistency**: All execution modes use unified data source and replacement strategy
2. **Maintainability**: Clear layered architecture, clear responsibilities
3. **Scalability**: Easy to add new execution modes or variable replacement strategies
4. **Efficiency**: Directly pass SuiteId, avoid additional queries