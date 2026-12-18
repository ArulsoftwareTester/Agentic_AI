# semantic_harness 17-Stage 流水线机制笔记 + Appium 差距清单

> 任务：`adapt-appium-to-harness` Task 1 深度调研。纯只读调研产物，供后续 Appium 接入 Web 用例生产流水线的适配设计使用。
> 调研基准：本仓库（CMP）`scripts/semantic_harness/` 源码 + `src/appium_server/` + `src/mcp_server/`。
> 所有平台假设均给出 文件路径 + 行号 证据。

---

## 1. 流水线总览

### 1.1 三个 Phase、17 个 Stage

`STAGE_ORDER` 定义于 `scripts/semantic_harness/_90_pipeline/run_pipeline.py` **L1028-1046**；stage 依赖注册表 `_STAGE_REGISTRY` 在 **L9320-9338**（每个 stage 绑定 runner 函数 + 上游依赖列表）。另有 Stage 0 `prerun_check`（**L1258-1373**，不在 STAGE_ORDER 中，前置阻塞检查）。

```
Stage 0  prerun_check（L1258）— 环境检查单：env vars / frontend / backend / mcp 可达性
         frontend/backend 不可达 → StageError 中止（M9 防御，L1334-1345）；mcp 不可达仅 WARNING

Phase 1 发现（Discovery）
  1  source_probe            静态扫描 FE/BE 源码 + nav 菜单发现 + element_registry（L1496-2080）
  1.5 entity_classification  4 层业务/技术实体分类 override>cache>heuristic>LLM（L2085-2476）
  1.6 stage_1_6_cq_quality_assurance  CQ 生成 + R1-R8 质量门 + L-Ref LLM 增强（L2482 起；非阻塞软门）
  2  runtime_census          Playwright 无头 DOM 普查（L3029-3278）

Phase 2 理解（Understanding）
  3  semantic_builder        intent_extractor + ast_rules + semantic_model（L3283 起）
  4  semantic_finalize       质量门：每页必须有 intent_hints + snapshot + template（L3519-3660，BLOCKING）
  2.5 ontology_audit         element_registry vs 最新 census 漂移门，默认阈值 10%（L9293-9310）

Phase 3 生成与执行（Generation → Execution）
  5  case_generator          用例生成 + DNA handshake 内联 + search_discoverer 内联（L4015 起）
  5.5 scenario_coverage_check 8 类 LLM fallback 场景覆盖检查 + 补洞用例（L4993 起）
  8  standardize             LLM 生成 IntentHint（01-StandardizeTestSteps prompt）（L8476-8613）
  9  resolver                注入 resolved_url / resolved_menu_path（L8616-8740）
  6.5 whole_case_validation   静态逐用例预检 Categories A-D（L5410-5700）
  6  validation              dry_run_audit（阻塞）+ convergence_audit（阻塞）+ dry_run_engine（非阻塞）（L5925 起）
  6.7 capabilitygap_processing  处理 CapabilityGap：模板自动扩展 + 报告（L7007-7324，非阻塞）
  7.5 precheck                真实无头浏览器前 4 步预检（L7329-7803，非阻塞）
  7  import_postprocess      case_importer 落库 + executor_extender + pre_sediment（L7808-8475）
  12 auto_execute             【可选 --auto-execute】入队执行（L8825-9290）
```

### 1.2 调度与失败语义

- **顺序执行**（spec §9.6）：stage 崩溃 → `StageError` → 阻断全部下游（模块 docstring L57-59）。
- **阻塞 vs 非阻塞**：
  - 阻塞：prerun_check(frontend/backend)、semantic_finalize、dry_run_audit、convergence_audit、case_importer 出错（L8106-8108）、auto_execute 后端调用失败（L9149-9155）。
  - 非阻塞：runtime_census（Playwright 缺失→skip）、precheck（失败用例落库为 `RunStatus=Blocked`）、capabilitygap_processing、whole_case_validation（模块缺失则跳过）。
- **StageStamp 缓存**：每个 stage 写 `<output_dir>/.pipeline/<stage>.stamp.json`（L1142-1180），含起止时间 + 输出文件 md5；`_check_upstream_freshness`（L1183-1206）检测上游比下游新时告警。
- **stage_contracts 跨 stage 契约门**（`stage_contracts.py` L1-84）：9 条历史事故规则（unicode_label_conservation / intent_hints_required_fields / no_placeholder_residue / hint_action_alignment / resolved_url_preserved / template_fingerprint_present / role_assignment / fill_value_membership / drift_baseline_freshness），error 级违规在下一 stage 开始前中止管线；默认开启（`contracts_on=True` L11506-11508）。

### 1.3 增量模式

- **`--from-stage validation`**（run_pipeline L11801-11936）：跳过早期 stage（标记 REUSED），从指定 stage 起跑；若复用的 precheck 结果 verify_template_fingerprint 与当前模板不符则拒绝（P-Fix-PrecheckSameSource，L11500-11505、L11813-11832，可用 `--allow-stale-precheck` 强行继续）。
- **case-level stage**（`CASE_LEVEL_STAGES` L1081：standardize / resolver / scenario_coverage_check / quality_gate）：
  - `--case-id <id>` / `--batch cases.json` → 路由到 `_run_case_level_incremental`（L10980），跳过全部项目级 stage（`PROJECT_LEVEL_STAGES` L1087-1095），默认跑 standardize → resolver → scenario_coverage_check → quality_gate（`DEFAULT_CASE_LEVEL_STAGES` L1108）；precheck 需 `--include-precheck` 显式开启。
  - `--stage standardize`（无 --case-id）→ 批量子 stage：对 DB 中全部用例重新生成 IntentHint（L9929 起 `_run_standardize_substage`，直接查库）。
- **`--cases-only`**（L11756-11779）：跳过 source_probe + runtime_census，只重跑生成以后的部分。
- **`--regen-stale-only`**（L4048-4107）：census 漂移后只重生成 stale 用例，合并发生在 generator 之外。
- **`--failed-only`**（precheck 增量重跑，L7484-7532）：只重跑上次 precheck 失败的用例并 merge 回全量 `precheck_results.json`。

---

## 2. 逐 Stage 笔记表（17/17）

"引擎"取值：**静态**=纯文件/AST 处理；**LLM**=AzureOpenAIClient；**PW**=Playwright 浏览器；**DB**=SQL Server（pymssql/pyodbc）；**HTTP**=调 C# 后端 REST。

| # | Stage | 输入 | 输出 artifact | 引擎 | 平台假设（Web 耦合点，文件+行号） | Appium 对应物 / 缺失 |
|---|-------|------|--------------|------|----------------------------------|---------------------|
| 0 | prerun_check | 环境变量、服务 URL | `harness_prerun_checklist.json` | HTTP 探活 | frontend/backend URL 假设（run_pipeline.py L1334-1345）；Appium server / 设备不在检查单中 | 缺 Appium server 探活 + 设备就绪检查 |
| 1 | source_probe | `fe_src_path`/`be_src_path` 源码、ontology.yaml | static_probe_results.json、nav_menu_inventory.json、element_registry.json、route_to_menu.json、business_flows_raw.json、change_impact_report.json | 静态（AST 扫描 tsx/py） | React SPA 假设：`Layout.tsx`/`routes.config.tsx` 发现 nav（L1794-1900）；`?view=` 路由模式拼 route_to_menu（L1821-1835）；`live_ui_overrides` 修正 DOM label（L1843-1854、L1943-1961） | **整体缺失**：无 App 源码扫描；需 mobile 端"页面/控件清单"来源（UI dump / app 源码扫描） |
| 1.5 | entity_classification | business_flows_raw.json | entity_classification.json、ontology.yaml 实体回写 | 静态 + 可选 LLM | 无直接 Web 耦合（实体名来自 BE 源码） | 平台无关，可复用（前提是 Stage 1 产出输入） |
| 1.6 | cq_quality_assurance | business_flows.yaml、PRD 文本 | cq_inventory.json、cq_quality_report.json | 静态 + 可选 LLM(L-Ref) | CQ 面向 Web 页面/流程措辞（cq_generator 语境） | CQ 语义层面平台无关，但 executable_rate 判定基于 Web 操作词表 |
| 2 | runtime_census | static_probe_results.json、nav_menu_inventory.json、element_registry.json | runtime_dom_inventory.json、test_points.json | **PW** | census_probe.py L54（`from playwright.sync_api import sync_playwright`）、L1673-1674（`p.chromium.launch(headless=True)`）、L859 `_login`（Web 表单登录+storage_state）；run_pipeline.py L3030-3040 | **缺失**：需 Appium 版 census（page_source/控件树 dump）替代 |
| 3 | semantic_builder | element_registry.json、BE 源码 | semantic_layer_bundle/intent_hints.json、business_rules.json、operation_registry | 静态 | intent_hints 按"页面"组织，label 为 DOM 文本；action 词表为 Web 操作（intent_models.py L44-47 引 intent_extractor.py ACTION_VOCABULARY 14 动词） | 机制可复用，但词表/目标模型需替换为移动语义 |
| 4 | semantic_finalize | intent_hints、element_registry、nav_menu、**page_template.py.tpl** | snapshot.json、template_extensions/、semantic_layer_manifest.json（BLOCKING） | 静态 | **硬阻塞**：每"页"必须有 Playwright 模板——`_resolve_template_path`（run_pipeline.py L1217-1231）→ `src/mcp_server/projects/<p>/templates/page_template.py.tpl`；L3520-3583 任一页缺 intent_hints+snapshot+template 即 StageError | **最大阻塞点**：mobile 工程无 page_template.py.tpl；需 mobile 版模板概念或降级该门 |
| 2.5 | ontology_audit | element_registry.json vs runtime_dom_inventory.json | ontology_freshness_report.json（漂移>阈值 StageError） | 静态 | 比较 DOM 元素计数（L9293-9310） | 若无 mobile census 则此门空转；可跳过 |
| 5 | case_generator | 语义层 + ontology + census | generated_cases_v2.json、supervision_report.json、dna_handshake_report.json、search_inventory.json | 静态 + 可选 LLM(L3) | 用例 schema：page_name、navigate 步骤、"Click header menu 'X'" 措辞；DNA handshake 内联调 script_builder → MCP action_codegen **生成 Playwright 脚本**（script_builder.py L341-353、L411-413）；search_discoverer 匹配 Web 搜索框→table_id（L4109-4130） | **缺失**：需移动用例生成器（tap/input/deep_link 步骤模板）；DNA handshake 编译路径需旁路 |
| 5.5 | scenario_coverage_check | generated_cases_v2.json | 覆盖报告 + 补洞用例回写 cases | 静态（classify 9 规则） | 8 场景定义本身偏 Web（iframe_context、multi_target drag 等，scenario_coverage_check.py L55-64） | 规则集需为 mobile 重定义（见 G10） |
| 8 | standardize | generated_cases_v2.json | generated_cases_v2_standardized.json（每步附 intent_hint） | **LLM** | prompt `01-StandardizeTestSteps-System.txt`（batch_standardizer.py L817-946；文件位于 **C# 后端 repo** config/prompts，候选路径 L887-908，本仓库无此文件）；输出 target_type/label 语义为 Web DOM | prompt 需 mobile 版（target_type 如 button/input → 移动控件），或新增平台参数 |
| 9 | resolver | generated_cases_v2_standardized.json | generated_cases_v2_resolved.json | 静态 | intent_resolver.py L16-19：注入 `resolved_url`（浏览器 URL 路径）与 `resolved_menu_path`（Web 菜单层级）；幂等 L256-268；根级扁平注入供 TSC 读取 L331-348 | **Web 专属**：mobile 无 URL/菜单导航；可注入 deep_link/启动 activity 等替代锚点 |
| 6.5 | whole_case_validation | generated_cases_v2_resolved.json + helper_manifest.json + element_dna YAML | whole_case_validation_report.json + 每用例 sidecar `<case>_validation.json` | 静态 | Categories A-D 基于 Playwright helper/模板知识（whole_case_validator.py L206-314 helper_manifest、L441-486 dna_id 注册表） | 机制可复用（纯静态校验），但 helper/ DNA 数据需 mobile 版 |
| 6 | validation | resolved cases + intent_hints + route_inventory | case_semantic_audit.json、dry_run_report.json | 静态审计 + **PW 脚本编译** + 虚拟 DOM mock | audit Check 2/10 校验 DOM label（L5980-6007，test_points.json 运行时标签）；Check 13 路由矩阵校验 nav_menu（L6009-6077）；dry_run_engine 编译 **Playwright** 脚本 + 虚拟 DOM mock（dry_run_engine.py L3-29、L55 `build_virtual_dom`），**无浏览器** | 审计可改造复用；dry_run 脚本编译对 mobile 无意义（见 G7） |
| 6.7 | capabilitygap_processing | dry_run_report.template_gaps + 后端 CapabilityGap API | capabilitygap_resolution_report.json | 静态 + HTTP | auto_extend 直接改写 `page_template.py.tpl`（L7126-7182，Playwright 模板） | mobile 无模板可扩展；gap 需路由到移动能力登记 |
| 7.5 | precheck | resolved cases + element_registry | precheck_results.json | **PW**（真实浏览器） | runtime_executability_precheck.py L108-121（`pw.chromium.launch(headless=True)`）、L130-145（Web 登录 selector 表）、L149-206（SSO storage_state）、L12（`page.goto(start_url)`）；执行前 4 步用的是 **Playwright 页面执行器 sample code**；并发 3（run_pipeline.py L7607-7617） | **缺失**：Appium 版 precheck（真实设备/模拟器 smoke）需新建 |
| 7 | import_postprocess | resolved cases + precheck_results.json + dry_run_report | case_import_report.json、executor_extensions/manifest.json、pre_sediment_report.json、repair_queue.json | **DB** + 静态 | TestCaseEntity INSERT 列表无 platform/device 列（case_importer.py L1662-1695）；`StartUrl` 为 Web URL（L1689-1691 `_absolute_start_url`）；Step-1 项目切换假设 Web 前端 localStorage（L651-660）；executor_extender 注册的是 Playwright 模板扩展（L8140-8201） | 需 platform 列或独立表；Step-1 切换步对非平台 SUT 已被跳过（`_is_platform_case` L540-560，**这是已有先例**） |
| 12 | auto_execute | case_import_report.json | auto_execute_report.json | HTTP | POST `/TestCase/EnqueueAllForProject`（L9111-9125），payload `{ProjectId, EnvironmentId, TestCaseIds, SuiteId}`（L9101-9117）；EnvironmentId/SuiteId 是 Web 平台环境概念（L8743-8822 项目作用域环境解析） | payload 需扩展 device/app 维度（或由 Environment 承载） |

---

## 3. IntentHints 生命周期专题

IntentHint 是 harness 的核心中间产物：LLM 生成 → 规则注入 → 审计校验 → 落库 → 运行时消费。

### 3.1 生成（standardize stage）
- 执行体：`_65_dryrun/batch_standardizer.py`。`batch_standardize_cases()`（L1921）读用例 JSON，构造 **batch prompt**（JSON 数组进/出，L37-38），调 LLM。
- 系统 prompt 从 `01-StandardizeTestSteps-System.txt` 加载（L817-946）：搜索顺序 repo `config/prompts/` → 后端 `\Prompts\` → CMP/后端 `config\prompts\`（L887-908）；`{{#context#}}` 占位符注入项目知识（L1065-1097）。**该文件不在本仓库**，属 C# 后端 repo。
- prompt 内联 fallback 明确要求 "Set llm_fallback_eligible=false"（L849-852、L1654、L1679）——即 LLM 生成的 hint 默认静态可执行，`llm_fallback_eligible` 由 harness 后处理（分类器）改写。
- 契约：hint 数与 step 数必须对齐（stage_contracts 规则 4 `hint_action_alignment`，L36-39）；`resolved_url` 在 standardize 前后不得被改写（规则 5，L39-41）。

### 3.2 IntentHint 字段结构（对接 `src/mcp_server/intent_models.py`）
- pydantic 模型 `IntentHint`（intent_models.py **L409-469**，`extra="forbid"` 严格校验）：
  - 必填 `action: ActionLiteral`（词表 L43-101，含 click/fill/select/verify/navigate/search/sort/upload…，**全部是 Web/DOM 语义**）；
  - `target: Target`（L357-383）：`type/label/text/value/semantic_locator/container_anchor/resolved_url/resolved_menu_path` —— `container_anchor.card_selector` 是 **CSS selector**（L268-294），`semantic_locator` 是"无 CSS 的语义定位"（L296-354）；
  - `assertion`（L385-408）：verify 用 operator/expected；
  - `llm_fallback_eligible: bool`（L456-469）；
  - **没有 `platform` / `selector{strategy,value}` 字段**（对 intent_models.py 全文 grep "platform" = 0 命中）。
- 运行时 `nl_tools_registry.py` 用的 `parsed` dict 在 P0-A/P0-B 归一化时可携带 `platform/session_id/capabilities`（L1108-1112），但这是 **MCP 入参层**字段，不是 harness IntentHint 产物字段。

### 3.3 注入导航锚点（resolver stage）
- `_55_semantic_layer/intent_resolver.py`：`resolve_intent_hint()`（L183-268）向 `intent_hint.target` 写入 `resolved_url`（如 "/suite"）与 `resolved_menu_path`（如 "Test Suite"）——**注释原文即"the URL path the browser should land on"**（L16-17）；幂等跳过 L256-268；对 TestStepComplete 消费的扁平结构在根级注入（L299-348）。`page_template.py.tpl` 优先读这两个字段（L19）。
- `inject_inline_edit_anchors()`（L92-122）：行级表格操作锚点（Web 表格概念）。

### 3.4 审计校验（validation stage + contracts）
- `stage_contracts.py` 规则 2 `intent_hints_required_fields`（L16-31）：IntentHint 必须保留 `action` 非空、`assertion.operator` 存在则 `expected` 必须在（历史 "expected:false stripped" 事故）——因为 **C# IntentHintEntry 按固定 DTO 反序列化，未知字段被 Newtonsoft 静默丢弃**（case_importer.py L810-819 同一警告）。
- audit Check 2/10 用 runtime labels（test_points.json）降级 DOM label 缺失为 WARNING（run_pipeline.py L5980-6007）；Check 13 用路由矩阵校验 nav 目标（L6009-6077）。

### 3.5 落库（import_postprocess）
`case_importer.py` 写 3 个 IntentHint 相关通道：
1. **`TestCaseEntity.IntentHints` 列**（build_intent_hints_json L830-944）：JSON 数组，envelope 字段锁死为 5 个——`StepNo / Action / Target / LlmFallbackEligible / Source`（`INTENT_HINTS_SCHEMA_FIELDS` L822-828）；`Target` 是完整 intent_hint dict 透传（JObject）。写入 `Source="harness_standardize"`（L930）。有契约守卫：出现未声明字段直接 raise（L932-943）。
2. **`TestStepComplete` 列**（build_test_step_complete L636-778）：Base64(JSON `{"steps":[...], "source":"import_prebuild"}`)；每步含 `lockedStepScript`（L741 透传，见 3.6）与 `intent_hint`（L751-768，并盖 `project` 章 L763-764）。
3. **case 级 `LlmFallbackEligible` 列**：`compute_case_level_llm_eligible`（L947-977）= **ANY(step.intent_hint.llm_fallback_eligible)** 或 `_stale_llm_fallback` 标记。
- 另写 `IntentHintObtainedAt`=import 时间戳（L1687）。

### 3.6 lockedStepScript 机制（case_importer.py L664-726）
- **harness 不预置 lockedStepScript**（L714 注释原文："No lockedStepScript: execution-stage mechanism, harness does not preset"）。它是执行阶段机制：绕过 LLM 路由、把步骤钉死到一段具体实现脚本。
- 历史演进：项目切换 Step-1 曾用 lockedStepScript（localStorage+goto 硬编码），被 DNA 引用（`intent_hint.dna_id="project_selector"` + `dna_params`，L717-725）取代——理由是锁定脚本无法适应前端变化（L673-684）。
- `s.get("lockedStepScript")` 对普通步骤仍是透传（L741）：即若上游（或 UI 编辑）给了锁定脚本，执行端会优先使用。

### 3.7 运行时消费
- **C# 端**：`IntentHintLoader` 读 `TestCaseEntity.IntentHints`（当 `Orchestrator:IntentHintSource=db`），逐 StepNo join 覆盖 `TestStep.IntentHint`；缺失时回退 `legacy_file`（TSC 里的 intent_hint）→ `legacy_llm`（重新 LLM standardize）（case_importer.py L845-849 注释）。
- `OrchestratorStepExecutor`：检查 `llm_fallback_eligible` → IntentDirect 失败时路由 LLM fallback → gap 记入 CapabilityGap 表（run_pipeline.py L6044-6059 注释，C# 代码不在本仓库）。
- **Python MCP 端**（平台=0 Web 路径）：nl_tools_registry `structured_intent` → action_codegen 模板生成 Playwright 脚本（L1160-1163）；**平台>0 走 Appium 直连**（见 §6）。

---

## 4. dry_run_engine 与 precheck 执行机制专题

### 4.1 dry_run_engine（validation stage 内，纯 mock、无浏览器）
- 定位（dry_run_engine.py docstring **L3-29**）："Pure mock runner that consumes pre-compiled scripts"——消费 Stage 5 DNA handshake **预编译**的 intent/script，对**虚拟 DOM**（`build_virtual_dom`，L55 从 mock_runner 导入）mock 执行；性能目标 <10ms/用例。
- 三级失败定位：`failed_stage ∈ {intent_compile, script_build, mock_run, template_gap}` + `failed_step` + `root_cause`（L85-87）；handshake 已判定 template_gap/script_build 失败的用例跳过 mock 直接带失败（L232-236、L258-261）。
- 输出 `dry_run_report.json`：`case_results[].passed / mock_run_result / failed_stage / root_cause`（L23-29）。
- 用例级失败**非阻塞**——由 case_importer 落库时标记（run_pipeline.py L6242-6244）；>50% 同模式失败触发 CircuitBreaker rewind 告警（L6283-6305）。
- 关键限制（L479-486 注释自述）：虚拟 DOM 不建模 nav 菜单结构，导航类失败靠 case_quality_gate（静态）补检——即 dry_run 对"运行时会怎样"只提供**脚本可编译性 + 控件存在性**证据。

### 4.2 precheck（Stage 7.5，真实浏览器）
- 执行体：`_80_precheck/runtime_executability_precheck.py` `RuntimeExecutabilityPrecheck`（L1063）。
- 流程（docstring L8-36）：
  1. **一个**无头 chromium 会话复用到全部用例（L108-121 `pw.chromium.launch(headless=True)`）；会话死 → 用例 verdict="skipped"（环境问题）。
  2. 登录：优先 `notes/<project>/harness/storage_state.json`（SSO 复用，L149-177），否则 `HARNESS_LOGIN_USER/HARNESS_LOGIN_PASSWORD` 表单登录（L180-315，selector 表 L130-145）。
  3. `page.goto(case.start_url)`（L12，wait domcontentloaded）。
  4. 逐条执行前 **N=4** 步：`build_step_sample_code` 生成的 **Playwright 执行器代码**（L552 `_default_build_step_sample_code`、L390 `_resolve_page_executor_class`），验证"每步 target 可从上一步页面状态到达"。
  5. verdict：全过="passed"；找不到 target="failed"（reason=`target_unreachable_from_prior_step_state`，L102）；异常="failed"；环境问题="skipped"（L99-102、L1161）。
- 写 `precheck_results.json`（含 `verify_template_fingerprint` 供 --from-stage 判断陈旧，stage_contracts 规则 6 L44-45）。
- 门控链（run_pipeline.py L7329-7803）：
  - 先过滤已失败质量门的用例（audit/dry_run/quality_gate/wcv，L7416-7453）；
  - **P-DryResolve-Gate**（L7534-7605）：`precheck_dry_resolve.gate_cases()` 在进浏览器前做两项语义 dry 检查（fill label 不在 registry / P19 无 validator 字段却期待报错）；**默认 advisory**（precheck_dry_resolve.py L63 `GATE_BLOCKING = False`）。
  - 并发 3（L7607-7617，可 `--precheck-concurrency`）。
- 落库联动：failed → `PrecheckResult='failed'` + `RunStatus=Blocked(6)`（`TestCaseRunStatus.Blocked=6`，case_importer.py L275-283、L1611-1615）；passed/skipped 正常导入；stage 级失败 → 全部 `PrecheckResult='not_run'`。

---

## 5. 落库与执行专题

### 5.1 case_importer 写入的 TestCaseEntity 列（case_importer.py L1662-1695）
```
Id(雪花), ProjectId, TestId, TestName, TestStepComplete(Base64), TestCaseDetail(可读步骤),
Module(page_name), Tag, Base*审计列, IsAutomation=1, NewCreate=1, AutoStepLock=1, Priority=0,
IsLockQuery=0, AccountId(AgentAccountSecret 自动解析), LibraryId(自动解析), FileUploadId=0,
RunResult=0, RunStatus(precheck failed→6 Blocked，否则 0),
PrecheckResult('passed'/'failed'/'skipped'/'not_run'), PrecheckFailedStep, PrecheckFailedReason,
IntentHints(JSON), IntentHintObtainedAt, LlmFallbackEligible(bit),
StartUrl(绝对 Web URL), RoleId, RoleHandleStatus, RoleHandleDetail
```
- **没有 Platform / Device / AppPackage / Capabilities 列**——DB 模型是纯 Web 语义。
- 附带：`TestCaseVariableEntity` builtin 变量 upsert（L1698-1699、L1703-1723）；套件内 Out 变量重命名去重（L1746 起）；upsert 路径含 STALE 检测（TSC 被改动→`_stale_llm_fallback`，L973-977、L1018-1026）。
- **平台先例**：`_is_platform_case()`（L540-560）+ P-Fix-PlatformStepLeak——对"外部 SUT 项目"自动跳过 Web 平台特有的 Step-1 项目切换步。这证明"平台分支开关"在落库层已有实现模式可循。

### 5.2 executor_extender（run_pipeline.py L8140-8201）
- 读 `template_gap_report.json`（dry_run 引擎产物的旧通道），对每个 `block_generated` 的 gap：把生成的代码块写 `executor_extensions/<action>_block.py` → `register_extended_action(context, action, template_path)` 注册进 Playwright 模板 → 新 context 则生成 `<ctx>_executor.py` stub → 写 `executor_extensions/manifest.json`。
- **与 capabilitygap_processing（Stage 6.7）的区别**：6.7 直接改 `page_template.py.tpl` 源模板；executor_extender 走扩展注册机制。两者都只面向 Playwright 模板体系。

### 5.3 pre_sediment（L8203-8237）
- `_75_import/import_pre_sediment.run_import_pre_sediment`：IntentHint 合并 + CapabilityLearned 预沉淀；IntentHints/TSC 持久化所有权在 standardize stage 的 `_persist_to_db`（batch_standardizer.py L3712 起，经 POST /TestCase/UpdateIntentHints），此处 `skip_intent_persistence=True` 防二次写竞争（L8203-8211）。

### 5.4 auto_execute 与 C# 消费入口
- `_run_auto_execute`（L8825-9290，仅 `--auto-execute`）：读 `case_import_report.json` 取 inserted/updated 用例 DB Id → 项目作用域解析 EnvironmentId（无全局兜底，fail-safe，L8743-8822）→ 自动解析 SuiteId（L9063-9099）→ **POST `/TestCase/EnqueueAllForProject`**，payload `{ProjectId, EnvironmentId, TestCaseIds[, SuiteId]}`（L9101-9117）。路由为属性路由（无 /api 前缀，L9111-9116 实测注释）。
- C# 侧（不在本仓库）：TestCaseEnqueueService 把用例从 RunResult=NotRun 转为 **RunStatus=NoStart**，随后 **AutoJob** 拾取执行（L8828-8836 注释；AutoJob 过滤条件为 RunStatus ∉ {Running/NoStart/…}——Blocked=6 的用例被完全跳过，case_importer.py L275-278）；执行时 OrchestratorEngine 校验 TSC 标准化状态（`CheckTestStepCompleteIsStandardized`，case_importer.py L641-644）、IntentHintLoader 按 source=db 加载 IntentHints、OrchestratorStepExecutor 按 `llm_fallback_eligible` 路由 LLM fallback（run_pipeline.py L6044-6059）。

---

## 6. Appium 现状对照

### 6.1 现有 Appium 执行链（已存在、与 harness 解耦）
- **分流点**：`src/mcp_server/nl_tools_registry.py` **L1126-1158**——`parsed["platform"] > 0`（1=Android/2=iOS）→ `get_appium_manager().get_or_create_session(platform, capabilities)` → `appium_execute_intent(client, parsed)` → 归还池；platform=0 走原 Playwright codegen+exec 路径（L1160 起）。
- **会话管理**：`src/appium_server/appium_manager.py` L8-12/L93-104——**只管原生移动**；platform=0 传入会 raise。
- **执行器**：`src/appium_server/appium_executor.py` `execute_intent`（**L150-222**），支持 **12 个 action**：tap / input / scroll / swipe / find_element / back / home / press_keycode / long_press / drag / deep_link / scroll_to_element；入参 intent dict 的键（L156-165）：`action, selector{strategy,value}, text, direction, platform, url, package, label`；失败附加 `failure_artifacts`（截图+page_source，L120-147）；自愈定位 `engine_self_healing_appium.py` + `llm_locator.py`。
- REST 直连：`appium_rest_client.py`（Appium server HTTP 协议封装）。

### 6.2 关键问题：harness 的 IntentHint/用例 JSON 能否直接喂 execute_intent？
**不能，字段差距是结构性的**：

| 维度 | harness IntentHint / 用例 JSON | execute_intent 期望 | 差距 |
|------|-------------------------------|--------------------|------|
| action 词表 | click/fill/select/verify/navigate/search/sort/upload…（Web，intent_models.py L43-101） | tap/input/scroll/swipe/…（移动 12 动词，appium_executor.py L156-158） | 需要动作映射层（click→tap、fill→input、navigate→deep_link/launch，verify 无对应） |
| 定位 | `target.type/label/text/semantic_locator/container_anchor.card_selector(CSS)` | `selector{strategy(id/xpath/accessibility_id/uiautomator…), value}`（L37-54 `_build_selector_payload`） | 无 label→mobile selector 转换；harness 产物中根本没有 mobile strategy 字段 |
| 导航 | `resolved_url/resolved_menu_path`（Web URL/菜单） | deep_link 需 `url(+package)` 字段 | resolver 对 mobile 无可注入锚点 |
| 验证 | `assertion{operator,expected}` 语义为 DOM 可见性/文本 | execute_intent 无 verify 动作 | 移动验证需基于 page_source 的独立断言引擎 |
| 平台 | 用例 JSON / IntentHint / IntentHints DB 列均无 platform/device 字段 | `platform` 必须由调用方塞进 intent dict | 数据模型整体缺平台维度 |

---

## 7. Appium 差距清单（G1…G12）

> 每项：缺口描述 / 证据位置 / 影响的 stage。

- **G1 动作词表不兼容**：harness 全链（extractor 词表、standardize prompt、audit、codegen）使用 Web 动词；Appium executor 只有 12 个移动动词，无映射层。证据：intent_models.py L43-101、appium_executor.py L150-202。影响：3/5/8/9/6/7.5/执行。
- **G2 定位语义不兼容**：IntentHint.target 全部是 DOM/CSS/label 语义（container_anchor.card_selector 是 CSS selector）；execute_intent 需要 `{strategy, value}`（id/xpath/accessibility_id）。证据：intent_models.py L268-294、L296-354；appium_executor.py L37-54。影响：3/5/8/执行。
- **G3 resolver 只会注入 Web 导航锚点**：resolved_url/resolved_menu_path 是浏览器 URL/菜单概念，mobile 无对应物（deep_link 除外）。证据：intent_resolver.py L16-19、L256-268。影响：9（resolver）、7（StartUrl 列）。
- **G4 数据模型缺平台维度**：generated_cases_v2*.json、IntentHint pydantic、IntentHints DB envelope（5 字段）、EnqueueAllForProject payload 均无 platform/device/capabilities；nl_tools_registry 的 platform 来自 MCP 入参归一化（P0-A/P0-B），不是 harness 产物。证据：case_importer.py L822-828、L9101-9117；intent_models.py L409-469（grep platform=0 命中）；nl_tools_registry.py L1108-1126。影响：全链 17 stage。
- **G5 TestCaseEntity 无平台列**：INSERT 列表只有 StartUrl（Web URL）等；mobile 用例需 device/app/capabilities/appium server 信息，目前无处落。证据：case_importer.py L1662-1695。影响：7（import）、12（auto_execute）、C# AutoJob。
- **G6 precheck 是 Playwright 专属**：无头 chromium + Web 登录（storage_state/HARNESS_LOGIN_*）+ Playwright sample code 执行。mobile 需要完全不同的预检实现（Appium session smoke）。证据：runtime_executability_precheck.py L108-121、L130-145、L149-206；run_pipeline.py L7607-7617。影响：7.5。
- **G7 dry_run_engine 的编译+虚拟 DOM 是 Playwright 专属**：script_builder 调 MCP action_codegen 产 Playwright 脚本（script_builder.py L341-353、L411-413），mock_runner 只会跑虚拟 DOM。mobile 步骤无法编译/模拟 → validation stage 的 6c 语义失效。证据：dry_run_engine.py L3-29、L55。影响：6。
- **G8 source_probe/runtime_census 前提不成立**：Phase 1 需 React 前端源码（tsx/Layout.tsx）+ 浏览器 DOM 普查；mobile App 无这些输入（除非引入 app 源码扫描 / UI dump 型 census）。证据：run_pipeline.py L1794-1900；census_probe.py L54、L1673-1674。影响：1/2/2.5（连带 3/4 输入）。
- **G9 semantic_finalize 的 BLOCKING 门绑死 Playwright 模板**：每"页"必须有 intent_hints+snapshot+`page_template.py.tpl`，缺一即 StageError 中止全管线——mobile 工程没有该模板，17-stage 全流程会在 Stage 4 硬中断。证据：run_pipeline.py L3520-3583、L1217-1231。影响：4（以及 6.7/executor_extender 的模板扩展目标）。
- **G10 llm_fallback 规则与执行层耦合 Playwright**：8 场景中 iframe_context/multi_target(drag) 等是 Web 概念；C# OrchestratorStepExecutor 的 LLM fallback 与 MCP platform=0 的 codegen 路径都产 Playwright 脚本。mobile 需要"规则重定义 + 移动版 fallback 出口（llm_locator？）"。证据：llm_fallback_classifier.py L393-414；scenario_coverage_check.py L55-64；nl_tools_registry.py L1160-1163。影响：5.5/8/执行。
- **G11 verify/assertion 无移动引擎**：assertion operator（visible/equals…）与 `_infer_assertion_from_expectation` 基于 DOM 文本验证；execute_intent 不含 verify 动作，page_source 断言引擎不存在。证据：stage_contracts.py L26-31；appium_executor.py L150-202。影响：3/6/8/执行。
- **G12 登录/账号/环境模型是 Web 的**：precheck/census 用网页登录 + storage_state；AccountId/RoleId 关联 AgentAccountSecret 网页账号；EnvironmentId 是平台 Web 环境概念。mobile 登录（app 内账号/capabilities 凭证）无通道。证据：runtime_executability_precheck.py L149-315；case_importer.py L1571-1575、L1626-1633；run_pipeline.py L8743-8822。影响：0/2/7.5/7/12。

---

## 8. 开放问题（需用户/架构决策）

1. **接入深度**：Appium 用例是走 17-stage 全流水线（需要 mobile 版 Phase1/2 数据源与 Stage 4 模板替代方案），还是旁路 Phase 1/2、直接复用 Phase 3（standardize→resolver→…→import）？
2. **平台列设计**：TestCaseEntity 加 `Platform/Device/Capabilities` 列，还是复用 Environment 表扩展，还是新表？C# IntentHintEntry DTO 需同步（未知字段会被 Newtonsoft 静默丢弃——case_importer.py L810-819）。
3. **standardize prompt**：`01-StandardizeTestSteps-System.txt` 在 C# 后端 repo，是否新建 mobile 版 prompt（动作词表/target_type 白名单不同）还是改现有 prompt 加平台参数？
4. **precheck/dry_run 对 mobile 的策略**：跳过、降级为静态校验（如仅 dry-resolve gate），还是新建 Appium 版 precheck（涉及设备资源与并发预算）？
5. **StartUrl 语义**：mobile 用例的 StartUrl 是否承载 deep link / 启动页，还是留空由 capabilities 决定？
6. **llm_fallback_eligible 9 规则的 mobile 版**：tap/input 是否恒为 default_static？哪些场景算移动端 complex_verify？
7. **C# 消费端路由**：AutoJob/OrchestratorEngine 如何区分并路由 mobile 用例到 Appium 执行器（本仓库无 C# 源码，需与后端 repo 确认）？
8. **census 来源**：mobile 的"运行时控件普查"用什么采集（Appium page_source 定期 dump？uiautomator dump？），element_registry 的 mobile 等价物是什么？
