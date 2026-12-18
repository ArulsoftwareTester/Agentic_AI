# Checklist

- [x] 设计文档覆盖四个环节（配置载体/下发通道/Python 消费/会话隔离），每处有勘测锚点（文件:行号，代理已 Read 源码核实）
- [x] 缺省链 diff=0：双轨设计——无 profile 走原时间戳键会话池与原 caps 逐字节保持；7 场景 diff=0 论证表 + 覆盖优先级矩阵（StartUrl > Role > 硬编码）
- [x] 并行安全：跨 Role 并行不冲突（(server_url, udid, platform) 池键 + per-key 并发=1 + SlotLedger 槽位端口分配）；同 Role 串行复用既有 LoginMutex
- [x] Precheck 扩展非阻塞（DB 直查 + server/udid 占用探测；不可达→skipped/environment_unavailable，不卡流水线）
- [x] 分阶段任务拆分（Phase1-5）含验收口径与 fake appium 多实例测试方案（双 fake server 不同端口 + udid 路由断言）；契约锁 DeviceProfileContractTests 跨仓互锁方案
