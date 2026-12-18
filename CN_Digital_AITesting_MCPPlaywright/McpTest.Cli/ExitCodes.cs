namespace McpTest.Cli;

public static class ExitCodes
{
    public const int Success = 0;
    public const int TestFailed = 1;
    public const int InvalidArgs = 2;
    public const int AuthError = 3;
    public const int NetworkError = 4;
    public const int Timeout = 5;
    public const int NoTestCases = 6;
    public const int Error = 7;
    public const int NotAuthenticated = 8;
    public const int TestFailure = 9;
    public const int Interrupted = 130;
}
