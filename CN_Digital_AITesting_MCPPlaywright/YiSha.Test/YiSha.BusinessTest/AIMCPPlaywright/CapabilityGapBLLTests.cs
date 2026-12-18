using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using FluentAssertions;
using Moq;
using NUnit.Framework;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util.Model;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// CapabilityGapBLL 单元测试 — P3 BuilderFailure + 阈值告警。
    ///
    /// 覆盖点：
    ///   - ReportBuilderFailureAsync 上报后 count 累加
    ///   - 阈值未达（count &lt; 3）不触发告警
    ///   - 阈值达成（count &gt;= 3）触发告警
    ///   - GetThresholdAlertsAsync 只返回 BuilderFailure 类型且 count &gt;= threshold
    ///   - NoBuilder 与 BuilderFailure 分开聚合（不同 GapType）
    /// </summary>
    [TestFixture]
    public class CapabilityGapBLLTests
    {
        private Mock<CapabilityGapService> _serviceMock;
        private CapabilityGapBLL _bll;
        private List<CapabilityGapEntity> _storage;

        [SetUp]
        public void Setup()
        {
            _storage = new List<CapabilityGapEntity>();
            _serviceMock = new Mock<CapabilityGapService>();

            /* UpsertAsync: 简化实现，按 (Context, Action, GapType, ErrorPattern) 聚合 count */
            _serviceMock
                .Setup(s => s.UpsertAsync(It.IsAny<CapabilityGapEntity>()))
                .Returns<CapabilityGapEntity>(entity =>
                {
                    var exists = _storage.Find(e =>
                        e.Context == entity.Context
                        && e.Action == entity.Action
                        && e.GapType == entity.GapType
                        && e.ErrorPattern == entity.ErrorPattern);
                    if (exists != null)
                    {
                        exists.OccurrenceCount++;
                        return Task.FromResult(false);
                    }
                    entity.OccurrenceCount = 1;
                    _storage.Add(entity);
                    return Task.FromResult(true);
                });

            /* GetListAsync: 返回 storage 中的记录 */
            _serviceMock
                .Setup(s => s.GetListAsync(It.IsAny<string>(), It.IsAny<string>()))
                .Returns<string, string>((project, status) => Task.FromResult(new List<CapabilityGapEntity>(_storage)));

            /* 通过 internal 构造函数注入 mock service */
            _bll = new CapabilityGapBLL(_serviceMock.Object);
        }

        [Test]
        public async Task ReportBuilderFailureAsync_ShouldSetGapTypeToBuilderFailure()
        {
            /* 验证：上报时 GapType 必须设为 2 (BuilderFailure) */
            await _bll.ReportBuilderFailureAsync(
                project: "pid_1", context: "flow_modal", action: "verify",
                targetType: "radio", errorPattern: "Expected text not found",
                rootCauseCode: "ASSERTION_FAILED", runGuid: "rg-1");

            _storage.Should().ContainSingle(e =>
                e.GapType == 2
                && e.Context == "flow_modal"
                && e.Action == "verify"
                && e.ErrorPattern == "Expected text not found"
                && e.RootCauseCode == "ASSERTION_FAILED");
        }

        [Test]
        public async Task ReportBuilderFailureAsync_BelowThreshold_ShouldNotAlert()
        {
            /* 场景：上报 2 次（< threshold=3），不应触发告警 */
            for (int i = 0; i < 2; i++)
            {
                var result = await _bll.ReportBuilderFailureAsync(
                    project: "pid_1", context: "flow_form", action: "fill",
                    targetType: "input", errorPattern: "Input not visible",
                    rootCauseCode: "ELEMENT_NOT_FOUND", runGuid: "rg-1");
                result.Data.Should().BeFalse($"第 {i + 1} 次上报未达阈值 3");
            }
        }

        [Test]
        public async Task ReportBuilderFailureAsync_AtThreshold_ShouldAlert()
        {
            /* 场景：上报 3 次（= threshold=3），应触发告警，Data=true */
            TData<bool> result = null;
            for (int i = 0; i < 3; i++)
            {
                result = await _bll.ReportBuilderFailureAsync(
                    project: "pid_1", context: "flow_table", action: "click",
                    targetType: "button", errorPattern: "Click intercepted",
                    rootCauseCode: "STRICT_MODE", runGuid: "rg-1");
            }

            result.Tag.Should().Be(1, "Tag=1 表示正常执行");
            result.Data.Should().BeTrue("count=3 >= threshold=3 应触发告警");
            result.Message.Should().Contain("ALERT", "告警消息应包含 ALERT 前缀");
        }

        [Test]
        public async Task GetThresholdAlertsAsync_ShouldOnlyReturnBuilderFailureAboveThreshold()
        {
            /* 场景：1 条 NoBuilder（count=5）+ 1 条 BuilderFailure（count=5）+ 1 条 BuilderFailure（count=1）
             * 阈值=3，应只返回 BuilderFailure count=5 那条 */
            _storage.Add(new CapabilityGapEntity
            {
                Project = "pid_1", Context = "ctx_a", Action = "act_a",
                GapType = 1, ErrorPattern = "no builder", OccurrenceCount = 5, Status = "open"
            });
            _storage.Add(new CapabilityGapEntity
            {
                Project = "pid_1", Context = "ctx_b", Action = "act_b",
                GapType = 2, ErrorPattern = "fail pattern", OccurrenceCount = 5, Status = "open"
            });
            _storage.Add(new CapabilityGapEntity
            {
                Project = "pid_1", Context = "ctx_c", Action = "act_c",
                GapType = 2, ErrorPattern = "rare pattern", OccurrenceCount = 1, Status = "open"
            });

            var result = await _bll.GetThresholdAlertsAsync("pid_1", threshold: 3);

            result.Data.Should().HaveCount(1, "只有 1 条 BuilderFailure count=5 >= 3");
            result.Data[0].GapType.Should().Be(2, "应为 BuilderFailure 类型");
            result.Data[0].OccurrenceCount.Should().Be(5);
        }

        [Test]
        public async Task ReportBuilderFailureAsync_DifferentErrorPatterns_ShouldAggregateSeparately()
        {
            /* 验证：相同 (Context, Action) 但不同 ErrorPattern 应分开聚合 */
            await _bll.ReportBuilderFailureAsync("pid_1", "ctx", "act", "btn",
                "Pattern A", "TIMEOUT", "rg-1");
            await _bll.ReportBuilderFailureAsync("pid_1", "ctx", "act", "btn",
                "Pattern B", "STRICT_MODE", "rg-1");

            _storage.Should().HaveCount(2, "不同 ErrorPattern 应分开聚合");
            _storage.Should().Contain(e => e.ErrorPattern == "Pattern A" && e.OccurrenceCount == 1);
            _storage.Should().Contain(e => e.ErrorPattern == "Pattern B" && e.OccurrenceCount == 1);
        }

        [Test]
        public async Task ReportBuilderFailureAsync_NullOrEmptyContext_ShouldReturnTag0()
        {
            /* 边界：Context 为空应拒绝 */
            var result = await _bll.ReportBuilderFailureAsync(
                "pid_1", "", "act", "btn", "err", "TIMEOUT", "rg-1");

            result.Tag.Should().Be(0, "Context 为空应返回 Tag=0");
            result.Message.Should().Contain("不能为空");
        }

        // ============================================================
        // P1a-BatchResolve: 批量标记已解决
        // ============================================================

        [Test]
        public async Task ResolveBatchAsync_NoFilters_ShouldReject()
        {
            /* 安全护栏：所有过滤条件为空时应拒绝，防止清空全部 */
            var result = await _bll.ResolveBatchAsync(
                project: null, context: null, action: null, errorPattern: null, gapType: 0);

            result.Tag.Should().Be(0, "无过滤条件应返回 Tag=0");
            result.Message.Should().Contain("至少需要 1 个过滤条件");
        }

        [Test]
        public async Task ResolveBatchAsync_WithProjectFilter_ShouldResolveAllMatching()
        {
            /* 场景：3 条记录（2 条 project=pid_1 open, 1 条 project=pid_2 open），
             * 按 project=pid_1 批量 resolve，应影响 2 条 */
            _storage.Add(new CapabilityGapEntity { Project = "pid_1", Context = "c1", Action = "a1", GapType = 2, Status = "open", ErrorPattern = "e1" });
            _storage.Add(new CapabilityGapEntity { Project = "pid_1", Context = "c2", Action = "a2", GapType = 2, Status = "open", ErrorPattern = "e2" });
            _storage.Add(new CapabilityGapEntity { Project = "pid_2", Context = "c3", Action = "a3", GapType = 2, Status = "open", ErrorPattern = "e3" });

            /* Mock ResolveBatchAsync: 按 (project, context, action, errorPattern, gapType) 过滤并标记 resolved */
            _serviceMock
                .Setup(s => s.ResolveBatchAsync(It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<string>(), It.IsAny<string>(), It.IsAny<int>(),
                    It.IsAny<string>(), It.IsAny<string>()))
                .Returns<string, string, string, string, int, string, string>((project, context, action, errorPattern, gapType, resolvedBy, resolvedRunGuid) =>
                {
                    int affected = 0;
                    foreach (var e in _storage)
                    {
                        if (e.Status != "open") continue;
                        if (!string.IsNullOrEmpty(project) && e.Project != project) continue;
                        if (!string.IsNullOrEmpty(context) && e.Context != context) continue;
                        if (!string.IsNullOrEmpty(action) && e.Action != action) continue;
                        if (!string.IsNullOrEmpty(errorPattern) && e.ErrorPattern != errorPattern) continue;
                        if (gapType > 0 && e.GapType != gapType) continue;
                        e.Status = "resolved";
                        affected++;
                    }
                    return Task.FromResult(affected);
                });

            var result = await _bll.ResolveBatchAsync(project: "pid_1");

            result.Tag.Should().Be(1, "成功执行应返回 Tag=1");
            result.Data.Should().Be(2, "应 resolve 2 条 pid_1 的记录");
            _storage.Count(e => e.Status == "resolved" && e.Project == "pid_1").Should().Be(2);
            _storage.Count(e => e.Status == "open" && e.Project == "pid_2").Should().Be(1, "pid_2 不应受影响");
        }

        [Test]
        public async Task ResolveBatchAsync_WithGapTypeFilter_ShouldOnlyResolveMatchingType()
        {
            /* 场景：1 条 NoBuilder (GapType=1) + 1 条 BuilderFailure (GapType=2)，都同 project
             * 按 project + gapType=2 批量 resolve，应只影响 BuilderFailure 那条 */
            _storage.Add(new CapabilityGapEntity { Project = "pid_1", Context = "c1", Action = "a1", GapType = 1, Status = "open", ErrorPattern = "no_builder" });
            _storage.Add(new CapabilityGapEntity { Project = "pid_1", Context = "c2", Action = "a2", GapType = 2, Status = "open", ErrorPattern = "fail" });

            _serviceMock
                .Setup(s => s.ResolveBatchAsync(It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<string>(), It.IsAny<string>(), It.IsAny<int>(),
                    It.IsAny<string>(), It.IsAny<string>()))
                .Returns<string, string, string, string, int, string, string>((project, context, action, errorPattern, gapType, resolvedBy, resolvedRunGuid) =>
                {
                    int affected = 0;
                    foreach (var e in _storage)
                    {
                        if (e.Status != "open") continue;
                        if (!string.IsNullOrEmpty(project) && e.Project != project) continue;
                        if (gapType > 0 && e.GapType != gapType) continue;
                        e.Status = "resolved";
                        affected++;
                    }
                    return Task.FromResult(affected);
                });

            var result = await _bll.ResolveBatchAsync(project: "pid_1", gapType: 2);

            result.Tag.Should().Be(1);
            result.Data.Should().Be(1, "只应 resolve 1 条 BuilderFailure");
            _storage.Find(e => e.GapType == 1).Status.Should().Be("open", "NoBuilder 不应受影响");
            _storage.Find(e => e.GapType == 2).Status.Should().Be("resolved");
        }

        [Test]
        public async Task ResolveBatchAsync_GapTypeOnly_ShouldPassGuard()
        {
            /* 安全护栏：仅 gapType>0 也应通过（因为 gapType 是有效过滤条件） */
            _serviceMock
                .Setup(s => s.ResolveBatchAsync(It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<string>(), It.IsAny<string>(), It.IsAny<int>(),
                    It.IsAny<string>(), It.IsAny<string>()))
                .Returns<string, string, string, string, int, string, string>((p, c, a, e, g, rb, rg) => Task.FromResult(0));

            var result = await _bll.ResolveBatchAsync(gapType: 2);

            result.Tag.Should().Be(1, "gapType=2 应通过安全护栏");
        }

        [Test]
        public async Task ResolveBatchAsync_ByErrorPattern_ShouldResolveExactMatch()
        {
            /* 场景：2 条同 (project, context, action) 但不同 errorPattern
             * 按 errorPattern 精确匹配，只 resolve 1 条 */
            _storage.Add(new CapabilityGapEntity { Project = "pid_1", Context = "form", Action = "fill", GapType = 2, Status = "open", ErrorPattern = "Timeout 5000ms" });
            _storage.Add(new CapabilityGapEntity { Project = "pid_1", Context = "form", Action = "fill", GapType = 2, Status = "open", ErrorPattern = "Element not visible" });

            _serviceMock
                .Setup(s => s.ResolveBatchAsync(It.IsAny<string>(), It.IsAny<string>(),
                    It.IsAny<string>(), It.IsAny<string>(), It.IsAny<int>(),
                    It.IsAny<string>(), It.IsAny<string>()))
                .Returns<string, string, string, string, int, string, string>((project, context, action, errorPattern, gapType, resolvedBy, resolvedRunGuid) =>
                {
                    int affected = 0;
                    foreach (var e in _storage)
                    {
                        if (e.Status != "open") continue;
                        if (!string.IsNullOrEmpty(errorPattern) && e.ErrorPattern != errorPattern) continue;
                        e.Status = "resolved";
                        affected++;
                    }
                    return Task.FromResult(affected);
                });

            var result = await _bll.ResolveBatchAsync(errorPattern: "Timeout 5000ms");

            result.Data.Should().Be(1, "只应 resolve 1 条 errorPattern 精确匹配的记录");
        }

        // ============================================================
        // P8-DiagRich: 诊断快照字段（FailedScript / PageUrl / DomSummary）
        // ============================================================

        [Test]
        public async Task ReportBuilderFailureAsync_WithDiagFields_ShouldPersistToEntity()
        {
            /* 验证：传入 P8-DiagRich 三个诊断字段后，entity 应正确写入 */
            var failedScript = "await page.wait_for_load_state('load', timeout=30000)";
            var pageUrl = "https://ch-stg-web.oneforma2.com/webapp/pm/dashboardPage";
            var domSummary = "container=modal strategy=role target=<button class='ofmain-btn'>";

            await _bll.ReportBuilderFailureAsync(
                project: "oneforma", context: "menu", action: "click",
                targetType: "menu_item", errorPattern: "Timeout 30000ms exceeded",
                rootCauseCode: "TIMEOUT", runGuid: "rg-diag",
                failedScript: failedScript, pageUrl: pageUrl, domSummary: domSummary);

            _storage.Should().ContainSingle(e =>
                e.FailedScript == failedScript
                && e.PageUrl == pageUrl
                && e.DomSummary == domSummary
                && e.RunGuid == "rg-diag");
        }

        [Test]
        public async Task ReportBuilderFailureAsync_NullDiagFields_ShouldNotBreak()
        {
            /* 边界：不传诊断字段（旧调用方兼容）应正常工作，三字段为 null */
            await _bll.ReportBuilderFailureAsync(
                project: "pid_1", context: "form", action: "fill",
                targetType: "input", errorPattern: "err", rootCauseCode: "FAIL",
                runGuid: "rg-1");

            _storage.Should().ContainSingle(e =>
                e.FailedScript == null
                && e.PageUrl == null
                && e.DomSummary == null);
        }

        [Test]
        public void CapabilityGapEntity_DiagFields_ShouldBeNullableStrings()
        {
            /* 类型契约：P8-DiagRich 三字段应为可空 string，默认 null（不破坏旧记录） */
            var entity = new CapabilityGapEntity();

            entity.FailedScript.Should().BeNull();
            entity.PageUrl.Should().BeNull();
            entity.DomSummary.Should().BeNull();

            /* 可赋值长字符串（脚本内容可达 2000 字符） */
            entity.FailedScript = new string('a', 2000);
            entity.PageUrl = "https://example.com/long/path/with/many/segments";
            entity.DomSummary = "container=form strategy=role buttons=[] menus=[]";
            entity.FailedScript.Length.Should().Be(2000);
        }

        /// <summary>
        /// P2.1-AutoHealLoop: GapType=0 (AutoHealPattern) 必须被 UpsertAsync 保留，
        /// 不能被强制改为默认值 1 (NoBuilder)。
        ///
        /// 场景：MCP AutoHealer 每次触发上报 GapType=0，需要 (Project, Context, Action, GapType=0, ErrorPattern) 聚合 key。
        /// 若 GapType=0 被改为 1，会与 NoBuilder 记录混淆，无法区分"AutoHeal 反复触发"和"无 builder"。
        /// </summary>
        [Test]
        public async Task UpsertAsync_WithGapTypeZero_AutoHealPattern_ShouldPreserveGapType()
        {
            /* Setup：mock 一个真实聚合行为（同 key 累加 count） */
            var storage = new List<CapabilityGapEntity>();
            _serviceMock
                .Setup(s => s.UpsertAsync(It.IsAny<CapabilityGapEntity>()))
                .Returns<CapabilityGapEntity>(entity =>
                {
                    /* 模拟 CapabilityGapService.UpsertAsync 的 gapType 保留逻辑 */
                    int gapType = entity.GapType < 0 ? 1 : entity.GapType;
                    var exists = storage.Find(e =>
                        e.Project == entity.Project
                        && e.Context == entity.Context
                        && e.Action == entity.Action
                        && e.GapType == gapType
                        && e.ErrorPattern == (entity.ErrorPattern ?? ""));
                    if (exists != null)
                    {
                        exists.OccurrenceCount++;
                        return Task.FromResult(false);
                    }
                    entity.GapType = gapType;
                    entity.OccurrenceCount = 1;
                    storage.Add(entity);
                    return Task.FromResult(true);
                });

            /* Act：上报 GapType=0 (AutoHealPattern) 3 次（达到阈值，提示开发者补 builder） */
            for (int i = 0; i < 3; i++)
            {
                var entity = new CapabilityGapEntity
                {
                    Project = "flow",
                    Context = "button",
                    Action = "PSA PID",
                    GapType = 0,  /* AutoHealPattern */
                    ErrorPattern = "strategy_generated",
                    TargetType = "autoheal_pattern",
                    RootCauseCode = "AUTOHEAL_PATTERN",
                    IntentSnippet = "PSA PID select",
                    Status = "open"
                };
                await _bll.UpsertAsync(entity);
            }

            /* Assert：仅 1 条聚合记录，GapType=0 保留，count=3 */
            storage.Should().ContainSingle(e =>
                e.GapType == 0
                && e.Context == "button"
                && e.Action == "PSA PID"
                && e.ErrorPattern == "strategy_generated"
                && e.OccurrenceCount == 3,
                "GapType=0 (AutoHealPattern) 必须保留并按 (Project,Context,Action,GapType,ErrorPattern) 聚合");
        }

        // ============================================================
        // P1: GetAuditClueForPromptAsync — 跨 case 复用失败教训
        // ============================================================

        /// <summary>
        /// 辅助：在 mock service 上配置 GetForPromptAsync 的内存实现。
        /// 按 (project, context?, errorPattern?) 过滤 _storage，返回 GapType ∈ {0,2} 且 Status=open 的记录。
        /// </summary>
        private void SetupGetForPromptMock()
        {
            _serviceMock
                .Setup(s => s.GetForPromptAsync(It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(), It.IsAny<int>()))
                .Returns<string, string, string, int>((project, context, errorPattern, topN) =>
                {
                    var q = _storage.Where(e =>
                        e.Project == project
                        && e.Status == "open"
                        && (e.GapType == 0 || e.GapType == 2));
                    if (!string.IsNullOrEmpty(context))
                        q = q.Where(e => e.Context == context);
                    if (!string.IsNullOrEmpty(errorPattern))
                        q = q.Where(e => e.ErrorPattern == errorPattern);
                    return Task.FromResult(q.OrderByDescending(e => e.OccurrenceCount).Take(topN).ToList());
                });
        }

        [Test]
        public async Task GetAuditClueForPromptAsync_EmptyProject_ShouldReturnEmpty()
        {
            /* 边界：project 为空应返回空字符串，不查 service */
            var result = await _bll.GetAuditClueForPromptAsync(project: "");
            result.Should().BeEmpty();
            _serviceMock.Verify(s => s.GetForPromptAsync(It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(), It.IsAny<int>()), Times.Never);
        }

        [Test]
        public async Task GetAuditClueForPromptAsync_NoGaps_ShouldReturnEmpty()
        {
            /* 无 Gap 数据应返回空字符串 */
            SetupGetForPromptMock();
            var result = await _bll.GetAuditClueForPromptAsync("pid_1");
            result.Should().BeEmpty();
        }

        [Test]
        public async Task GetAuditClueForPromptAsync_WithGaps_ShouldFormatAsAuditClue()
        {
            /* 验证格式：[context=xxx, action=yyy] errorPattern (count=N) */
            SetupGetForPromptMock();
            _storage.Add(new CapabilityGapEntity
            {
                Project = "pid_1", Context = "form", Action = "fill",
                GapType = 2, ErrorPattern = "Timeout 5000ms", OccurrenceCount = 3, Status = "open"
            });

            var result = await _bll.GetAuditClueForPromptAsync("pid_1");

            result.Should().Contain("[context=form, action=fill]");
            result.Should().Contain("Timeout 5000ms");
            result.Should().Contain("(count=3)");
        }

        [Test]
        public async Task GetAuditClueForPromptAsync_MultipleGaps_ShouldJoinWithNewline()
        {
            /* 多条 Gap 应以换行分隔 */
            SetupGetForPromptMock();
            _storage.Add(new CapabilityGapEntity
            {
                Project = "pid_1", Context = "form", Action = "fill",
                GapType = 2, ErrorPattern = "Pattern A", OccurrenceCount = 2, Status = "open"
            });
            _storage.Add(new CapabilityGapEntity
            {
                Project = "pid_1", Context = "table", Action = "click",
                GapType = 0, ErrorPattern = "Pattern B", OccurrenceCount = 5, Status = "open"
            });

            var result = await _bll.GetAuditClueForPromptAsync("pid_1");

            result.Should().Contain("Pattern A");
            result.Should().Contain("Pattern B");
            result.Should().Contain("\n", "多条记录应以换行分隔");
        }

        [Test]
        public async Task GetAuditClueForPromptAsync_TopN_ShouldLimitReturnedCount()
        {
            /* topN=2 应只返回 2 条（按 OccurrenceCount 降序） */
            SetupGetForPromptMock();
            _storage.Add(new CapabilityGapEntity { Project = "pid_1", Context = "c1", Action = "a1", GapType = 2, ErrorPattern = "p1", OccurrenceCount = 1, Status = "open" });
            _storage.Add(new CapabilityGapEntity { Project = "pid_1", Context = "c2", Action = "a2", GapType = 2, ErrorPattern = "p2", OccurrenceCount = 10, Status = "open" });
            _storage.Add(new CapabilityGapEntity { Project = "pid_1", Context = "c3", Action = "a3", GapType = 0, ErrorPattern = "p3", OccurrenceCount = 5, Status = "open" });

            var result = await _bll.GetAuditClueForPromptAsync("pid_1", topN: 2);

            result.Should().Contain("p2", "count=10 排第一");
            result.Should().Contain("p3", "count=5 排第二");
            result.Should().NotContain("p1", "count=1 被 topN=2 排除");
        }

        [Test]
        public async Task GetAuditClueForPromptAsync_LongLine_ShouldTruncateAt500Chars()
        {
            /* 单行超 500 字符应截断 */
            SetupGetForPromptMock();
            var longError = new string('x', 600);
            _storage.Add(new CapabilityGapEntity
            {
                Project = "pid_1", Context = "ctx", Action = "act",
                GapType = 2, ErrorPattern = longError, OccurrenceCount = 1, Status = "open"
            });

            var result = await _bll.GetAuditClueForPromptAsync("pid_1");

            var lines = result.Split('\n');
            lines.Should().HaveCount(1);
            lines[0].Length.Should().BeLessOrEqualTo(500, "单条 Gap 不应超过 500 字符");
            lines[0].Should().EndWith("...");
        }

        [Test]
        public async Task GetAuditClueForPromptAsync_ServiceThrows_ShouldReturnEmpty()
        {
            /* service 抛异常应被吞掉，返回空字符串 */
            _serviceMock
                .Setup(s => s.GetForPromptAsync(It.IsAny<string>(), It.IsAny<string>(), It.IsAny<string>(), It.IsAny<int>()))
                .ThrowsAsync(new System.Exception("db down"));

            var result = await _bll.GetAuditClueForPromptAsync("pid_1");
            result.Should().BeEmpty("异常应被吞掉");
        }

        [Test]
        public async Task GetAuditClueForPromptAsync_OnlyAutoHealAndBuilderFailureIncluded()
        {
            /* GapType=1 (NoBuilder) 不应被包含 */
            SetupGetForPromptMock();
            _storage.Add(new CapabilityGapEntity { Project = "pid_1", Context = "c1", Action = "a1", GapType = 0, ErrorPattern = "autoheal", OccurrenceCount = 1, Status = "open" });
            _storage.Add(new CapabilityGapEntity { Project = "pid_1", Context = "c2", Action = "a2", GapType = 1, ErrorPattern = "nobuilder", OccurrenceCount = 1, Status = "open" });
            _storage.Add(new CapabilityGapEntity { Project = "pid_1", Context = "c3", Action = "a3", GapType = 2, ErrorPattern = "builderfail", OccurrenceCount = 1, Status = "open" });

            var result = await _bll.GetAuditClueForPromptAsync("pid_1");

            result.Should().Contain("autoheal", "GapType=0 应包含");
            result.Should().Contain("builderfail", "GapType=2 应包含");
            result.Should().NotContain("nobuilder", "GapType=1 不应包含");
        }

        [Test]
        public async Task GetAuditClueForPromptAsync_OnlyOpenStatusIncluded()
        {
            /* Status != open 的记录不应被包含 */
            SetupGetForPromptMock();
            _storage.Add(new CapabilityGapEntity { Project = "pid_1", Context = "c1", Action = "a1", GapType = 2, ErrorPattern = "open_err", OccurrenceCount = 1, Status = "open" });
            _storage.Add(new CapabilityGapEntity { Project = "pid_1", Context = "c2", Action = "a2", GapType = 2, ErrorPattern = "resolved_err", OccurrenceCount = 1, Status = "resolved" });

            var result = await _bll.GetAuditClueForPromptAsync("pid_1");

            result.Should().Contain("open_err");
            result.Should().NotContain("resolved_err");
        }

        [Test]
        public async Task GetAuditClueForPromptAsync_WithIntentSnippetFallback_ShouldUseErrorPatternFirst()
        {
            /* 有 ErrorPattern 时优先用 ErrorPattern，IntentSnippet 仅作 fallback */
            SetupGetForPromptMock();
            _storage.Add(new CapabilityGapEntity
            {
                Project = "pid_1", Context = "c", Action = "a",
                GapType = 2, ErrorPattern = "ERR_PATTERN", IntentSnippet = "SNIPPET_FALLBACK",
                OccurrenceCount = 1, Status = "open"
            });

            var result = await _bll.GetAuditClueForPromptAsync("pid_1");

            result.Should().Contain("ERR_PATTERN");
            result.Should().NotContain("SNIPPET_FALLBACK");
        }

        [Test]
        public async Task GetAuditClueForPromptAsync_EmptyErrorPattern_ShouldFallbackToIntentSnippet()
        {
            /* ErrorPattern 为空时应 fallback 到 IntentSnippet */
            SetupGetForPromptMock();
            _storage.Add(new CapabilityGapEntity
            {
                Project = "pid_1", Context = "c", Action = "a",
                GapType = 2, ErrorPattern = "", IntentSnippet = "SNIPPET_FALLBACK",
                OccurrenceCount = 1, Status = "open"
            });

            var result = await _bll.GetAuditClueForPromptAsync("pid_1");

            result.Should().Contain("SNIPPET_FALLBACK");
        }

        [Test]
        public async Task GetAuditClueForPromptAsync_LongIntentSnippet_ShouldTruncateTo100Chars()
        {
            /* IntentSnippet 超 100 字符应截断加 ... */
            SetupGetForPromptMock();
            var longSnippet = new string('y', 200);
            _storage.Add(new CapabilityGapEntity
            {
                Project = "pid_1", Context = "c", Action = "a",
                GapType = 2, ErrorPattern = "", IntentSnippet = longSnippet,
                OccurrenceCount = 1, Status = "open"
            });

            var result = await _bll.GetAuditClueForPromptAsync("pid_1");

            /* 截断后的 snippet 应 ≤ 103 字符（100 + "..."） */
            result.Should().Contain(new string('y', 100) + "...");
        }
    }
}
