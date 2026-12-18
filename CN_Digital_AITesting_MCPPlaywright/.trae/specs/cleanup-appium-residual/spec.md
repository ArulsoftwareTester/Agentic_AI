# Appium 残留清理 Spec

## Why

`audit-appium-flow-gaps` spec 在快速落地 11 个缺口修复时，可能引入了少量冗余：未使用 import、过时 docstring 残留、方法数清单不一致、测试文件中重复 mock 定义、spec 文档中重复说明等。本 spec 对所有新增/修改文件做一次清理，确保代码与文档保持精简且自洽。

## What Changes

- **审计** 11 个修改文件中的冗余项（不修改既有正确逻辑）
- **删除** 未使用 import / 死代码 / 过时注释 / 重复 mock 定义
- **统一** 文档中方法计数（41→48 等）
- **不引入** 新功能、不改 API 签名、不动 IntentHintSchema Literal 联合（除非发现明显不一致）

## Impact

### Affected specs
- `audit-appium-flow-gaps`（清理其落地产物）
- `appium-test-flow-reference`（同步文档计数）

### Affected code
- `src/appium_server/appium_rest_client.py`
- `src/appium_server/appium_executor.py`
- `src/appium_server/appium_manager.py`
- `src/appium_server/app_adapter.py`
- `src/appium_server/engine_self_healing_appium.py`
- `src/mcp_server/intent_models.py`
- `tests/appium_server/test_dynamic_scroll_rect.py`
- `tests/appium_server/test_session_retry.py`
- `tests/appium_server/test_wait_for_element.py`
- `tests/appium_server/test_failure_artifacts.py`
- `docs/appium-test-flow-reference.md`
- `docs/appium-setup.md`

## ADDED Requirements

### Requirement: Appium 残留清理

系统 SHALL 对 `audit-appium-flow-gaps` spec 修改的 11 个文件做冗余审计，删除未使用 import / 死代码 / 过时注释，同步文档计数。

#### Scenario: 清理未使用 import
- **WHEN** sub-agent 用 pyflakes 或 AST 扫描发现 `appium_rest_client.py` / `appium_executor.py` 等文件有未使用 import
- **THEN** 删除该 import，py_compile 仍通过

#### Scenario: 同步文档方法计数
- **WHEN** `appium-test-flow-reference.md` 中"自检"章节仍写"41 个方法"但实际已 48 个
- **THEN** 修正为 48，与正文方法清单计数一致

#### Scenario: 保留所有公开 API
- **WHEN** 清理过程中发现某个新增方法"似乎未被调用"
- **THEN** **不删除该方法**（属于公开 API 资产），仅在报告里列出可疑未用项

## MODIFIED Requirements

无

## REMOVED Requirements

无
