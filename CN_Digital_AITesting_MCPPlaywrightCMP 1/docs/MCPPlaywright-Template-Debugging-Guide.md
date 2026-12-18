# Template 在 LMSL 架构中的定位、更新与调试指南

> Date: 2026-06-30 | Status: Active | Audience: Debug 维护者

## 1. Template 现在的定位（一句话总结）

**Template = 执行算法（控制流 + fallback 顺序），DB/yaml = 数据（选择器值）。**

LMSL 之前：template 既写「怎么找元素」又写「找什么选择器」(如 `.ant-form` 硬编码在 `.py.tpl` 里)。
LMSL 之后：template 只写「怎么找元素的策略」(Priority 0/1/2...)，选择器值从 DB 注入。

## 2. 三层职责拆分

```
┌────────────────────────────────────────────────────────────────────┐
│  Layer 1: Algorithm (template .py.tpl)                              │
│  ─────────────────────────────────────────────────────────────      │
│  • 控制 Priority 0/1/2... 顺序                                      │
│  • 写 try/except fallback 链                                        │
│  • 处理 strict mode / 异常 / retry                                  │
│  • 不含具体选择器值（用 _semantic_snapshot.get("container") 读取）   │
│  • 改这里 = 改"找元素的逻辑"（永久性变更，影响所有项目）              │
└────────────────────────────────────────────────────────────────────┘
                              ↓ reads
┌────────────────────────────────────────────────────────────────────┐
│  Layer 2: SemanticMemory (process-level singleton, LRU+TTL)         │
│  ─────────────────────────────────────────────────────────────      │
│  • 内存缓存（60s TTL）                                              │
│  • Source chain: Memory → DB → yaml → empty                        │
│  • Read-Time Merge（SQL dedup + field-level merge + cache version） │
│  • 改这里 = 改"缓存策略"（一般不需要改）                             │
└────────────────────────────────────────────────────────────────────┘
                              ↓ reads
┌────────────────────────────────────────────────────────────────────┐
│  Layer 3: Data (DB AuditDomRecordEntity + yaml fallback)            │
│  ─────────────────────────────────────────────────────────────      │
│  • DB row = {"container": ".ant-form", "item_label": "..."}        │
│  • Probe 写入 → 一次写入，多次读取                                   │
│  • 改这里 = 改"某个项目/页面的选择器值"（局部性变更，只影响该项目）    │
└────────────────────────────────────────────────────────────────────┘
```

## 3. Case Step 失败时的调试决策树

```
Case Step Failed
      │
      ├─ 查 MCP 日志 → 失败的 action 是什么？(click/fill/verify...)
      │
      ├─ Step 1: 先看是不是 DB 数据问题
      │    SELECT PageKey, Category, SnapshotJson FROM AuditDomRecordEntity
      │    WHERE Project='flow' AND PageKey='task_edit' ORDER BY CapturedAt DESC
      │
      │    ├─ DB 有 row，但 SnapshotJson 里的选择器过时了
      │    │   → 重新跑 probe（probe_lib.py 自动覆盖最新 row）
      │    │   → 或直接 UPDATE DB 行（手动改 SnapshotJson 字段）
      │    │
      │    └─ DB 没 row（empty_fallbacks +1）
      │         → 跑 probe 采集
      │         → 或手动 INSERT 一行（如果暂时不能跑 probe）
      │
      ├─ Step 2: DB 有正确选择器，但还是失败
      │    → 看 template 的 Priority 0 fast-path 是否真的命中
      │    → 看 Priority 1/2/3 cascade 是否覆盖了这个场景
      │
      │    ├─ Priority 0 命中了但选择器错了 → DB 数据问题（回到 Step 1）
      │    │
      │    ├─ Priority 0 没命中（snapshot 选择器 is_visible 返回 false）
      │    │   → 页面结构变了，probe 的旧选择器失效 → 重跑 probe
      │    │
      │    └─ 所有 Priority 都没命中 → template 缺少这种场景的策略
      │        → 需要改 template（见下面 §4）
      │
      └─ Step 3: 改完后验证
           → 调用 semantic_cache_stats MCP tool 看命中率
           → 重跑该 case step
           → 如果通过，把改动同步到 template 文件（git commit）
```

## 4. 改 Template vs 改 DB 的决策矩阵

| 场景 | 改什么 | 影响范围 | 改动成本 | 验证方式 |
|------|--------|---------|---------|---------|
| 选择器过时（`.ant-form` → `.ant-form-vertical`） | **DB 行** 的 SnapshotJson | 仅该项目+页面 | 低（UPDATE SQL 或重跑 probe） | 重跑 case step |
| 新增页面（task_create），probe 没采过 | 跑 probe 写 DB | 仅新页面 | 低 | `semantic_cache_stats` 看 db_reads |
| 项目换了 UI 框架（Ant → Element） | DB 行 + 可能改 template 的 Priority | 该项目 | 中 | 全量回归 |
| Cascade 找不到元素（所有选择器都没命中） | **template** 加新 Priority | 所有项目 | 高 | 跑全量测试 |
| strict mode violation（多个元素匹配） | **template** 加 `.first` 或更精确选择器 | 所有项目 | 中 | 单步重跑 |
| 某种交互模式（如 drawer form）没覆盖 | **template** 加新 form_type | 所有项目 | 高 | 补单元测试 |
| 临时改选择器做实验 | **DB 行**（UPDATE 一次） | 仅该项目 | 极低 | 重跑 case step |

## 5. 改 Template 的标准流程（重要！）

### 5.1 之前怎么改（500 轮调试经验）

```python
# 直接编辑 form_template.py.tpl
# 在 _locate_form() 里加新的 Priority：
try:
    _new = page.locator(".some-new-selector").first
    if await _new.is_visible(timeout=1500):
        return ("new-type", _new)
except Exception:
    pass
# → 重启 MCP server → 重跑 case step
```

### 5.2 现在怎么改（LMSL 后）

**优先级 1：先改 DB 数据（不动 template）**

```sql
-- 某个 case step 一直过不去，发现 .ant-form 选择器在该页面已失效
-- 但其他页面 .ant-form 还能用 → 不能改 template（会影响其他页面）
-- 改 DB 行：
UPDATE AuditDomRecordEntity
SET SnapshotJson = '{"container": ".ant-form-vertical", "item_label": ".ant-form-item-label"}'
WHERE Project = 'flow' AND PageKey = 'task_edit' AND Category = 'form'
  AND CapturedAt = (SELECT MAX(CapturedAt) FROM AuditDomRecordEntity
                    WHERE Project = 'flow' AND PageKey = 'task_edit' AND Category = 'form')
```

或通过 probe 重跑：
```powershell
python scripts/probes/probe_flow_semantic.py --page task_edit
# → probe_lib.py 自动写新 DB 行（new CapturedAt），SemanticMemory TTL 60s 后自动读到
```

**优先级 2：DB 改不动时再改 template**

如果该选择器值所有页面都失效（如 Ant Design 升级了），改 template 的 Priority 顺序：

```python
# form_template.py.tpl — 在 _locate_form() 加 Priority 0.5（snapshot 之后、modal-form 之前）
# 用 .replace() 注入的 _semantic_snapshot 是 dict，可以直接读多字段
_snap_drawer = _semantic_snapshot.get("drawer_form") if _semantic_snapshot else None
if _snap_drawer:
    try:
        _df = page.locator(_snap_drawer).first
        if await _df.is_visible(timeout=1500):
            return ("drawer-form", _df)
    except Exception:
        pass
```

改完 template **必须**：
1. `python -m pytest tests/test_lmsl_p3_injector.py -v` — 验证 ast.parse 通过
2. `python -m pytest tests/test_probes.py -v` — 验证现有测试不破坏
3. 重启 MCP server：`netstat -ano | findstr :8002` → `Stop-Process -Id <PID> -Force` → `python main.py`

## 6. 调试时常用的 MCP Tool 与 SQL

### 6.1 看缓存命中率

```bash
# MCP tool — semantic_cache_stats
curl http://localhost:8002/api/semantic_cache_stats
# 返回：
# {
#   "status": "ok",
#   "stats": {
#     "hits": 45,           ← 命中次数（高=好）
#     "misses": 3,          ← 未命中（DB 读了一次）
#     "db_reads": 3,        ← DB 查询次数（应该=misses）
#     "yaml_fallbacks": 0,  ← DB 没数据降级到 yaml（高=需要跑 probe）
#     "empty_fallbacks": 1, ← DB+yaml 都没数据（高=probe 没采过该页面）
#     "entries": 12         ← 当前缓存条目数
#   }
# }
```

诊断决策：
- `yaml_fallbacks > 0` → DB 没数据，跑 probe
- `empty_fallbacks > 0` → 某个 (project, page_key) 全无数据，probe 没采过
- `hits = 0` 但 `db_reads` 高 → TTL 太短或 cache invalidate 太频繁
- `hits` 高但 case 还失败 → 不是数据问题，是 template 逻辑问题

### 6.2 看某个页面的 DB 数据

```sql
-- 看所有项目的最新数据
SELECT Project, PageKey, Category, PageUrl, CapturedAt,
       LEN(SnapshotJson) AS json_size,
       JSON_VALUE(SnapshotJson, '$.container') AS container
FROM AuditDomRecordEntity
WHERE CapturedAt = (
    SELECT MAX(CapturedAt) FROM AuditDomRecordEntity sub
    WHERE sub.Project = AuditDomRecordEntity.Project
      AND sub.PageKey = AuditDomRecordEntity.PageKey
      AND sub.Category = AuditDomRecordEntity.Category
)
ORDER BY Project, PageKey, Category;
```

### 6.3 强制刷新缓存

```python
# 在 Python shell 里（或写个临时 script）
from src.mcp_server.semantic_memory import invalidate
invalidate("flow", "task_edit")  # 清空 (flow, task_edit, *) 所有 category
# 60s TTL 也会自动过期，但 invalidate 立即生效
```

### 6.4 看注入的 sample_code 实际长什么样

case 失败时，MCP 日志里有 base64 编码的 sample_code。解码看 `__SEMANTIC_SNAPSHOT_JSON__` 是否注入成功：

```python
# decode_test.py
import base64
b64 = "日志中的base64字符串"
decoded = base64.b64decode(b64).decode('utf-8')
# 找 _semantic_snapshot = _json.loads('...') 这行
# 如果是 '{}' → SemanticMemory 返回了空（DB 没数据）
# 如果是 '{"container":".ant-form"}' → 注入成功
for line in decoded.split('\n'):
    if '_semantic_snapshot' in line:
        print(line)
```

## 7. 各场景的调试模板（基于 500 轮经验）

### 场景 A：fill input 失败 — 找不到输入框

```
日志：Timeout 30000ms exceeded - element is not visible
```

诊断路径：
1. 看 DB 是否有 form category 的 container 字段
2. 看 Priority 0 snapshot fast-path 是否命中（日志有 `return ("snapshot-form", _sf)` 吗？）
3. 如果 snapshot 命中但还失败 → 选择器在该页面失效 → 改 DB 或重跑 probe
4. 如果 snapshot 没命中 → 看 Priority 1-8 cascade 是否覆盖该 form 结构

### 场景 B：click button 失败 — strict mode violation

```
日志：strict mode violation: locator resolved to 3 elements
```

诊断路径：
1. **不是 DB 问题**，是 template 的选择器太宽泛
2. 改 template 的 button 定位逻辑，加 `.first` 或更精确的 selector
3. 或在 DB 的 form category 加 `button_primary` 字段，让 Priority 0 优先用精确选择器

### 场景 C：select dropdown 失败 — 下拉框选项找不到

```
日志：option "Active" not found in dropdown
```

诊断路径：
1. 看 DB 的 form category 是否有 `item_label` 字段（用于定位 form-item 容器）
2. 如果 DB 没数据，cascade 会走 `.ant-form-item-label` 硬编码 → 在某些自定义下拉上失效
3. 改 template 加新的 dropdown 定位 Priority（如 `.ant-select-selection-item`）

### 场景 D：verify text 失败 — 断言文本不对

```
日志：QA Low Risk switch is not OFF
```

诊断路径：
1. **不是 template 问题**，是测试数据或 case 步骤定义问题
2. 看 case 的 expected 值是否合理
3. 如果 expected 对但实际值不对 → 前一步骤没执行成功，看前一步日志

### 场景 E：navigate menu 超时 — 菜单找不到

```
日志：Timeout 15000ms exceeded - element is not visible (.el-submenu__title)
```

诊断路径：
1. 看 DB 的 page category 是否有 `sidebar` 字段（菜单容器选择器）
2. 如果没数据 → cascade 走 `.el-menu` / `.ant-menu` 硬编码
3. 如果有数据但选择器过时 → 改 DB 的 `sidebar` 字段值

### 场景 F：登录后第一次操作失败

```
日志：TargetClosedError / page.evaluate failed
```

诊断路径：
1. **不是 template 问题**，是浏览器/session 生命周期问题
2. 看 session_status MCP tool，确认 session 没 crash
3. 如果 crash 了 → 看 CrashDetect 日志，重启 MCP server

### 场景 G：并发已满 Active=N/3

```
日志：Active=N/3, waiting for slot
```

诊断路径：
1. **不是 template 问题**，是并发限制
2. 等当前 case 完成，或调整并发数配置

## 8. 何时必须改 Template（不可绕过）

| 场景 | 为什么必须改 template |
|------|----------------------|
| 新的 UI 框架（如 Ant Design 6.0 改了 class 命名） | cascade 里所有 `.ant-*` 选择器都失效 |
| 新的交互模式（如 virtualized table） | 现有 Priority 不覆盖，需要加 scroll-into-view 逻辑 |
| strict mode violation 普遍出现 | 选择器太宽泛，需要加 `.first` 或更精确的定位 |
| 新增 action 类型（如 drag_drop） | 现有模板没有这个 action 分支 |

## 9. 改 Template 的代码审查清单

改完 template 后，逐项确认：

- [ ] `python -m pytest tests/test_lmsl_p3_injector.py -v` 通过（ast.parse 无 SyntaxError）
- [ ] `python -m pytest tests/test_probes.py -v` 通过（现有逻辑不破坏）
- [ ] 新加的 Priority 有 `try/except` 包裹（不能让一个失败影响后续）
- [ ] 新加的 Priority 有 `timeout=1500`（不能无限等待）
- [ ] 新加的 Priority 返回值是 `(type_str, locator)` 元组（保持接口一致）
- [ ] 注释说明为什么加这个 Priority（关联到哪个 case 的失败日志）
- [ ] 重启 MCP server 后 `semantic_cache_stats` 能正常返回

## 10. 一句话总结

> **改 DB = 改数据（局部、可逆、低风险）**；
> **改 template = 改算法（全局、需测试、高风险）**；
> **优先改 DB，DB 救不了再改 template。**

---

*End of Guide — Status: Active*
