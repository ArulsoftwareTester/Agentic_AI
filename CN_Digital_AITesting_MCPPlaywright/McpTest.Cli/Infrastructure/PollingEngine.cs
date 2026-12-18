namespace McpTest.Cli.Infrastructure;

public class PollingEngine
{
    private readonly int _maxIntervalSeconds = 30;
    private readonly int[] _intervals = { 10, 10, 20, 20, 30 };
    private const int HeartbeatIntervalSeconds = 60;

    public async Task<TResult> PollUntilAsync<TResult>(
        Func<Task<TResult>> fetchFunc,
        Func<TResult, bool> isComplete,
        Func<TResult, string> progressMessage,
        int timeoutSeconds,
        CancellationToken cancellationToken = default)
    {
        var startTime = DateTime.UtcNow;
        var intervalIndex = 0;
        var lastHeartbeat = DateTime.UtcNow;

        while (!cancellationToken.IsCancellationRequested)
        {
            var result = await fetchFunc();

            if (isComplete(result))
                return result;

            var elapsed = (DateTime.UtcNow - startTime).TotalSeconds;
            if (elapsed > timeoutSeconds)
                throw new TimeoutException($"Batch run did not complete within {timeoutSeconds}s");

            var message = progressMessage(result);
            
            var now = DateTime.UtcNow;
            if ((now - lastHeartbeat).TotalSeconds >= HeartbeatIntervalSeconds)
            {
                var heartbeatMessage = $"[{HeartbeatIntervalSeconds}s heartbeat] {message ?? "Waiting..."}";
                Console.WriteLine(heartbeatMessage);
                lastHeartbeat = now;
            }
            else if (!string.IsNullOrEmpty(message))
            {
                Console.Error.WriteLine($"[{(int)elapsed}s] {message}");
            }

            var interval = _intervals[Math.Min(intervalIndex, _intervals.Length - 1)];
            if (intervalIndex >= _intervals.Length) interval = _maxIntervalSeconds;
            intervalIndex++;

            await Task.Delay(interval * 1000, cancellationToken);
        }

        throw new OperationCanceledException("Polling was cancelled");
    }
}
