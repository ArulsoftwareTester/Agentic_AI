# Tasks

- [x] Task 1: Phase1 C# 数据层——TestCaseDeviceConfigEntity + 幂等迁移 20260924120000（过滤唯一索引 WHERE BaseIsDelete=0）+ Service/BLL（全 virtual）+ TestCaseController 5 CRUD 端点 + 12 BLL 测试（偏差已校正：雪花 ID 非 IDENTITY、实体 [Table] 特性自动扫描）
- [x] Task 2: Phase3+5 Python——device_profile.py 白名单解析/DEVICE_PROFILE_KEYS 闭集 + appium_manager SlotLedger/双轨会话池/四层 caps merge（systemPort=8200+slot、wdaPort=8300+slot）+ precheck DB 直查分组探测（loader 依赖注入）+ 17 契约测试 + 8 precheck 测试
- [x] Task 3: Phase2 C# 下发——Engine BuildDeviceProfileAsync（StartUrl app:// 组装期覆盖）+ inputs["deviceProfile"] + StepExecutor InjectDeviceProfileIntoIntentJson（5 注入点，_testPlatform>0 双守卫）+ DeviceProfileContractTests 13 用例跨仓锁
- [x] Task 4: Phase4 Web——TestDeviceConfigConnectivity 端点（/status+/sessions 占用探测）+ /device-config 管理页（Settings 菜单组入口，三段式抽屉+连通性测试，原生按钮约束落实）
- [x] Task 5: 回归验收——build 0 Error、C# 235/0、Python appium 64/0、双 fake server 端到端路由测试补齐跑绿、走查 diff=0/覆盖优先级/并行安全全过、Web tsc 通过

# Task Dependencies
- Task 1 / 2 并行 → Task 3（依赖 1）、Task 4（依赖 1）→ Task 5
