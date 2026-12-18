using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using Newtonsoft.Json;
using Newtonsoft.Json.Linq;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Enum.AIMCPPlaywright;
using YiSha.Model.APIInput.ProjectHost;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;

namespace YiSha.Business.AIMCPPlaywright
{
    /// <summary>
    /// ProjectHostBLL — business logic for AI Native Project Host.
    /// Spec: rebuild-home-and-add-ai-native-project-host/spec.md Section 2 / 4 / 7.
    /// Encapsulates: project CRUD, state machine (PENDING -> IN_PROGRESS -> COMPLETED/BLOCKED),
    /// AI output validation, auto-advance of next step, goal progress calculation, PO sign-off.
    /// </summary>
    public class ProjectHostBLL
    {
        private readonly ProjectHostService _service;

        public ProjectHostBLL() : this(new ProjectHostService()) { }

        internal ProjectHostBLL(ProjectHostService service)
        {
            _service = service ?? new ProjectHostService();
        }

        #region Read

        /// <summary>
        /// List all AI Native projects (oldest first).
        /// </summary>
        public async Task<TData<List<ProjectHostSummaryDto>>> GetAllProjectsAsync()
        {
            var list = await _service.GetListAsync();
            var dtos = list.Select(ToSummaryDto).ToList();
            return new TData<List<ProjectHostSummaryDto>> { Data = dtos, Total = dtos.Count, Tag = 1 };
        }

        /// <summary>
        /// Get project detail including all 6 steps + goal progress.
        /// </summary>
        public async Task<TData<ProjectHostDetailDto>> GetProjectDetailAsync(long projectId)
        {
            var project = await _service.GetEntityAsync(projectId);
            if (project == null)
            {
                return new TData<ProjectHostDetailDto> { Tag = 0, Message = "Project not found" };
            }

            var steps = await _service.GetStepsByProjectAsync(projectId);
            var stepDtos = steps.Select(ToStepDto).ToList();

            var dto = new ProjectHostDetailDto
            {
                Project = ToSummaryDto(project),
                GoalAProgress = project.GoalAProgress,
                GoalBProgress = project.GoalBProgress,
                GoalCProgress = project.GoalCProgress,
                SignOffDecision = project.SignOffDecision,
                Steps = stepDtos
            };
            return new TData<ProjectHostDetailDto> { Data = dto, Tag = 1 };
        }

        #endregion

        #region Create

        /// <summary>
        /// Create a new AI Native project with 6 default steps (Wave 1..5 + Post-Wave) all in PENDING.
        /// Spec Section 7 Step 0.
        /// </summary>
        public async Task<TData<ProjectHostDetailDto>> CreateProjectAsync(string name, int? casesTotal)
        {
            if (string.IsNullOrWhiteSpace(name))
            {
                return new TData<ProjectHostDetailDto> { Tag = 0, Message = "Project name cannot be empty" };
            }

            var project = new ProjectHostEntity
            {
                Name = name.Trim(),
                CurrentWave = (int)ProjectHostWaveStage.Wave_1,
                OverallProgress = 0,
                Status = (int)ProjectHostStatus.PENDING,
                GoalAProgress = 0,
                GoalBProgress = 0,
                GoalCProgress = 0,
                CasesTotal = casesTotal ?? 0,
                CasesGenerated = 0,
                CasesExecuted = 0,
                PassRate = 0,
                CoverageRate = 0
            };
            await _service.SaveProjectAsync(project);

            // Create the 6 default steps
            var steps = BuildDefaultSteps(project.Id.Value);
            await _service.InsertStepsAsync(steps);

            // Re-query for the detail DTO (steps now have Ids / timestamps)
            return await GetProjectDetailAsync(project.Id.Value);
        }

        #endregion

        #region AI output submit

        /// <summary>
        /// Submit AI output JSON for a step:
        /// 1. Validate JSON against schema (Section 3.1).
        /// 2. Store to ProjectHostStepOutputEntity.
        /// 3. Transition step PENDING/IN_PROGRESS -> COMPLETED.
        /// 4. Auto-advance next step (set to PENDING — UI shows action button).
        /// 5. Update project goal progress + overall progress + key metrics.
        /// </summary>
        public async Task<TData<bool>> SubmitAIOutputAsync(long projectId, string stepId, string aiOutputJson)
        {
            if (string.IsNullOrEmpty(stepId))
            {
                return new TData<bool> { Tag = 0, Message = "stepId is required" };
            }
            if (string.IsNullOrWhiteSpace(aiOutputJson))
            {
                return new TData<bool> { Tag = 0, Message = "aiOutputJson is required" };
            }

            var project = await _service.GetEntityAsync(projectId);
            if (project == null)
            {
                return new TData<bool> { Tag = 0, Message = "Project not found" };
            }

            var step = await _service.GetStepByStepIdAsync(projectId, stepId);
            if (step == null)
            {
                return new TData<bool> { Tag = 0, Message = $"Step '{stepId}' not found in project" };
            }

            // 1. Validate JSON
            var validation = ValidateAIOutputJson(aiOutputJson);
            if (!validation.IsValid)
            {
                return new TData<bool> { Tag = 0, Message = validation.ErrorMessage };
            }

            // 2. Store output
            var output = new ProjectHostStepOutputEntity
            {
                StepId = step.Id.Value,
                ProjectHostId = projectId,
                OutputJson = aiOutputJson,
                SubmittedAt = DateTime.Now,
                SubmittedBy = "ai-cli"
            };
            await _service.SaveOutputAsync(output);

            // 3. Transition step -> COMPLETED (capture blockers if any)
            var parsed = JObject.Parse(aiOutputJson);
            var blockers = ExtractBlockers(parsed);
            if (blockers.Count > 0)
            {
                step.Status = (int)ProjectHostStepStatus.BLOCKED;
                step.Blockers = JsonConvert.SerializeObject(blockers);
            }
            else
            {
                step.Status = (int)ProjectHostStepStatus.COMPLETED;
            }
            step.CompletedAt = DateTime.Now;
            await _service.SaveStepAsync(step);

            // 4. Update project key metrics from the AI output (coverage_audit etc.)
            UpdateProjectMetricsFromAIOutput(project, step, parsed);

            // 5. Auto-advance: set project.CurrentWave to next wave, mark project ACTIVE
            var nextStep = await GetNextStepAsync(projectId, step);
            if (nextStep != null)
            {
                project.CurrentWave = nextStep.Wave;
            }
            if (project.Status == (int)ProjectHostStatus.PENDING)
            {
                project.Status = (int)ProjectHostStatus.ACTIVE;
            }

            // 6. Recompute progress
            await RecomputeAndSaveProgressAsync(project);

            return new TData<bool> { Data = true, Tag = 1 };
        }

        #endregion

        #region Start execution (TC step)

        /// <summary>
        /// Transition step PENDING -> IN_PROGRESS (TC responsibility, e.g., Wave 2 probe / Wave 5 case execution).
        /// MVP+1: also seeds ProgressPercent=0 + a per-wave message so the frontend can render a progress bar.
        ///
        /// What is implemented (MVP+1):
        ///   - State transition + StartedAt + initial progress fields.
        ///   - Polling endpoint (GetStepStatusAsync) so frontend can read progress.
        ///   - Progress update endpoint (UpdateStepProgressAsync) so TC executor can post mid-execution progress.
        ///
        /// What is still TODO (full integration):
        ///   - Wave 2: actually invoke the Python probe scripts (scripts/probes/probe_*.py) via subprocess
        ///     or a new MCP endpoint. Currently the Python probes exist as CLI tools, not callable from C#.
        ///     Needed: a new endpoint on MCP server (port 8002) that takes a project name + page list and
        ///     runs the appropriate probe_*.py, streaming progress back. Or a Process.Start("python ...")
        ///     invocation with output parsing.
        ///   - Wave 5: actually invoke TestCaseEnqueueService.EnqueueTestCaseBatchAsync with the new_cases.json
        ///     produced by Wave 4. This requires:
        ///       1. ProjectHost to track SuiteId + EnvironmentId (currently not stored on ProjectHostEntity).
        ///       2. A new field on ProjectHostEntity linking to a Suite (e.g., SuiteId long?).
        ///       3. The cases from Wave 4 new_cases.json to be imported as TestCaseEntity rows first
        ///          (so they have TestCaseId values to enqueue).
        ///     For now, the TC executor is expected to call UpdateStepProgressAsync + SubmitAIOutputAsync
        ///     as it executes — manual or via an external orchestrator.
        /// </summary>
        public async Task<TData<bool>> StartExecutionAsync(long projectId, string stepId)
        {
            var project = await _service.GetEntityAsync(projectId);
            if (project == null)
            {
                return new TData<bool> { Tag = 0, Message = "Project not found" };
            }

            var step = await _service.GetStepByStepIdAsync(projectId, stepId);
            if (step == null)
            {
                return new TData<bool> { Tag = 0, Message = $"Step '{stepId}' not found in project" };
            }

            if (step.Status != (int)ProjectHostStepStatus.PENDING
                && step.Status != (int)ProjectHostStepStatus.BLOCKED)
            {
                return new TData<bool> { Tag = 0, Message = $"Step is not in PENDING state (current={step.Status})" };
            }

            step.Status = (int)ProjectHostStepStatus.IN_PROGRESS;
            step.StartedAt = DateTime.Now;
            step.ProgressPercent = 0;
            step.ProgressMessage = GetInitialProgressMessage(stepId);
            await _service.SaveStepAsync(step);

            // TODO (full integration): trigger actual TC execution asynchronously here.
            //   - Wave 2: kick off Python probe scripts via subprocess or MCP endpoint.
            //   - Wave 5: enqueue cases via TestCaseEnqueueService (needs SuiteId/EnvironmentId linkage).
            // For MVP+1, execution completion is still recorded by a separate SubmitAIOutputAsync call
            // (TC-side executor posts results back to the AI output endpoint with responsibility="tc").
            // The TC executor is expected to call UpdateStepProgressAsync periodically while running.

            if (project.Status == (int)ProjectHostStatus.PENDING)
            {
                project.Status = (int)ProjectHostStatus.ACTIVE;
                await _service.SaveProjectAsync(project);
            }

            return new TData<bool> { Data = true, Tag = 1 };
        }

        /// <summary>
        /// MVP+1: Get a lightweight step status snapshot for frontend polling.
        /// Returns the current Status / ProgressPercent / ProgressMessage without re-fetching the whole project.
        /// </summary>
        public async Task<TData<ProjectHostStepStatusDto>> GetStepStatusAsync(long projectId, string stepId)
        {
            if (string.IsNullOrEmpty(stepId))
            {
                return new TData<ProjectHostStepStatusDto> { Tag = 0, Message = "stepId is required" };
            }

            var step = await _service.GetStepByStepIdAsync(projectId, stepId);
            if (step == null)
            {
                return new TData<ProjectHostStepStatusDto> { Tag = 0, Message = $"Step '{stepId}' not found in project" };
            }

            var dto = new ProjectHostStepStatusDto
            {
                StepId = step.StepId,
                Status = ((ProjectHostStepStatus)step.Status).ToString(),
                ProgressPercent = step.ProgressPercent,
                ProgressMessage = step.ProgressMessage,
                StartedAt = step.StartedAt,
                CompletedAt = step.CompletedAt,
                Blockers = ParseStringArray(step.Blockers)
            };
            return new TData<ProjectHostStepStatusDto> { Data = dto, Tag = 1 };
        }

        /// <summary>
        /// MVP+1: Update progress mid-execution (called by TC executor).
        /// Only valid when step is IN_PROGRESS. Validates percent is in [0, 100].
        /// </summary>
        public async Task<TData<bool>> UpdateStepProgressAsync(long projectId, string stepId, int? progressPercent, string progressMessage)
        {
            if (string.IsNullOrEmpty(stepId))
            {
                return new TData<bool> { Tag = 0, Message = "stepId is required" };
            }

            var step = await _service.GetStepByStepIdAsync(projectId, stepId);
            if (step == null)
            {
                return new TData<bool> { Tag = 0, Message = $"Step '{stepId}' not found in project" };
            }

            if (step.Status != (int)ProjectHostStepStatus.IN_PROGRESS)
            {
                return new TData<bool> { Tag = 0, Message = $"Step is not IN_PROGRESS (current={step.Status})" };
            }

            if (progressPercent.HasValue && (progressPercent.Value < 0 || progressPercent.Value > 100))
            {
                return new TData<bool> { Tag = 0, Message = "progressPercent must be in [0, 100]" };
            }

            step.ProgressPercent = progressPercent;
            if (progressMessage != null)
            {
                step.ProgressMessage = progressMessage;
            }
            await _service.SaveStepAsync(step);

            return new TData<bool> { Data = true, Tag = 1 };
        }

        private static string GetInitialProgressMessage(string stepId)
        {
            switch (stepId)
            {
                case "wave_2_dynamic_probe":
                    return "Probe scan queued — waiting for executor to start.";
                case "wave_5_execute_validate":
                    return "Case execution queued — waiting for executor to start.";
                default:
                    return "Execution started.";
            }
        }

        #endregion

        #region PO sign-off

        /// <summary>
        /// Record PO sign-off decision for the project (Post-Wave step).
        /// APPROVED -> project status = LONG_TERM_SEDIMENTATION
        /// REJECTED -> project status = NEEDS_REMEDIATION (remediationPlan required)
        /// NEEDS_REVISION -> project status stays ACTIVE (revisionNotes stored)
        /// </summary>
        public async Task<TData<bool>> SignOffAsync(long projectId, string decision, string remediationPlan, string revisionNotes)
        {
            var project = await _service.GetEntityAsync(projectId);
            if (project == null)
            {
                return new TData<bool> { Tag = 0, Message = "Project not found" };
            }

            string normalized = (decision ?? string.Empty).Trim().ToUpperInvariant();
            if (normalized != "APPROVED" && normalized != "REJECTED" && normalized != "NEEDS_REVISION")
            {
                return new TData<bool> { Tag = 0, Message = "decision must be APPROVED / REJECTED / NEEDS_REVISION" };
            }

            if (normalized == "REJECTED" && string.IsNullOrWhiteSpace(remediationPlan))
            {
                return new TData<bool> { Tag = 0, Message = "remediationPlan is required when decision=REJECTED" };
            }

            project.SignOffDecision = normalized;
            project.SignOffNotes = normalized == "REJECTED"
                ? remediationPlan
                : (normalized == "NEEDS_REVISION" ? revisionNotes : null);

            switch (normalized)
            {
                case "APPROVED":
                    project.Status = (int)ProjectHostStatus.LONG_TERM_SEDIMENTATION;
                    // Mark Post-Wave step as COMPLETED if not already
                    await TryCompletePostWaveStepAsync(projectId);
                    break;
                case "REJECTED":
                    project.Status = (int)ProjectHostStatus.NEEDS_REMEDIATION;
                    break;
                case "NEEDS_REVISION":
                    // Keep current status (likely ACTIVE)
                    break;
            }

            await _service.SaveProjectAsync(project);
            await RecomputeAndSaveProgressAsync(project);

            return new TData<bool> { Data = true, Tag = 1 };
        }

        #endregion

        #region Progress computation

        /// <summary>
        /// Compute overall progress as weighted sum of step completion.
        /// Weight per step: Wave 1=15, Wave 2=15, Wave 3=25, Wave 4=20, Wave 5=20, Post-Wave=5 (sums to 100).
        /// COMPLETED = full weight, IN_PROGRESS = half weight, BLOCKED/PENDING = 0.
        /// </summary>
        public async Task<int> ComputeOverallProgressAsync(long projectId)
        {
            var steps = await _service.GetStepsByProjectAsync(projectId);
            int total = 0;
            foreach (var step in steps)
            {
                int weight = GetStepWeight(step.StepId);
                if (step.Status == (int)ProjectHostStepStatus.COMPLETED)
                {
                    total += weight;
                }
                else if (step.Status == (int)ProjectHostStepStatus.IN_PROGRESS)
                {
                    total += weight / 2;
                }
            }
            return Math.Min(total, 100);
        }

        /// <summary>
        /// Compute the 3 goal progress values per spec Section 2.3.
        /// Goal A: based on Wave 3 status + (casesGenerated/casesTotal) * 0.1 (capped 100).
        /// Goal B: based on Wave 5 status + (casesExecuted/casesTotal).
        /// Goal C: based on Post-Wave status + PO sign-off APPROVED.
        /// </summary>
        public async Task<(int goalA, int goalB, int goalC)> ComputeGoalProgressAsync(long projectId)
        {
            var project = await _service.GetEntityAsync(projectId);
            if (project == null) return (0, 0, 0);

            var steps = await _service.GetStepsByProjectAsync(projectId);
            var wave3 = steps.FirstOrDefault(s => s.StepId == "wave_3_merge_foundation");
            var wave5 = steps.FirstOrDefault(s => s.StepId == "wave_5_execute_validate");
            var postWave = steps.FirstOrDefault(s => s.StepId == "post_wave_coverage_audit");

            // Goal A: Complete Semantic Layer
            int goalA = 0;
            if (wave3 != null)
            {
                if (wave3.Status == (int)ProjectHostStepStatus.COMPLETED)
                {
                    goalA = 100;
                }
                else if (wave3.Status == (int)ProjectHostStepStatus.IN_PROGRESS)
                {
                    goalA = 50;
                }
            }
            // Bonus: IntentHint coverage (casesGenerated/casesTotal * 10)
            if (project.CasesTotal > 0)
            {
                int bonus = (int)Math.Round((double)project.CasesGenerated / project.CasesTotal * 10);
                goalA = Math.Min(goalA + bonus, 100);
            }

            // Goal B: High-Executability Cases
            int goalB = 0;
            if (wave5 != null)
            {
                if (wave5.Status == (int)ProjectHostStepStatus.COMPLETED
                    || wave5.Status == (int)ProjectHostStepStatus.IN_PROGRESS)
                {
                    if (project.CasesTotal > 0)
                    {
                        goalB = (int)Math.Round((double)project.CasesExecuted / project.CasesTotal * 100);
                    }
                    else if (wave5.Status == (int)ProjectHostStepStatus.COMPLETED)
                    {
                        goalB = 100;
                    }
                }
            }

            // Goal C: PO/PM Decision Report
            int goalC = 0;
            if (postWave != null)
            {
                if (postWave.Status == (int)ProjectHostStepStatus.COMPLETED)
                {
                    goalC = 100;
                }
                else if (postWave.Status == (int)ProjectHostStepStatus.IN_PROGRESS)
                {
                    goalC = 50;
                }
                else if (string.Equals(project.SignOffDecision, "APPROVED", StringComparison.OrdinalIgnoreCase))
                {
                    goalC = 100;
                }
            }

            return (goalA, goalB, goalC);
        }

        #endregion

        #region Private helpers

        private static ProjectHostSummaryDto ToSummaryDto(ProjectHostEntity p)
        {
            return new ProjectHostSummaryDto
            {
                ProjectId = p.Id.ParseToString(),
                Name = p.Name,
                CurrentWave = GetWaveLabel((ProjectHostWaveStage)p.CurrentWave),
                OverallProgress = p.OverallProgress,
                Status = ((ProjectHostStatus)p.Status).ToString(),
                CasesTotal = p.CasesTotal,
                CasesGenerated = p.CasesGenerated,
                CasesExecuted = p.CasesExecuted,
                PassRate = p.PassRate,
                CoverageRate = p.CoverageRate
            };
        }

        private static ProjectHostStepDto ToStepDto(ProjectHostStepEntity s)
        {
            return new ProjectHostStepDto
            {
                StepId = s.StepId,
                Wave = GetWaveLabel((ProjectHostWaveStage)s.Wave),
                Name = s.Name,
                Responsibility = ((ProjectHostResponsibility)s.Responsibility).ToString(),
                Status = ((ProjectHostStepStatus)s.Status).ToString(),
                Inputs = ParseStringArray(s.Inputs),
                Outputs = ParseStringArray(s.Outputs),
                Blockers = ParseStringArray(s.Blockers),
                StartedAt = s.StartedAt,
                CompletedAt = s.CompletedAt,
                ProgressPercent = s.ProgressPercent,
                ProgressMessage = s.ProgressMessage
            };
        }

        private static List<string> ParseStringArray(string json)
        {
            if (string.IsNullOrWhiteSpace(json)) return new List<string>();
            try
            {
                return JsonConvert.DeserializeObject<List<string>>(json) ?? new List<string>();
            }
            catch
            {
                return new List<string>();
            }
        }

        private static string GetWaveLabel(ProjectHostWaveStage wave)
        {
            switch (wave)
            {
                case ProjectHostWaveStage.Wave_1: return "Wave 1";
                case ProjectHostWaveStage.Wave_2: return "Wave 2";
                case ProjectHostWaveStage.Wave_3: return "Wave 3";
                case ProjectHostWaveStage.Wave_4: return "Wave 4";
                case ProjectHostWaveStage.Wave_5: return "Wave 5";
                case ProjectHostWaveStage.Post_Wave: return "Post-Wave";
                default: return wave.ToString();
            }
        }

        private static int GetStepWeight(string stepId)
        {
            switch (stepId)
            {
                case "wave_1_static_scan": return 15;
                case "wave_2_dynamic_probe": return 15;
                case "wave_3_merge_foundation": return 25;
                case "wave_4_generate_cases": return 20;
                case "wave_5_execute_validate": return 20;
                case "post_wave_coverage_audit": return 5;
                default: return 0;
            }
        }

        private static List<ProjectHostStepEntity> BuildDefaultSteps(long projectHostId)
        {
            return new List<ProjectHostStepEntity>
            {
                new ProjectHostStepEntity
                {
                    ProjectHostId = projectHostId,
                    StepId = "wave_1_static_scan",
                    Wave = (int)ProjectHostWaveStage.Wave_1,
                    Name = "Wave 1: Static Scan",
                    Responsibility = (int)ProjectHostResponsibility.AI,
                    Status = (int)ProjectHostStepStatus.PENDING,
                    Inputs = JsonConvert.SerializeObject(new[] { "source_code_path", "db_cases_nl" }),
                    Outputs = JsonConvert.SerializeObject(new[] { "gap_report.json", "step_patterns.json", "semantic_layer_draft.yaml" })
                },
                new ProjectHostStepEntity
                {
                    ProjectHostId = projectHostId,
                    StepId = "wave_2_dynamic_probe",
                    Wave = (int)ProjectHostWaveStage.Wave_2,
                    Name = "Wave 2: Dynamic Probe Scan",
                    Responsibility = (int)ProjectHostResponsibility.TC,
                    Status = (int)ProjectHostStepStatus.PENDING,
                    Inputs = JsonConvert.SerializeObject(new[] { "wave_1_outputs", "page_access" }),
                    Outputs = JsonConvert.SerializeObject(new[] { "probe_selectors.json", "diff_report.json" })
                },
                new ProjectHostStepEntity
                {
                    ProjectHostId = projectHostId,
                    StepId = "wave_3_merge_foundation",
                    Wave = (int)ProjectHostWaveStage.Wave_3,
                    Name = "Wave 3: Merge to Practical Foundation",
                    Responsibility = (int)ProjectHostResponsibility.AI,
                    Status = (int)ProjectHostStepStatus.PENDING,
                    Inputs = JsonConvert.SerializeObject(new[] { "wave_1_outputs", "wave_2_outputs" }),
                    Outputs = JsonConvert.SerializeObject(new[]
                    {
                        "semantic_snapshot.yaml",
                        "page_template.py.tpl",
                        "intent_hint_patterns.json",
                        "guide.rule",
                        "_ACTION_BUILDERS"
                    })
                },
                new ProjectHostStepEntity
                {
                    ProjectHostId = projectHostId,
                    StepId = "wave_4_generate_cases",
                    Wave = (int)ProjectHostWaveStage.Wave_4,
                    Name = "Wave 4: Generate Cases",
                    Responsibility = (int)ProjectHostResponsibility.AI,
                    Status = (int)ProjectHostStepStatus.PENDING,
                    Inputs = JsonConvert.SerializeObject(new[] { "wave_3_foundation", "old_cases_nl" }),
                    Outputs = JsonConvert.SerializeObject(new[] { "new_cases.json", "generation_report.json", "coverage_audit.json" })
                },
                new ProjectHostStepEntity
                {
                    ProjectHostId = projectHostId,
                    StepId = "wave_5_execute_validate",
                    Wave = (int)ProjectHostWaveStage.Wave_5,
                    Name = "Wave 5: Execute & Validate",
                    Responsibility = (int)ProjectHostResponsibility.TC,
                    Status = (int)ProjectHostStepStatus.PENDING,
                    Inputs = JsonConvert.SerializeObject(new[] { "wave_4_new_cases" }),
                    Outputs = JsonConvert.SerializeObject(new[] { "execution_results", "corrected_cases", "capability_learned" })
                },
                new ProjectHostStepEntity
                {
                    ProjectHostId = projectHostId,
                    StepId = "post_wave_coverage_audit",
                    Wave = (int)ProjectHostWaveStage.Post_Wave,
                    Name = "Post-Wave: Coverage Audit & Sign-Off",
                    Responsibility = (int)ProjectHostResponsibility.AI,
                    Status = (int)ProjectHostStepStatus.PENDING,
                    Inputs = JsonConvert.SerializeObject(new[] { "wave_5_results" }),
                    Outputs = JsonConvert.SerializeObject(new[] { "coverage_report", "po_signoff", "edge_case_recordings" })
                }
            };
        }

        private async Task<ProjectHostStepEntity> GetNextStepAsync(long projectId, ProjectHostStepEntity current)
        {
            var steps = await _service.GetStepsByProjectAsync(projectId);
            return steps.FirstOrDefault(s => s.Wave > current.Wave);
        }

        private async Task TryCompletePostWaveStepAsync(long projectId)
        {
            var postWave = await _service.GetStepByStepIdAsync(projectId, "post_wave_coverage_audit");
            if (postWave != null && postWave.Status != (int)ProjectHostStepStatus.COMPLETED)
            {
                postWave.Status = (int)ProjectHostStepStatus.COMPLETED;
                postWave.CompletedAt = DateTime.Now;
                await _service.SaveStepAsync(postWave);
            }
        }

        private async Task RecomputeAndSaveProgressAsync(ProjectHostEntity project)
        {
            int overall = await ComputeOverallProgressAsync(project.Id.Value);
            var (goalA, goalB, goalC) = await ComputeGoalProgressAsync(project.Id.Value);
            project.OverallProgress = overall;
            project.GoalAProgress = goalA;
            project.GoalBProgress = goalB;
            project.GoalCProgress = goalC;
            await _service.SaveProjectAsync(project);
        }

        private static List<string> ExtractBlockers(JObject parsed)
        {
            var blockers = new List<string>();
            var token = parsed["blockers"];
            if (token is JArray arr)
            {
                foreach (var item in arr)
                {
                    string text = item?.ToString();
                    if (!string.IsNullOrWhiteSpace(text))
                    {
                        blockers.Add(text);
                    }
                }
            }
            return blockers;
        }

        private static void UpdateProjectMetricsFromAIOutput(ProjectHostEntity project, ProjectHostStepEntity step, JObject parsed)
        {
            // Spec Section 3.3: if output includes coverage_audit.json, update project metrics.
            var outputsToken = parsed["outputs"] as JArray;
            if (outputsToken == null) return;

            bool hasCoverageAudit = false;
            bool hasExecutionResults = false;
            int executedCount = 0;
            int passCount = 0;
            int coverageRate = -1;

            foreach (var outItem in outputsToken)
            {
                string fileName = outItem["file_name"]?.ToString() ?? string.Empty;
                if (fileName.IndexOf("coverage_audit", StringComparison.OrdinalIgnoreCase) >= 0)
                {
                    hasCoverageAudit = true;
                    var summary = outItem["summary"] as JObject;
                    if (summary != null)
                    {
                        // Try common field names: coverage_rate / coverage
                        var rateToken = summary["coverage_rate"] ?? summary["coverage"];
                        if (rateToken != null && int.TryParse(rateToken.ToString(), out int r))
                        {
                            coverageRate = r;
                        }
                        // Also try to read casesGenerated
                        var genToken = summary["cases_generated"] ?? summary["generated"];
                        if (genToken != null && int.TryParse(genToken.ToString(), out int g) && g > 0)
                        {
                            project.CasesGenerated = g;
                        }
                    }
                }
                if (fileName.IndexOf("new_cases", StringComparison.OrdinalIgnoreCase) >= 0)
                {
                    var summary = outItem["summary"] as JObject;
                    if (summary != null)
                    {
                        var countToken = summary["case_count"] ?? summary["count"];
                        if (countToken != null && int.TryParse(countToken.ToString(), out int c) && c > 0)
                        {
                            project.CasesGenerated = c;
                        }
                    }
                }
                if (fileName.IndexOf("execution_results", StringComparison.OrdinalIgnoreCase) >= 0)
                {
                    hasExecutionResults = true;
                    var summary = outItem["summary"] as JObject;
                    if (summary != null)
                    {
                        var totalToken = summary["total"] ?? summary["cases_total"];
                        var passedToken = summary["passed"] ?? summary["cases_passed"];
                        if (totalToken != null && int.TryParse(totalToken.ToString(), out int t) && t > 0)
                        {
                            executedCount = t;
                            project.CasesExecuted = t;
                        }
                        if (passedToken != null && int.TryParse(passedToken.ToString(), out int p))
                        {
                            passCount = p;
                        }
                    }
                }
            }

            if (hasCoverageAudit && coverageRate >= 0)
            {
                project.CoverageRate = Math.Min(coverageRate, 100);
            }
            if (hasExecutionResults && executedCount > 0)
            {
                project.PassRate = (int)Math.Round((double)passCount / executedCount * 100);
            }
        }

        /// <summary>
        /// Validate AI output JSON against spec Section 3.1 schema (basic field presence check).
        /// Required top-level fields: project, wave, step, responsibility, completed_at, inputs_used,
        /// outputs, quality_metrics, next_step_recommendation, blockers.
        /// </summary>
        internal static AIOutputValidation ValidateAIOutputJson(string json)
        {
            if (string.IsNullOrWhiteSpace(json))
            {
                return new AIOutputValidation { IsValid = false, ErrorMessage = "AI output JSON is empty" };
            }

            JObject parsed;
            try
            {
                parsed = JObject.Parse(json);
            }
            catch (JsonReaderException ex)
            {
                return new AIOutputValidation { IsValid = false, ErrorMessage = $"Invalid JSON: {ex.Message}" };
            }

            string[] requiredFields =
            {
                "project", "wave", "step", "responsibility", "completed_at",
                "inputs_used", "outputs", "quality_metrics",
                "next_step_recommendation", "blockers"
            };

            foreach (var field in requiredFields)
            {
                var token = parsed[field];
                if (token == null)
                {
                    return new AIOutputValidation { IsValid = false, ErrorMessage = $"Missing required field: {field}" };
                }
                if (token.Type == JTokenType.Null)
                {
                    // blockers and notes may be empty arrays / nulls in practice, but spec lists them as required.
                    // Allow null for blockers / next_step_recommendation; reject for others.
                    if (field != "blockers" && field != "next_step_recommendation")
                    {
                        return new AIOutputValidation { IsValid = false, ErrorMessage = $"Required field is null: {field}" };
                    }
                }
            }

            // Type checks for array-typed fields
            if (parsed["inputs_used"] is not JArray)
            {
                return new AIOutputValidation { IsValid = false, ErrorMessage = "Field 'inputs_used' must be an array" };
            }
            if (parsed["outputs"] is not JArray)
            {
                return new AIOutputValidation { IsValid = false, ErrorMessage = "Field 'outputs' must be an array" };
            }
            if (parsed["blockers"] != null && parsed["blockers"].Type != JTokenType.Null && parsed["blockers"] is not JArray)
            {
                return new AIOutputValidation { IsValid = false, ErrorMessage = "Field 'blockers' must be an array" };
            }

            return new AIOutputValidation { IsValid = true };
        }

        internal struct AIOutputValidation
        {
            public bool IsValid;
            public string ErrorMessage;
        }

        #endregion
    }
}
