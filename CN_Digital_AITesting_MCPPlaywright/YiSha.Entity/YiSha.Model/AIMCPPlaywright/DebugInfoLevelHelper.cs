using System.Collections.Generic;
using System.Linq;
using YiSha.Enum.AIMCPPlaywright;

namespace YiSha.Entity.AIMCPPlaywright
{
    public static class DebugInfoLevelHelper
    {
        /// <summary>
        /// Filter by Category level (legacy, for DebugInfoLevel on SuiteEntity).
        /// </summary>
        public static List<DebugInfoEntry> FilterByLevel(
            List<DebugInfoEntry> entries,
            int maxLevel,
            bool isAdmin)
        {
            if (entries == null) return new List<DebugInfoEntry>();
            if (isAdmin) return entries;
            return entries.Where(e =>
            {
                if (int.TryParse(e.Category, out int level))
                    return level <= maxLevel;
                if (System.Enum.TryParse(typeof(DebugInfoCategory), e.Category, out object cat))
                    return (int)cat <= maxLevel;
                return true;
            }).ToList();
        }

        /// <summary>
        /// Filter by Severity. minSeverity=2 means only Error; 1 means Warn+Error; 0 means all.
        /// </summary>
        public static List<DebugInfoEntry> FilterBySeverity(
            List<DebugInfoEntry> entries,
            int minSeverity,
            bool isAdmin)
        {
            if (entries == null) return new List<DebugInfoEntry>();
            if (isAdmin) return entries;
            return entries.Where(e => e.Severity >= minSeverity).ToList();
        }

        public static bool IsVisible(int categoryLevel, int maxLevel, bool isAdmin)
        {
            if (isAdmin) return true;
            return categoryLevel <= maxLevel;
        }
    }
}
