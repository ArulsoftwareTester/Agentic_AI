# Checklist

- [ ] 文档明确回答"platform 存在哪、为什么没有表结构调整"（既有 TSC nvarchar(max) JSON 列顶层键 + StartUrl 前缀兜底，零 DB 加列是设计决策）
- [ ] 三存储载体矩阵完整（TSC JSON 顶层键 / StartUrl app:// 前缀 / harness case JSON 顶层键），每载体含写入方、读取方、兜底关系、保护机制
- [ ] 保护机制均有代码证据：TestStepSaveMergeHelper P-Platform-Persist、WriteBackBLL PreservePlatformOnWriteBack + HasPlatformKey、统一 resolver（C# TestPlatformHelper / Python resolve_platform_value）
- [ ] 所有结论附文件:行号级引用
- [ ] 零源码改动（仅新增 1 个 docs 文件）
- [ ] 与既有 spec 结论一致（零 DB 加列决策可溯源到 adapt-appium-to-harness）
