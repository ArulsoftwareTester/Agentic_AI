# App 用例 IntentHint 编辑体验改进 — 设计文档

> Date: 2026-10-21 | Status: Draft（待评审） | Audience: 开发团队 / 测试负责人
>
> 适用范围：App 平台（`platform > 0`，Appium）用例的 IntentHint（每步的元素定位提示）生成、编辑、保存与复用。
> 涉及三个仓库：CMP（Python MCP + harness）、API（C# WebAPI）、Web（前端）。

## 1. 背景

2026-10-15 ～ 10-20 期间调试了 4 条 Outlook + Intune 的 App 用例：

| TestCaseId | 用例 | 结果 | 手改提示词的步骤数 |
|---|---|---|---|
| 1029039885203283968 | SaveTo:OD4B&SharePoint:ManagedToUnmanaged | 12/12 通过 | 4 |
| 1029040252120997888 | ManagedToManaged | 9/9 通过 | 4（第 3、5、7、9 步） |
| 1029040459860680704 | UnmanagedToManaged | 8/8 通过 | 4（第 3、6、8、10 步，后又整体重新编号） |
| 1029040702958346240 | UnmanagedToUnmanaged | 8/8 通过 | 复制上一条的手改结果 |

每条用例最终都能通过，但**都离不开手改 IntentHint**，而且每一处手改都需要开发人员抓设备界面结构、读 MCP 日志才能确定写法。普通测试人员基本无法独立完成。

## 2. 问题分析（附证据）

### 2.1 不知道该怎么写

- 用户看不到元素的真实属性。例如 Outlook 抽屉左侧的账号头像（Compose `Button`）**没有任何 text / content-desc / resource-id**，只能按位置定位：
  `(//*[@resource-id='com.microsoft.office.outlook:id/account_navigation_view']//android.widget.Button)[3]`。
  这个结论是用 `adb shell uiautomator dump` 抓界面结构才得出的。
- harness 标准化只能根据步骤文字猜选择器，默认猜成 `accessibility_id`。界面上显示的文字（如账号邮箱）并不是无障碍标签，因此一定找不到。
- 受管应用禁止截屏（`FLAG_SECURE`），步骤截图是黑屏，用户无法从截图判断失败原因。

### 2.2 JSON 编辑容易出错

- 当前编辑方式是在 `TestCaseHarnessBar.tsx` 的抽屉里直接改整段 JSON。
- 每一步的选择器在 JSON 里出现**两次**（`Target.value` 和 `Target.target.value`），必须同时改。
- 实际发生过：只改了 `value`、没改 `strategy`（`accessibility_id` + `new UiSelector().text(...)`）。这一步最后靠自愈链碰巧在 UiAutomator 分支命中，单步耗时约 27 秒。

### 2.3 改完要跑整条用例才知道对不对

- 没有「单步试验」能力。一个选择器写错，要完整运行用例、看 API 日志和 MCP 日志、再改，通常要来回 2～4 轮。

### 2.4 改好的提示词会丢失或错位

- 提示词按 `StepNo` 与步骤对应。在 Edit View 删除第 4、5 步后，原第 6、8、10 步的手改提示词停留在旧编号上。
- harness 重新标准化时（`scripts/semantic_harness/_65_dryrun/batch_standardizer.py` 的 `_persist_to_db`），会用 `_existing_entry_matches_action` 比对手改提示词的标签与**同编号**步骤的文字：
  - 对得上 → 保留；
  - 对不上 → 丢弃手改内容、重新生成（重新生成的结果大概率又是错的）。
  
  这次是靠临时脚本整体重新编号才保住手改内容。
- 前端 `markManualEditedIntentHints`（`src/api/harnessService.ts`）按 `StepNo` 比较新旧条目。编号一变，**所有条目都被标为 `manual_edit`**，以后这些步骤再也不会被自动更新。

### 2.5 同样的元素在每条用例里重复手改

- `test.pdf`、收件箱第一封邮件、账号邮箱文字这几个元素，在 4 条用例里被手改了 3～4 次，写法完全一样。
- 自愈或 LLM 找到元素后，结果只写进内存里的 `step["resolved_strategy"]`（`src/appium_server/engine_self_healing_appium.py`），没有持久化，下次运行照样从失败开始重试。
- 系统已有元素别名库（`ElementAliasDictionaryBLL`，C# `OrchestratorStepExecutor` 中的 EAD 逻辑），但它只保存「标签 → 实际标签」的映射，为 Web 用例设计，不保存选择器。

### 2.6 自愈链缺少「按文字查找」

`engine_self_healing_appium.py` 的 Android 自愈链为：

```python
ANDROID_FALLBACK = [
    ("accessibility id", "accessibility_id"),
    ("xpath", "xpath"),
    ("class name", "class_name"),
    ("-android uiautomator", "uiautomator"),
]
```

每一步都把**同一个原始值**原样传入。对普通文字（如邮箱地址）来说：

- 没有任何一步是按显示文字查找的；
- xpath / UiAutomator 两步会把文字当成表达式解析，最终报出误导性的 `invalid selector`（`Could not parse selector expression new UiSelector().default_policy@...`）。

2.1 节中大部分「按文字」的手改（账号邮箱、`Subject` 等），本质上都是在弥补这一缺口。

## 3. 目标与非目标

**目标**

1. 能按界面文字定位的元素，不再需要手改。
2. 必须手改时，不懂选择器语法的测试人员也能在几分钟内独立完成并当场验证。
3. 增删、调整步骤后，手改的提示词不丢失、不错位。
4. 验证过的定位方式可以在同一项目的用例之间复用。

**非目标**

- 不改变 Web 用例（`platform = 0`）的现有行为。
- 不在本期支持 iOS 真机调试（iOS 只做与 Android 对称的最小改动）。
- 不替代 harness 标准化，只改进其结果的修正与保留方式。

## 4. 方案总览

| 阶段 | 内容 | 主要改动位置 | 工作量 | 解决的问题 |
|---|---|---|---|---|
| 1 | 自愈加按文字查找；增删步骤时自动重新编号；只标记真正改动的条目 | CMP 自愈引擎、Web 前端、harness 保留逻辑 | 小 | 2.4、2.6，以及 2.1 的大部分 |
| 2 | 表单编辑器 + 格式检查 + 单步试验 | Web 前端、CMP 新增试验接口 | 中 | 2.2、2.3 |
| 3 | 从设备点选元素、失败步骤一键修复、自动沉淀与项目级复用 | 三个仓库 | 较大 | 2.1、2.5 |

## 5. 第 1 阶段：减少手改、保证不丢

### 5.1 自愈链加入按文字 / 描述查找

**改动**：`src/appium_server/engine_self_healing_appium.py`

- 在 Android 链中、`accessibility_id` 之后插入两步：
  - `new UiSelector().text("<value>")`：按显示文字精确匹配；
  - `new UiSelector().description("<value>")`：按 content-desc 精确匹配。
  
  生成表达式时对 `\` 和 `"` 做转义。
- xpath 与 UiAutomator 两步**只在值本身符合对应语法时才尝试**：
  - xpath：以 `/` 或 `(` 开头；
  - UiAutomator：以 `new Ui` 开头。
  
  否则跳过，避免产生误导性的 `invalid selector` 报错。
- iOS 链对称加入：`-ios predicate string` 形式的 `label == "<value>" OR name == "<value>"`。
- 失败时抛出的最后一个异常，改为汇总各策略的失败原因（例如「accessibility_id: 未找到；text: 未找到；description: 未找到」），替代目前只抛最后一项的做法。

**验收**：

- 用例 1029040252120997888 的第 3、9 步，把提示词恢复为 harness 默认的 `accessibility_id` 后仍能通过（经自愈按文字命中）。
- 单元测试覆盖：普通文字、含引号的文字、xpath 表达式、UiAutomator 表达式四类输入，分别走到正确的分支。

### 5.2 增删步骤时自动重新对应提示词

**改动**：Web 前端保存流程（`useRunMonitor.saveTestCaseSteps`）+ API 新增 / 扩展接口

- 保存步骤时，前端把「旧步骤列表 → 新步骤列表」的变化一并提交。
- 后端按步骤文字（复用 harness 的 `_existing_entry_matches_action` 规则：标签包含于步骤文字、或步骤引号内容包含于标签、或词重合率 ≥ 50%）把每条提示词重新对应到新步骤号：
  - 能对应的：改编号，保留原内容和 `Source`；
  - 对应不上的手改提示词：**保存前在前端弹窗提示**「以下手改提示词将被丢弃：……」，用户确认后才继续。
- 被删除步骤的提示词一并删除，不再以「无步骤的孤儿条目」形式残留。

**验收**：在 10 步用例中删除第 4、5 步并保存，手改的第 6、8、10 步自动变为第 4、6、8 步，`Source` 保持 `manual_edit`，重新标准化后仍保留。

### 5.3 只把真正改动过的条目标记为手改

**改动**：`src/api/harnessService.ts` 的 `markManualEditedIntentHints`

- 比较时忽略 `StepNo`（按「去掉 StepNo 和 Source 后的内容」匹配原条目），只有内容真正变化的条目才标为 `manual_edit`。
- 补充单元测试：整体重新编号、内容不变时，`Source` 保持原值。

## 6. 第 2 阶段：表单编辑器与单步试验

### 6.1 表单编辑器

**改动**：`TestCaseHarnessBar.tsx`（新增表单模式，保留 JSON 模式供高级用户使用）

每步一行，字段：

| 字段 | 控件 | 说明 |
|---|---|---|
| 步骤号 + 步骤文字 | 只读 | 来自 TestStepComplete，便于对照 |
| 动作 | 下拉 | navigate / click / verify / back / input … |
| 查找方式 | 下拉 | 无障碍标签 / 显示文字 / 描述 / 资源 ID / xpath / UiAutomator |
| 值 | 输入框 | 选「显示文字」「描述」时只填文字，系统自动生成 `new UiSelector().text("...")` 等表达式 |
| 来源 | 标签 | 自动生成 / 手改 / 运行验证通过（见 6.3） |
| 操作 | 按钮 | 单步试验、恢复为自动生成 |

保存时由前端统一写入 `Target.value` 与 `Target.target.value` 两处，用户不再接触 JSON 结构。

### 6.2 格式检查

保存前校验，发现问题直接提示并给出一键修正：

- 值以 `new Ui` 开头，但查找方式不是 UiAutomator；
- 值以 `/` 或 `(` 开头，但查找方式不是 xpath；
- 查找方式为无障碍标签，但值里含 `@`、空格较多等典型「显示文字」特征（提示改为「显示文字」）；
- xpath 中出现与被测应用包名不一致的 resource-id（例如本次出现过的 Gmail `com.google.android.gm`）。

### 6.3 单步试验

**改动**：

- CMP 新增 MCP 工具 `appium_probe_locator(strategy, value, device_profile)`：用当前设备会话执行 `find_elements`，返回匹配数量、每个元素的 bounds、text、content-desc、resource-id。
- API 转发接口；前端在表单行内显示结果：「找到 1 个 ✓ / 没找到 / 找到 N 个（不唯一）」。

**约束**：

- 同一设备上有用例正在运行时拒绝试验（`appium_manager` 的 `(server, udid)` 锁已保证同设备并发为 1，试验需走同一把锁并在被占用时立即返回「设备忙」）。
- 试验只做查找，不做点击，不改变设备状态。

## 7. 第 3 阶段：点选元素、一键修复、沉淀复用

### 7.1 从设备点选元素

- CMP 新增 `appium_capture_ui`：获取当前 `page_source`，解析为元素列表（类名、text、content-desc、resource-id、bounds、clickable、selected）。
- 前端展示为可搜索的表格；有截图时叠加显示元素框（受管应用截图为黑屏时只显示表格）。
- 用户点选一个元素后，系统按以下优先级生成选择器，并自动调用 6.3 的试验确认唯一性：
  1. resource-id（唯一时）
  2. content-desc（无障碍标签）
  3. text（显示文字）
  4. 以最近的带 resource-id 的上级为锚点的 xpath（必要时带序号）

### 7.2 失败步骤一键修复

- 自愈链与 LLM 推断阶段已经获取过失败时的 `page_source`。将其（截断后）随失败结果写入运行结果的 DiagnosticReport。
- 运行结果页的失败步骤上增加「修复这一步」按钮：打开表单编辑器，自动带上失败时的元素列表和 LLM 给出的候选选择器（含置信度），用户选择后可直接试验、保存。

### 7.3 自动沉淀「验证通过的定位方式」

- 步骤通过且是由自愈 / LLM 兜底命中时，把实际生效的 `(using, value)` 回传给 C#，存为该步骤的「建议提示词」（`Source = auto_heal_suggested`），**不直接覆盖**原提示词。
- 前端在该步骤上显示「上次运行找到了更好的定位方式，是否采纳？」，一键采纳后转为 `manual_edit`。
- 低于置信度阈值（`LLM_MIN_CONFIDENCE = 0.6`）的 LLM 结果不沉淀。

### 7.4 项目级定位库复用

- 扩展现有元素别名库（`ElementAliasDictionaryEntity`），增加 App 平台的选择器字段（platform、strategy、value、app_package、验证次数）；或新建 `AppLocatorLibrary` 表，评审时二选一。
- 手改并经运行验证通过的提示词，按「项目 + 应用包名 + 元素标签」写入库中。
- harness 标准化 App 用例时，先按标签查库，命中且验证次数 ≥ 1 时直接使用库中的选择器，未命中再交给 LLM 生成。

## 8. 数据与接口变更汇总

| 位置 | 变更 | 阶段 |
|---|---|---|
| CMP `engine_self_healing_appium.py` | 自愈链加入 text / description，语法预检，汇总失败原因 | 1 |
| Web `harnessService.ts` | `markManualEditedIntentHints` 忽略 StepNo 比较 | 1 |
| Web `useRunMonitor.ts` + API | 保存步骤时提交新旧步骤映射；后端重新对应提示词 | 1 |
| Web `TestCaseHarnessBar.tsx` | 表单模式、格式检查、单步试验 | 2 |
| CMP 新工具 `appium_probe_locator` + API 转发 | 单步试验 | 2 |
| CMP 新工具 `appium_capture_ui` + API 转发 | 界面元素列表 | 3 |
| DiagnosticReport | 增加失败时的界面结构（截断） | 3 |
| IntentHints `Source` 新值 | `auto_heal_suggested` | 3 |
| 元素别名库 / 新表 | App 选择器字段 | 3 |

## 9. 风险与应对

| 风险 | 应对 |
|---|---|
| 自愈加入文字查找后，可能匹配到同名但错误的元素 | 仅精确匹配；命中多个时视为失败并在日志中列出数量；保留现有「拒绝非被测应用包名元素」检查 |
| 单步试验与正在运行的用例抢同一设备 | 复用 `(server, udid)` 锁，被占用时立即返回「设备忙」 |
| 抓取的界面结构可能包含敏感数据（邮件内容等） | 只在本地 MCP 与 API 间传输；写入 DiagnosticReport 时截断并去掉 text 中的长文本 |
| 按位置的 xpath（如 `[3]`）在账号增减后失效 | 点选生成时标注「按位置定位，较脆弱」；定位库记录验证次数，失败时自动降级 |
| 自动重新对应提示词误配 | 复用 harness 已在用的匹配规则；对应不上的手改条目必须用户确认才丢弃 |

## 10. 测试计划

- **单元测试**：自愈链分支选择（Python）；`markManualEditedIntentHints`（前端）；提示词重新对应规则（C# 或 Python，取决于实现位置）。
- **回归用例**：本文第 1 节的 4 条 Outlook 用例。
  - 第 1 阶段完成后：把第 3、9 步等「按文字」的手改恢复为 harness 默认值，确认仍能通过。
  - 删除 / 插入步骤后保存，确认手改提示词自动跟随。
- **Web 用例回归**：确认 `platform = 0` 的用例行为不变（自愈链只影响 Appium 路径）。

## 11. 待评审确认的问题

1. 第 1 阶段的「重新对应提示词」放在前端还是后端实现？（建议后端，前端只负责展示确认弹窗。）
2. 第 3 阶段定位库：扩展现有元素别名库，还是新建表？
3. 「建议提示词」是否允许在验证次数达到阈值后自动采纳，还是始终需要人工确认？
4. 是否需要支持多设备（多个 udid）上的单步试验与点选？
5. 各阶段的排期与负责人。
