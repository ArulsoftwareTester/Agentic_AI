using System;
using System.Threading;
using System.Threading.Tasks;
using YiSha.Util;

namespace YiSha.Business.AutoJob.AIMCPPlaywright
{
    /// <summary>
    /// P1 (batch-run-zero-pass-rate-fix/spec.md):
    /// Background watchdog that detects if AutoJob has stopped ticking.
    /// 
    /// AutoJob ticks every ~30s. If no tick is recorded in 5 minutes,
    /// this watchdog emits a CRITICAL alert log.
    /// 
    /// Usage: Call AutoJobHealthWatchdog.RecordTick() at the start of each
    /// PostTestCaseToAI execution. The watchdog runs a background timer
    /// that checks the last tick timestamp every 60s.
    /// </summary>
    public static class AutoJobHealthWatchdog
    {
        private static DateTime _lastTickUtc = DateTime.UtcNow;
        private static readonly TimeSpan _alertThreshold = TimeSpan.FromMinutes(5);
        private static readonly TimeSpan _checkInterval = TimeSpan.FromMinutes(1);
        private static Timer _watchdogTimer;
        private static bool _started = false;
        private static readonly object _startLock = new object();

        /// <summary>
        /// Called at the start of each AutoJob tick to record that the job is alive.
        /// </summary>
        public static void RecordTick()
        {
            _lastTickUtc = DateTime.UtcNow;
        }

        /// <summary>
        /// Start the watchdog background timer. Safe to call multiple times
        /// (only starts once).
        /// </summary>
        public static void Start()
        {
            if (_started) return;
            lock (_startLock)
            {
                if (_started) return;
                _started = true;
                _watchdogTimer = new Timer(CheckHealth, null, _checkInterval, _checkInterval);
                LogHelper.Info("[AutoJobWatchdog] Started — will alert if AutoJob stops ticking for 5 minutes");
            }
        }

        /// <summary>
        /// Stop the watchdog (called on application shutdown).
        /// </summary>
        public static void Stop()
        {
            _watchdogTimer?.Dispose();
            _watchdogTimer = null;
            _started = false;
        }

        private static void CheckHealth(object state)
        {
            var elapsed = DateTime.UtcNow - _lastTickUtc;
            if (elapsed > _alertThreshold)
            {
                LogHelper.Error($"[AutoJobWatchdog] CRITICAL: AutoJob has not ticked in {elapsed.TotalMinutes:F1} minutes! " +
                                $"Cases may be stranded as NoStart. Check Quartz scheduler and Backend health.");
            }
        }
    }
}
