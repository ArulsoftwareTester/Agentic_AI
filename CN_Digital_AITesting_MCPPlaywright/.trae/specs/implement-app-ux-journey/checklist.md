# Checklist

- [x] Project Setting 弹窗可配置默认平台/Appium Server，保存后 DB AppSettingsJson 正确、重开回显（回显 try-catch 容错；条件保存 echo.existed||appChanged 才传，否则 null 走后端短路）
- [x] 三个创建入口（TestSuite/Site/McpTestSuite）均有平台下拉与联动占位符，Site/McpTestSuite 默认值继承项目配置（android→1、ios→3、未配置→回落 0）
- [x] 用例详情 API 透出 PlatformInt，详情页可查看/修改平台；未改平台保存传 0 → MapInputPlatformToKey(0)=null 不注入 → TSC 顶层 platform 键保留原值
- [x] 既有 Web 用例旅程 diff=0（DTO/实体新字段可空；抽屉字段并集无丢失——Site 版无独有字段；三入口旧路径 0 残留引用）
- [x] dotnet build 0 Error（209 测试全绿：TestPlatformHelper+IntentHintSchema+TestStepSaveMergeHelper）；tsc -b + pnpm build 通过
