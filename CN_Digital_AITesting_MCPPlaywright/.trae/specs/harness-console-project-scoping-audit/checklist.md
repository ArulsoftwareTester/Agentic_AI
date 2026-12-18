# Checklist

- [x] spec.md 记录了全部 6 类落库/存储点的审计结论（4 张 DB 表均含 ProjectId、CQ 文件按 slug 目录、前端 localStorage per-project）
- [x] spec.md 记录了 DealForce 存档验证证据（LoadInputs found=True、09:25 run fedd09292121、09:41 run 581d77a1a046）
- [x] HarnessConsole.tsx 的 load→save 幂等回写已修复（StrictMode 安全的 JSON 值快照，覆盖 load → prefill 全链路）
- [x] tsc --noEmit 零错误（退出码 0）
- [x] 浏览器验证：DealForce 与 Testing Coworker 两项目表单各自正确加载（回归）
- [x] 后端日志验证：LoadInputs 之后不再出现紧随的 SaveInputs（用户未编辑时；10:55:57 / 10:56:40 两次 Load 后无 Save）
- [x] 手动编辑验证：debounced SaveInputs 仍正常触发（11:00:56 / 11:01:13 两次编辑保存，保存路径不回归）
