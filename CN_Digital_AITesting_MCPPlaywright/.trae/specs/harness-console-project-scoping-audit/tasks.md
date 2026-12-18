# Tasks

- [x] Task 1: 修复 load→save 幂等回写（HarnessConsole.tsx gate 时序）
  - [x] SubTask 1.1: 定位 `loadingFromDbRef` gate 的交互点，确定改法（初版：对象身份快照；实测被 React StrictMode updater 双调用破坏，浏览器复现取证后改为 StrictMode 安全的 JSON 值快照 + `inputsLoadVersion` 计数 + 声明顺序保证的快照 effect）
  - [x] SubTask 1.2: 实施修改（保持用户主动编辑仍触发 save 的既有行为不变）
  - [x] SubTask 1.3: `npx tsc --noEmit` 编译零错误（退出码 0）
- [x] Task 2: 浏览器 + 日志验证
  - [x] SubTask 2.1: 浏览器访问 `/harness-console?project=1013446403617202176`（DealForce）与 `?project=1001196378115809280`（Testing Coworker），确认表单各自正确加载（TC: `D:\EDGE\AI\codenew` + `http://localhost:5173/`；DF: `C:\MCPPlayWright\DealForce` + dealforce-test URL）
  - [x] SubTask 2.2: 检查后端日志：LoadInputs 之后不再出现紧随的 SaveInputs（10:55:57 TC / 10:56:40 DF 两次 Load 后均无 Save；修复前 09:51 / 09:57（×2）/ 10:45（×3）均有 ~1.2s 配对）
  - [x] SubTask 2.3: 在 DealForce 页面手动编辑 App URL 字段（追加/复原 "z"），确认 debounced SaveInputs 仍正常触发（11:00:56 / 11:01:13 两次 SaveInputs，后端日志证据）

# Task Dependencies
- Task 2 依赖 Task 1
