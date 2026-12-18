# Checklist

## Stage 覆盖

- [ ] 17/17 stage（STAGE_ORDER 全量）每个有独立分析段落
- [ ] 每个 stage 有固定模板：职责与产物 / Web 实现 / Appium 现状 / 三分类结论
- [ ] stage 清单与 run_pipeline.py STAGE_ORDER（L1028-1046）一致

## 结论质量

- [ ] 每个三分类结论附代码证据（文件/方法级）
- [ ] 总体分层结论明确：数据/模型层、探测/执行层、交互层各自的统一可行性
- [ ] "可统一"stage 每项有落地建议（编排文件 + 平台参数 + 改造点）
- [ ] "不可统一"stage 每项有 Appium 替代方案与双轨边界
- [ ] 有强行统一的反模式风险提示

## 一致性

- [ ] 结论与既有 spec（add-appium-driver / audit-appium-flow-gaps / add-fake-appium-server-tests）无矛盾
- [ ] 零源码改动（仅新增 docs/web-vs-appium-unification-analysis.md）
