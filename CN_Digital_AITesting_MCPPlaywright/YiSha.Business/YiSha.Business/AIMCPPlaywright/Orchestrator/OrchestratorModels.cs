using System;
using System.Collections.Generic;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;

namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    internal class TestStep
    {
        public int StepNo { get; set; }
        public string Action { get; set; } = "";
        public string Expectation { get; set; } = "";

        /// <summary>
        /// 结构化意图提示 (P0-A)，由标准化阶段 LLM 产出，供 Router/Executor 消费。
        /// JSON 字符串，解析后对应 IntentHint 对象。空字符串表示未提供。
        /// </summary>
        public string IntentHint { get; set; } = "";

        /// <summary>
        /// Immutable recorder-produced intent hint (P-Fix-RecordIntentHint).
        /// Produced by MCP nl_converter at recording time; carries the original
        /// recorded_locator + container_anchor selector data. The standardize pass
        /// must NOT overwrite this field; it is preserved verbatim through
        /// PreserveRecorderFieldsThroughStandardization and written to RunHistory.
        /// When a user edits a step (action/parameter changed),
        /// TestStepSaveMergeHelper clears this field to signal "recorder data is stale".
        /// FastPath prefers RecordIntentHint over IntentHint when present.
        /// JSON string (same format as IntentHint). Empty = not a recorded step.
        /// </summary>
        public string RecordIntentHint { get; set; } = "";

        /// <summary>
        /// 锁定脚本 (Base64 编码的 Playwright 代码)
        /// AIWithLockedRoute 路由下，锁定步骤有此字段，直接执行无需 MCP 工具或 LLM
        /// </summary>
        public string LockedStepScript { get; set; } = "";

        /// <summary>
        /// MCP 工具调用名称 (对应 Dify YAML 中的 MCPToolCallName)
        /// Run Lock 模式下，锁定步骤可能指定了 MCP 工具而非 Playwright 脚本
        /// </summary>
        public string McpToolCallName { get; set; } = "";

        /// <summary>
        /// 是否使用 MCP 工具调用 (对应 Dify YAML 中的 UseMCPToolCall)
        /// 1 = 使用 MCP 工具, 0 = 使用 Playwright 脚本
        /// </summary>
        public int UseMcpToolCall { get; set; }

        /// <summary>
        /// MCP 工具调用输入参数 (JSON 格式, 对应 Dify YAML 中的 MCPToolCallInput)
        /// </summary>
        public string McpToolCallInput { get; set; } = "";

        /// <summary>
        /// Spec: restore-llm-fallback-with-throttling-and-incremental-harness (Task 1).
        /// Per-step LLM fallback eligibility flag.
        /// When True, IntentDirect failure on this step may fall back to LLM
        /// (subject to LLM_RPM_QUOTA availability). When False (default),
        /// IntentDirect failure goes directly to diagnostic SOP without
        /// invoking LLM — preserving the IntentDirect-only main path for
        /// 90% of cases that don't need LLM fallback.
        ///
        /// Populated by IntentHintLoader.ApplyDbIntentHintsAsync from
        /// IntentHintEntry.LlmFallbackEligible (DB column IntentHints JSON
        /// per-step field). Stays False when:
        ///   - Feature flag is "legacy_llm" or "legacy_file" (no DB data)
        ///   - DB IntentHints is NULL (legacy case not yet harnessed)
        ///   - Harness standardize set it to False (regular click/fill/select)
        ///
        /// Aggregate (ANY step true) is mirrored to TestCaseEntity.LlmFallbackEligible
        /// for UI filtering. Per-step granularity lives here so that a case with
        /// one complex verify step (eligible=true) and four simple click steps
        /// (eligible=false) only invokes LLM on the verify step failure.
        /// </summary>
        public bool LlmFallbackEligible { get; set; } = false;

        /// <summary>
        /// Spec: strengthen-cq-kpi-achievement (Task 3) + csharp-retry-executor-implementation (Task 1).
        /// Python-side retry directive emitted by cq_to_scenario_mapper._apply_stability_hints()
        /// on action steps (click/fill/select/submit). When non-null and the step fails with
        /// ELEMENT_NOT_FOUND or TIMEOUT, OrchestratorStepExecutor retries up to MaxAttempts
        /// times with WaitSeconds delay between attempts. Null = no retry (default, preserves
        /// backward compatibility for legacy cases).
        /// Serialized from Python snake_case "retry_hint" JSON field.
        /// </summary>
        [JsonProperty("retry_hint")]
        public RetryHint RetryHint { get; set; }

        /// <summary>
        /// Spec: strengthen-cq-kpi-achievement (Task 3) + csharp-retry-executor-implementation (Task 1).
        /// Python-side wait directive emitted by cq_to_scenario_mapper._apply_stability_hints()
        /// on verify steps. Instructs the executor to wait for the target element to become
        /// visible BEFORE running the assertion, preventing flaky assertion_failed caused by
        /// element-not-yet-rendered race conditions.
        /// Supported values: "wait_for_element:2s" / "wait_for_state:visible".
        /// Null/empty = no pre-assertion wait (default, preserves backward compatibility).
        /// Serialized from Python snake_case "wait_strategy" JSON field.
        /// </summary>
        [JsonProperty("wait_strategy")]
        public string WaitStrategy { get; set; }

        /// <summary>
        /// 解析 IntentHint 为强类型对象；解析失败或为空返回 null。
        /// </summary>
        public IntentHint ParsedIntentHint => IntentHintParser.Parse(IntentHint);
    }

    /// <summary>
    /// Spec: csharp-retry-executor-implementation (Task 1).
    /// Retry directive consumed by OrchestratorStepExecutor on action-step failures
    /// (ELEMENT_NOT_FOUND / TIMEOUT). Emitted by Python cq_to_scenario_mapper via
    /// _apply_stability_hints() as {"max_attempts": 2, "wait_seconds": 2}.
    /// max_attempts=2 means 1 initial attempt + 1 retry (NOT infinite retry).
    /// </summary>
    public class RetryHint
    {
        /// <summary>
        /// Total attempts including the initial one. 2 = 1 initial + 1 retry.
        /// </summary>
        [JsonProperty("max_attempts")]
        public int MaxAttempts { get; set; } = 2;

        /// <summary>
        /// Seconds to wait between retry attempts.
        /// </summary>
        [JsonProperty("wait_seconds")]
        public int WaitSeconds { get; set; } = 2;
    }

    /// <summary>
    /// 结构化意图提示 (P0-A)。
    /// 由标准化阶段产出，描述步骤的语义意图，供 Router 优先消费，减少 LLM 猜测。
    /// 所有字段均可空——规则识别不到的字段留空，由 Router 兜底。
    /// </summary>
    public class IntentHint
    {
        /// <summary>操作发生的区域：table|form|page|menu|modal</summary>
        public string Context { get; set; }
        /// <summary>动作类型：click|fill|select|verify|navigate|toggle|scroll|upload|wait|keyboard</summary>
        public string Action { get; set; }
        /// <summary>目标元素类型：link|button|icon|input|dropdown|checkbox|tab|cell|menu_item|body|text|switch</summary>
        public string TargetType { get; set; }
        /// <summary>目标元素的标签文本（如 "Status"、"Search Document Name"）</summary>
        public string Label { get; set; }
        /// <summary>输入值或选项值（如 "In Progress"、"flow_DT.docx"）</summary>
        public string Value { get; set; }
        /// <summary>
        /// Mobile (Appium) hints carry target.value as a locator object
        /// {"strategy":"accessibility_id","value":"Outlook"} instead of a string.
        /// Kept verbatim (Value stays null) and re-emitted as "value" so the
        /// Python appium_intent_adapter can use the strategy directly.
        /// </summary>
        public JObject ValueLocator { get; set; }
        /// <summary>
        /// P-Fix-IntentHintCountSync: keyboard repeat count (LLM emits count=3
        /// for "press Tab 3 times"). Without a POCO property + serializer entry
        /// the count is silently dropped during DB serialization and the
        /// execution layer would press the key once. Optional; null = single.
        /// </summary>
        public int? Count { get; set; }
        /// <summary>
        /// Appium press_keycode: Android KeyEvent keycode (e.g. 29=A, 31=C, 50=V).
        /// Must round-trip to MCP — appium_intent_adapter reads hint["keycode"];
        /// without it the adapter falls back to the first integer in the wording.
        /// </summary>
        public int? Keycode { get; set; }
        /// <summary>
        /// Appium press_keycode modifier flags (e.g. 4096 = META_CTRL_ON for Ctrl+A/C/V).
        /// Dropping it turns Ctrl+C into a plain "c" keystroke.
        /// </summary>
        public int? Metastate { get; set; }
        /// <summary>表格列名（仅 context=table）</summary>
        public string Column { get; set; }
        /// <summary>"first|last|N"（仅 context=table）</summary>
        public string Row { get; set; }

        /// <summary>
        /// P-Fix-ExecutabilityContractGate: Positional row descriptor extracted
        /// from synthetic labels like "first row" / "last row" / "second row".
        /// Values: "first" | "last" | "second" | "third" | "fourth" | "fifth" | "N".
        /// When present, the table executor (_locate_row) locates the row by
        /// index instead of by label text (DOM has no "first row" text).
        /// Serialized as flat "row_spec" in IntentHint JSON sent to MCP; MCP
        /// normalize_flat_to_nested moves it to target.semantic_locator.row_spec.
        /// Spec: harness-executability-contract-gate/spec.md
        /// </summary>
        public string RowSpec { get; set; }

        /// <summary>
        /// P-Fix-ExecutabilityContractGate: Positional column descriptor extracted
        /// from synthetic labels like "first column" / "last column".
        /// Values: "first" | "last" | "N".
        /// When present, the table executor locates the column by index.
        /// Serialized as flat "column_spec" in IntentHint JSON sent to MCP;
        /// MCP normalize_flat_to_nested moves it to target.semantic_locator.column_spec.
        /// Spec: harness-executability-contract-gate/spec.md
        /// </summary>
        public string ColumnSpec { get; set; }

        /// <summary>从第几步继承 label（多选下拉框连续选项场景）</summary>
        public int? InheritsLabelFrom { get; set; }
        /// <summary>点击后是否预期页面跳转</summary>
        public bool? WaitNavigation { get; set; }
        /// <summary>仅 verify：true=验证存在，false=验证不存在</summary>
        public bool? Expected { get; set; }

        /// <summary>
        /// P-StateChanged: cross-step element state reference.
        /// Optional integer referencing a prior step whose element snapshot
        /// (captured before/after that step's click/toggle/fill/select action)
        /// is used in place of re-locating the element by label/text.
        /// The verify executor reads StepVariables[step_N_snapshot] =
        /// {before: {...}, after: {...}} and compares before[attribute] !=
        /// after[attribute]. Null/absent = traditional label-based location.
        /// Serialized as target.ref_step in the VerifyIntent JSON sent to MCP.
        /// </summary>
        public int? RefStep { get; set; }

        /// <summary>
        /// P-Fix-ContainerAnchor: container anchor JSON captured by the recorder.
        /// Contains {heading, heading_tag, card_class, card_selector} for locating
        /// no-label controls (e.g., shadcn Switch) inside a card/section container.
        /// Stored as compact JSON string; empty = no anchor (label-based location).
        /// </summary>
        public string ContainerAnchor { get; set; }

        /// <summary>
        /// P3-RecordedLocator: recorded locator JSON captured by the recorder at click time.
        /// Contains {css_selector, ordinal_index, depth_path, composite_key, container_anchor}.
        /// Used by execution templates as the first-priority location strategy
        /// (_locate_by_recorded_locator) before falling back to NL-driven _locate_xxx.
        /// Stored as compact JSON string; empty = no recorded locator (NL-driven location).
        /// Serialized as top-level "recorded_locator" in IntentHint JSON sent to MCP;
        /// MCP structured_intent_executor moves it to target.semantic_locator.recorded_locator.
        /// </summary>
        public string RecordedLocator { get; set; }

        /// <summary>
        /// P-AssertPreserve: assertion block emitted by the LLM (e.g.
        /// {"type":"state_changed","attribute":"checked"}). Preserved verbatim
        /// through IntentHint round-trip serialization so VerifyIntentBuilder's
        /// rawHint["assertion"] passthrough (L127-128) can pick it up.
        ///
        /// Background: GetIntentHintJson() re-serializes the IntentHint POCO back
        /// to JSON. Without this field, the LLM-emitted assertion block is dropped
        /// during IntentHint → JSON → IntentHint round-trip. MCP then receives an
        /// intent without an assertion block, normalize_verify_intent falls back
        /// to _infer_assertion_from_expectation, and P-Fix20 converts it to a
        /// generic "visible" assertion — losing the state_changed semantics.
        ///
        /// Stored as JObject (not string) so it serializes as a nested JSON object,
        /// matching the LLM-emitted format. Null = no assertion (default behavior).
        /// </summary>
        public JObject Assertion { get; set; }

        /// <summary>
        /// P-DNA: Element DNA Registry identifier for hard-to-locate controls.
        /// When present, structured_intent_executor queries the DNA registry
        /// (5a path) and executes the strategy chain, bypassing locator_engine.
        /// Set by case_importer when dna_confidence > 0.7.
        /// Serialized as "dna_id" in IntentHint JSON sent to MCP.
        /// </summary>
        public string DnaId { get; set; }

        /// <summary>
        /// P-DNA: Low-confidence DNA identifier (draft trial path, 5b/5d).
        /// When present (and DnaId is empty), structured_intent_executor first
        /// tries locator_engine; on failure, degrades to DNA draft trial.
        /// Set by case_importer when 0.5 <= dna_confidence <= 0.7.
        /// Serialized as "dna_suggested_id" in IntentHint JSON sent to MCP.
        /// </summary>
        public string DnaSuggestedId { get; set; }

        /// <summary>
        /// P-DNA: Parameters for DNA strategy variable substitution.
        /// Contains values like {"project_name": "Testing Coworker"} that
        /// replace {project_name} placeholders in localization_strategies.
        /// Serialized as "dna_params" in IntentHint JSON sent to MCP.
        /// </summary>
        public JObject DnaParams { get; set; }

        /// <summary>
        /// P5-IntentResolver: canonical menu path injected by harness resolver stage.
        /// Read from IntentHints JSON per-step field "resolved_menu_path".
        /// Serialized as flat "resolved_menu_path" in IntentHint JSON sent to MCP;
        /// MCP normalize_flat_to_nested moves it to target.resolved_menu_path.
        /// page_template.py.tpl reads target.resolved_menu_path FIRST and falls back
        /// to label-driven _navigate_menu when absent.
        /// </summary>
        public string ResolvedMenuPath { get; set; }

        /// <summary>
        /// P5-IntentResolver: canonical URL injected by harness resolver stage.
        /// Same lifecycle as ResolvedMenuPath. Serialized as flat "resolved_url".
        /// </summary>
        public string ResolvedUrl { get; set; }

        /// <summary>
        /// P-Fix-IntentHintSchemaSync: element text written by the harness
        /// standardizer at intent_hint top level (declared in MCP
        /// intent_hint.schema.json under target.semantic_locator.text).
        /// Must survive the IntentHint → JSON → IntentHint round-trip so
        /// GetIntentHintJson can serialize it back to MCP; otherwise MCP
        /// normalize_flat_to_nested never sees it and the field is lost.
        /// Spec: repair-cases-only-pipeline-drop-gates/spec.md (Evidence #1).
        /// </summary>
        public string Text { get; set; }

        /// <summary>
        /// P-Fix-IntentHintSchemaSync: row/card heading written by the harness
        /// standardizer at intent_hint top level (declared in MCP
        /// intent_hint.schema.json under target.semantic_locator.title).
        /// Distinct from Label (the element's own text) and from
        /// ContainerAnchor.Heading. Same round-trip lifecycle as Text.
        /// Spec: repair-cases-only-pipeline-drop-gates/spec.md (Evidence #1).
        /// </summary>
        public string Title { get; set; }

        /// <summary>
        /// P-Fix-IntentHintSchemaSync: raw menu path written by the harness
        /// standardizer at intent_hint top level (declared in MCP
        /// intent_hint.schema.json under target.semantic_locator.menu_path).
        /// Serialized as flat "menu_path". IMPORTANT: intentionally coexists
        /// with ResolvedMenuPath — menu_path is the standardizer's raw value,
        /// resolved_menu_path is the resolver-injected canonical value. Do not
        /// merge or rename either.
        /// Spec: repair-cases-only-pipeline-drop-gates/spec.md (Evidence #1).
        /// </summary>
        public string MenuPath { get; set; }
    }

    /// <summary>
    /// Spec: restore-llm-fallback-with-throttling-and-incremental-harness (Task 7)
    /// Per-step IntentHint entry persisted in TestCaseEntity.IntentHints JSON array.
    /// Array of these entries is serialized to DB column "IntentHints" (nvarchar(max)).
    /// Each entry represents ONE step's harness-standardized IntentHint + provenance.
    /// </summary>
    public class IntentHintEntry
    {
        /// <summary>Step number (1-based, matches TestStep.StepNo).</summary>
        public int StepNo { get; set; }

        /// <summary>Action verb (click/fill/select/verify/navigate/toggle/scroll/upload/wait/keyboard).</summary>
        public string Action { get; set; }

        /// <summary>
        /// IntentHint target structure as raw JSON (JObject) to preserve the full
        /// nested intent_hint shape regardless of format (flat OR MCP StructuredIntent).
        /// Use IntentHintParser.Parse(Target.ToString()) to extract the flat IntentHint POCO.
        /// May contain: type, label, semantic_locator, resolved_url, resolved_menu_path,
        /// context, value, column, row, assertion, dna_id, recorded_locator, container_anchor, etc.
        /// </summary>
        public JObject Target { get; set; }

        /// <summary>
        /// Step-level LLM fallback eligibility flag.
        /// True = IntentDirect failure on this step may fall back to LLM (subject to LLM_RPM_QUOTA).
        /// False (default) = IntentDirect failure goes directly to diagnostic SOP.
        /// Aggregate (ANY step true) is mirrored to TestCaseEntity.LlmFallbackEligible.
        /// </summary>
        public bool LlmFallbackEligible { get; set; } = false;

        /// <summary>
        /// Provenance: who produced this IntentHint entry.
        /// Values: "harness_standardize" / "harness_resolver" / "manual_edit" / "recording".
        /// - harness_standardize: harness standardize stage (LLM-produced)
        /// - harness_resolver: harness resolver stage (resolved_url / resolved_menu_path injected)
        /// - manual_edit: user-edited via TestCasePage "Edit IntentHint" modal
        /// - recording: produced by Interactive Case Recorder
        /// </summary>
        public string Source { get; set; }
    }

    /// <summary>
    /// IntentHint 解析工具：容错解析 JSON 字符串为 IntentHint 对象。
    /// </summary>
    internal static class IntentHintParser
    {
        public static IntentHint Parse(string json)
        {
            if (string.IsNullOrWhiteSpace(json)) return null;
            try
            {
                var jo = JObject.Parse(json);
                var valueToken = jo["value"] ?? jo["Value"]
                                 ?? jo["target"]?["value"]
                                 ?? jo["Target"]?["Value"]
                                 ?? jo["Target"]?["value"];
                var hint = new IntentHint
                {
                    // P-Fix-CaseInsensitive: intent_hint may be PascalCase
                    // (TestCaseEntity.TestStepComplete, produced by recorder/
                    // standardize without LLM normalization in Run Standard
                    // mode) OR camelCase (after LLM standardize in Run From
                    // Start mode). Read both forms so IntentHint is always
                    // populated regardless of run mode.
                    // Evidence: runGuid=9be3cd3b Step7 — TestCaseEntity had
                    // PascalCase intent_hint (Context/Action/Target_type/Value)
                    // but IntentHintParser only read camelCase, so all fields
                    // were null → VerifyIntentBuilder received empty IntentHint
                    // → verify ran as assertion=text, context=page (not
                    // row_filter_match, table) → false pass.
                    // P-Fix-NestedContext: mirror the TargetType/Label nested-schema
                    // fallback (P-Fix-NestedSchemaCompat above). Recorder/inline
                    // intent_hint payloads nest context inside target.semantic_locator
                    // (MCP StructuredIntent shape); the parser only read the flat
                    // top-level key, so Context parsed as null → IntentDirect
                    // required-fields gate rejected the step (missing_field) →
                    // LLM fallback → false SELECT_NO_EFFECT STRICT escalation.
                    // Evidence: runGuid=9cffe008 Step1 "select 'Testing Coworker'
                    // menu_item" — hint had target.semantic_locator.context="menu"
                    // but log showed context=(null).
                    Context = (jo["context"] ?? jo["Context"] ?? jo["page"]
                               ?? jo["target"]?["context"]
                               ?? jo["target"]?["semantic_locator"]?["context"]
                               ?? jo["Target"]?["Context"]
                               ?? jo["Target"]?["context"]
                               ?? jo["Target"]?["semantic_locator"]?["Context"]
                               ?? jo["Target"]?["SemanticLocator"]?["Context"])?.Value<string>(),
                    Action = (jo["action"] ?? jo["Action"])?.Value<string>(),
                    // P-Fix-NestedSchemaCompat: LLM standardize sometimes emits nested
                    // schema (target.type / target.label / target.semantic_locator.label)
                    // instead of flat (target_type / label). Without this fallback,
                    // 61/79 testing_coworker cases had TargetType=null → IntentDirect
                    // routing failed → LLM fallback → "Unsupported target type for
                    // page click: menu_item". Mirrors normalize_flat_to_nested in
                    // intent_models.py (Python side) which already accepts both shapes.
                    //
                    // P-Fix-NestedTargetType: harness standardize wraps fields in a
                    // PascalCase "Target" object (not "target"), and uses snake_case
                    // "target_type" (not "type"). The original fix only checked
                    // jo["target"]?["type"] and jo["Target"]?["Type"], missing
                    // jo["Target"]?["target_type"]. Evidence: case 38 step 4 had
                    // Target.target_type="element" but TargetType parsed as null
                    // → "Unsupported target type for page click: element".
                    TargetType = (jo["target_type"] ?? jo["Target_type"]
                                  ?? jo["target"]?["type"] ?? jo["Target"]?["Type"]
                                  ?? jo["target"]?["target_type"] ?? jo["Target"]?["target_type"])?.Value<string>(),
                    Label = (jo["label"] ?? jo["Label"]
                             ?? jo["target"]?["label"]
                             ?? jo["target"]?["semantic_locator"]?["label"]
                             ?? jo["Target"]?["Label"]
                             ?? jo["Target"]?["label"]
                             ?? jo["Target"]?["semantic_locator"]?["label"])?.Value<string>(),
                    Value = valueToken?.Type == JTokenType.Object ? null : valueToken?.Value<string>(),
                    ValueLocator = valueToken as JObject,
                    Column = (jo["column"] ?? jo["Column"]
                              ?? jo["target"]?["semantic_locator"]?["column"])?.Value<string>(),
                    Row = (jo["row"] ?? jo["Row"]
                           ?? jo["target"]?["semantic_locator"]?["row"])?.Value<string>(),
                    // P-Fix-ExecutabilityContractGate: read positional descriptor
                    // fields (row_spec / column_spec) from flat top-level OR
                    // nested target.semantic_locator (also PascalCase form, see
                    // P-Fix-CaseInsensitive). Without parsing, GetIntentHintJson
                    // cannot serialize them back → MCP normalize_flat_to_nested
                    // never sees row_spec → table executor reads None → defaults
                    // to "first" regardless of intent → wrong row clicked.
                    // Spec: harness-executability-contract-gate/spec.md
                    RowSpec = (jo["row_spec"] ?? jo["Row_spec"]
                               ?? jo["target"]?["semantic_locator"]?["row_spec"])?.Value<string>(),
                    ColumnSpec = (jo["column_spec"] ?? jo["Column_spec"]
                                  ?? jo["target"]?["semantic_locator"]?["column_spec"])?.Value<string>(),
                    InheritsLabelFrom = (jo["inherits_label_from"] ?? jo["Inherits_label_from"])?.Value<int>(),
                    // P-Fix-IntentHintCountSync: keyboard repeat count round-trip.
                    Count = (jo["count"] ?? jo["Count"])?.Value<int>(),
                    Keycode = ReadOptionalInt(jo["keycode"] ?? jo["Keycode"]
                                              ?? jo["target"]?["semantic_locator"]?["keycode"]),
                    Metastate = ReadOptionalInt(jo["metastate"] ?? jo["Metastate"]
                                                ?? jo["target"]?["semantic_locator"]?["metastate"]),
                    WaitNavigation = (jo["wait_navigation"] ?? jo["Wait_navigation"])?.Value<bool>(),
                    // P-Fix-ExpectedType: harness standardize emits `expected` as a
                    // string description (e.g., "SEARCH box shows 'Amazon'") for all
                    // steps, but verify steps use it as a boolean (true/false). Calling
                    // .Value<bool>() on a string JToken throws an exception, causing
                    // IntentHintParser.Parse to return null in the catch block, which
                    // makes IntentHintLoader reject ALL steps with target_parse_failed.
                    // Fix: only read as bool when the token is actually a boolean;
                    // ignore string descriptions (set to null).
                    Expected = (jo["expected"] ?? jo["Expected"])?.Type == JTokenType.Boolean
                        ? (jo["expected"] ?? jo["Expected"]).Value<bool>()
                        : (bool?)null,
                    // P-StateChanged: read ref_step from top-level OR nested
                    // target.ref_step (mirrors ContainerAnchor/RecordedLocator
                    // pattern). Top-level is the LLM-emitted IntentHint format;
                    // nested is the VerifyEngine JSON format (defensive).
                    RefStep = (jo["ref_step"] ?? jo["Ref_step"] ?? jo["target"]?["ref_step"])?.Value<int>(),
                    // P-DNA: read dna_id / dna_suggested_id (also PascalCase form,
                    // see P-Fix-CaseInsensitive). These are set by case_importer
                    // when the step references a hard-to-locate control in the
                    // Element DNA Registry. Without parsing, GetIntentHintJson
                    // cannot serialize them back → MCP never sees dna_id → DNA
                    // check point (5a/5b) is silently skipped → step falls through
                    // to LLM free-parse → "project navigator" not found.
                    DnaId = (jo["dna_id"] ?? jo["Dna_id"])?.Value<string>(),
                    DnaSuggestedId = (jo["dna_suggested_id"] ?? jo["Dna_suggested_id"])?.Value<string>(),
                    // P5-IntentResolver: read resolved_menu_path / resolved_url
                    // (also PascalCase form, see P-Fix-CaseInsensitive; also nested
                    // target.resolved_menu_path / target.resolved_url form). These
                    // are injected by the harness resolver stage and must survive
                    // the IntentHint → JSON → IntentHint round-trip so that
                    // GetIntentHintJson can serialize them back to MCP; otherwise
                    // the resolver-injected canonical menu_path is lost and
                    // page_template.py.tpl falls back to label-driven _navigate_menu
                    // (which produces wrong "Test Suite->Test Case Library" when
                    // dna_id injects a stale value field).
                    ResolvedMenuPath = (jo["resolved_menu_path"] ?? jo["Resolved_menu_path"]
                                         ?? jo["target"]?["resolved_menu_path"])?.Value<string>(),
                    ResolvedUrl = (jo["resolved_url"] ?? jo["Resolved_url"]
                                    ?? jo["target"]?["resolved_url"])?.Value<string>(),
                    // P-Fix-IntentHintSchemaSync: read text / title / menu_path
                    // (also PascalCase form, see P-Fix-CaseInsensitive; also
                    // nested target.semantic_locator form). These are written
                    // by the harness standardizer at intent_hint top level and
                    // declared in MCP intent_hint.schema.json. Without parsing,
                    // GetIntentHintJson cannot serialize them back → MCP never
                    // sees the standardizer's menu_path/text/title → navigation
                    // and element location lose the semantic anchors (1301
                    // D-class warnings in the 2026-09-21 flow_tms run).
                    // menu_path (standardizer's raw value) intentionally
                    // coexists with resolved_menu_path (resolver-injected).
                    Text = (jo["text"] ?? jo["Text"]
                            ?? jo["target"]?["semantic_locator"]?["text"])?.Value<string>(),
                    Title = (jo["title"] ?? jo["Title"]
                             ?? jo["target"]?["semantic_locator"]?["title"])?.Value<string>(),
                    MenuPath = (jo["menu_path"] ?? jo["Menu_path"]
                                ?? jo["target"]?["semantic_locator"]?["menu_path"])?.Value<string>()
                };

                // P-Fix-ContainerAnchor: extract container_anchor from multiple
                // possible locations in the JSON (also PascalCase form, see P-Fix-CaseInsensitive):
                //   1. target.semantic_locator.container_anchor (recorded format)
                //   2. container_anchor (top-level, EAD-injected or FastPath format)
                //   3. Container_anchor (PascalCase, TestCaseEntity form)
                var anchorToken = jo["target"]?["semantic_locator"]?["container_anchor"]
                                  ?? jo["container_anchor"]
                                  ?? jo["Container_anchor"];
                if (anchorToken != null && anchorToken.Type != JTokenType.Null)
                {
                    hint.ContainerAnchor = anchorToken.ToString(Formatting.None);
                }

                // P3-RecordedLocator: extract recorded_locator from multiple
                // possible locations in the JSON (also PascalCase, mirrors ContainerAnchor):
                //   1. target.semantic_locator.recorded_locator (recorded format from nl_converter)
                //   2. recorded_locator (top-level, EAD-injected or FastPath format)
                //   3. Recorded_locator (PascalCase, TestCaseEntity form)
                var recordedLocatorToken = jo["target"]?["semantic_locator"]?["recorded_locator"]
                                           ?? jo["recorded_locator"]
                                           ?? jo["Recorded_locator"];
                if (recordedLocatorToken != null && recordedLocatorToken.Type != JTokenType.Null)
                {
                    hint.RecordedLocator = recordedLocatorToken.ToString(Formatting.None);
                }

                // P-AssertPreserve: extract assertion block from top-level JSON.
                // LLM-emitted intent_hint has assertion at top level (e.g.,
                // {"assertion":{"type":"state_changed","attribute":"checked"}}).
                // Without this extraction, the assertion is dropped during
                // IntentHint → JSON → IntentHint round-trip serialization in
                // GetIntentHintJson(), causing Step 4 verify to fall back to
                // a generic "visible" assertion (lost state_changed semantics).
                var assertionToken = jo["assertion"];
                if (assertionToken is JObject assertionObj)
                {
                    hint.Assertion = assertionObj;
                }

                // P-DNA: extract dna_params (JObject) for variable substitution
                // in DNA localization_strategies. Read from top-level dna_params
                // or Dna_params (PascalCase). Mirrors Assertion extraction pattern.
                var dnaParamsToken = jo["dna_params"] ?? jo["Dna_params"];
                if (dnaParamsToken is JObject dnaParamsObj)
                {
                    hint.DnaParams = dnaParamsObj;
                }

                // P-Fix-MenuAliasNormalize: LLM standardize sometimes emits
                // target_type="menu" (or nested target.type="menu") for click
                // actions on menu items. "menu" is a context value (ContextLiteral),
                // NOT a valid target_type — TargetTypeLiteral only has "menu_item".
                // Without this normalization, click:menu routing fails (ACTION_BLOCKS
                // has click:menu_item, not click:menu) → "Unsupported target type
                // for page click: menu" error. Affected: 61/79 testing_coworker cases.
                // Skip for action="navigate" — navigate+menu is a valid combination
                // (nl_tools_registry.py L1292 treats target_type="menu" as context
                // = "menu" signal for navigate routing).
                if (string.Equals(hint.TargetType, "menu", StringComparison.OrdinalIgnoreCase)
                    && !string.Equals(hint.Action, "navigate", StringComparison.OrdinalIgnoreCase))
                {
                    hint.TargetType = "menu_item";
                }

                // P-Fix-ElementFallback: harness standardize sometimes emits
                // target_type="element" when it can't determine the specific
                // element type. "element" is NOT a valid TargetTypeLiteral —
                // ACTION_BLOCKS has no click:element entry. Without this
                // fallback, click:element routing fails → "Unsupported target
                // type for page click: element". Default to "button" since
                // most click targets in web apps are buttons or button-like
                // elements. Evidence: case 38 step 4 had target_type="element".
                if (string.Equals(hint.TargetType, "element", StringComparison.OrdinalIgnoreCase)
                    && string.Equals(hint.Action, "click", StringComparison.OrdinalIgnoreCase))
                {
                    hint.TargetType = "button";
                }

                return hint;
            }
            catch
            {
                return null;
            }
        }

        /// <summary>
        /// Integer token (or numeric string) → int; anything else → null.
        /// Unlike Value&lt;int&gt;(), never throws — a malformed optional field
        /// must not make Parse return null for the whole hint.
        /// </summary>
        private static int? ReadOptionalInt(JToken token)
        {
            if (token == null) return null;
            if (token.Type == JTokenType.Integer) return token.Value<int>();
            if (token.Type == JTokenType.String
                && int.TryParse(token.Value<string>(), out var parsed))
            {
                return parsed;
            }
            return null;
        }
    }

    /// <summary>
    /// Case 执行上下文 (P0-A) — per runGuid，贯穿整个 case 生命周期。
    /// 记录页面状态、打开的下拉框、表格列名等，供下一步路由消费，避免 LLM "占卜"。
    /// </summary>
    internal class CaseExecutionContext
    {
        /// <summary>最近一次执行成功的步骤号</summary>
        public int LastPassedStepNo { get; set; } = -1;

        /// <summary>最近一次执行成功的步骤 action 文本（兼容旧 _lastPassedStepAction）</summary>
        public string LastPassedAction { get; set; } = "";

        /// <summary>最近一次执行成功的步骤的 IntentHint（解析后）</summary>
        public IntentHint LastPassedHint { get; set; }

        /// <summary>当前打开的下拉框 label（前一步 select 后设置，下一步 click option 后清空）</summary>
        public string OpenDropdownLabel { get; set; }

        /// <summary>最近进入的表格列名集合（进入表格时扫描，供后续步骤校验列名存在）</summary>
        public List<string> CurrentTableColumns { get; set; } = new List<string>();

        /// <summary>最近进入的表单 label 集合（进入表单时扫描）</summary>
        public List<string> CurrentFormLabels { get; set; } = new List<string>();

        /// <summary>当前页面 URL（每步执行后更新）</summary>
        public string CurrentUrl { get; set; }

        /// <summary>当前 blade/tab 标题（Intune 专用）</summary>
        public string CurrentBlade { get; set; }

        /// <summary>
        /// P9-CascadeDetect: 最近一次 NVR warning（点击 button 但 URL 未变）的步骤号。
        /// null=无 NVR warning；>0=该步骤号触发过 NVR warning（用于级联失败回溯）。
        /// 当 NVR 重试 URL 已变化时清空；当下游步骤成功时也清空。
        /// </summary>
        public int? LastNavWarningStepNo { get; set; }

        /// <summary>
        /// P9-CascadeDetect: NVR warning 时的 url_before（即点击前的 URL）。
        /// 下游步骤失败时，若当前 URL 仍等于此 url_before，说明该 NVR 重试失败，
        /// 当前步骤失败是级联失败。
        /// </summary>
        public string LastNavWarningUrlBefore { get; set; }

        /// <summary>
        /// 跨步骤值记忆存储 (P-VarMemory)：per runGuid，贯穿整个 case 生命周期。
        /// note/extract/verify 步骤执行后捕获的值（如 log count、selected value）写入，
        /// 后续 verify 步骤通过 {{var_name}} 引用。
        /// Key = 变量名；Value = 捕获的实际值。
        /// </summary>
        public Dictionary<string, string> StepVariables { get; set; } = new Dictionary<string, string>();

        /// <summary>
        /// P-StepVarActionMeta: Per-step action type metadata (key="step_N", value=action type).
        /// Populated alongside StepVariables when a step captures a value.
        /// Used by InjectRowMatchValuesForDelete to filter ONLY input-class actions
        /// (fill/select/input/enter/choose/type) when locating the row to delete.
        /// This prevents noise values (e.g., toast text from click steps, verify
        /// captured values) from polluting row_match_values and causing wrong-row
        /// deletion.
        /// </summary>
        public Dictionary<string, string> StepVariableActions { get; set; } = new Dictionary<string, string>();

        /// <summary>
        /// P-Fix-SearchNoiseFilter: Per-step label metadata (key="step_N", value=label).
        /// Populated alongside StepVariables when a step captures a value.
        /// Used by InjectCrossStepValues to exclude search/filter-class fill steps
        /// (label contains "search"/"filter"/"find") from expected_values collection.
        /// This prevents search-input values from polluting filter_tokens and causing
        /// false filter mismatch on verify steps.
        /// Evidence: runGuid=f2ceacff Step12 — expected_values contained "test" from
        /// Step3 search input → row_filter_match couldn't match any table row
        /// (row contains "test1aa" not "test") → false failure.
        /// </summary>
        public Dictionary<string, string> StepVariableLabels { get; set; } = new Dictionary<string, string>();

        /// <summary>
        /// P1-PreFlight: Pre-flight connectivity check result (DB/MCP/LLM probes).
        /// Populated by PostTestCaseToAIAgentJob.PreFlightCheckAsync before
        /// ExecuteViaOrchestrator is launched. Null = PreFlight not yet run or
        /// not applicable (e.g. DirectRun path skips PreFlight).
        /// </summary>
        public PreFlightResult PreFlight { get; set; }

        /// <summary>
        /// 根据 IntentHint 的 inherits_label_from 解析继承的 label。
        /// 若 hint.InheritsLabelFrom 有值且 > 0，从历史 steps 中查找对应 step_no 的 label。
        /// </summary>
        public string ResolveInheritedLabel(IntentHint hint, IReadOnlyList<TestStep> allSteps)
        {
            if (hint == null || !hint.InheritsLabelFrom.HasValue) return hint?.Label;
            var fromStepNo = hint.InheritsLabelFrom.Value;
            foreach (var s in allSteps)
            {
                if (s.StepNo == fromStepNo)
                {
                    var prevHint = s.ParsedIntentHint;
                    if (prevHint != null && !string.IsNullOrEmpty(prevHint.Label))
                        return prevHint.Label;
                }
            }
            return hint.Label;
        }

        /// <summary>
        /// 步骤执行成功后更新上下文。
        /// </summary>
        /// <param name="currentUrl">MCP 返回的当前页面 URL（可为 null）</param>
        /// <param name="currentBlade">MCP 返回的当前 blade 标题（可为 null）</param>
        public void UpdateOnStepPassed(TestStep step, IntentHint resolvedHint, string currentUrl = null, string currentBlade = null)
        {
            LastPassedStepNo = step.StepNo;
            LastPassedAction = step.Action;
            LastPassedHint = resolvedHint ?? step.ParsedIntentHint;

            // 更新当前 URL 和 Blade（供 EAD 查询和 LLM Router context 使用）
            if (!string.IsNullOrEmpty(currentUrl))
                CurrentUrl = currentUrl;
            if (!string.IsNullOrEmpty(currentBlade))
                CurrentBlade = currentBlade;

            /* P9-CascadeDetect: 步骤成功表示链路恢复正常，
             * 清空 NVR warning 记录，避免下游再误判为级联 */
            LastNavWarningStepNo = null;
            LastNavWarningUrlBefore = null;

            if (resolvedHint != null)
            {
                // 仅 select dropdown 后设置 OpenDropdownLabel（radio/checkbox 不得污染）
                if (!string.IsNullOrEmpty(resolvedHint.Action)
                    && resolvedHint.Action == "select"
                    && string.Equals(resolvedHint.TargetType, "dropdown", StringComparison.OrdinalIgnoreCase)
                    && !string.IsNullOrEmpty(resolvedHint.Label))
                {
                    OpenDropdownLabel = resolvedHint.Label;
                }
                // 非 dropdown select / 非 verify 操作清空 OpenDropdownLabel
                else if (!string.IsNullOrEmpty(resolvedHint.Action)
                         && (resolvedHint.Action != "select"
                             || !string.Equals(resolvedHint.TargetType, "dropdown", StringComparison.OrdinalIgnoreCase))
                         && resolvedHint.Action != "verify")
                {
                    OpenDropdownLabel = null;
                }
            }
        }

        /// <summary>
        /// 生成供 LLM Router 消费的结构化 context JSON（紧凑单行）。
        /// 仅包含非空字段，避免 prompt 膨胀。
        /// </summary>
        public string ToRouterContextJson()
        {
            var jo = new JObject();
            if (LastPassedStepNo > 0)
                jo["last_step_no"] = LastPassedStepNo;
            if (!string.IsNullOrEmpty(LastPassedAction))
                jo["last_action"] = LastPassedAction;
            if (LastPassedHint != null)
            {
                var hintJo = new JObject();
                if (!string.IsNullOrEmpty(LastPassedHint.Context)) hintJo["context"] = LastPassedHint.Context;
                if (!string.IsNullOrEmpty(LastPassedHint.Action)) hintJo["action"] = LastPassedHint.Action;
                if (!string.IsNullOrEmpty(LastPassedHint.Label)) hintJo["label"] = LastPassedHint.Label;
                if (!string.IsNullOrEmpty(LastPassedHint.Value)) hintJo["value"] = LastPassedHint.Value;
                if (hintJo.HasValues) jo["last_hint"] = hintJo;
            }
            if (!string.IsNullOrEmpty(OpenDropdownLabel))
                jo["open_dropdown_label"] = OpenDropdownLabel;
            if (CurrentTableColumns != null && CurrentTableColumns.Count > 0)
                jo["table_columns"] = new JArray(CurrentTableColumns);
            if (CurrentFormLabels != null && CurrentFormLabels.Count > 0)
                jo["form_labels"] = new JArray(CurrentFormLabels);
            if (!string.IsNullOrEmpty(CurrentUrl))
                jo["current_url"] = CurrentUrl;
            if (!string.IsNullOrEmpty(CurrentBlade))
                jo["current_blade"] = CurrentBlade;
            /* P-VarMemory: include StepVariables so AutoHeal LLM and downstream
             * verify steps can reference captured values (e.g. original_total_count). */
            if (StepVariables != null && StepVariables.Count > 0)
            {
                var varsJo = new JObject();
                foreach (var kv in StepVariables)
                {
                    if (!string.IsNullOrEmpty(kv.Key))
                        varsJo[kv.Key] = kv.Value ?? "";
                }
                if (varsJo.HasValues)
                    jo["step_variables"] = varsJo;
            }
            return jo.HasValues ? jo.ToString(Formatting.None) : null;
        }

        /// <summary>
        /// 用 StepVariables 中存储的值替换 text 中的 {{var_name}} 占位符。
        /// 未找到的变量保持原样（不替换），便于上层诊断。
        /// </summary>
        public string ResolveVariables(string text)
        {
            if (string.IsNullOrEmpty(text) || StepVariables == null || StepVariables.Count == 0)
                return text;
            var result = text;
            foreach (var kv in StepVariables)
            {
                if (string.IsNullOrEmpty(kv.Key)) continue;
                result = result.Replace("{{" + kv.Key + "}}", kv.Value ?? "");
            }
            return result;
        }

        /// <summary>
        /// 判断 text 是否包含未解析的 {{var}} 占位符。
        /// </summary>
        public static bool HasVariableReference(string text)
        {
            if (string.IsNullOrEmpty(text)) return false;
            return text.Contains("{{") && text.Contains("}}");
        }

        /// <summary>
        /// 从 "note/remember/记录/记住" 步骤文本中提取变量名。
        /// 约定语法："note the X as {var_name}" / "remember X as {var_name}" / "记录X为{var_name}"
        /// 若无 as/为 子句，按目标元素自动生成变量名（如 "log_count"）。
        /// </summary>
        public static string ExtractVariableName(string stepText, string fallbackName = null)
        {
            if (string.IsNullOrEmpty(stepText)) return fallbackName;
            var lower = stepText.ToLowerInvariant();
            // "as {var}" / "为 {var}" / "存为 {var}"
            var asIdx = lower.IndexOf(" as ");
            if (asIdx < 0) asIdx = lower.IndexOf(" 为 ");
            if (asIdx < 0) asIdx = lower.IndexOf(" 存为 ");
            if (asIdx >= 0)
            {
                var rest = stepText.Substring(asIdx + 4).Trim();
                // 取第一个单词/引号内容
                var quoted = System.Text.RegularExpressions.Regex.Match(rest, @"['""]([^'""]+)['""]");
                if (quoted.Success) return quoted.Groups[1].Value;
                var word = System.Text.RegularExpressions.Regex.Match(rest, @"^(\w+)");
                if (word.Success) return word.Groups[1].Value;
            }
            /* P-VarMemory: note/remember/记录/记住 步骤无 "as" 子句时，从文本提取语义化变量名。
             * 支持所有值类型 (count, text, value, color, selected, url, title 等) 和中英文。
             * "Note the current total log count" → "total_log_count"
             * "记录当前用户名" → "current_username_text"
             * "Remember the selected status" → "selected_status_selected"
             * 规则：检测值类型关键词 → 取前面的名词短语作 label → 下划线连接 + 类型后缀 */
            var noteIdx = lower.IndexOf("note ");
            if (noteIdx < 0) noteIdx = lower.IndexOf("remember ");
            if (noteIdx < 0) noteIdx = lower.IndexOf("record ");
            if (noteIdx < 0) noteIdx = lower.IndexOf("extract ");
            if (noteIdx < 0) noteIdx = lower.IndexOf("capture ");
            if (noteIdx < 0) noteIdx = lower.IndexOf("记录");
            if (noteIdx < 0) noteIdx = lower.IndexOf("记住");
            if (noteIdx < 0) noteIdx = lower.IndexOf("留意");
            if (noteIdx < 0) noteIdx = lower.IndexOf("提取");
            if (noteIdx >= 0)
            {
                var afterNote = stepText.Substring(noteIdx).Trim();
                var lowerAfter = afterNote.ToLowerInvariant();

                /* Value-type keyword table: (keywords, suffix)
                 * Order: specific multi-word patterns first, then single keywords. */
                var valueTypes = new[]
                {
                    new { Keywords = new[] { "row count", "行数" }, Suffix = "row_count" },
                    new { Keywords = new[] { "count", "总数", "数量", "个数", "条数" }, Suffix = "count" },
                    new { Keywords = new[] { "text", "文本", "内容", "文字" }, Suffix = "text" },
                    new { Keywords = new[] { "value", "值" }, Suffix = "value" },
                    new { Keywords = new[] { "color", "colour", "颜色" }, Suffix = "color" },
                    new { Keywords = new[] { "selected", "选中", "已选" }, Suffix = "selected" },
                    new { Keywords = new[] { "url", "link", "链接", "地址" }, Suffix = "url" },
                    new { Keywords = new[] { "title", "标题" }, Suffix = "title" },
                    new { Keywords = new[] { "placeholder", "占位符", "提示文字" }, Suffix = "placeholder" },
                    new { Keywords = new[] { "status", "状态" }, Suffix = "status" },
                };

                string detectedSuffix = null;
                int typeIdx = -1;
                foreach (var vt in valueTypes)
                {
                    foreach (var kw in vt.Keywords)
                    {
                        var idx = lowerAfter.IndexOf(kw);
                        if (idx >= 0)
                        {
                            detectedSuffix = vt.Suffix;
                            typeIdx = idx;
                            break;
                        }
                    }
                    if (detectedSuffix != null) break;
                }

                if (detectedSuffix != null && typeIdx > 0)
                {
                    var beforeType = afterNote.Substring(0, typeIdx).Trim();
                    // Clean common English prefixes
                    beforeType = System.Text.RegularExpressions.Regex.Replace(
                        beforeType, @"^(the|a|an|current|total|all|page|displayed|on|shown|of)\s+", "",
                        System.Text.RegularExpressions.RegexOptions.IgnoreCase).Trim();
                    beforeType = System.Text.RegularExpressions.Regex.Replace(
                        beforeType, @"^(the|a|an|current|total|all|page|displayed|on|shown|of)\s+", "",
                        System.Text.RegularExpressions.RegexOptions.IgnoreCase).Trim();
                    if (!string.IsNullOrEmpty(beforeType))
                    {
                        var varName = beforeType.ToLowerInvariant()
                            .Replace(" ", "_")
                            .Replace("-", "_")
                            .Trim('_') + "_" + detectedSuffix;
                        if (!string.IsNullOrEmpty(varName) && varName != "_" + detectedSuffix)
                            return varName;
                    }
                }
                // Fallback: just use the detected suffix as variable name
                if (detectedSuffix != null)
                    return detectedSuffix;
            }
            return fallbackName;
        }
    }

    internal class StepExecutionResult
    {
        public int StepNo { get; set; }
        public string Status { get; set; } = "";
        public string Reason { get; set; } = "";
        /// <summary>Safe MCP action receipts carried to later mobile steps.</summary>
        public JArray MobileActionReceipts { get; set; }
        /// <summary>Full-case Copilot outcomes; present when one Copilot session owned the case.</summary>
        public JArray CopilotCaseResults { get; set; }
        /// <summary>MCP 返回的当前页面 URL（供 CaseContext 更新）</summary>
        public string CurrentUrl { get; set; }
        /// <summary>MCP 返回的当前 blade 标题（供 CaseContext 更新）</summary>
        public string CurrentBlade { get; set; }
        /// <summary>P1-RootCauseCode: executor 失败根因码（ELEMENT_NOT_FOUND/STRICT_MODE/TIMEOUT/...）
        /// 由 MCP Python 端 _infer_root_cause 推断，经 _fail_extra 透传，后端解析。
        /// 用于 HealRouter 精准决策 + DebugInfo 分类 + CapabilityGap 聚合。</summary>
        public string RootCauseCode { get; set; } = "";

        /// <summary>
        /// P-VarMemory: MCP 返回的捕获值（如 log count、selected value）。
        /// 由 verify count/row_count/value 或 select 空value兜底返回。
        /// 上层循环在 UpdateOnStepPassed 时写入 CaseExecutionContext.StepVariables。
        /// 空字符串表示无值捕获。
        /// </summary>
        public string CapturedValue { get; set; } = "";

        /// <summary>
        /// P-Fix-SedimentColumn: LLM 路由生成的完整 MCP 工具参数 JSON（含 column/row 等字段）。
        /// 由 ExecuteSingleStepAsync 内部 routedToolArgs 填充，供外层 C1-Fix sediment 逻辑使用。
        /// 空字符串表示非 LLM 路由（如 FastPath hit、Locked Script 等场景）。
        /// </summary>
        public string RoutedToolArgs { get; set; } = "";

        /// <summary>
        /// P-Snapshot: MCP 返回的元素状态快照 JSON（{before:{...}, after:{...}}）。
        /// 由 action 步骤（click/toggle/fill/select）的 Python 端 playwright_manager.py
        /// 在执行前后捕获 5 个属性（checked/value/text/color/visible），存入响应的 "snapshot" 字段。
        /// 外层循环在 UpdateOnStepPassed 时写入 CaseExecutionContext.StepVariables["step_N_snapshot"]。
        /// 后续 verify 步骤通过 ref_step + state_changed 断言读取此快照对比 before/after。
        /// 空字符串表示无快照（非 action 步骤或 Python 端未捕获）。
        /// </summary>
        public string SnapshotJson { get; set; } = "";
    }

    /// <summary>
    /// Result of a full test case execution, returned by CaseExecutionOrchestrator.ExecuteCaseAsync
    /// </summary>
    public class CaseExecutionResult
    {
        public int TotalSteps { get; set; }
        public int PassedSteps { get; set; }
        public int FailedSteps { get; set; }
        public int SkippedSteps { get; set; }
        public bool IsSuccess { get; set; }
        public string ErrorMessage { get; set; } = "";
    }

    /// <summary>
    /// MCP 工具调用结果封装
    /// </summary>
    public class McpToolResult
    {
        public bool IsSuccess { get; private set; }
        public string Content { get; private set; } = "";
        public string ErrorMessage { get; private set; } = "";
        public bool IsNotSupported { get; private set; }
        public bool IsNotAvailable { get; private set; }

        public static McpToolResult Success(string content) => new()
        {
            IsSuccess = true,
            Content = content
        };

        public static McpToolResult Failed(string error) => new()
        {
            IsSuccess = false,
            ErrorMessage = error
        };

        public static McpToolResult NotSupported(string message) => new()
        {
            IsSuccess = false,
            IsNotSupported = true,
            ErrorMessage = message
        };

        public static McpToolResult NotAvailable(string message) => new()
        {
            IsSuccess = false,
            IsNotAvailable = true,
            ErrorMessage = message
        };
    }

    /// <summary>
    /// P1-PreFlight: Result of the PreExec pre-flight connectivity check.
    ///
    /// Before launching ExecuteViaOrchestrator, PostTestCaseToAIAgentJob probes
    /// DB, MCP, and LLM reachability. If any probe fails, the case is deferred
    /// (RunStatus=Deferred) and retried on the next AutoJob tick, up to
    /// MAX_DEFER_ATTEMPTS (3). This prevents transient infrastructure failures
    /// (DB timeouts, MCP restarts, LLM rate limits) from permanently marking
    /// cases as Failure.
    ///
    /// Evidence: 17/31 cases in a recent batch were marked Failure with generic
    /// "PreExec error" messages because DB timeouts propagated to the outer
    /// catch block. PreFlight defers these cases instead.
    /// </summary>
    public class PreFlightResult
    {
        /// <summary>DB connectivity probe result. false = DB unreachable/timed out.</summary>
        public bool DbOk { get; set; }

        /// <summary>MCP Server (port 8002) reachability probe result. false = MCP unreachable.</summary>
        public bool McpOk { get; set; }

        /// <summary>LLM endpoint reachability probe result. false = LLM endpoint unreachable (network error only; 401 = reachable).</summary>
        public bool LlmOk { get; set; }

        /// <summary>Aggregated failure reasons for all failed probes (empty when all pass).</summary>
        public string FailureReason { get; set; } = "";

        /// <summary>True when all three probes passed.</summary>
        public bool AllOk => DbOk && McpOk && LlmOk;
    }

    /// <summary>
    /// P2-RootCauseCode: 标准化失败根因码枚举。
    ///
    /// 设计原则：
    /// - 码表与 Python 端 _infer_root_cause 完全对应（字符串值一致）
    /// - HealRouter 根据 RootCauseCode 决策自愈策略，不再依赖字符串匹配
    /// - CapabilityGap 按 RootCauseCode 聚合，避免每个场景特殊处理
    ///
    /// 码表与 HealRouter 策略对应：
    ///   ELEMENT_NOT_FOUND  → AutoHealScript / CorrectType
    ///   STRICT_MODE        → AutoHealScript
    ///   TIMEOUT            → DefaultRetry
    ///   STATE_MISMATCH     → CorrectType / DefaultRetry
    ///   DROPDOWN_LEAK      → 不重试（executor bug 已修）
    ///   MODAL_BLOCKED      → CorrectType-B / LmslReRoute
    ///   ELEMENT_DISABLED   → LmslReRoute
    ///   LOCATOR_AMBIGUOUS  → AutoHealScript
    ///   NAV_NOT_TRIGGERED  → DefaultRetry（点击未触发导航，弹窗遮挡等）
    ///   PAGE_CRASHED       → 不重试（页面崩溃）
    ///   ERROR_TOAST        → DefaultRetry（页面出现错误提示）
    ///   SCHEMA_VIOLATION   → DefaultRetry + 上报 CapabilityGap（producer 产出非法 IntentHint）
    ///   UNKNOWN            → DefaultRetry
    /// </summary>
    public static class RootCauseCode
    {
        public const string ElementNotFound = "ELEMENT_NOT_FOUND";
        public const string StrictMode = "STRICT_MODE";
        public const string Timeout = "TIMEOUT";
        public const string StateMismatch = "STATE_MISMATCH";
        public const string DropdownLeak = "DROPDOWN_LEAK";
        public const string ModalBlocked = "MODAL_BLOCKED";
        public const string ElementDisabled = "ELEMENT_DISABLED";
        public const string LocatorAmbiguous = "LOCATOR_AMBIGUOUS";
        public const string NavNotTriggered = "NAV_NOT_TRIGGERED";

        /// <summary>
        /// P3-NavigateRetry: a navigate-typed step (action="navigate" OR a click
        /// step with IntentHint.WaitNavigation=true) timed out even after the
        /// P3 retry (navigate-to-base-URL + re-execute). Indicates the menu /
        /// navigation element is not findable on the page (e.g., SPA didn't
        /// render it, wrong page state, locator stale). Distinct from
        /// NavNotTriggered (which means the click ran but URL didn't change) —
        /// NavElementNotFound means the step never completed at all.
        /// Spec: batch-run-zero-pass-rate-fix Task 3.
        /// </summary>
        public const string NavElementNotFound = "NAV_ELEMENT_NOT_FOUND";
        public const string PageCrashed = "PAGE_CRASHED";
        public const string ErrorToast = "ERROR_TOAST";
        public const string ModalNotOpened = "MODAL_NOT_OPENED";
        /// <summary>
        /// P-Fix-ModalTriggerZeroEffect: script reported click success but zero side
        /// effect (no_effect=True, dom_delta=0). The click landed on icon/disabled/
        /// covered element without achieving the modal_trigger semantic goal.
        /// Evidence: runGuid=597af1e2 Step25 "Add Existing Locale" — clicked lucide-plus
        /// icon but DOM didn't change at all → silently false-passed → Step26 cascaded fail.
        /// Treated as REAL failure (l1IsRealFailure=true) to prevent silent cascade.
        /// </summary>
        public const string ModalNotOpenedZeroEffect = "MODAL_NOT_OPENED_ZERO_EFFECT";

        /// <summary>
        /// L1Verify: script tried text input but no DOM change detected (input rejected).
        /// Root cause: fill/select action produced zero side effect — input value unchanged,
        /// dom_delta < 10. This is a REAL failure: the input was rejected (disabled/readonly/
        /// covered/wrong element type). Must be treated as failed (not warning) to:
        /// 1. Trigger recording check (run-with-recording mode stays open for user to record fix)
        /// 2. Abort remaining steps (downstream steps depend on the rejected input value)
        /// 3. Prevent ClosedLoop from marking case Finished before recording starts
        /// Evidence: runGuid=5f46bce1 Step6 — LLM Router misrouted dropdown as input →
        /// fill produced no DOM change → INPUT_REJECTED → treated as warning →
        /// recording not triggered → ClosedLoop marked case Finished → recording panel
        /// disappeared immediately in run-with-recording mode.
        /// Source: l1_verdict_engine.py _judge_text_input returns status="failed",
        /// root_cause="INPUT_REJECTED" — C# must honor the Python verdict.
        /// </summary>
        public const string InputRejected = "INPUT_REJECTED";

        /// <summary>
        /// P1-M2: IntentHint JSON 违反 schema contract（unknown field / invalid Literal / missing required）。
        /// 修复方向：检查 producer（LLM/C# mirror/nl_converter）是否产出非法 JSON。
        /// 与 SCHEMA_VIOLATION 配合：上报 CapabilityGap，触发 producer 修复闭环。
        /// </summary>
        public const string SchemaViolation = "SCHEMA_VIOLATION";

        public const string Unknown = "UNKNOWN";
    }
}
