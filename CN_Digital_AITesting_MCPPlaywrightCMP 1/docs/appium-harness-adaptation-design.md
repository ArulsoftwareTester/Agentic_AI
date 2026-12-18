# Appium 适配 semantic_harness 设计文档

> 任务：`adapt-appium-to-harness` Task 2。基于 Task 1 调研（`docs/harness-17-stage-mechanism-notes.md`，12 个差距 G1-G12）产出适配设计。
> 本文档只做设计，不改任何代码。所有文件/行号引用均已在本仓库源码核实（2026-09-21）。
> 设计总原则：最小可行接入、不破坏 Web 流水线、遵守硬约束（IntentHintSchema 同步 / IntentHints 5 字段 envelope / BuiltinVariableManager 唯一变量生成器 / uiautomator2 小写 / scroll+percent）、拒绝过度设计。

---

## 0. 一个决定性调研结论（设计基石）

**`intent_models.py` 的 `ActionLiteral`（L49-83）已经包含 8 个移动动词**：`scroll / drag / back / home / press_keycode / long_press / deep_link / scroll_to_element`（audit-appium-flow-gags spec 加入）。词表层面 Web 与 mobile 的真实差距只有 3 组映射：

| Web 动词（harness 产物） | Appium 12-action（appium_executor.py L150-222） |
|---|---|
| `click` / `submit` | `tap` |
| `fill` / `clear` | `input`（text 取自 `target.semantic_locator.text`，见 §4） |
| `navigate` | `deep_link`（url）或启动即达（省略） |
| 其余移动动词 | 直通（ActionLiteral 已收） |
| `verify` | 降级为 `find_element` 存在性弱断言（G11，见 §2） |

且 `Target.value` 的类型是 `Optional[Any]`（intent_models.py **L377**，自由字段）——这是 Appium locator 的天然容器。**因此本设计不需要改动 `intent_models.py` 的任何 Literal 或字段**，SchemaSyncTests（`tests/test_schema_sync.py`）零风险（§4 详证）。

---

## 1. 设计决策记录（8 项）

### 决策 1：接入深度 = 最小可行路径（五处分流）

- **决策**：mobile 工程走 harness 既有 17-stage 编排骨架，不改 `STAGE_ORDER` / `_STAGE_REGISTRY`（run_pipeline.py L1028-1046、L9320-9338）。Phase 1/2 源码探针层**不为 mobile 造探针**：`source_probe` 对 mobile 工程显式跳过（C）；mobile 的语义输入 = **Appium census**（page_source 普查，替代 Playwright census）+ **人工/LLM 提供的页面清单** `notes/<project>/harness/mobile_pages.json`（同时充当 business_flows 的输入）。mobile 工程推荐入口为 `--cases-only`（run_pipeline.py L11756-11779，跳过 source_probe + runtime_census）；census 分流仍实现，保证全量入口也能走通。
- **依据**：G8 证据——census_probe.py L54 依赖 `playwright.sync_api`、L1673-1674 chromium launch；source_probe 依赖 React tsx/Layout.tsx（run_pipeline.py L1794-1900）。mobile 无这些输入，造双份探针违反最小可行原则。
- **涉及文件**：`scripts/semantic_harness/_12_runtime_probe/appium_census_probe.py`（新增）；`_90_pipeline/run_pipeline.py::_run_source_probe`（L1496，加 mobile 早退分支）；`_90_pipeline/run_pipeline.py::_run_runtime_census`（L3029，L3041 import 处加 platform 分流）。

### 决策 2：platform 标记 = case JSON 顶层字段 + StartUrl `app://` 前缀（不加 DB 列）

- **决策**：三层载体，全部零 schema 变更：
  1. **项目级源头**：`ProjectConfig` 增加 `platform: str = "web"` 属性（`_00_config` 读取项目配置；缺省 web）。
  2. **case 级盖章**：case_generator 生成时给每个 case 写 `case["platform"]`（`"web"`/`"mobile"`），mobile case 可附带 `case["appium"] = {"platform_num": 1, "capabilities": {...}, "server_url": ""}`（可选覆盖，缺省走 env）。case JSON 是 harness 内部产物（generated_cases_v2*.json），不经过任何 C# DTO 反序列化，加字段无静默丢失风险。
  3. **DB 载体（唯一落库通道）**：复用既有 `TestCaseEntity.StartUrl` 列——mobile case 的 start_url 约定为 `app://<deep-link-or-launch-path>`，import 时**原样写入**（不做 urljoin）。C# AutoJob 按前缀路由（接口说明见 §附录，本仓库不实现）。
  - 公共判定函数：`_case_platform(case) -> str`（case_importer.py，紧邻既有先例 `_is_platform_case` L540-556；`case["platform"]` 优先，缺失时按 start_url `app://` 前缀判定，兜底 "web"）。
- **依据**：`_is_platform_case()`（case_importer.py L540-560，P-Fix-PlatformStepLeak）已证明"case dict 字段驱动的平台分支"是本仓库既定模式；TestCaseEntity INSERT 列表（L1662-1695）无 platform 列且禁止新增（C# DTO 静默丢字段风险 + 需改 C# 后端）。
- **涉及文件**：`_00_config/`（ProjectConfig.platform）；`_60_generator/case_generator_v2.py`（盖章）；`_90_pipeline/case_importer.py`（`_case_platform`）；`_90_pipeline/run_pipeline.py`（各 stage runner 读 config.platform）。
- **红线**：IntentHints DB envelope（5 字段）绝不加字段；IntentHint pydantic 不加字段。

### 决策 3：mobile standardize prompt = 新增变体文件，按 platform 选择

- **决策**：新增 `config/prompts/01-StandardizeTestSteps-Mobile-System.txt`（本仓库 `config/prompts/`，可入库自持，不依赖 C# 后端 repo）。`batch_standardizer._load_raw_standardize_prompt()`（L858-949）加 `platform: str = "web"` 参数：`platform="mobile"` 时候选文件名切换为 Mobile 变体（搜索顺序同 L887-908 四级），找不到则**报错而非静默回退 Web prompt**（mobile prompt 缺失会导致词表错乱，必须响亮失败）；`_load_standardize_prompt()`（L1065）与 `batch_standardize_cases()`（L1921）透传 platform。`01-StandardizeTestSteps-System.txt` 原文一字不动。
- **依据**：Web prompt 位于 C# 后端 repo（L887-908 候选路径），修改它跨仓且影响线上 Orchestrator；变体文件是唯一不破坏单源的做法。prompt 内容要求：动作白名单 = §0 表；定位约定 = `target.type="element"` + `target.value={"strategy","value"}` + 输入文本写 `target.semantic_locator.text`；导航约定 = deep_link 步骤（action=`navigate`/`deep_link`，url 写 `target.semantic_locator.url`）；`llm_fallback_eligible=false` 规则不变（L849-852 同款）。
- **涉及文件**：`scripts/semantic_harness/_65_dryrun/batch_standardizer.py`（L858-949、L1065、L1921 三处加参）；`config/prompts/01-StandardizeTestSteps-Mobile-System.txt`（新增）；`_90_pipeline/run_pipeline.py::_run_standardize_full_pipeline`（L8524 调用处传 `platform=config.platform`）。
- **stage_contracts 兼容**：规则 4 `hint_action_alignment`、规则 5 `resolved_url_preserved` 对 mobile 天然满足——mobile hint 的 action 来自 mobile prompt 白名单（与步骤措辞对齐），且不携带 resolved_url（无可改写物）。

### 决策 4：precheck = 连接性预检（Appium server 可达 + capabilities 可建 session）

- **决策**：新增 `AppiumConnectivityPrecheck`（连接性是**环境级**而非 case 级）：① GET `/status` 探活；② 可选 create_session → 立即 delete_session 冒烟（支持 `FAKE_APPIUM_URL` 无设备模式）。verdict 映射对齐 Web 语义（runtime_executability_precheck.py L99-102）：server 不可达 → 全部 case `verdict="skipped"`（环境问题，非阻塞）；session 创建失败 → `"failed"`；均通过 → `"passed"`。`verify_template_fingerprint` 写常量 `"appium_no_template"`（保持 `--from-stage` 的 P-Fix-PrecheckSameSource 检查 L11500-11505 可比较且恒等）。真实设备逐步预检（前 N 步执行）为可选扩展，本期不实现。
- **依据**：G6——Web precheck 绑死 chromium launch + Web 登录 selector 表 + Playwright sample code（runtime_executability_precheck.py L108-121、L130-145、L552）；AppiumManager 已提供 session 生命周期（appium_manager.py L93-128，含 3 次退避重试 L225-244），连接性检查是对其最小复用。
- **涉及文件**：`scripts/semantic_harness/_80_precheck/appium_connectivity_precheck.py`（新增）；`_90_pipeline/run_pipeline.py::_run_precheck`（L7329，L7386 加载 cases 后按 platform 分流）。

### 决策 5：C# AutoJob 路由 = Python 侧只做入队标记，C# 分流留接口说明

- **决策**：`_run_auto_execute`（run_pipeline.py L8825）的 payload `{ProjectId, EnvironmentId, TestCaseIds[, SuiteId]}`（L9101-9109）**不变**；EnvironmentId 沿用既有项目作用域解析（L8743-8822）。mobile 用例的路由标记 = StartUrl `app://` 前缀（决策 2）。C# 侧（TestCaseEnqueueService → AutoJob → OrchestratorEngine）如何识别并路由到 Appium 执行器，写入本文档 §附录接口说明，**本仓库不实现**。
- **依据**：C# 源码不在本仓库（Task 1 笔记 §5.4）；改 payload 结构会破坏现有 Web 用例入队路径，违反"Web 零变化"。

### 决策 6：G9 模板门 = mobile 工程 semantic_finalize 免 page_template.py.tpl 门

- **决策**：`finalizer.finalize()`（`_55_semantic_layer/finalizer.py`）加参数 `require_template: bool = True`；`_run_semantic_finalize`（run_pipeline.py L3519）按 `config.platform` 传入——mobile 时 `template_path=""`（L3558 的 `_resolve_template_path` L1217-1231 跳过）+ `require_template=False`，snapshot/manifest 照常产出，manifest 每页显式标注 `"template": null, "platform": "mobile"`。连带：Stage 6.7 `capabilitygap_processing`（L7007，auto_extend 直改 page_template.py.tpl L7126-7182）与 executor_extender（L8140-8201）对 mobile 工程 skip（无模板可扩展，capability gap 只记录报告）。
- **依据**：G9——Stage 4 是 BLOCKING 门，任一页缺 template 即 StageError 中止全管线（L3520-3583）；mobile 工程无 Playwright 模板概念。

### 决策 7：dry_run = 分流到 appium_executor.execute_intent 冒烟

- **决策**：新增 `mobile_dry_run_cases()`（`_65_dryrun/appium_dry_run.py`）：逐 case 逐 step，经适配层 `hint_to_appium_intent`（§2 G1）转成 execute_intent 入参 → `appium_executor.execute_intent`（复用 12-action 链 + failure_artifacts 行为，L120-147/203-222）→ 汇总。产物 `dry_run_report.json` **与 Web 同构**：`case_results[].{passed, mock_run_result, failed_stage, failed_step, root_cause}`，顶层加 `"execution_engine": "appium"` 标注；`failed_stage ∈ {intent_map, session_create, execute}`。server 地址解析顺序：`FAKE_APPIUM_URL` > case/project 级覆盖 > `APPIUM_SERVER_URL` > `http://localhost:4723`。**默认走 FAKE_APPIUM_URL 无设备模式**（fake server 无副作用，验证"intent 可映射 + session 可建 + action 被接受"）；真实设备模式文档标注会改变 App 状态。用例级失败非阻塞，对齐 Web 语义（run_pipeline.py L6242-6244）。
- **依据**：G7——dry_run_engine 是"预编译 Playwright 脚本 + 虚拟 DOM"（dry_run_engine.py L3-29、L55），mobile 步骤无法编译；而 nl_tools_registry 已证明 execute_intent 是可编程消费的执行面（nl_tools_registry.py L1126-1158）。
- **涉及文件**：`_65_dryrun/appium_dry_run.py`（新增）；`_90_pipeline/run_pipeline.py::_run_validation`（L5925，dry_run_engine 调用前按 platform 分流；audit 6a/convergence 6b 对 mobile 降级为非阻塞或跳过——Check 2/10/13 依赖 test_points 与路由矩阵，mobile census 空时已有降级路径 L5998-6007）。

### 决策 8：llm_fallback = harness 侧 mobile 不套 Web 9 规则，执行端走 appium llm_locator

- **决策**：`llm_fallback_classifier.classify_case_steps()`（llm_fallback_classifier.py L438+）入口加 platform 短路：`case["platform"] != "web"` → 所有步骤 `(False, "mobile_appium_executor")`。理由：Rule 2（KNOWN_ACTION_VERBS 不含移动动词会误判 template_not_implemented）、Rule 3（KNOWN_TARGET_TYPES 不含 `element`+dict value 语境）、Rule 5（iframe 是 Web 概念）都只对 IntentDirect/Playwright 执行链成立；App 用例执行失败时由执行端路由 appium `llm_locator.py`（已有）兜底，harness 侧标记恒 False 反而诚实。
- **依据**：G10——9 规则与 Playwright IntentDirect 模板耦合（L393-414）；决策 8 明确"harness 侧只保证不误判"。
- **涉及文件**：`_75_import/llm_fallback_classifier.py`（L438 附近入口）；`compute_case_level_llm_eligible`（case_importer.py L947-977）无需改（ANY 语义对全 False 结果自然为 False）。

---

## 2. G1-G12 逐项决策表

> 选型口径：**A** = 复用现有 Appium/Web 能力，零新增；**B** = 新增小功能；**C** = 本期显式跳过。统计：**A=2，B=9，C=2**（G8 拆双轨：source_probe=C、census=B）。

| # | 差距 | 选型 | 具体改法（文件/函数/签名） |
|---|------|------|---------------------------|
| G1 | 动作词表不兼容 | **B** | 新增 `src/appium_server/appium_intent_adapter.py`：`hint_to_appium_intent(intent_hint: dict, *, platform_num: int, capabilities: dict \| None = None) -> dict`。映射表：click/submit→tap、fill/clear→input（text 取 `target.semantic_locator.text`，见 §4）、navigate→deep_link（url 取 `target.semantic_locator.url`，无 url 则省略该步=启动即达）、verify→find_element（G11）、back/home/press_keycode/long_press/scroll/drag/deep_link/scroll_to_element 直通。输出 dict 键对齐 execute_intent 入参（appium_executor.py L156-165：action/selector/text/direction/platform/url/package/label）。ActionLiteral 不扩（tap/input 仅存在于执行层，不进 harness 产物）。不选 A 的原因：Web 动词与 12-action 无同名词面，映射层不可省。 |
| G2 | 定位语义不兼容 | **B** | 同 `appium_intent_adapter.py` 内 `_build_selector(intent_hint) -> dict`：`target.value` 为 dict `{"strategy","value"}` 时直用（strategy 取值域 = `_STRATEGY_TO_USING` 键集，appium_executor.py L21-29，**uiautomator2 相关 strategy 名一律小写** `android_uiautomator`）；否则降级 `{"strategy": "accessibility_id", "value": target.label}`，失败后由既有 self_healing（engine_self_healing_appium.py）+ llm_locator 兜底。CSS 语义字段（container_anchor.card_selector 等）mobile prompt 明确禁产。 |
| G3 | resolver 只会注入 Web 导航锚点 | **B** | `intent_resolver.resolve_intent_hint()`（L183-268）签名加 `platform: str = "web"`；非 web 原样 return（幂等性保持，Web 默认值零变化）。mobile 导航锚点改由生成侧承担：standardize mobile prompt 直接产 `navigate`/`deep_link` 步骤（url 在 `target.semantic_locator.url`）。resolver stage runner `_run_resolver_full_pipeline`（run_pipeline.py L8616）传 `platform=config.platform`。 |
| G4 | 数据模型缺平台维度 | **B** | 见决策 2 三层载体。核心新函数：`case_importer._case_platform(case: dict) -> str`（紧邻 `_is_platform_case` L540 落位，注释互引）；`ProjectConfig.platform` 属性；case_generator 盖章 `case["platform"]`。IntentHints envelope、IntentHint pydantic、EnqueueAllForProject payload 三者零变更。 |
| G5 | TestCaseEntity 无平台列 | **A** | 复用既有 `StartUrl` 列承载 `app://` 标记；device/app/capabilities 不落 DB——由执行环境 env（`APPIUM_SERVER_URL`/`APPIUM_APPS_DIR`/`ANDROID_HOME`/`IOS_WDA_PORT`，appium_manager.py L47-50）+ 项目配置承载。INSERT 列表（L1662-1695）零改动。落库分支：`_absolute_start_url`（L612-633）头部加 mobile 早退——`_case_platform(case) != "web"` 时原样返回 `app://` 值，不 urljoin。 |
| G6 | precheck 是 Playwright 专属 | **B** | 新增 `scripts/semantic_harness/_80_precheck/appium_connectivity_precheck.py`：`class AppiumConnectivityPrecheck: def __init__(self, *, server_url: str = "", platform_num: int = 1, capabilities: dict \| None = None)`；`async def run(self, cases: list[dict]) -> list[dict]`。verdict 语义见决策 4。产物 `precheck_results.json` 字段同构（case_id/verdict/reason + `verify_template_fingerprint: "appium_no_template"`）。复用 AppiumRestClient.create_session/delete_session（appium_rest_client.py）。分流点：`_run_precheck`（run_pipeline.py L7329）。 |
| G7 | dry_run 编译+虚拟 DOM 是 Playwright 专属 | **B** | 新增 `scripts/semantic_harness/_65_dryrun/appium_dry_run.py`：`def mobile_dry_run_cases(cases: list[dict], *, platform_num: int, server_url: str, package: str = "") -> dict`。见决策 7。分流点：`_run_validation`（L5925）。Web 的 `dry_run_cases`（dry_run_engine.py L336-347）不传 mobile case，签名不变。 |
| G8 | source_probe / runtime_census 前提不成立 | **C+B** | source_probe（**C**）：`_run_source_probe`（L1496）对 `config.platform=="mobile"` 早退，产出最小骨架 `{"frontend": {"route_inventory": []}, "element_registry": []}` + WARNING，理由：mobile 无 React/tsx 源码可扫，造双份探针违反最小可行；后续路径=app 源码扫描或 UI dump 导入。census（**B**）：新增 `scripts/semantic_harness/_12_runtime_probe/appium_census_probe.py`：`def run_appium_census(pages: list[dict], *, server_url: str, platform_num: int) -> dict`——逐页面清单项 deep_link/launch → `page_source` dump → 解析 `resource-id`/`text`/`content-desc` → 产出 `runtime_dom_inventory.json` + `test_points.json` 同构文件（test_points 元素含 `{id, label, type}`）。FAKE_APPIUM_URL 模式可跑（fake page_source XML）。ontology_audit（2.5）对 mobile：census 为空 → 沿用既有"空清单告警跳过"路径（L9293-9310），无需改。 |
| G9 | semantic_finalize BLOCKING 门绑死 Playwright 模板 | **B** | `finalizer.finalize(project, semantic_layers, *, require_template: bool = True)`（新增关键字参数）；`_run_semantic_finalize`（L3519）按 platform 传参（见决策 6）。manifest 标注无模板。连带 skip：capabilitygap_processing（L7007）、executor_extender（L8140-8201）mobile 早退。 |
| G10 | llm_fallback 规则与执行层耦合 Playwright | **B** | `classify_case_steps`（llm_fallback_classifier.py L438+）入口 platform 短路 → `(False, "mobile_appium_executor")`（见决策 8）。执行端出口（C# OrchestratorStepExecutor llm_fallback → appium llm_locator）写 §附录接口说明。 |
| G11 | verify/assertion 无移动引擎 | **A**（弱断言）+ C（强断言） | **A**：adapter 将 `verify` 映射为 `find_element`（execute_intent 既有 action，L290-331 含 is_displayed 检查）作存在性弱断言，result 附加 `"verify_downgraded": true`——零新增执行能力。**C**：强断言（text equals / operator 语义、page_source 断言引擎）本期不支持——生成侧规避：mobile prompt 指示 verify 步骤转为"定位存在"措辞；scenario_coverage_check（L4993）mobile 时跳过 verify 类补洞。理由：page_source 断言引擎是新子系统，超出最小可行；后续路径=基于 page_source XML 的 assertion engine（C 项遗留）。 |
| G12 | 登录/账号/环境模型是 Web 的 | **C** | 本期不支持 mobile 登录建模：连接性预检 + fake 模式无登录需求；真实设备场景由 capabilities 承载已登录态（如 appPackage/appActivity 直达）。AccountId/RoleId 落库解析照旧执行（AgentAccountSecret，case_importer.py L1571-1575）但 App 执行端不消费（文档标注）。EnvironmentId 沿用 Web 解析（payload 不变）。后续路径=app 内账号通道 + Environment 表扩展（跨仓，遗留）。 |

---

## 3. 五处分流点设计

> 统一分流判定：**platform 源头是项目级 `ProjectConfig.platform`**（Phase 1/2 项目级 stage 用）；case 级 stage（standardize 增量 / import / classifier）用 **`case["platform"]`**（`_case_platform()` 判定），两者同源（生成时盖章）。所有分支必须带回退：platform 判定异常/缺省 → "web"，走原路径。

### 3.1 census（Stage 2 `_run_runtime_census`，L3029）

- **判定**：`config.platform == "mobile"`（项目级）。
- **分支**：mobile → `run_appium_census(mobile_pages.json, ...)`（G8-B），产出 `runtime_dom_inventory.json` + `test_points.json` 同构物；Playwright census 代码不加载（`from playwright...` import 移入 web 分支内，避免 mobile 环境强制装 Playwright——对齐 L3030-3040 现有 skip 语义）。
- **回退**：census 失败 → 非阻塞 skip + 空 test_points（沿用现有"Playwright 缺失→skip"行为，L5998-6007 的 validation 降级依赖此语义，不受影响）。web → 原路径逐行不变。

### 3.2 standardize（Stage 8 `_run_standardize_full_pipeline`，L8476）

- **判定**：`config.platform`（全量）；`--case-id` 增量路径 `_run_standardize_substage`（L9929）按 `case["platform"]`。
- **分支**：mobile → `batch_standardize_cases(..., platform="mobile")` → `_load_raw_standardize_prompt("mobile")` 加载 Mobile 变体 prompt（决策 3）；产物仍写 `generated_cases_v2_standardized.json`（链式文件名不变，下游无感）。
- **回退**：mobile prompt 文件缺失 → StageError（响亮失败，见决策 3）；web → 原路径（含 `_INLINE_STANDARDIZE_PROMPT_FALLBACK` 逻辑 L844-855）逐行不变。

### 3.3 dry_run（Stage 6 `_run_validation`，L5925）

- **判定**：cases 按平台分组：`mobile_cases = [c for c in cases if _case_platform(c) != "web"]`（本期约定单工程单平台，分组只为防御混批）。
- **分支**：mobile_cases 非空 → `mobile_dry_run_cases(...)`（决策 7）产出同构 dry_run_report，两组结果合并写入 `dry_run_report.json`（mobile 条目带 `execution_engine: "appium"`）；audit 6a / convergence 6b 对 mobile_cases 降级为非阻塞（Check 2/10/13 的 Web 数据前提不成立，mobile census 空时已有 WARNING 降级路径）。
- **回退**：mobile_cases 为空 → 原路径逐行不变；FAKE_APPIUM_URL/APPIUM_SERVER_URL 均不可达 → mobile_cases 全部 `passed=False, failed_stage="session_create"`（非阻塞，由 import 落库标记，不中止管线）。

### 3.4 precheck（Stage 7.5 `_run_precheck`，L7329）

- **判定**：同 3.3 分组（在 L7386 加载 cases 之后、L7416 质量门过滤之前分流）。
- **分支**：mobile → `AppiumConnectivityPrecheck.run(mobile_cases)`（决策 4）；产物合并进 `precheck_results.json`（字段同构，`verify_template_fingerprint="appium_no_template"`）。并发=1（session 创建本身串行，无浏览器并发概念）。
- **回退**：server 不可达 → 全部 `verdict="skipped"`（非阻塞，落库 `PrecheckResult='skipped'`，沿用 case_importer.py L1611-1615 语义）；web → 原路径逐行不变（并发 3、浏览器会话复用等逻辑零触碰）。

### 3.5 import + execute（Stage 7 `_run_import_postprocess`，L7808 + Stage 12 `_run_auto_execute`，L8825）

- **判定**：case 级 `_case_platform(case)`。
- **import 分支**：
  - Step-1 项目切换：`_prepend_switch = bool(project_id) and _is_platform_case(case)`（L894）——mobile 工程名 ≠ testing_coworker，天然 False，**无需改代码**；防御性补充：`_is_platform_case` 结果与 `_case_platform(case)=="mobile"` 做 and 归并，杜绝 mobile 工程误叫平台名时错插 Web 切换步。
  - StartUrl：`_absolute_start_url`（L612-633）mobile 早退，`app://` 原样写列（G5-A）。
  - 跳过项：executor_extender / pre_sediment 的模板扩展部分对 mobile case 跳过（Playwright 模板体系）；`build_intent_hints_json`（L830-944）**主体不动**——mobile hint 的 Target dict 照常透传（§4），envelope 5 字段与契约守卫（L936-943）不变。
  - 落库列清单（L1662-1695）零改动；IntentHintObtainedAt / LlmFallbackEligible 照常。
- **execute 分支**：`_run_auto_execute` payload 不变（决策 5）；`auto_execute_report.json` 增加 `platform_breakdown`（app/web 入队分桶 + `routing_marker` 审计字段，实现为 `run_pipeline._auto_execute_platform_breakdown`，app 用例入队时打 WARNING"路由依赖后端支持"）。C# 侧消费 = §附录接口（不在本仓库实现）。
- **回退**：web case → 全部原路径逐行不变。

---

## 4. schema 兼容性确认（Appium locator 如何装进 5 字段 envelope）

### 4.1 结论

**IntentHints DB envelope 保持锁死的 5 字段（`INTENT_HINTS_SCHEMA_FIELDS`，case_importer.py L822-828）零变更；Appium locator 全部装进 `Target`（passthrough JObject）内部，且不新增 Target 键**：

| Appium 语义 | IntentHint 承载字段 | 类型依据 |
|---|---|---|
| selector（strategy+value） | `target.value = {"strategy": "accessibility_id", "value": "login_btn"}` | `Target.value: Optional[Any]`（intent_models.py **L377**）——自由字段，dict 合法 |
| 定位类型 | `target.type = "element"` | `TargetTypeLiteral` 已含 `"element"`（L123），无需扩 |
| input 输入文本 | `target.semantic_locator.text` | `SemanticLocator.text: Optional[str]`（**L325**）已存在 |
| deep_link URL | `target.semantic_locator.url` | `SemanticLocator.url: Optional[str]`（**L331**）已存在（注释原文即"Direct URL for navigate actions"） |
| 滚动方向 | `target.semantic_locator` 外经 step action 文本表达；executor 侧 direction 缺省 down/left，percent 由 `_do_scroll`/`_do_swipe` 内置 0.75（appium_executor.py **L259/L281**，硬约束由执行链保证，adapter 不重造） | — |

**为什么不选其他方案**：
- 不加 `target.selector` 新键：`Target` 是 `extra="forbid"`（L373），加键必须改 intent_models.py → 触发 `generate_schema_artifacts.py` 重生成 + `IntentHintSchema.Generated.cs` 同步；该 C# 文件不在本 checkout（`tests/test_schema_sync.py` L53-61 指向的路径不存在，C# 断言 skip）——无法闭环验证跨仓同步，违反硬约束。
- 不用 `"strategy:value"` 字符串：与 dict 相比需二次解析且无类型保护；`Target.value` 本就是 Any，dict 形态零成本且 C# `IntentHintEntry.Target` 是 `JObject`（test_intent_hints_contract.py L459-470 synthetic DTO 证实 passthrough），dict 照样透传。

### 4.2 SchemaSyncTests 逐项验证（tests/test_schema_sync.py）

| 测试类 | 影响 | 结论 |
|---|---|---|
| TestActions（L137-175，Python Literal == JSON enum == C# consts） | `ActionLiteral` 未改 | ✅ 绿 |
| TestTargetTypes / TestContexts / TestAssertionTypes / TestOperators | 对应 Literal 未改 | ✅ 绿 |
| TestFieldSets（L244-268，`model_fields` == C# AllowedXxxFields） | IntentHint/Target/SemanticLocator/Assertion/ContainerAnchor 字段集未增删 | ✅ 绿 |
| TestFieldLevelLiterals（row_spec/column_spec） | 未触碰 | ✅ 绿 |
| TestVerifyIntentCrossCheck（AssertionTypeLiteral == verify_intent._SUPPORTED_ASSERTION_TYPES） | 未触碰 | ✅ 绿 |
| TestGeneratorIdempotent（L374-403） | intent_models.py 未改 → artifacts 无需重生成 → 幂等 | ✅ 绿 |

**额外契约面**（同样零破坏）：
- `test_intent_hints_contract.py`：WriterEnvelopeContractTests 字节锁（L322-337）针对 Web fixture，mobile 不改变 writer 逻辑；TargetPassthroughSentinelTests（L359-405）证明 dict（含 falsy/嵌套结构）原样透传——`target.value` 的 `{"strategy","value"}` dict 同机制透传。建议 Task 8 增补一条 mobile fixture 哨兵（§5）。
- stage_contracts 规则 2 `intent_hints_required_fields`（action 非空 / assertion.operator→expected）：mobile hint 无 assertion（G11 降级），天然满足。
- `compute_case_level_llm_eligible`（L947-977）：mobile 全 False → case 级 False，行为正确。

---

## 5. 测试方案

### 5.1 新增测试（全部无真设备：复用 `tests/appium_server/fake_appium_server.py`——纯标准库 W3C 模拟器，`monkeypatch.setenv("APPIUM_SERVER_URL", server.base_url)` 即可注入）

| 文件 | 覆盖点 |
|---|---|
| `tests/semantic_harness/test_appium_harness_platform.py` | `_case_platform`：显式字段 / 缺省回退 web / `app://` 前缀 fallback；`ProjectConfig.platform` 读取与缺省；case_generator 盖章存在性 |
| `tests/semantic_harness/test_appium_intent_adapter.py` | 映射表全量：click→tap、fill→input（text 取 semantic_locator.text）、navigate→deep_link、verify→find_element+verify_downgraded、移动动词直通；selector：dict value 直用 / label 降级 accessibility_id；输出键与 execute_intent 入参（L156-165）一致；断言 adapter 不产出 percent 字段（percent 由 executor 内置——防硬约束漂移） |
| `tests/semantic_harness/test_appium_dry_run.py` | fake server + `mobile_dry_run_cases`：session_failures 注入（fake 构造参数）验证 session_create 失败→非阻塞失败；报告同构断言（case_results 键集 == Web 版 + execution_engine 标注）；server 不可达路径 |
| `tests/semantic_harness/test_appium_connectivity_precheck.py` | 可达+session ok→passed；不可达→skipped；session 建失败→failed；`verify_template_fingerprint=="appium_no_template"` 恒定（P-Fix-PrecheckSameSource 兼容） |
| `tests/semantic_harness/test_standardize_mobile_prompt.py` | platform="mobile" 加载 Mobile 变体候选路径；变体缺失→StageError；platform 缺省 → Web 候选顺序与现行为完全一致（回归锚） |
| `tests/semantic_harness/test_import_mobile_cases.py` | `app://` StartUrl 原样落库（不 urljoin）；无 Step-1 prepend；IntentHints envelope 仍 5 字段 + 契约守卫不触发；mobile selector dict passthrough 哨兵（`target.value` dict 经 build_intent_hints_json 原样保留）；executor_extender/pre_sediment mobile 跳过 |
| `tests/semantic_harness/test_llm_fallback_mobile.py` | mobile case → 全步 `(False, "mobile_appium_executor")`；web case 行为不变（现有 fixture 回放） |

### 5.2 Web 零变化回归面（既有测试即证明，全部不得改动、必须保持绿）

| 测试 | 证明什么 |
|---|---|
| `tests/test_schema_sync.py` | schema 三方契约未动 |
| `scripts/semantic_harness/_90_pipeline/test_intent_hints_contract.py` | envelope 5 字段 + 字节锁 + C# reader 契约 |
| `tests/semantic_harness/test_platform_step_leak_and_starturl.py` | `_is_platform_case` / StartUrl Web 行为 |
| `tests/semantic_harness/test_intent_resolver_flat_nav.py` | resolver Web 路径（platform 默认参数零影响） |
| `tests/test_standardize_output_contract.py` + `tests/semantic_harness/test_standardize_output_contract.py` | Web standardize 输出契约 |
| `tests/semantic_harness/test_mock_runner.py` + `test_mock_runner_platform_consistency.py` | dry_run Web 路径 |
| `tests/test_precheck_dry_resolve.py` / `tests/test_precheck_same_source.py` / `tests/test_precheck_failed_only.py` | precheck Web 门控/增量/指纹 |
| `tests/test_intent_models.py` + `tests/test_intent_models_smoke.py` | pydantic 模型未变 |

### 5.3 集成冒烟（手测脚本级，不入 CI）

fake server 起本地端口 → `run_pipeline.py --cases-only --project <mobile工程>` 走 standardize→resolver→validation→precheck→import 全链（LLM 用 mock/缓存），核对五处产物 JSON 均生成且 Web fixture 工程同命令行为与主干一致（diff 报告）。

---

## 6. 实施顺序与风险（Task 3-8）

```
Task 3  platform 基建（G4/G5）
        _case_platform + ProjectConfig.platform + case 盖章 + _absolute_start_url app:// 分支
        ── 无外部依赖，先行；后续所有分流点依赖它
Task 4  适配层（G1/G2）                    ┐
        src/appium_server/appium_intent_adapter.py        ├── 互相独立，可并行
Task 5  Phase1/2（G8 census + G9 模板门）   │   （都不依赖 Task 4）
        appium_census_probe + finalizer.require_template   ┘
Task 6  standardize/resolver（决策 3 + G3）── 依赖 Task 3（platform 参数来源）
Task 7  dry_run + precheck（决策 7 + 决策 4）
        mobile_dry_run 依赖 Task 4（adapter）；appium_connectivity_precheck 独立，
        可与 Task 6 并行 → 建议并行批：{Task6 + Task7-precheck} → Task7-dry_run
Task 8  import/execute 收口 + 测试收口（决策 5 + G10 + G11 生成侧规避 + §5 全量测试）
        依赖 Task 3/4/7；最后跑 Web 回归面（§5.2）+ SchemaSyncTests
```

**每步风险与缓解**：

| 步骤 | 风险 | 缓解 |
|---|---|---|
| Task 3 | `case["platform"]` 被下游未知消费方（如 merge_cases / regen 路径）剥掉 | 盖章放在生成器最末端；`_case_platform` 带双通道判定兜底 |
| Task 4 | adapter 映射遗漏导致静默 unknown action（executor L202 返回 success=False） | 映射表显式穷举 + 未知动词显式 raise（不静默）；单测全量断言 |
| Task 5 | census 解析 page_source 对不同 App 的 XML 结构脆弱 | 解析容错（无 resource-id 降级 text/content-desc）；失败→空清单非阻塞 |
| Task 6 | mobile prompt 质量依赖 LLM 遵守 selector 约定 | prompt 内嵌 2 个完整输出示例；standardize 后置校验：mobile hint 出现 CSS 语义键（container_anchor.card_selector）→ 告警+清洗 |
| Task 7 | **最大风险①**：dry_run 真调 Appium，无设备环境 server 不可达 → mobile 工程.validation 全红或超时 | 默认强制 FAKE_APPIUM_URL 优先级最高；不可达→非阻塞 failed（不 StageError）；timeout 预算写入 mobile_dry_run_cases（每 intent 10s） |
| Task 7 | precheck session 冒烟在真实设备上产生副作用 | 连接性预检默认只 GET /status；create_session 冒烟需 `--precheck-session-smoke` 显式开启 |
| Task 8 | **最大风险②**：C# AutoJob 侧按 `app://` 路由的实现不在本仓库，Python 标记可能无人消费 → mobile 用例入队后不被执行 | §附录接口说明先行与后端 repo 对齐；未对齐前 auto_execute 对 mobile case 打 WARNING"路由依赖后端支持" |
| Task 8 | IntentHint `extra="forbid"`：实现者误在 hint 根级/Target 加新键 → STRICT_SCHEMA 拒绝 | 本文档 §4 约定即规范；adapter 是唯一转换出口，prompt 只允许白名单字段 |

---

## 附录：C# 侧接口说明（留档，本仓库不实现）

**给 C# 后端 repo（YiSha.Business/AIMCPPlaywright/Orchestrator）的对齐要点**：

1. **识别 mobile 用例**：`TestCaseEntity.StartUrl` 以 `app://` 开头（invariant culture, OrdinalIgnoreCase）⇒ mobile。StartUrl 去掉 scheme 后即 deep link 或 launch 占位（`app://main`）。
2. **路由**：TestCaseEnqueueService/AutoJob 入队时按上述前缀将用例路由到 Appium 执行通道（对应 MCP 侧 `nl_tools_registry` platform>0 分支，nl_tools_registry.py L1126-1158 的会话管理复用 `AppiumManager`）。
3. **IntentHints 消费不变**：`IntentHintLoader`（Orchestrator:IntentHintSource=db）按 StepNo join 的机制零变更；`IntentHintEntry.Target` 是 JObject passthrough，`target.value` 内嵌 `{"strategy","value"}` dict 无需 DTO 变更；`llm_fallback_eligible` 对 mobile 用例恒 false（harness 侧已保证），执行失败直接走 appium `llm_locator` 自愈链，不走 Web 的 LLM fallback 生成 Playwright 脚本路径。
4. **执行 intent 构造**：执行端从 Target 组装 execute_intent 入参的参考实现 = 本仓库 `src/appium_server/appium_intent_adapter.py`（Task 4 交付物），两端映射表必须一致（该文件 docstring 即契约）。
