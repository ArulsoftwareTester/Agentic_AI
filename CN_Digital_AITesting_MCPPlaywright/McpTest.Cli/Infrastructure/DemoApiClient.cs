using McpTest.Cli.Models;

namespace McpTest.Cli.Infrastructure;

public class DemoApiClient
{
    private static readonly string DEMO_BATCH_RUN_ID = "BR-20260511-DEMO01";
    private int _pollingCallCount = 0;

    public async Task<ApiResponse<List<CliProjectModel>>> GetProjectsAsync()
    {
        await SimulateNetworkDelay();
        return new ApiResponse<List<CliProjectModel>>
        {
            Tag = 1,
            Message = "success",
            Data = new List<CliProjectModel>
            {
                new() { Id = 1, Name = "E-Commerce Platform", Description = "Main e-commerce web application" },
                new() { Id = 2, Name = "Admin Portal", Description = "Internal management dashboard" },
                new() { Id = 3, Name = "Mobile API Gateway", Description = "API gateway for mobile clients" }
            }
        };
    }

    public async Task<ApiResponse<List<CliModuleModel>>> GetModulesAsync(string project)
    {
        await SimulateNetworkDelay();
        var modules = project switch
        {
            "1" or "E-Commerce Platform" => new List<CliModuleModel>
            {
                new() { Module = "UserAuth", LockedCaseCount = 12, TotalCaseCount = 12 },
                new() { Module = "ProductCatalog", LockedCaseCount = 8, TotalCaseCount = 8 },
                new() { Module = "ShoppingCart", LockedCaseCount = 15, TotalCaseCount = 15 },
                new() { Module = "Checkout", LockedCaseCount = 10, TotalCaseCount = 10 },
                new() { Module = "Payment", LockedCaseCount = 6, TotalCaseCount = 6 }
            },
            "2" or "Admin Portal" => new List<CliModuleModel>
            {
                new() { Module = "Dashboard", LockedCaseCount = 5, TotalCaseCount = 5 },
                new() { Module = "UserManagement", LockedCaseCount = 8, TotalCaseCount = 8 },
                new() { Module = "Reporting", LockedCaseCount = 3, TotalCaseCount = 3 }
            },
            _ => new List<CliModuleModel>
            {
                new() { Module = "Default", LockedCaseCount = 0, TotalCaseCount = 0 }
            }
        };
        return new ApiResponse<List<CliModuleModel>> { Tag = 1, Message = "success", Data = modules };
    }

    public async Task<ApiResponse<CliTriggerRunResponse>> TriggerRunAsync(CliTriggerRunRequest request)
    {
        await SimulateNetworkDelay();
        return new ApiResponse<CliTriggerRunResponse>
        {
            Tag = 1,
            Message = "success",
            Data = new CliTriggerRunResponse
            {
                BatchRunId = DEMO_BATCH_RUN_ID,
                TotalCases = 51,
                QueuedCases = 49,
                RejectedCases = 2,
                RejectedDetails = new List<RejectedDetail>
                {
                    new() { TestCaseId = "TC-0099", TestName = "Legacy Payment Redirect", Reason = "Test case is deprecated" },
                    new() { TestCaseId = "TC-0100", TestName = "Old Cart Migration", Reason = "Environment not supported" }
                }
            }
        };
    }

    public async Task<ApiResponse<CliBatchStatusModel>> GetBatchStatusAsync(string batchRunId)
    {
        await SimulateNetworkDelay();
        _pollingCallCount++;
        var status = _pollingCallCount switch
        {
            1 => BuildStatus("Running", 51, 8, 5, 2, 1, 36, 5),
            2 => BuildStatus("Running", 51, 22, 18, 3, 1, 27, 15),
            3 => BuildStatus("Running", 51, 38, 33, 4, 1, 11, 28),
            4 => BuildStatus("Running", 51, 47, 42, 4, 1, 2, 35),
            _ => BuildStatus("Finished", 51, 51, 44, 6, 0, 0, 42)
        };
        return new ApiResponse<CliBatchStatusModel> { Tag = 1, Message = "success", Data = status };
    }

    public async Task<ApiResponse<CliBatchResultModel>> GetBatchResultsAsync(string batchRunId)
    {
        await SimulateNetworkDelay();
        var cases = new List<CaseResult>
        {
            new() { TestCaseId = "TC-0001", TestName = "Login with valid credentials", Module = "UserAuth", RunResult = "Success", DurationSeconds = 3 },
            new() { TestCaseId = "TC-0002", TestName = "Login with invalid password", Module = "UserAuth", RunResult = "Success", DurationSeconds = 2 },
            new() { TestCaseId = "TC-0003", TestName = "Password reset flow", Module = "UserAuth", RunResult = "Success", DurationSeconds = 5 },
            new() { TestCaseId = "TC-0004", TestName = "Session timeout handling", Module = "UserAuth", RunResult = "Failure", DurationSeconds = 8, IssueSummary = "Session did not expire after configured timeout" },
            new() { TestCaseId = "TC-0005", TestName = "Browse product list", Module = "ProductCatalog", RunResult = "Success", DurationSeconds = 4 },
            new() { TestCaseId = "TC-0006", TestName = "Search products by keyword", Module = "ProductCatalog", RunResult = "Success", DurationSeconds = 3 },
            new() { TestCaseId = "TC-0007", TestName = "Filter products by category", Module = "ProductCatalog", RunResult = "Success", DurationSeconds = 2 },
            new() { TestCaseId = "TC-0008", TestName = "Add item to cart", Module = "ShoppingCart", RunResult = "Success", DurationSeconds = 3 },
            new() { TestCaseId = "TC-0009", TestName = "Update cart quantity", Module = "ShoppingCart", RunResult = "Success", DurationSeconds = 2 },
            new() { TestCaseId = "TC-0010", TestName = "Remove item from cart", Module = "ShoppingCart", RunResult = "Failure", DurationSeconds = 6, IssueSummary = "Cart item removal API returned 500" },
            new() { TestCaseId = "TC-0011", TestName = "Checkout with credit card", Module = "Checkout", RunResult = "Success", DurationSeconds = 7 },
            new() { TestCaseId = "TC-0012", TestName = "Checkout with PayPal", Module = "Checkout", RunResult = "Failure", DurationSeconds = 12, IssueSummary = "PayPal redirect URL not returned" },
            new() { TestCaseId = "TC-0013", TestName = "Apply discount coupon", Module = "Payment", RunResult = "Success", DurationSeconds = 3 },
            new() { TestCaseId = "TC-0014", TestName = "Process refund", Module = "Payment", RunResult = "Success", DurationSeconds = 5 },
            new() { TestCaseId = "TC-0015", TestName = "View order history", Module = "UserAuth", RunResult = "Success", DurationSeconds = 2 }
        };
        return new ApiResponse<CliBatchResultModel>
        {
            Tag = 1,
            Message = "success",
            Data = new CliBatchResultModel
            {
                BatchRunId = batchRunId ?? DEMO_BATCH_RUN_ID,
                Status = "Finished",
                Summary = new ResultSummary
                {
                    Total = cases.Count,
                    Passed = cases.Count(c => c.RunResult == "Success"),
                    Failed = cases.Count(c => c.RunResult == "Failure")
                },
                Cases = cases
            }
        };
    }

    public async Task<ApiResponse<Dictionary<string, int>>> CancelRunAsync(string batchRunId)
    {
        await SimulateNetworkDelay();
        return new ApiResponse<Dictionary<string, int>>
        {
            Tag = 1,
            Message = "success",
            Data = new Dictionary<string, int> { ["cancelledCases"] = 7 }
        };
    }

    public void ResetPollingState() => _pollingCallCount = 0;

    private static CliBatchStatusModel BuildStatus(string status, int total, int finished, int passed, int failed, int cancelled, int pending, int elapsed)
    {
        return new CliBatchStatusModel
        {
            BatchRunId = DEMO_BATCH_RUN_ID,
            Status = status,
            TotalCases = total,
            FinishedCases = finished,
            PassedCases = passed,
            FailedCases = failed,
            CancelledCases = cancelled,
            QueuedCases = pending,
            RunningCases = status == "Running" ? Math.Min(3, pending) : 0,
            ElapsedSeconds = elapsed,
            Modules = new List<ModuleStatus>
            {
                new() { Module = "UserAuth", Total = 12, Passed = 10, Failed = 2, Pending = 0 },
                new() { Module = "ProductCatalog", Total = 8, Passed = 8, Failed = 0, Pending = 0 },
                new() { Module = "ShoppingCart", Total = 15, Passed = 12, Failed = 2, Pending = 1 },
                new() { Module = "Checkout", Total = 10, Passed = 8, Failed = 1, Pending = 1 },
                new() { Module = "Payment", Total = 6, Passed = 6, Failed = 1, Pending = 0 }
            }
        };
    }

    private static async Task SimulateNetworkDelay() => await Task.Delay(Random.Shared.Next(200, 600));
}
