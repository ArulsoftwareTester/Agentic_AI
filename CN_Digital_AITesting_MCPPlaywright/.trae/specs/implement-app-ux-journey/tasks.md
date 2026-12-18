# Tasks

- [x] Task 1: P0-2 WebApi 项目级 App 配置链路（Entity 列 + EF 迁移 + DTO + Controller + Service + 查询透出）——AppSettingsJson nvarchar(max) 可空 + 幂等迁移 20260924000000 + DTO/Controller null 短路；查询经 ProjectEntity 直出
- [x] Task 2: P0-1 Web 抽屉共享化——实际 3 份副本（McpTestSuite 版与 Site 版逐字节相同）收敛为 src/components/CreateTestCaseDrawer/index.tsx，常量入 src/constants.ts（TEST_PLATFORM/platformOptions），三入口切换，旧目录删除
- [x] Task 3: P1-1 WebApi 用例详情 API 透出解析后 platform int——TestCaseModel.PlatformInt + GetTestcase 赋值 ResolveFromEntity（0-2 路由语义）
- [x] Task 4: P0-3 + P0-4 Web 弹窗 App 配置区（appPlatform/appiumServerUrl，回显容错 + 条件保存 null 短路）+ 创建默认值继承（useProjectDefaultPlatform hook，三入口传 defaultPlatform）
- [x] Task 5: P1-2 Web 详情页平台查看/修改——TestCaseInfoSection 平台 Select（主方案，复用既有 saveTestCaseSteps 链路）+ useRunMonitor toInputPlatform 映射（1→1、2→3、0→0）
- [x] Task 6: 回归验证——build 0 Error、C# 209/0、tsc -b 通过、走查四项全过（无残留引用/diff=0 三点/语义映射/迁移幂等）

# Task Dependencies
- Task 1 / 2 / 3 并行 → Task 4（依赖 1+2）、Task 5（依赖 3）→ Task 6
