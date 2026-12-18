# Tasks — reflect-ontology-ai-first-dimensions

- [x] Task 1: 取证固化——把反思所需实测数据整理为结构化证据（不产 markdown）
  - [x] 1.1 registry 统计核对基线：120 条目 / 12 页面；element_type 分布（button 56 / table_column 37 / form_field 21 / search_input 6）；preconditions 0/120；validators 10/120 全 required；label_drift_history 12/120；element_id 0 重复——注意：这些统计在 Health tab 运行时计算（Task 2.1），本任务仅作核对
  - [x] 1.2 失败关联快照（带 as-of 戳 "batch 9/17–9/18"）：99 条 → D=9（冻结时间戳，已修复+canary PASS）、B=15（按钮 DISABLED 前置未满足）、C=22（gate 同源假拒收 root_cause 空）、A=stale label（12 处已 heal）、其余单发
  - [x] 1.3 形似不同类实例：'Save Task' vs 'Save'、'Add Option' vs 'Add'、"ppportunity" 活体拼写（ad78545d062a）
  - [x] 1.4 真实关联清单：ontology-freshness-audit / live-ui-drift-probe / census-reliability-audit / harness-runtime-executability-precheck §15.3-15.4
  - [x] 1.5 资产完整清单取证：Layer 1 九类（api/ontology.ts 接口集：EntityHierarchy/Triples/PageDependency/CoreFlow/CrossObjectFlow/TestDataNaming/Permission Matrix/Glossary/CQ Inventory）+ Layer 2 四件（element_registry.json / test_points.json / live_ui_overrides / census 产物）+ 消费回路清单（生成器/gate/precheck/三个 audit skill/verify_engine）
  - [x] 1.6 落库结构取证（DB 现状）：HarnessCanonicalFileEntity 内容镜像模型（ProjectId+FileName+Content nvarchar(max)+Version+Source+Checksum，(ProjectId,FileName) 唯一）；PERSIST_FILE_NAMES 已含 element_registry.json/test_points.json/triples.json/operation_registry.json/entity_classification.json/ontology_rebuilt.json/ontology_gap_report.json/ontology.yaml；未落库：permission_matrix JSON、live_ui_overrides JSON；结构化表仅卫星件（TerminologyEntity/DomCensusSnapshotEntity/UiDriftReportEntity/ElementAliasDictionaryEntity/IntentEntity/CapabilityGapEntity）；无本体↔案例执行证据关联表
  - [x] 1.7 计算 C1/C2 基线实数（"Computable now" 就要算出来，不留"待算"）：一次性脚本跑 generated_cases_v2.json × element_registry.json → C1 步骤 label 命中率、C2 幻觉元素率（引用但 registry 无的元素清单）；实数落 Health tab 快照常量（带 as-of 戳）
- [x] Task 2: OntologyBrowser 新增 Ontology Health 本体评估报告 tab（前端；评估报告随迭代再生，复用 PermissionHealthCard/PermissionBadge 健康卡模式）
  - [x] 2.1 战略定位段（飞轮：项目 case 生成执行 → 沉淀验证 ontology → 服务业务与 AI）+ 六章正文（现状机制/实证证据/差距结论 × 6），英文内容 + 中英对照标签 + Fluent 风格 + 图文并茂；registry 统计运行时计算（与 Elements tab 共用数据源），快照证据带 as-of 戳
  - [x] 2.2 P0/P1 backlog 卡片区：含规模估计、依赖标注（P1-3 hard blocked by P0-1；P0-3 与 P0-2 element_id 协同）、对 case/coverage 的影响预估（P1-4=+22）、"后续独立 spec"徽章
  - [x] 2.3 重跑影响说明卡 + 落库结构完整性结论卡（镜像模型现状/两件未落库/三结构缺口/A→C→B 顺序）
  - [x] 2.4 本体验证指标区（元验证）：元素验证覆盖率/drift 事件与 heal 成功率/权限 verdict 分布；无证据表时空态 "Awaiting P0-3 evidence table" 并链接 backlog
  - [x] 2.5 双向赋能指标区（正向 LLM→本体：推断采纳率 [Awaiting P0-3]、元素自动发现占比 [Computable now, dom_source]；反向 本体→LLM：步骤 label 命中率 [Computable now]、幻觉元素率 [Computable now]、产出拦截率 [Awaiting P1-5]、冻结 token 逃逸数 [快照基线 9]；每项带可算性徽章）
  - [x] 2.6 收敛判据卡：六项阈值表（目标值 + 当前值 + 达标状态徽章 on-track/off-track/awaiting-evidence）+ 冲突裁决规则说明（活体优先/双活体一致且 baseline 内既有元素 → 自动 heal 写回，超出 baseline → 人工裁决/单信源仲裁/heal 可回滚）
- [x] Task 3: OntologyBrowser 新增 Elements tab（前端 + 可能的最小后端）
  - [x] 3.1 数据源确认（DB 优先）：先查既有 harnessService/ontology API 是否已能读取 HarnessCanonicalFileEntity 镜像（FileName=element_registry.json，DB 是真相）；其次才考虑读 notes/<project>/harness/ 本地文件；两者都无则新增最小只读端点（一处复用，Health tab 与 Elements tab 共用）
  - [x] 3.2 按 element_type 分组的 registry 表：element_id、label、constraints 列（空态文案 "Constraints not yet collected — see Ontology Health → backlog P0-1" 中英对照）、label_drift_history 时间线、census 可见率徽章；随项目选择器实例化
- [x] Task 4: 差量 run 薄编排 `scripts/ops/delta_run.py`（**最小版防过度设计**：只封装两条已验证既有路径，不做新机制）
  - [x] 4.1 路径 A `rerun-affected`：读最近一次 change_impact_report.affected_case_ids → 转 ids-file → rerun_with_canary（--canary 3 先行）
  - [x] 4.2 路径 B `regen-delta`：run_pipeline --from-stage generate + --import-mode incremental（affected_case_ids upsert）→ 再走路径 A
  - [x] 4.3 dry-run 输出预估（受影响 case 数/来源报告 as-of）；(page,label)→case 反查 fallback **不在本次范围**（v2，等 P0-2 身份统一后再议）
- [x] Task 5: OntologyBrowser Health tab Delta Run 卡片（差量启动点，前端 + 触发通道）
  - [x] 5.1 触发通道：优先复用既有 harness 触发端点；若无则新增最小 POST /api/harness/delta-run（转发 delta_run.py，返回任务 id + 结果轮询）
  - [x] 5.2 卡片交互（最小版）：两按钮（Rerun affected / Regenerate delta）→ Dry Run 预估表（受影响 case 数）→ 确认执行 → 结果回链；**不做**单元素 scope 下拉等复杂选择器
- [x] Task 6: 校验——数据引用与实测一致；统计为运行时计算而非硬编码；六维逐章对齐框架；规模/依赖/case 影响标注齐全；通用性与战略定位写明；前端构建通过且两个 tab 可访问；delta_run dry-run 对 dealforce 实测出预估数字

# Task Dependencies

- Task 2 depends on Task 1（证据数据就绪）
- Task 3.2 depends on Task 3.1（数据源确认）
- Task 2 与 Task 3 相互独立，可并行（OntologyBrowser.tsx 的 tab 注册点需先合并，再并行写组件内容）
- Task 4（delta_run 编排）与 Task 2/3 独立，可并行
- Task 5.2 depends on Task 4（编排可用）+ Task 5.1（触发通道）
- Task 6 depends on Task 2 + Task 3 + Task 4 + Task 5

# 执行模式说明

- 前端两 tab 可由两个 sub-agent 并行实现（共享 tab 注册点先合并）
- 后端只读端点（若需要）由 Task 3 的 agent 一并处理；delta-run 端点由 Task 5 的 agent 处理
- Task 4 为纯后端编排脚本，独立 sub-agent 并行
- 77 案失败池重跑（T4，后台）结果出来后，仅更新快照证据常量对应数字（as-of 戳同步更新）
