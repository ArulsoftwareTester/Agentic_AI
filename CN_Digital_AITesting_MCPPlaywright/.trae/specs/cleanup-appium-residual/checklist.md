# Checklist

## 源代码清理

### Task 1: 未使用 import

- [x] `appium_rest_client.py` 无未使用 import（pyflakes 0 warnings）
- [x] `appium_executor.py` 无未使用 import
- [x] `appium_manager.py` 无未使用 import
- [x] `app_adapter.py` 无未使用 import
- [x] `engine_self_healing_appium.py` 无未使用 import
- [x] `intent_models.py` 无未使用 import
- [x] 所有文件 py_compile 仍通过

### Task 2: appium_executor.py docstring 与注释

- [x] 无 `_DEFAULT_SCROLL_RECT` 拋留引用（含 docstring）
- [x] 新增 7 个 `_do_*` 函数 docstring 简洁清晰
- [x] `_capture_failure_artifacts` docstring 说明 best-effort 性质

### Task 3: appium_rest_client.py 重复 import / 内联 import

- [x] 无重复 import 行
- [x] 新增方法体内无内联 import（顶部已有）
- [x] `wait_for_element` / `element_screenshot` / `get_window_size` / `press_keycode` 签名清晰

### Task 4: 测试文件冗余 mock

- [x] 4 个测试文件无重复 fake client 定义（或合理提取公共 fixture）
- [x] 测试断言精简（无 `assert True` 这类无效断言）
- [x] 所有测试仍通过

## Schema 同步

### Task 5: intent_models.py

- [x] `ActionLiteral` 无重复成员（去重）
- [x] SchemaSyncTests 9 passed
- [x] `intent_hint.schema.json` 与 `intent_models.py` 一致

## 文档清理

### Task 6: appium-test-flow-reference.md

- [x] "自检"章节方法计数与正文清单一致（48 个）
- [x] "5 个 action" 已改为 "12 个 action"（或对应实际数字）
- [x] 无重复章节描述

### Task 7: appium-setup.md

- [x] §8 常见问题 2 条与正文无重复
- [x] iOS alert 配置说明一处即可（不重复）

## 全局自检

- [x] 所有源文件 py_compile 通过
- [x] 所有 `tests/appium_server/` 测试通过
- [x] SchemaSyncTests 通过
- [x] pyflakes 0 warnings
- [x] 未删除任何新增公开方法（API 资产保留）
- [x] 未修改 `action_codegen.py`（保留契约性 assert 分支）
