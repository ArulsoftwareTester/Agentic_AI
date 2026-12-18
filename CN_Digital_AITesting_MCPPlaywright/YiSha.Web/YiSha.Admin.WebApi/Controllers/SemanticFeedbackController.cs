using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using Microsoft.AspNetCore.Authorization;
using Microsoft.AspNetCore.Mvc;
using Newtonsoft.Json;
using YiSha.Util;
using YiSha.Util.Model;

namespace YiSha.Admin.WebApi.Controllers
{
    /// <summary>
    /// Semantic-loop feedback API (M8). Lets the C# runtime report selector
    /// failures back to the harness so the next pipeline run can avoid the
    /// same failure modes.
    ///
    /// Endpoint:
    ///   POST /api/aimcpplaywright/semantic-feedback
    ///        Body: { "case_name", "step_index", "selector", "failure_type", "timestamp" }
    ///
    /// Security (M8):
    ///   1. Internal-token auth  — X-Internal-Token header must equal
    ///      SystemConfig.InternalApiToken (else 401). Bypasses the global
    ///      JWT AuthorizeFilterAttribute via the IgnoreToken whitelist entry
    ///      "/api/aimcpplaywright/".
    ///   2. Rate limiting         — 100 req/min per client IP (fixed window).
    ///      Exceeding returns 429 with Retry-After.
    ///   3. Idempotency           — Idempotency-Key header (5-min TTL).
    ///      A duplicate key within the TTL returns the cached 200 response.
    ///
    /// Storage:
    ///   Appends the report to
    ///     &lt;repo&gt;/CN_Digital_AITesting_MCPPlaywrightCMP/notes/testing_coworker/harness/selector_feedback.json
    ///   as a JSON array element (read-modify-write under a process-wide lock
    ///   so concurrent reports do not clobber each other).
    /// </summary>
    [Route("api/aimcpplaywright")]
    [ApiController]
    [AllowAnonymous]
    public class SemanticFeedbackController : ControllerBase
    {
        // ── Internal-token auth ──────────────────────────────────────────

        /// <summary>
        /// Read the X-Internal-Token header and compare it to the configured
        /// shared secret. Returns true when the request is authorized.
        /// Empty/unconfigured token → always rejects (fail-closed).
        /// </summary>
        private bool IsAuthorizedInternalToken()
        {
            var expected = GlobalContext.SystemConfig?.InternalApiToken;
            if (string.IsNullOrEmpty(expected))
            {
                return false;
            }
            var provided = Request.Headers["X-Internal-Token"].ToString();
            if (string.IsNullOrEmpty(provided))
            {
                return false;
            }
            // Constant-time compare so the token is not leaked via timing.
            return FixedTimeEqualsString(provided, expected);
        }

        private static bool FixedTimeEqualsString(string a, string b)
        {
            var ba = Encoding.UTF8.GetBytes(a ?? string.Empty);
            var bb = Encoding.UTF8.GetBytes(b ?? string.Empty);
            return CryptographicOperations.FixedTimeEquals(ba, bb);
        }

        // ── Rate limiting (100 req/min per IP, fixed window) ─────────────

        private const int RateLimitPerMinute = 100;
        private static readonly TimeSpan RateLimitWindow = TimeSpan.FromSeconds(60);

        private class RateBucket
        {
            public DateTime WindowStartUtc;
            public int Count;
        }

        private static readonly ConcurrentDictionary<string, RateBucket> _rateBuckets =
            new ConcurrentDictionary<string, RateBucket>();

        /// <summary>
        /// Returns the seconds until the current window resets, or null when
        /// the caller is still within budget. When the caller has exceeded
        /// 100 req/min, returns the seconds remaining in the window (used as
        /// the Retry-After header value).
        /// </summary>
        private int? CheckRateLimit(string ip, DateTime nowUtc)
        {
            var bucket = _rateBuckets.GetOrAdd(ip, _ => new RateBucket
            {
                WindowStartUtc = nowUtc,
                Count = 0
            });

            lock (bucket)
            {
                if ((nowUtc - bucket.WindowStartUtc) >= RateLimitWindow)
                {
                    bucket.WindowStartUtc = nowUtc;
                    bucket.Count = 0;
                }
                bucket.Count++;
                if (bucket.Count > RateLimitPerMinute)
                {
                    var elapsed = nowUtc - bucket.WindowStartUtc;
                    var remaining = RateLimitWindow - elapsed;
                    return remaining > TimeSpan.Zero
                        ? (int)Math.Ceiling(remaining.TotalSeconds)
                        : 1;
                }
            }
            return null;
        }

        // ── Idempotency (Idempotency-Key, 5-min TTL) ─────────────────────

        private static readonly TimeSpan IdempotencyTtl = TimeSpan.FromMinutes(5);

        private class IdempotencyEntry
        {
            public DateTime ExpiresAtUtc;
            public object CachedResponse;
        }

        private static readonly ConcurrentDictionary<string, IdempotencyEntry> _idempotencyCache =
            new ConcurrentDictionary<string, IdempotencyEntry>(StringComparer.OrdinalIgnoreCase);

        private static long _lastIdempotencySweepTicks;

        /// <summary>
        /// Opportunistic sweep of expired idempotency keys. Time-gated to at
        /// most one sweep per 60s so the per-request cost stays O(1) amortized
        /// while preventing unbounded growth of the cache.
        /// </summary>
        private static void SweepExpiredIdempotencyKeys(DateTime nowUtc)
        {
            var lastSweep = Interlocked.Read(ref _lastIdempotencySweepTicks);
            if (nowUtc.Ticks - lastSweep < TimeSpan.FromSeconds(60).Ticks)
            {
                return;
            }
            if (Interlocked.CompareExchange(ref _lastIdempotencySweepTicks, nowUtc.Ticks, lastSweep) != lastSweep)
            {
                return;
            }
            foreach (var key in _idempotencyCache.Keys)
            {
                if (_idempotencyCache.TryGetValue(key, out var entry) && entry.ExpiresAtUtc <= nowUtc)
                {
                    _idempotencyCache.TryRemove(key, out _);
                }
            }
        }

        private string TryGetIdempotencyKey()
        {
            var key = Request.Headers["Idempotency-Key"].ToString();
            return string.IsNullOrWhiteSpace(key) ? null : key.Trim();
        }

        // ── Endpoint ────────────────────────────────────────────────────

        /// <summary>
        /// POST /api/aimcpplaywright/semantic-feedback
        ///
        /// Receives a selector-failure report from the C# runtime and appends
        /// it to selector_feedback.json for the next harness pipeline run to
        /// consume.
        /// </summary>
        [HttpPost("semantic-feedback")]
        public IActionResult SemanticFeedback([FromBody] SemanticFeedbackInput input)
        {
            // 1. Internal-token auth (fail-closed).
            if (!IsAuthorizedInternalToken())
            {
                LogHelper.Warn(
                    "[SemanticFeedback] rejected — missing/invalid X-Internal-Token "
                    + $"path={Request.Path}, ip={GetClientIp()}");
                return Unauthorized(new { error = "missing or invalid X-Internal-Token" });
            }

            var nowUtc = DateTime.UtcNow;
            var ip = GetClientIp();

            // 2. Rate limit (100 req/min per IP).
            var retryAfter = CheckRateLimit(ip, nowUtc);
            if (retryAfter.HasValue)
            {
                LogHelper.Warn(
                    $"[SemanticFeedback] rate-limited — ip={ip}, retryAfter={retryAfter}s");
                Response.Headers["Retry-After"] = retryAfter.Value.ToString();
                return StatusCode(429, new { error = "rate limit exceeded", retry_after = retryAfter.Value });
            }

            // 3. Idempotency — return cached 200 for a duplicate key within TTL.
            var idempotencyKey = TryGetIdempotencyKey();
            SweepExpiredIdempotencyKeys(nowUtc);
            if (idempotencyKey != null &&
                _idempotencyCache.TryGetValue(idempotencyKey, out var cached) &&
                cached.ExpiresAtUtc > nowUtc)
            {
                LogHelper.Info(
                    $"[SemanticFeedback] idempotent replay — key={idempotencyKey}, "
                    + $"case={input?.CaseName ?? "(null)"}");
                return Ok(cached.CachedResponse);
            }

            // 4. Validate body.
            if (input == null || string.IsNullOrWhiteSpace(input.CaseName))
            {
                return BadRequest(new { error = "body must include case_name" });
            }

            // 5. Persist the feedback (side effect).
            var stored = AppendFeedback(input, ip, nowUtc);

            var response = new
            {
                status = "ok",
                case_name = input.CaseName,
                step_index = input.StepIndex,
                received = true,
                stored,
                received_at = nowUtc.ToString("o")
            };

            // 6. Cache the response for idempotent replays (5-min TTL).
            if (idempotencyKey != null)
            {
                _idempotencyCache[idempotencyKey] = new IdempotencyEntry
                {
                    ExpiresAtUtc = nowUtc + IdempotencyTtl,
                    CachedResponse = response
                };
            }

            LogHelper.Info(
                $"[SemanticFeedback] accepted — case={input.CaseName}, "
                + $"step={input.StepIndex}, failure_type={input.FailureType ?? "(none)"}, "
                + $"stored={stored}, ip={ip}, idempotency_key={(idempotencyKey ?? "(none)")}");
            return Ok(response);
        }

        // ── Helpers ──────────────────────────────────────────────────────

        private string GetClientIp()
        {
            var remote = HttpContext.Connection?.RemoteIpAddress?.ToString();
            return string.IsNullOrEmpty(remote) ? "unknown" : remote;
        }

        /// <summary>
        /// Append a feedback entry to selector_feedback.json (read-modify-write
        /// under a process-wide lock so concurrent reports do not clobber each
        /// other). Returns false when the write failed (logged; still returns
        /// 200 so the reporter does not retry-storm).
        /// </summary>
        private static readonly object _fileLock = new object();

        private bool AppendFeedback(SemanticFeedbackInput input, string ip, DateTime nowUtc)
        {
            try
            {
                var filePath = ResolveFeedbackPath();
                var dir = Path.GetDirectoryName(filePath);
                if (!string.IsNullOrEmpty(dir))
                {
                    Directory.CreateDirectory(dir);
                }

                var entry = new Dictionary<string, object>
                {
                    ["case_name"] = input.CaseName ?? "",
                    ["step_index"] = input.StepIndex,
                    ["selector"] = input.Selector ?? "",
                    ["failure_type"] = input.FailureType ?? "",
                    ["timestamp"] = input.Timestamp ?? "",
                    ["received_at"] = nowUtc.ToString("o"),
                    ["client_ip"] = ip,
                };

                lock (_fileLock)
                {
                    var list = new List<Dictionary<string, object>>();
                    // Use System.IO.File fully qualified: ControllerBase.File (inherited
                    // method) shadows the unqualified "File" name inside a controller.
                    if (System.IO.File.Exists(filePath))
                    {
                        try
                        {
                            var existing = System.IO.File.ReadAllText(filePath);
                            if (!string.IsNullOrWhiteSpace(existing))
                            {
                                var parsed = JsonConvert.DeserializeObject<List<Dictionary<string, object>>>(existing);
                                if (parsed != null)
                                {
                                    list = parsed;
                                }
                            }
                        }
                        catch (Exception ex)
                        {
                            // Corrupt file — start fresh but warn so it is noticed.
                            LogHelper.Warn(
                                $"[SemanticFeedback] existing selector_feedback.json unreadable "
                                + $"(will overwrite): {ex.Message}");
                        }
                    }
                    list.Add(entry);
                    System.IO.File.WriteAllText(filePath, JsonConvert.SerializeObject(list, Formatting.Indented));
                }
                return true;
            }
            catch (Exception ex)
            {
                LogHelper.Error($"[SemanticFeedback] failed to persist feedback: {ex.Message}");
                return false;
            }
        }

        /// <summary>
        /// Resolve the absolute path to selector_feedback.json.
        /// Priority:
        ///   1. env var SEMANTIC_FEEDBACK_REPO_ROOT (points to the CMP repo root)
        ///   2. walk up from ContentRootPath for a sibling
        ///      CN_Digital_AITesting_MCPPlaywrightCMP marker directory
        ///   3. fall back to a path relative to ContentRootPath
        /// Mirrors the resolution strategy used by ElementDnaRegistryController.
        /// </summary>
        private static string ResolveFeedbackPath()
        {
            // Not const — Path.Combine is not a constant expression.
            string relativePath = Path.Combine(
                "CN_Digital_AITesting_MCPPlaywrightCMP",
                "notes", "testing_coworker", "harness", "selector_feedback.json");

            var envRoot = Environment.GetEnvironmentVariable("SEMANTIC_FEEDBACK_REPO_ROOT");
            if (!string.IsNullOrEmpty(envRoot))
            {
                return Path.Combine(envRoot, relativePath);
            }

            var startDir = GlobalContext.HostingEnvironment?.ContentRootPath ?? AppContext.BaseDirectory;
            var dir = new DirectoryInfo(startDir);
            while (dir != null)
            {
                var markerDir = Path.Combine(dir.FullName, "CN_Digital_AITesting_MCPPlaywrightCMP");
                if (Directory.Exists(markerDir))
                {
                    return Path.Combine(dir.FullName, relativePath);
                }
                dir = dir.Parent;
            }
            return Path.Combine(startDir, relativePath);
        }
    }

    /// <summary>
    /// Body for POST /api/aimcpplaywright/semantic-feedback.
    /// </summary>
    public class SemanticFeedbackInput
    {
        /// <summary>Failed case name / id (required).</summary>
        public string CaseName { get; set; }
        /// <summary>0-based index of the failed step in the case.</summary>
        public int StepIndex { get; set; }
        /// <summary>The selector that failed to locate the target.</summary>
        public string Selector { get; set; }
        /// <summary>Failure category (e.g. "not_found", "stale", "timeout").</summary>
        public string FailureType { get; set; }
        /// <summary>Reporter-side ISO timestamp of the failure.</summary>
        public string Timestamp { get; set; }
    }
}
