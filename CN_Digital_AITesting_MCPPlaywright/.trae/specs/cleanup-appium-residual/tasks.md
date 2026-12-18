# Tasks

## 阶段一：审计与清理

- [x] **Task 1**: 用 pyflakes/AST 扫描 6 个源文件的未使用 import
  - [x] SubTask 1.1: 安装/调用 `python -m pyflakes` 或用 `python -c "import ast; ..."` 扫描每个文件
  - [x] SubTask 1.2: 列出所有未使用 import，删除安全项（标准库先删，第三方不动）
  - [x] SubTask 1.3: py_compile 验证语法仍通过

- [x] **Task 2**: 审计 `appium_executor.py` docstring 与代码注释
  - [x] SubTask 2.1: grep `_DEFAULT_SCROLL_RECT` 在文件内的所有出现（含 docstring）
  - [x] SubTask 2.2: 删除仅历史说明性 docstring 引用（保留必要的 API 说明）
  - [x] SubTask 2.3: 检查新增 7 个 `_do_*` 函数 docstring 是否清晰无冗余

- [x] **Task 3**: 审计 `appium_rest_client.py` 是否有重复 import / 重复方法
  - [x] SubTask 3.1: grep `^import` / `^from` 检查是否有重复行
  - [x] SubTask 3.2: 检查 `wait_for_element` / `element_screenshot` 等新方法是否有内联 `import asyncio` / `import base64` / `import time`（应已提到顶部）
  - [x] SubTask 3.3: 如发现内联 import，删除（顶部已有）

- [x] **Task 4**: 审计 4 个测试文件的冗余 mock 定义
  - [x] SubTask 4.1: 检查 `test_dynamic_scroll_rect.py` / `test_session_retry.py` / `test_wait_for_element.py` / `test_failure_artifacts.py` 是否有重复 fake client 定义
  - [x] SubTask 4.2: 如有可提取的公共 fixture，仅在简单情况下合并；不强制做 conftest 重构

- [x] **Task 5**: 审计 `intent_models.py` 的 Literal 联合与 schema.json
  - [x] SubTask 5.1: 检查 `ActionLiteral` 是否有重复成员（去重）
  - [x] SubTask 5.2: 运行 `pytest tests/test_schema_sync.py` 确认 9 passed

- [x] **Task 6**: 同步 `docs/appium-test-flow-reference.md` 文档计数
  - [x] SubTask 6.1: grep 文档中所有数字（"41 个"、"48 个"等），与实际方法清单计数对照
  - [x] SubTask 6.2: 修正不一致的计数
  - [x] SubTask 6.3: 检查 "5 个 action" → "12 个 action" 等数字描述是否同步

- [x] **Task 7**: 审计 `docs/appium-setup.md` 是否有冗余描述
  - [x] SubTask 7.1: 检查 §8 常见问题新增的 2 条（iOS alert 处理 + Appium-Python-Client 不依赖声明）是否与正文有重复
  - [x] SubTask 7.2: 如有重复，合并到一处

## 阶段二：验收

- [x] **Task 8**: 全局自检
  - [x] SubTask 8.1: 所有源文件 py_compile 通过
  - [x] SubTask 8.2: 所有 appium_server 测试通过（pytest tests/appium_server/ -v）
  - [x] SubTask 8.3: SchemaSyncTests 通过
  - [x] SubTask 8.4: 无未使用 import（pyflakes 0 warnings）
  - [x] SubTask 8.5: 未删除任何新增公开方法（API 资产保留）

# Task Dependencies

- Task 1-7 可并行（每个独立文件或独立检查项）
- Task 8 依赖 Task 1-7 完成

# 并行化建议

- **Wave 1（并行）**：Task 1 / Task 2 / Task 3 / Task 4 / Task 5 / Task 6 / Task 7
- **Wave 2**：Task 8 全局自检
