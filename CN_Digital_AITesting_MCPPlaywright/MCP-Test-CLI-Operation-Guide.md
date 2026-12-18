# MCP Test CLI 工具操作指南

## 一、产品概述

MCP Test CLI 是一款基于命令行的自动化测试执行工具，专为 CI/CD 集成场景设计，支持通过脚本或命令行触发批量测试用例执行，并生成标准化的测试报告。

### 核心价值

- **自动化执行**：通过命令行自动触发测试，无需人工干预
- **持续集成**：无缝集成 Azure DevOps Pipeline，实现代码提交后自动测试
- **报告生成**：自动生成 JUnit XML 格式报告，便于集成测试平台
- **状态追踪**：实时查询测试执行状态和结果

---

## 二、环境配置

### 2.1 配置信息

| 配置项 | 说明 | 示例值 |
|--------|------|--------|
| MCP_TEST_SERVER | API 服务地址 | http://159.27.51.86 |
| MCP_TEST_LOGIN_URL | 登录接口地址 | http://159.27.51.86 |
| MCP_TEST_WEB_UI_BASE_URL | Web UI 基础地址 | http://159.27.51.86:82 |
| MCP_TEST_API_KEY | API 密钥 | mcp_sk_xxx |
| MCP_TEST_PROJECT | 项目 ID | 852574561168793600 |

### 2.2 配置方式

**方式一：环境变量（推荐用于 CI/CD）**

```bash
export MCP_TEST_SERVER=http://159.27.51.86
export MCP_TEST_LOGIN_URL=http://159.27.51.86
export MCP_TEST_WEB_UI_BASE_URL=http://159.27.51.86:82
export MCP_TEST_API_KEY=mcp_sk_your_api_key
export MCP_TEST_PROJECT=852574561168793600
```

**方式二：配置文件（本地开发）**

```json
{
  "Server": "http://159.27.51.86",
  "ApiKey": "",
  "Project": "852574561168793600"
}
```

---

## 三、命令使用

### 3.1 认证登录

```bash
mcp-test auth login --server http://159.27.51.86 --username Intune --password 123456
```

**输出示例：**
```
>> Attempting login...
>> Server: http://159.27.51.86
>> Username: Intune
>> Password set: YES
>> Login successful!
```

### 3.2 查看项目列表

```bash
mcp-test projects
```

**输出示例：**
```
Available projects:
  - OneForma (ID: 852574561168793600)
```

### 3.3 查看模块列表

```bash
mcp-test modules --project 852574561168793600
```

### 3.4 查看测试套件

```bash
mcp-test suites --project 852574561168793600
```

### 3.5 触发测试执行

```bash
# 按模块执行
mcp-test run --project 852574561168793600 --module "Module1,Module2"

# 按套件执行
mcp-test run --project 852574561168793600 --suite 957267418101587968
```

**输出示例：**
```
? Batch run triggered successfully.
  Batch Run ID: 986715690075430912
  Total cases: 2
  Queued cases: 2
  Rejected cases: 0

Waiting for batch run to complete (timeout: 600s)...
```

### 3.6 查看测试状态

```bash
mcp-test status 986715690075430912
```

### 3.7 获取测试结果

```bash
mcp-test results 986715690075430912
```

### 3.8 生成测试报告

```bash
mcp-test report 986715690075430912 --format junit --output ./test-results
```

### 3.9 取消测试执行

```bash
mcp-test cancel 986715690075430912
```

### 3.10 触发手动测试（部署完成后）

```bash
mcp-test trigger --project 852574561168793600
```

---

## 四、CI/CD 集成流程

### 4.1 Azure DevOps Pipeline 配置

```yaml
variables:
  - name: MCP_TEST_SERVER
    value: 'http://159.27.51.86'
  - name: MCP_TEST_LOGIN_URL
    value: 'http://159.27.51.86'
  - name: MCP_TEST_WEB_UI_BASE_URL
    value: 'http://159.27.51.86:82'
  - name: MCP_TEST_API_KEY
    value: $(MCP_TEST_API_KEY)
  - name: MCP_TEST_PROJECT
    value: '852574561168793600'

stages:
  - stage: Deploy
    jobs:
      - job: Deploy
        steps:
          - script: |
              echo "部署应用到测试服务器..."
              # Web Deploy 发布命令

  - stage: Test
    dependsOn: Deploy
    jobs:
      - job: RunTests
        steps:
          - script: |
              echo "等待部署完成..."
              # 等待确认部署成功
              
              echo "运行测试..."
              mcp-test run --project $(MCP_TEST_PROJECT) --module "All"
            env:
              MCP_TEST_SERVER: $(MCP_TEST_SERVER)
              MCP_TEST_LOGIN_URL: $(MCP_TEST_LOGIN_URL)
              MCP_TEST_WEB_UI_BASE_URL: $(MCP_TEST_WEB_UI_BASE_URL)
              MCP_TEST_API_KEY: $(MCP_TEST_API_KEY)

          - task: PublishTestResults@2
            inputs:
              testResultsFormat: 'JUnit'
              testResultsFiles: '$(Build.SourcesDirectory)/test-results/*.xml'
```

### 4.2 完整流程说明

```
┌─────────────────────────────────────────────────────────────────┐
│                        完整执行流程                               │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  1. 代码提交                                                     │
│     │                                                            │
│     ▼                                                            │
│  2. Azure DevOps 触发构建                                         │
│     │                                                            │
│     ▼                                                            │
│  3. 编译代码 & 执行单元测试                                        │
│     │                                                            │
│     ▼                                                            │
│  4. Web Deploy 部署到测试服务器                                    │
│     │                                                            │
│     ▼                                                            │
│  5. 手动审批（可选）                                               │
│     │                                                            │
│     ▼                                                            │
│  6. 调用 /Cli/Trigger 接口通知服务有新版本                          │
│     │                                                            │
│     ▼                                                            │
│  7. MCP Test CLI 触发批量测试                                      │
│     │                                                            │
│     ▼                                                            │
│  8. 执行自动化测试用例                                             │
│     │                                                            │
│     ▼                                                            │
│  9. 生成 JUnit XML 报告                                           │
│     │                                                            │
│     ▼                                                            │
│ 10. 发布测试结果                                                   │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

---

## 五、报告查看

### 5.1 报告文件位置

测试完成后，报告文件位于配置的输出目录：

```
test-results/
├── TEST-986715690075430912.xml
└── summary.txt
```

### 5.2 报告内容

```xml
<?xml version="1.0" encoding="UTF-8"?>
<testsuite name="Batch Run #986715690075430912" tests="2" failures="0" errors="0">
  <testcase name="Check step1 Login" classname="Module1" time="45.2"/>
  <testcase name="Check step2 Dashboard" classname="Module1" time="32.1"/>
</testsuite>
```

### 5.3 查看测试详情

测试完成后，CLI 会输出所有可用的跳转链接：

```
═══════════════════════════════════════════════════════
  ? 测试执行完成！Batch Run ID: 986715690075430912
═══════════════════════════════════════════════════════

最终总结:
  - 测试用例总数: 2
  - 通过: 2
  - 失败: 0
  - 跳过: 0
  - 执行时间: 45秒

报告文件:
  - JUnit: ./test-results/TEST-986715690075430912.xml

链接列表:
  - 查看测试结果: http://159.27.51.86:82/suite/Detail/xxx?suiteId=xxx
```

---

## 六、常见问题

### Q1: 登录失败怎么办？

**检查项：**
1. 确认服务器地址是否正确
2. 确认用户名和密码是否有效
3. 确认 API 密钥是否正确配置

### Q2: 测试用例未找到？

**检查项：**
1. 确认项目 ID 是否正确
2. 确认模块/套件名称是否匹配
3. 确认测试用例是否已锁定（IsLockQuery=1）

### Q3: 批量测试触发成功但等待超时？

**检查项：**
1. 确认网络连接正常
2. 确认后端服务正常运行
3. 检查测试用例是否被其他进程占用

### Q4: 如何处理测试冲突？

当测试用例正在运行时，再次触发会返回冲突信息：
```
Rejected test cases:
  - 986023183733760000: Check step3 Resource Requirements
    Reason: This test case is currently running.
```

**解决方案：** 等待当前测试完成后再触发新测试。

---

## 七、联系方式

如遇问题，请联系技术支持团队。

---

*文档版本：v1.0*
*更新时间：2026-06-15*
