# Tasks

- [x] Task 1: 撰写 `docs/appium-device-routing-by-role-design.md`
  - [x] SubTask 1.1: 数据模型与管理界面（TestCaseDeviceConfig 过滤唯一索引/幂等迁移/5 CRUD API/独立配置页布局）
  - [x] SubTask 1.2: C# 下发通道（BuildDeviceProfileAsync 组装 + inputs["deviceProfile"] + intent device_profile 注入，含 StartUrl app:// case 级覆盖在 Engine 组装期完成）
  - [x] SubTask 1.3: Python 消费（白名单解析/四层 caps merge/双轨会话池 + SlotLedger 端口槽位）
  - [x] SubTask 1.4: 缺省链 diff=0 论证（7 场景逐行表）+ Precheck 扩展（DB 直查 loader 注入）+ 覆盖优先级矩阵
- [x] Task 2: 设计评审要素
  - [x] SubTask 2.1: 并行安全分析（6 组合矩阵、systemPort=8200+slot / wdaPort=8300+slot 区间不相交、同 Role 串行复用 LoginMutex 不新增排队）
  - [x] SubTask 2.2: Phase1-5 分阶段拆分与验收口径 + fake appium 双实例测试方案

# Task Dependencies
- Task 1 → Task 2（串行，同一文档内章节）
