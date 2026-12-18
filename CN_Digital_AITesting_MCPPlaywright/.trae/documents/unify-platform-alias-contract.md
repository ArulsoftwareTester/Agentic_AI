# 统一 platform 别名集（三端契约锁）

## Context

`audit-appium-harness-conformance` 审计确认的中危缺口：platform 字符串别名集三端不一致。C# `TestPlatformHelper.ResolveFromEntity` 认 `"ios"`/`"android"`，而 Python 侧 **8 处消费点全部只认 `("app", "mobile")`**——载体写 `"ios"`/`"android"` 的用例会在 harness 各分流点（census/standardize/dry_run/import）被静默判为 Web 渠道。当前生成源只产 `"web"/"app"` 所以触达面≈0，但 UI 手工创建的 iOS 用例（TSC 载体写 `"ios"`，C# 端正确路由）一旦流经 harness 即错轨。目标：统一别名映射、8 处消费点收敛到单一 resolver、建立三端契约锁。

已核实：MCP 路由（nl_tools_registry L1126）、appium_manager、前端 TSX 全部消费 **int**，无字符串别名判定，不涉及。

## 目标契约（字符串→平台值）

| 输入 | resolve_platform_value | 语义 |
|---|---|---|
| `"web"` | `"web"` | Web 渠道（显式短路，不走兜底） |
| `"app"` / `"android"` / `"mobile"` | `"app"` | Appium Android(1) |
| `"ios"` | `"ios"` | Appium iOS(2) |
| 空 / 未知值 | `""` | 由消费点决定兜底：case 级走 `app://` 前缀；项目级 garbage→web |

关键设计：**空/未知返回 `""` 而非 `"web"`**，否则 `is_app_case` 无法区分"显式 web（短路不兜底，测试 L46 已锁定）"与"未知值（走 app:// 兜底，对齐 C# switch 落出行为）"。大小写统一 strip+lower 后匹配。

## 改动清单

### Task 1：Python 收敛点（CMP 仓）

**1.1 `scripts/semantic_harness/_00_config/project_config.py`（常量归属叶层）**
- 新增模块级常量（唯一权威源）：
  - `PLATFORM_WEB_ALIASES = ("web",)`
  - `PLATFORM_APP_ALIASES = ("app", "android", "mobile")`
  - `PLATFORM_IOS_ALIASES = ("ios",)`
  - 注释注明：C# `TestPlatformHelperContractTests` 跨仓正则解析此书写形式，勿改字面量风格
- 新增纯函数 `resolve_platform_value(raw) -> "web"|"app"|"ios"|""`
- `_normalize_platform`（L144）改为消费 resolver：`resolve ∈ ("app","ios") → "app"`，否则 `"web"`（garbage→web 防御语义不变；项目级是 web/app 二值，ios 归 app）

**1.2 `scripts/semantic_harness/_90_pipeline/case_importer.py` `is_app_case`（L585-589）**
- 重构为：`resolve=="web"`→False；`∈("app","ios")`→True；`==""`→`app://` 兜底
- 行为变更：`ios`/`android`→True；非空未知值+`app://`→True（原 False）

**1.3 其余 6 处消费点改为消费 `resolve_platform_value`**（消除全部 `("app","mobile")` 字面量）：
- `_90_pipeline/run_pipeline.py:1250` `_is_app_project`
- `_55_semantic_layer/intent_resolver.py:117` `_is_app_platform`
- `_65_dryrun/batch_standardizer.py:855` `_normalize_platform_key`（返回 prompt 变体 "mobile"/"web"——ios 应选 Mobile 变体）
- `_65_dryrun/batch_standardizer.py:2210` `forced_platform in (...)`
- `_75_import/llm_fallback_classifier.py:456`（is_app_case 的防御性内联兜底；若原处有 try/except import 结构则将新 import 一并置于其内）
- `_60_generator/case_generator_v2.py:6620`（写入侧归一：扩别名判入但仍只盖 `"app"` 章，**不引入 ios 章值**；漏改会导致传 "ios" 误盖 "web" 章）

**1.4 docstring/文档同步**：`is_app_case`、`_normalize_platform`、`_is_app_platform`、`docs/appium-test-flow-reference.md` L676 附近别名描述

### Task 2：Python 测试

- `tests/semantic_harness/test_appium_harness_platform.py` 新增：
  - `{"platform":"ios"}`→True；`{"platform":"ANDROID"}`→True
  - `{"platform":"desktop","start_url":"app://x"}`→True（未知值兜底的行为翻转锁定）
  - `{"platform":"desktop"}`（无 app://）→False
  - 既有用例全保持（web+app://→False、空值兜底、app:// 大小写）
- 新增自锁测试：`_normalize_platform` 与 `resolve_platform_value` 一致性；6 个消费点对 `"ios"` 输入的路由抽样（全部走 app 侧）

### Task 3：C# 测试（主仓，零生产改动）

- `TestPlatformHelperTests.cs`（Orchestrator/）补用例：`android`/`mobile`→1、未知值+`app://`→1、未知值无 `app://`→0
- 新增 `TestPlatformHelperContractTests.cs`：仿 `IntentHintSchemaTests.Category M` 的 `FindSchemaFile` 跨仓路径解析读 CMP 仓 `project_config.py`；正则 `PLATFORM_(WEB|APP|IOS)_ALIASES\s*=\s*\(([^)]*)\)` 捕获后按 `["']([a-z]+)["']` 元素级提取；断言三组均非空、元素 ⊆ {web,app,android,ios,mobile}、`ResolveFromEntity` 对每个别名返回值与契约同构（web→0 / app 族→1 / ios→2）；提取失败即 Fail；文件缺失→`Assert.Inconclusive`

### Task 4：验证

- Python：`pytest tests/semantic_harness/test_appium_harness_platform.py` + `test_appium_connectivity_precheck.py` + `test_standardize_mobile_prompt.py` + `test_import_mobile_cases.py` + `test_appium_dry_run.py`；e2e 冒烟 `_demo_appium_e2e.py` 5/5
- C#：`dotnet build YiShaAdmin.sln` 0 Error；`dotnet test --filter "FullyQualifiedName~TestPlatformHelper|IntentHintSchemaTests"` 全绿

## Non-goal

- `is_app_case` 不提供 android/ios 区分返回（Python 侧无 1/2 区分消费方；区分只在 C# 执行端）
- 不动 `MapInputPlatformToKey`（int 归一侧）、save_cases 章值（仍只写 "web"/"app"）、nl_tools_registry / appium_server / 前端 TSX（int 消费）
- C# 生产代码零改动（现别名集即目标契约）

## 风险

- 行为变更面（ios/android→True、未知值+app://→True）只影响外部导入/手工载体数据——生成器从不写这些值，翻转面即修复目标本身
- 跨仓正则锁依赖 project_config.py 常量的书写形式，已在常量处加注释防无意识重排
