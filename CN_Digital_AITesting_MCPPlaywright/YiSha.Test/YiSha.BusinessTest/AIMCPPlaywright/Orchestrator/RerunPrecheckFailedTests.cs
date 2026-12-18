using FluentAssertions;
using NUnit.Framework;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.APIInput.TestCase;

namespace YiSha.BusinessTest.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// P1-Task9 (harness-runtime-executability-precheck) unit tests.
    ///
    /// Tests the PrecheckRerunBLL.RerunPrecheckFailedAsync closed-loop logic:
    ///   - Auto-unblock path: precheck-failed case (RunStatus=Blocked) → re-run passes
    ///     → RunStatus changes from Blocked to NoStart (autoUnblock=true).
    ///   - Still-failed path: precheck-failed case (RunStatus=Blocked) → re-run still fails
    ///     → RunStatus stays Blocked (autoUnblock=false).
    ///   - Correct summary counts (total/passed/failed/skipped/unblocked).
    ///   - includeNotRun flag behavior.
    ///   - Empty cases (no failed cases → returns total=0).
    ///   - P-App-Case-Skip: App cases (StartUrl "app://" / TSC platform) are reported
    ///     as skipped with reason "app_case_not_supported_by_web_precheck", never
    ///     passed to the Python Web-only precheck, and never written to DB.
    ///
    /// Uses a TestablePrecheckRerunBLL subclass that overrides the virtual hooks
    /// (project name resolution, DB query, Python invocation, precheck output parsing,
    /// DB update) to inject test data without hitting the real DB or launching Python.
    /// </summary>
    [TestFixture]
    public class RerunPrecheckFailedTests
    {
        /// <summary>
        /// Testable subclass that overrides all external dependencies.
        /// Records UpdateCasePrecheckResultAsync calls for assertion.
        /// </summary>
        private class TestablePrecheckRerunBLL : PrecheckRerunBLL
        {
            public string ProjectName { get; set; } = "testing_coworker";
            public List<TestCaseEntity> CasesToReturn { get; set; } = new();
            public string PythonStdout { get; set; } = "{}";
            /// <summary>When non-null, InvokePythonPrecheckAsync throws this message.</summary>
            public string PythonInvocationError { get; set; }
            public PrecheckOutputPayload ParsedOutput { get; set; } = new();
            public List<UpdateCallRecord> UpdateCalls { get; } = new();
            /// <summary>Number of times the Python precheck was invoked (0 = skipped).</summary>
            public int PythonInvocationCount { get; private set; }

            protected override Task<string> ResolveProjectNameAsync(long projectId)
            {
                return Task.FromResult(ProjectName);
            }

            protected override Task<List<TestCaseEntity>> QueryCasesToRecheckAsync(
                long projectId, bool includeNotRun)
            {
                return Task.FromResult(CasesToReturn);
            }

            protected override Task<string> WriteCasesToTempJsonAsync(
                List<TestCaseEntity> cases, string projectName)
            {
                // No file I/O — return a fake path.
                return Task.FromResult("/tmp/fake_precheck_input.json");
            }

            protected override Task<string> InvokePythonPrecheckAsync(
                string projectName, string inputJsonPath, bool headed)
            {
                PythonInvocationCount++;
                if (PythonInvocationError != null)
                {
                    throw new System.Exception(PythonInvocationError);
                }
                return Task.FromResult(PythonStdout);
            }

            internal override PrecheckOutputPayload ParsePrecheckOutput(
                string stdout, string projectName)
            {
                return ParsedOutput;
            }

            protected override Task<int> UpdateCasePrecheckResultAsync(
                long testCaseId, string result, int? failedStep,
                string failedReason, bool autoUnblock,
                string uiDriftStatus = null, string uiDriftDetail = null)
            {
                UpdateCalls.Add(new UpdateCallRecord
                {
                    TestCaseId = testCaseId,
                    Result = result,
                    FailedStep = failedStep,
                    FailedReason = failedReason,
                    AutoUnblock = autoUnblock,
                    UiDriftStatus = uiDriftStatus,
                    UiDriftDetail = uiDriftDetail,
                });
                return Task.FromResult(1);
            }
        }

        /// <summary>Record of an UpdateCasePrecheckResultAsync call for assertion.</summary>
        private class UpdateCallRecord
        {
            public long TestCaseId { get; set; }
            public string Result { get; set; }
            public int? FailedStep { get; set; }
            public string FailedReason { get; set; }
            public bool AutoUnblock { get; set; }
            public string UiDriftStatus { get; set; }
            public string UiDriftDetail { get; set; }
        }

        private static TestCaseEntity MakeCase(
            long id, string name, string precheckResult,
            TestCaseRunStatus runStatus = TestCaseRunStatus.Blocked)
        {
            return new TestCaseEntity
            {
                Id = id,
                TestName = name,
                PrecheckResult = precheckResult,
                RunStatus = runStatus,
                StartUrl = "/home",
            };
        }

        /// <summary>
        /// P-App-Case-Skip: an App case via the is_app_case StartUrl "app://"
        /// fallback channel (TSC platform left null — same as MakeCase).
        /// </summary>
        private static TestCaseEntity MakeAppCase(
            long id, string name, string precheckResult,
            TestCaseRunStatus runStatus = TestCaseRunStatus.Blocked)
        {
            return new TestCaseEntity
            {
                Id = id,
                TestName = name,
                PrecheckResult = precheckResult,
                RunStatus = runStatus,
                StartUrl = "app://settings",
            };
        }

        // ── Test 1: Auto-unblock path (failed → passed → RunStatus Blocked → NoStart) ──

        [Test]
        public async Task Test_AutoUnblock_WhenFailedCaseReRunsAsPassed()
        {
            var bll = new TestablePrecheckRerunBLL
            {
                CasesToReturn = new List<TestCaseEntity>
                {
                    MakeCase(101, "TC-101 Create Entity", "failed", TestCaseRunStatus.Blocked),
                },
                ParsedOutput = new PrecheckOutputPayload
                {
                    Status = "ok",
                    Results = new List<PrecheckResultEntry>
                    {
                        new PrecheckResultEntry
                        {
                            CaseName = "TC-101 Create Entity",
                            PrecheckResult = "passed",
                        },
                    },
                },
            };

            var response = await bll.RerunPrecheckFailedAsync(projectId: 1, headed: false);

            response.Total.Should().Be(1);
            response.Passed.Should().Be(1);
            response.Failed.Should().Be(0);
            response.Skipped.Should().Be(0);
            response.Unblocked.Should().Be(1, "a failed case that passed should be auto-unblocked");

            // Verify the DB update was called with autoUnblock=true.
            bll.UpdateCalls.Should().HaveCount(1);
            var call = bll.UpdateCalls[0];
            call.TestCaseId.Should().Be(101);
            call.Result.Should().Be("passed");
            call.AutoUnblock.Should().BeTrue("RunStatus was Blocked and result flipped to passed");

            // Verify the response result records the unblock.
            response.Results[0].WasUnblocked.Should().BeTrue();
            response.Results[0].PreviousResult.Should().Be("failed");
            response.Results[0].PrecheckResult.Should().Be("passed");
        }

        // ── Test 2: Still-failed path (failed → failed → RunStatus stays Blocked) ──

        [Test]
        public async Task Test_StillFailed_WhenFailedCaseReRunsAsFailed()
        {
            var bll = new TestablePrecheckRerunBLL
            {
                CasesToReturn = new List<TestCaseEntity>
                {
                    MakeCase(102, "TC-102 Fill Extension Secret", "failed", TestCaseRunStatus.Blocked),
                },
                ParsedOutput = new PrecheckOutputPayload
                {
                    Status = "ok",
                    Results = new List<PrecheckResultEntry>
                    {
                        new PrecheckResultEntry
                        {
                            CaseName = "TC-102 Fill Extension Secret",
                            PrecheckResult = "failed",
                            PrecheckFailedStep = 3,
                            PrecheckFailedReason = "target_unreachable_from_prior_step_state",
                        },
                    },
                },
            };

            var response = await bll.RerunPrecheckFailedAsync(projectId: 1, headed: false);

            response.Total.Should().Be(1);
            response.Passed.Should().Be(0);
            response.Failed.Should().Be(1);
            response.Skipped.Should().Be(0);
            response.Unblocked.Should().Be(0, "a still-failed case should NOT be unblocked");

            bll.UpdateCalls.Should().HaveCount(1);
            var call = bll.UpdateCalls[0];
            call.TestCaseId.Should().Be(102);
            call.Result.Should().Be("failed");
            call.FailedStep.Should().Be(3);
            call.FailedReason.Should().Be("target_unreachable_from_prior_step_state");
            call.AutoUnblock.Should().BeFalse("RunStatus stays Blocked when still failing");

            response.Results[0].WasUnblocked.Should().BeFalse();
            response.Results[0].PrecheckFailedStep.Should().Be(3);
            response.Results[0].PrecheckFailedReason.Should().Be("target_unreachable_from_prior_step_state");
        }

        // ── Test 3: Mixed results (1 passed, 1 failed, 1 skipped) ──

        [Test]
        public async Task Test_MixedResults_ReturnsCorrectCounts()
        {
            var bll = new TestablePrecheckRerunBLL
            {
                CasesToReturn = new List<TestCaseEntity>
                {
                    MakeCase(201, "TC-201 Case A", "failed", TestCaseRunStatus.Blocked),
                    MakeCase(202, "TC-202 Case B", "failed", TestCaseRunStatus.Blocked),
                    MakeCase(203, "TC-203 Case C", "failed", TestCaseRunStatus.Blocked),
                },
                ParsedOutput = new PrecheckOutputPayload
                {
                    Status = "ok",
                    Results = new List<PrecheckResultEntry>
                    {
                        new PrecheckResultEntry
                        {
                            CaseName = "TC-201 Case A",
                            PrecheckResult = "passed",
                        },
                        new PrecheckResultEntry
                        {
                            CaseName = "TC-202 Case B",
                            PrecheckResult = "failed",
                            PrecheckFailedStep = 2,
                            PrecheckFailedReason = "step_execution_error: TimeoutError",
                        },
                        new PrecheckResultEntry
                        {
                            CaseName = "TC-203 Case C",
                            PrecheckResult = "skipped",
                            PrecheckFailedReason = "browser_crash_during_case",
                        },
                    },
                },
            };

            var response = await bll.RerunPrecheckFailedAsync(projectId: 1);

            response.Total.Should().Be(3);
            response.Passed.Should().Be(1);
            response.Failed.Should().Be(1);
            response.Skipped.Should().Be(1);
            response.Unblocked.Should().Be(1, "only the passed case (was Blocked) gets unblocked");

            bll.UpdateCalls.Should().HaveCount(3);
            bll.UpdateCalls[0].AutoUnblock.Should().BeTrue();  // Case A: failed → passed
            bll.UpdateCalls[1].AutoUnblock.Should().BeFalse(); // Case B: failed → failed
            bll.UpdateCalls[2].AutoUnblock.Should().BeFalse(); // Case C: failed → skipped
        }

        // ── Test 4: Empty cases (no failed cases) ──

        [Test]
        public async Task Test_EmptyCases_ReturnsZeroTotal()
        {
            var bll = new TestablePrecheckRerunBLL
            {
                CasesToReturn = new List<TestCaseEntity>(),
            };

            var response = await bll.RerunPrecheckFailedAsync(projectId: 1);

            response.Total.Should().Be(0);
            response.Passed.Should().Be(0);
            response.Failed.Should().Be(0);
            response.Skipped.Should().Be(0);
            response.Unblocked.Should().Be(0);
            bll.UpdateCalls.Should().BeEmpty();
        }

        // ── Test 5: Case not found in precheck results → marked as skipped ──

        [Test]
        public async Task Test_CaseNotFoundInResults_MarkedAsSkipped()
        {
            var bll = new TestablePrecheckRerunBLL
            {
                CasesToReturn = new List<TestCaseEntity>
                {
                    MakeCase(301, "TC-301 Orphan Case", "failed", TestCaseRunStatus.Blocked),
                },
                ParsedOutput = new PrecheckOutputPayload
                {
                    Status = "ok",
                    Results = new List<PrecheckResultEntry>
                    {
                        // No matching case_name in results.
                        new PrecheckResultEntry
                        {
                            CaseName = "TC-999 Different Case",
                            PrecheckResult = "passed",
                        },
                    },
                },
            };

            var response = await bll.RerunPrecheckFailedAsync(projectId: 1);

            response.Total.Should().Be(1);
            response.Skipped.Should().Be(1, "case not found in precheck results should be skipped");
            response.Unblocked.Should().Be(0);

            bll.UpdateCalls.Should().HaveCount(1);
            bll.UpdateCalls[0].Result.Should().Be("skipped");
            bll.UpdateCalls[0].AutoUnblock.Should().BeFalse();
        }

        // ── Test 6: not_run case that passes → NOT unblocked (was not Blocked) ──

        [Test]
        public async Task Test_NotRunCasePasses_NotUnblockedWhenRunStatusIsNoRun()
        {
            // A legacy not_run case with RunStatus=NoRun (not Blocked).
            // When it passes precheck, it should NOT be "unblocked" because it
            // was never Blocked in the first place.
            var bll = new TestablePrecheckRerunBLL
            {
                CasesToReturn = new List<TestCaseEntity>
                {
                    MakeCase(401, "TC-401 Legacy Case", "not_run", TestCaseRunStatus.NoRun),
                },
                ParsedOutput = new PrecheckOutputPayload
                {
                    Status = "ok",
                    Results = new List<PrecheckResultEntry>
                    {
                        new PrecheckResultEntry
                        {
                            CaseName = "TC-401 Legacy Case",
                            PrecheckResult = "passed",
                        },
                    },
                },
            };

            var response = await bll.RerunPrecheckFailedAsync(projectId: 1, headed: false, includeNotRun: true);

            response.Passed.Should().Be(1);
            response.Unblocked.Should().Be(0, "not_run case with RunStatus=NoRun was never Blocked");
            bll.UpdateCalls[0].AutoUnblock.Should().BeFalse();
        }

        // ── Test 7: Python invocation failure → all cases skipped ──

        [Test]
        public async Task Test_PythonInvocationFailure_AllCasesSkipped()
        {
            var bll = new TestablePrecheckRerunBLL
            {
                CasesToReturn = new List<TestCaseEntity>
                {
                    MakeCase(501, "TC-501 Case A", "failed"),
                    MakeCase(502, "TC-502 Case B", "failed"),
                },
                PythonInvocationError = "python process not found",
            };

            var response = await bll.RerunPrecheckFailedAsync(projectId: 1);

            response.Total.Should().Be(2);
            response.Skipped.Should().Be(2, "Python failure → all cases skipped");
            response.Passed.Should().Be(0);
            response.Failed.Should().Be(0);
            response.Unblocked.Should().Be(0);
            response.ErrorMessage.Should().Contain("python process not found");
        }

        // ── Test 8: Unknown project → returns error ──

        [Test]
        public async Task Test_UnknownProject_ReturnsError()
        {
            var bll = new TestablePrecheckRerunBLL
            {
                ProjectName = "unknown",
            };

            var response = await bll.RerunPrecheckFailedAsync(projectId: 999);

            response.ErrorMessage.Should().NotBeNullOrEmpty();
            response.ErrorMessage.Should().Contain("999");
            response.Total.Should().Be(0);
        }

        // ── Test 8b (P-App-Case-Skip): all-App batch → Python never invoked ──

        [Test]
        public async Task Test_AllAppCases_Skipped_PythonNotInvoked()
        {
            var bll = new TestablePrecheckRerunBLL
            {
                CasesToReturn = new List<TestCaseEntity>
                {
                    MakeAppCase(601, "TC-601 App Case A", "failed", TestCaseRunStatus.Blocked),
                    MakeAppCase(602, "TC-602 App Case B", "not_run", TestCaseRunStatus.NoRun),
                },
                ParsedOutput = new PrecheckOutputPayload
                {
                    // If Python were (wrongly) invoked, this unmatched payload would
                    // also mark the cases as "case_not_found_in_precheck_results".
                    Status = "ok",
                },
            };

            var response = await bll.RerunPrecheckFailedAsync(projectId: 1, includeNotRun: true);

            bll.PythonInvocationCount.Should().Be(0,
                "the Web-only precheck must not run for an all-App batch");
            bll.UpdateCalls.Should().BeEmpty(
                "App cases must not get a Web verdict stamped into DB PrecheckResult");

            response.Total.Should().Be(2);
            response.Passed.Should().Be(0);
            response.Failed.Should().Be(0);
            response.Skipped.Should().Be(2);
            response.Unblocked.Should().Be(0);

            var appResult601 = response.Results.Single(r => r.TestCaseId == 601);
            appResult601.PrecheckResult.Should().Be("skipped");
            appResult601.PreviousResult.Should().Be("failed");
            appResult601.PrecheckFailedReason.Should().Be("app_case_not_supported_by_web_precheck");
            appResult601.WasUnblocked.Should().BeFalse();

            var appResult602 = response.Results.Single(r => r.TestCaseId == 602);
            appResult602.PrecheckResult.Should().Be("skipped");
            appResult602.PreviousResult.Should().Be("not_run");
            appResult602.PrecheckFailedReason.Should().Be("app_case_not_supported_by_web_precheck");
        }

        // ── Test 8c (P-App-Case-Skip): mixed batch → only Web cases prechecked ──

        [Test]
        public async Task Test_MixedAppAndWeb_OnlyWebGoesThroughPrecheck()
        {
            var bll = new TestablePrecheckRerunBLL
            {
                CasesToReturn = new List<TestCaseEntity>
                {
                    MakeCase(701, "TC-701 Web Case", "failed", TestCaseRunStatus.Blocked),
                    MakeAppCase(702, "TC-702 App Case", "failed", TestCaseRunStatus.Blocked),
                },
                ParsedOutput = new PrecheckOutputPayload
                {
                    Status = "ok",
                    Results = new List<PrecheckResultEntry>
                    {
                        new PrecheckResultEntry
                        {
                            CaseName = "TC-701 Web Case",
                            PrecheckResult = "passed",
                        },
                    },
                },
            };

            var response = await bll.RerunPrecheckFailedAsync(projectId: 1);

            bll.PythonInvocationCount.Should().Be(1, "the Web case still goes through Python");
            bll.UpdateCalls.Should().ContainSingle("only the Web case gets a DB write")
                .Which.TestCaseId.Should().Be(701);

            response.Total.Should().Be(2);
            response.Passed.Should().Be(1);
            response.Failed.Should().Be(0);
            response.Skipped.Should().Be(1, "the App case is counted as skipped");
            response.Unblocked.Should().Be(1, "the Web case flipped failed → passed while Blocked");

            var appResult = response.Results.Single(r => r.TestCaseId == 702);
            appResult.PrecheckResult.Should().Be("skipped");
            appResult.PrecheckFailedReason.Should().Be("app_case_not_supported_by_web_precheck");
            appResult.WasUnblocked.Should().BeFalse();
        }

        // ── Test 9: MatchCaseByName helper ──

        [Test]
        public void Test_MatchCaseByName_ExactMatch()
        {
            PrecheckRerunBLL.MatchCaseByName("TC-101 Create Entity", "TC-101 Create Entity", 101)
                .Should().BeTrue();
        }

        [Test]
        public void Test_MatchCaseByName_CaseInsensitive()
        {
            PrecheckRerunBLL.MatchCaseByName("tc-101 create entity", "TC-101 Create Entity", 101)
                .Should().BeTrue();
        }

        [Test]
        public void Test_MatchCaseByName_ContainsId()
        {
            PrecheckRerunBLL.MatchCaseByName("TC-101 some description", "different name", 101)
                .Should().BeTrue("case_name contains the testCaseId");
        }

        [Test]
        public void Test_MatchCaseByName_NoMatch()
        {
            PrecheckRerunBLL.MatchCaseByName("TC-999", "TC-101", 101)
                .Should().BeFalse();
        }

        [Test]
        public void Test_MatchCaseByName_EmptyStrings()
        {
            PrecheckRerunBLL.MatchCaseByName("", "", 0).Should().BeFalse();
        }
    }

    /// <summary>
    /// P0-3 (MCPPlaywright-Harness-Button-Chain-And-Drift-Spec) unit tests for
    /// PrecheckRerunBLL.UpdatePrecheckResultsBatchAsync — the batch write-back
    /// behind POST /TestCase/UpdatePrecheckResults (called by the Python
    /// case-level pipeline's post-precheck hook after --include-precheck).
    ///
    /// Coverage:
    ///   - Auto-unblock: previous failed + Blocked(6) → new "passed" → unblock
    ///     SQL requested + Unblocked counted.
    ///   - Still failed: new "failed" → no unblock, RunStatus untouched.
    ///   - Failed-but-not-blocked → "passed": precheck fields stamped,
    ///     unblock SQL requested (CASE guard) but not counted as unblocked.
    ///   - Verdict normalization (garbage → "not_run").
    ///   - Unknown TestCaseId (0 rows) → per-case error, batch continues.
    ///   - Executor throw for one id → error collected, other updates proceed.
    ///   - Empty updates → no SQL round-trips.
    /// </summary>
    [TestFixture]
    public class UpdatePrecheckResultsBatchTests
    {
        private const int RunStatusBlocked = 6;
        private const int RunStatusNoStart = 1;

        /// <summary>
        /// Testable subclass overriding the two virtual SQL hooks so tests
        /// inject row states and record update calls without a real DB.
        /// </summary>
        private class TestableBatchBLL : PrecheckRerunBLL
        {
            public Dictionary<long, PrecheckRerunBLL.PrecheckRowStateRow> RowStates { get; set; } = new();
            public List<BatchUpdateCallRecord> UpdateCalls { get; } = new();
            /// <summary>TestCaseIds for which the update should throw.</summary>
            public HashSet<long> ThrowForIds { get; set; } = new();
            /// <summary>TestCaseIds that should report 0 rows affected (unknown).</summary>
            public HashSet<long> ZeroRowIds { get; set; } = new();

            protected override Task<Dictionary<long, PrecheckRerunBLL.PrecheckRowStateRow>> QueryPrecheckRowStatesAsync(
                List<long> testCaseIds)
            {
                var result = new Dictionary<long, PrecheckRerunBLL.PrecheckRowStateRow>();
                foreach (var id in testCaseIds)
                {
                    if (RowStates.TryGetValue(id, out var row))
                    {
                        result[id] = row;
                    }
                }
                return Task.FromResult(result);
            }

            protected override Task<int> ExecutePrecheckBatchUpdateAsync(
                long testCaseId, string result, int? failedStep,
                string failedReason, bool unblock,
                string uiDriftStatus = null, string uiDriftDetail = null)
            {
                if (ThrowForIds.Contains(testCaseId))
                {
                    throw new System.Exception("simulated SQL failure");
                }
                UpdateCalls.Add(new BatchUpdateCallRecord
                {
                    TestCaseId = testCaseId,
                    Result = result,
                    FailedStep = failedStep,
                    FailedReason = failedReason,
                    Unblock = unblock,
                    UiDriftStatus = uiDriftStatus,
                    UiDriftDetail = uiDriftDetail,
                });
                return Task.FromResult(ZeroRowIds.Contains(testCaseId) ? 0 : 1);
            }
        }

        private class BatchUpdateCallRecord
        {
            public long TestCaseId { get; set; }
            public string Result { get; set; }
            public int? FailedStep { get; set; }
            public string FailedReason { get; set; }
            public bool Unblock { get; set; }
            public string UiDriftStatus { get; set; }
            public string UiDriftDetail { get; set; }
        }

        private static PrecheckRerunBLL.PrecheckRowStateRow MakeRow(
            long id, string precheckResult, int runStatus)
        {
            return new PrecheckRerunBLL.PrecheckRowStateRow
            {
                Id = id,
                PrecheckResult = precheckResult,
                RunStatus = runStatus,
            };
        }

        // ── Test 1: failed + Blocked → passed ⇒ auto-unblock ──

        [Test]
        public async Task Test_FailedBlocked_To_Passed_AutoUnblocks()
        {
            var bll = new TestableBatchBLL
            {
                RowStates = new Dictionary<long, PrecheckRerunBLL.PrecheckRowStateRow>
                {
                    { 101, MakeRow(101, "failed", RunStatusBlocked) },
                },
            };

            var response = await bll.UpdatePrecheckResultsBatchAsync(1, new List<UpdatePrecheckResultItem>
            {
                new UpdatePrecheckResultItem
                {
                    TestCaseId = 101, PrecheckResult = "passed",
                },
            });

            response.Total.Should().Be(1);
            response.Updated.Should().Be(1);
            response.Unblocked.Should().Be(1, "failed + Blocked → passed flips RunStatus 6→1");
            response.Errors.Should().BeEmpty();
            bll.UpdateCalls.Should().HaveCount(1);
            bll.UpdateCalls[0].Unblock.Should().BeTrue();
        }

        // ── Test 2: still failed ⇒ no unblock ──

        [Test]
        public async Task Test_StillFailed_DoesNotUnblock()
        {
            var bll = new TestableBatchBLL
            {
                RowStates = new Dictionary<long, PrecheckRerunBLL.PrecheckRowStateRow>
                {
                    { 201, MakeRow(201, "failed", RunStatusBlocked) },
                },
            };

            var response = await bll.UpdatePrecheckResultsBatchAsync(1, new List<UpdatePrecheckResultItem>
            {
                new UpdatePrecheckResultItem
                {
                    TestCaseId = 201, PrecheckResult = "failed",
                    FailedStep = 3, FailedReason = "element not found",
                },
            });

            response.Updated.Should().Be(1);
            response.Unblocked.Should().Be(0);
            bll.UpdateCalls[0].Unblock.Should().BeFalse();
            bll.UpdateCalls[0].FailedStep.Should().Be(3);
            bll.UpdateCalls[0].FailedReason.Should().Be("element not found");
        }

        // ── Test 3: failed but NOT blocked → passed ⇒ stamped, not counted unblocked ──

        [Test]
        public async Task Test_FailedNotBlocked_To_Passed_StampsButDoesNotCountUnblock()
        {
            var bll = new TestableBatchBLL
            {
                RowStates = new Dictionary<long, PrecheckRerunBLL.PrecheckRowStateRow>
                {
                    { 301, MakeRow(301, "failed", RunStatusNoStart) },
                },
            };

            var response = await bll.UpdatePrecheckResultsBatchAsync(1, new List<UpdatePrecheckResultItem>
            {
                new UpdatePrecheckResultItem
                {
                    TestCaseId = 301, PrecheckResult = "passed",
                },
            });

            response.Updated.Should().Be(1, "precheck fields are always stamped");
            response.Unblocked.Should().Be(0, "row was never Blocked");
            bll.UpdateCalls[0].Unblock.Should().BeTrue(
                "unblock SQL still requested — the SQL CASE guard re-checks RunStatus=6");
        }

        // ── Test 4: garbage verdict → normalized to not_run ──

        [Test]
        public async Task Test_GarbageVerdict_NormalizedToNotRun()
        {
            var bll = new TestableBatchBLL
            {
                RowStates = new Dictionary<long, PrecheckRerunBLL.PrecheckRowStateRow>
                {
                    { 401, MakeRow(401, "failed", RunStatusBlocked) },
                },
            };

            var response = await bll.UpdatePrecheckResultsBatchAsync(1, new List<UpdatePrecheckResultItem>
            {
                new UpdatePrecheckResultItem
                {
                    TestCaseId = 401, PrecheckResult = "PASSSED (typo)",
                },
            });

            response.Updated.Should().Be(1);
            bll.UpdateCalls[0].Result.Should().Be("not_run");
        }

        // ── Test 4b (P5-UiDrift): drift fields pass through to the SQL hook ──

        [Test]
        public async Task Test_UiDriftFields_PassThroughToSql()
        {
            var bll = new TestableBatchBLL
            {
                RowStates = new Dictionary<long, PrecheckRerunBLL.PrecheckRowStateRow>
                {
                    { 411, MakeRow(411, "failed", RunStatusBlocked) },
                    { 412, MakeRow(412, "failed", RunStatusBlocked) },
                    { 413, MakeRow(413, "failed", RunStatusBlocked) },
                },
            };

            var response = await bll.UpdatePrecheckResultsBatchAsync(1, new List<UpdatePrecheckResultItem>
            {
                new UpdatePrecheckResultItem
                {
                    TestCaseId = 411, PrecheckResult = "failed",
                    UiDriftStatus = "drifted",
                    UiDriftDetail = "step 2: '+ New Reference' → '＋ New Case' (renamed in live UI)",
                },
                new UpdatePrecheckResultItem
                {
                    TestCaseId = 412, PrecheckResult = "passed",
                    UiDriftStatus = "clean",
                },
                // No drift fields sent (older caller) → null status keeps the DB value.
                new UpdatePrecheckResultItem
                {
                    TestCaseId = 413, PrecheckResult = "passed",
                },
            });

            response.Updated.Should().Be(3);
            var drifted = bll.UpdateCalls.Single(c => c.TestCaseId == 411);
            drifted.UiDriftStatus.Should().Be("drifted");
            drifted.UiDriftDetail.Should().Contain("renamed in live UI");
            var clean = bll.UpdateCalls.Single(c => c.TestCaseId == 412);
            clean.UiDriftStatus.Should().Be("clean");
            clean.UiDriftDetail.Should().BeEmpty("a fresh clean status clears a stale detail");
            var legacy = bll.UpdateCalls.Single(c => c.TestCaseId == 413);
            legacy.UiDriftStatus.Should().BeNull(
                "missing drift status keeps the existing DB annotation (cannot clobber)");
        }

        // ── Test 5: unknown TestCaseId (0 rows) ⇒ per-case error ──

        [Test]
        public async Task Test_UnknownTestCaseId_RecordsError()
        {
            var bll = new TestableBatchBLL
            {
                RowStates = new Dictionary<long, PrecheckRerunBLL.PrecheckRowStateRow>(),
                ZeroRowIds = new HashSet<long> { 501 },
            };

            var response = await bll.UpdatePrecheckResultsBatchAsync(1, new List<UpdatePrecheckResultItem>
            {
                new UpdatePrecheckResultItem { TestCaseId = 501, PrecheckResult = "passed" },
            });

            response.Updated.Should().Be(0);
            response.Errors.Should().HaveCount(1);
            response.Errors[0].Should().Contain("501");
        }

        // ── Test 6: one failing id does not abort the batch ──

        [Test]
        public async Task Test_PerCaseError_DoesNotAbortBatch()
        {
            var bll = new TestableBatchBLL
            {
                RowStates = new Dictionary<long, PrecheckRerunBLL.PrecheckRowStateRow>
                {
                    { 601, MakeRow(601, "failed", RunStatusBlocked) },
                },
                ThrowForIds = new HashSet<long> { 602 },
            };

            var response = await bll.UpdatePrecheckResultsBatchAsync(1, new List<UpdatePrecheckResultItem>
            {
                new UpdatePrecheckResultItem { TestCaseId = 601, PrecheckResult = "passed" },
                new UpdatePrecheckResultItem { TestCaseId = 602, PrecheckResult = "passed" },
            });

            response.Updated.Should().Be(1, "601 succeeded despite 602 throwing");
            response.Errors.Should().HaveCount(1);
            response.Errors[0].Should().Contain("602");
            bll.UpdateCalls.Should().ContainSingle(c => c.TestCaseId == 601);
        }

        // ── Test 7: empty updates ⇒ no SQL round-trips ──

        [Test]
        public async Task Test_EmptyUpdates_NoSqlCalls()
        {
            var bll = new TestableBatchBLL();

            var response = await bll.UpdatePrecheckResultsBatchAsync(1, new List<UpdatePrecheckResultItem>());

            response.Total.Should().Be(0);
            response.Updated.Should().Be(0);
            bll.UpdateCalls.Should().BeEmpty();
        }

        // ── Test 8: NormalizePrecheckVerdict closed set ──

        [Test]
        public void Test_NormalizePrecheckVerdict_ClosedSet()
        {
            PrecheckRerunBLL.NormalizePrecheckVerdict("passed").Should().Be("passed");
            PrecheckRerunBLL.NormalizePrecheckVerdict("failed").Should().Be("failed");
            PrecheckRerunBLL.NormalizePrecheckVerdict("skipped").Should().Be("skipped");
            PrecheckRerunBLL.NormalizePrecheckVerdict(null).Should().Be("not_run");
            PrecheckRerunBLL.NormalizePrecheckVerdict("").Should().Be("not_run");
            PrecheckRerunBLL.NormalizePrecheckVerdict("PASSED").Should().Be("not_run",
                "normalization is exact-match, not case-insensitive (mirrors Python _VALID_RESULTS)");
        }
    }
}
