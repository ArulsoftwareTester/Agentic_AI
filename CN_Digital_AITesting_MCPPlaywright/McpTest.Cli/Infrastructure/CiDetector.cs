namespace McpTest.Cli.Infrastructure;

public static class CiDetector
{
    private static readonly string[] CiEnvVars =
    {
        "CI",
        "GITHUB_ACTIONS",
        "TF_BUILD",
        "GITLAB_CI",
        "JENKINS_URL",
        "BUILDKITE",
        "TRAVIS",
        "TEAMCITY_VERSION",
        "CIRCLECI"
    };

    public static bool IsCiEnvironment()
    {
        return CiEnvVars.Any(env => !string.IsNullOrEmpty(Environment.GetEnvironmentVariable(env)));
    }

    public static CiContext Detect()
    {
        var context = new CiContext
        {
            IsCI = IsCiEnvironment()
        };

        if (!string.IsNullOrEmpty(Environment.GetEnvironmentVariable("GITHUB_ACTIONS")))
        {
            context.Platform = CiPlatform.GitHubActions;
            context.CommitSha = GetEnvVar("GITHUB_SHA");
            context.Branch = GetEnvVar("GITHUB_REF_NAME");
            context.BuildNumber = GetEnvVar("GITHUB_RUN_ID");
            context.PipelineName = GetEnvVar("GITHUB_WORKFLOW");
        }
        else if (!string.IsNullOrEmpty(Environment.GetEnvironmentVariable("TF_BUILD")))
        {
            context.Platform = CiPlatform.AzureDevOps;
            context.CommitSha = GetEnvVar("BUILD_SOURCEVERSION");
            context.Branch = GetEnvVar("BUILD_SOURCEBRANCHNAME");
            context.BuildNumber = GetEnvVar("BUILD_BUILDID");
            context.PipelineName = GetEnvVar("BUILD_DEFINITIONNAME");
        }
        else if (!string.IsNullOrEmpty(Environment.GetEnvironmentVariable("GITLAB_CI")))
        {
            context.Platform = CiPlatform.GitLabCI;
            context.CommitSha = GetEnvVar("CI_COMMIT_SHA");
            context.Branch = GetEnvVar("CI_COMMIT_BRANCH");
            context.BuildNumber = GetEnvVar("CI_PIPELINE_ID");
            context.PipelineName = GetEnvVar("CI_PIPELINE_NAME");
        }
        else if (!string.IsNullOrEmpty(Environment.GetEnvironmentVariable("JENKINS_URL")))
        {
            context.Platform = CiPlatform.Jenkins;
            context.CommitSha = GetEnvVar("GIT_COMMIT");
            context.Branch = GetEnvVar("BRANCH_NAME");
            context.BuildNumber = GetEnvVar("BUILD_NUMBER");
            context.PipelineName = GetEnvVar("JOB_NAME");
        }
        else if (context.IsCI)
        {
            context.Platform = CiPlatform.Other;
        }

        return context;
    }

    private static string GetEnvVar(string name)
    {
        return Environment.GetEnvironmentVariable(name)?.Trim();
    }
}

public class CiContext
{
    public bool IsCI { get; set; }
    public CiPlatform? Platform { get; set; }
    
    public string CommitSha { get; set; }
    public string Branch { get; set; }
    public string BuildNumber { get; set; }
    public string PipelineName { get; set; }

    public bool ShouldWaitByDefault => IsCI;
    public bool ShouldDisableColor => IsCI;
    public bool ShouldDisablePrompts => IsCI;
    public int DefaultTimeout => IsCI ? 900 : 600;
}

public enum CiPlatform
{
    GitHubActions,
    AzureDevOps,
    GitLabCI,
    Jenkins,
    Other
}
