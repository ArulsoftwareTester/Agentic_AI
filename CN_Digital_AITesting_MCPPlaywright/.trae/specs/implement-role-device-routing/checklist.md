# Checklist

- [x] TestCaseDeviceConfig 表/迁移/CRUD 就绪，迁移幂等（OBJECT_ID/sys.indexes 包裹，过滤唯一索引）
- [x] device_profile 键集契约锁双侧（DeviceProfileContractTests 正则解析 device_profile.py DEVICE_PROFILE_KEYS ↔ C# DeviceProfileWireKeys，漂移即失败）
- [x] 配置 Role 后 App case 路由到 (server, udid)，caps 注入 udid/deviceName/systemPort 槽位；StartUrl app:// 覆盖 Role 默认 app（Engine:1212）；端到端双 fake server 测试断言通过
- [x] 无 profile 场景 diff=0（Engine 三重旁路/StepExecutor 双守卫/Python Track A 原路径逐字节，契约测试锁定）
- [x] 跨 Role 并行端口不冲突（SlotLedger FIFO 唯一分配+归还幂等；同 (server,udid) 并发=1 有测试）；precheck 不可达非阻塞 skipped
- [x] dotnet build 0 Error；C# 235/0（DeviceProfile+TestCaseDeviceConfig+TestPlatformHelper+IntentHintSchema+TestStepSaveMergeHelper）；Python 64/0；Web tsc + pnpm build 通过
