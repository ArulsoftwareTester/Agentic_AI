using System;
using System.IO;
using System.Linq;
using System.Reflection;
using FluentAssertions;
using NUnit.Framework;
using YiSha.Entity.AIMCPPlaywright;

namespace YiSha.BusinessTest.AIMCPPlaywright
{
    /// <summary>
    /// B18: DiagnosticReport column migration completeness — source-contract tests.
    ///
    /// Root cause being guarded against:
    ///   The original migration 20260813140000_Add_DiagnosticReport_To_RunResult.cs
    ///   was hand-written using raw SQL (migrationBuilder.Sql) and only added the
    ///   DiagnosticReport column to TestCaseRunResultEntity table. It missed
    ///   LockTestCaseQueryEntity, which inherits from BaseTestCaseRunResultEntity
    ///   and therefore has the DiagnosticReport property in its C# model.
    ///
    ///   EF Core generated INSERT/UPDATE/SELECT SQL referencing the DiagnosticReport
    ///   column on LockTestCaseQueryEntity, but the DB table did not have the column
    ///   → "Invalid column name 'DiagnosticReport'" during EndRunAsync /
    ///   AutoLockPassedSteps / AutoLockHealed.
    ///
    /// Fix:
    ///   1. New migration 20260815120000_Add_DiagnosticReport_To_LockTestCaseQuery.cs
    ///      adds the column to LockTestCaseQueryEntity (idempotent, same pattern as
    ///      the original migration).
    ///   2. ModelSnapshot updated to reflect DiagnosticReport on both entities.
    ///   3. SQL INSERT in TestCaseRunResultService.LockTestCaseQuery includes
    ///      DiagnosticReport column on both target (LockTestCaseQueryEntity) and
    ///      source (TestCaseRunResultEntity) sides, so lock records preserve the
    ///      diagnostic report.
    ///
    /// These tests guard against regression: any future migration that adds a
    /// BaseTestCaseRunResultEntity column must update BOTH tables, and the
    /// snapshot must reflect both.
    /// </summary>
    [TestFixture]
    public class DiagnosticReportMigrationTests
    {
        // ── Entity model contract ────────────────────────────────────────

        #region Entity model: DiagnosticReport property present on both entities

        [Test]
        public void BaseTestCaseRunResultEntity_HasDiagnosticReportProperty()
        {
            // Arrange / Act
            PropertyInfo prop = typeof(BaseTestCaseRunResultEntity)
                .GetProperty("DiagnosticReport",
                    BindingFlags.Instance | BindingFlags.Public);

            // Assert
            prop.Should().NotBeNull(
                "BaseTestCaseRunResultEntity must define DiagnosticReport — " +
                "it is the storage field for the 3-segment diagnosis JSON produced " +
                "by FailureAnalysisBLL.GetAiSuggestionAsync");
            prop.PropertyType.Should().Be(typeof(string),
                "DiagnosticReport stores JSON — must be string (mapped to NVARCHAR(MAX))");
        }

        [Test]
        public void TestCaseRunResultEntity_InheritsDiagnosticReportProperty()
        {
            // TestCaseRunResultEntity inherits BaseTestCaseRunResultEntity, so the
            // DiagnosticReport property is inherited. Verify the inheritance chain
            // is intact — if BaseTestCaseRunResultEntity loses DiagnosticReport,
            // this test fails (and EF Core would generate SQL without the column).
            PropertyInfo prop = typeof(TestCaseRunResultEntity)
                .GetProperty("DiagnosticReport",
                    BindingFlags.Instance | BindingFlags.Public);

            prop.Should().NotBeNull(
                "TestCaseRunResultEntity must expose DiagnosticReport (inherited from " +
                "BaseTestCaseRunResultEntity) so EF Core generates SQL with the column");
            prop.PropertyType.Should().Be(typeof(string));
        }

        [Test]
        public void LockTestCaseQueryEntity_InheritsDiagnosticReportProperty()
        {
            // This is the regression guard for the bug: the original migration missed
            // LockTestCaseQueryEntity. If the C# entity has the property but the DB
            // table does not, EF Core operations on this table will fail.
            PropertyInfo prop = typeof(LockTestCaseQueryEntity)
                .GetProperty("DiagnosticReport",
                    BindingFlags.Instance | BindingFlags.Public);

            prop.Should().NotBeNull(
                "LockTestCaseQueryEntity must expose DiagnosticReport (inherited from " +
                "BaseTestCaseRunResultEntity). Without the DB column, EF Core would " +
                "throw 'Invalid column name DiagnosticReport'");
            prop.PropertyType.Should().Be(typeof(string));
        }

        [Test]
        public void LockTestCaseQueryEntity_InheritsFromBaseTestCaseRunResultEntity()
        {
            // Inheritance contract — LockTestCaseQueryEntity shares the same schema
            // as TestCaseRunResultEntity. Any column added to BaseTestCaseRunResultEntity
            // must be added to BOTH DB tables.
            typeof(LockTestCaseQueryEntity).IsSubclassOf(typeof(BaseTestCaseRunResultEntity))
                .Should().BeTrue(
                    "LockTestCaseQueryEntity must inherit BaseTestCaseRunResultEntity — " +
                    "this is why the two DB tables share schema");
        }

        #endregion

        // ── Source-contract: migration files ────────────────────────────────

        #region Source-contract: 20260813140000 migration (original)

        [Test]
        public void Source_OriginalMigration_AddsDiagnosticReportToTestCaseRunResultEntity()
        {
            string sourcePath = ResolveMigrationPath(
                "20260813140000_Add_DiagnosticReport_To_RunResult.cs");
            if (!File.Exists(sourcePath))
                Assert.Ignore($"Original migration not found at {sourcePath}");

            string source = File.ReadAllText(sourcePath);

            source.Should().Contain("TestCaseRunResultEntity",
                "original migration must add DiagnosticReport to TestCaseRunResultEntity");
            source.Should().Contain("DiagnosticReport",
                "original migration must reference the DiagnosticReport column");
            source.Should().Contain("ALTER TABLE",
                "original migration must ALTER TABLE to add the column");
        }

        [Test]
        public void Source_OriginalMigration_OnlyTargetsTestCaseRunResultEntity()
        {
            // This test documents the bug: the original migration targets ONLY
            // TestCaseRunResultEntity. LockTestCaseQueryEntity is missing.
            // (We keep this as a "characterization test" — the original migration
            // is part of the historical record and we don't modify it; the fix is
            // in a separate migration.)
            string sourcePath = ResolveMigrationPath(
                "20260813140000_Add_DiagnosticReport_To_RunResult.cs");
            if (!File.Exists(sourcePath))
                Assert.Ignore($"Original migration not found at {sourcePath}");

            string source = File.ReadAllText(sourcePath);

            source.Should().NotContain("LockTestCaseQueryEntity",
                "original migration did NOT add the column to LockTestCaseQueryEntity — " +
                "this is the bug that the follow-up migration 20260815120000 fixes");
        }

        #endregion

        #region Source-contract: 20260815120000 migration (fix)

        [Test]
        public void Source_FixMigration_AddsDiagnosticReportToLockTestCaseQueryEntity()
        {
            string sourcePath = ResolveMigrationPath(
                "20260815120000_Add_DiagnosticReport_To_LockTestCaseQuery.cs");
            if (!File.Exists(sourcePath))
                Assert.Ignore($"Fix migration not found at {sourcePath}");

            string source = File.ReadAllText(sourcePath);

            source.Should().Contain("LockTestCaseQueryEntity",
                "fix migration must add DiagnosticReport to LockTestCaseQueryEntity");
            source.Should().Contain("DiagnosticReport",
                "fix migration must reference the DiagnosticReport column");
            source.Should().Contain("ALTER TABLE",
                "fix migration must ALTER TABLE to add the column");
        }

        [Test]
        public void Source_FixMigration_IsIdempotent()
        {
            // Mirrors the original migration's idempotent pattern — re-running must
            // not fail. Critical for production safety.
            string sourcePath = ResolveMigrationPath(
                "20260815120000_Add_DiagnosticReport_To_LockTestCaseQuery.cs");
            if (!File.Exists(sourcePath))
                Assert.Ignore($"Fix migration not found at {sourcePath}");

            string source = File.ReadAllText(sourcePath);

            source.Should().Contain("IF NOT EXISTS",
                "fix migration must guard ALTER TABLE with IF NOT EXISTS for idempotency");
            source.Should().Contain("INFORMATION_SCHEMA.COLUMNS",
                "fix migration must use INFORMATION_SCHEMA to detect column existence");
        }

        [Test]
        public void Source_FixMigration_HasDownMethod()
        {
            string sourcePath = ResolveMigrationPath(
                "20260815120000_Add_DiagnosticReport_To_LockTestCaseQuery.cs");
            if (!File.Exists(sourcePath))
                Assert.Ignore($"Fix migration not found at {sourcePath}");

            string source = File.ReadAllText(sourcePath);

            source.Should().Contain("override void Down",
                "fix migration must have a Down() method for rollback");
            source.Should().Contain("IF EXISTS",
                "Down() must guard DROP COLUMN with IF EXISTS for idempotency");
        }

        #endregion

        // ── Source-contract: ModelSnapshot ────────────────────────────────────

        #region Source-contract: ModelSnapshot reflects both entities

        [Test]
        public void Source_ModelSnapshot_HasDiagnosticReportOnTestCaseRunResultEntity()
        {
            string sourcePath = ResolveModelSnapshotPath();
            if (!File.Exists(sourcePath))
                Assert.Ignore($"ModelSnapshot not found at {sourcePath}");

            string source = File.ReadAllText(sourcePath);

            // ModelSnapshot contains entries for both entities. The DiagnosticReport
            // property must be defined inside BOTH entity blocks. We verify presence
            // of the property string and that it appears at least twice in the snapshot
            // (once per entity).
            int occurrences = CountOccurrences(source, "\"DiagnosticReport\"");
            occurrences.Should().BeGreaterOrEqualTo(2,
                "ModelSnapshot must define DiagnosticReport property for BOTH " +
                "TestCaseRunResultEntity and LockTestCaseQueryEntity. " +
                $"Found {occurrences} occurrence(s).");
        }

        [Test]
        public void Source_ModelSnapshot_BothEntityBlocksPresent()
        {
            // Verify the snapshot has both entity blocks (sanity check).
            string sourcePath = ResolveModelSnapshotPath();
            if (!File.Exists(sourcePath))
                Assert.Ignore($"ModelSnapshot not found at {sourcePath}");

            string source = File.ReadAllText(sourcePath);

            source.Should().Contain("\"YiSha.Entity.AIMCPPlaywright.LockTestCaseQueryEntity\"",
                "snapshot must have LockTestCaseQueryEntity entity block");
            source.Should().Contain("\"YiSha.Entity.AIMCPPlaywright.TestCaseRunResultEntity\"",
                "snapshot must have TestCaseRunResultEntity entity block");
        }

        #endregion

        // ── Source-contract: SQL INSERT in LockTestCaseQuery ────────────────

        #region Source-contract: SQL INSERT preserves DiagnosticReport

        [Test]
        public void Source_LockTestCaseQuerySqlInsert_IncludesDiagnosticReportColumn()
        {
            // The SQL INSERT in TestCaseRunResultService.LockTestCaseQuery copies
            // TestCaseRunResultEntity → LockTestCaseQueryEntity. Both the column
            // list (target) and SELECT list (source) must include DiagnosticReport
            // so lock records preserve the diagnostic report across re-runs.
            string sourcePath = ResolveServicePath(
                "YiSha.Business", "YiSha.Service", "AIMCPPlaywright",
                "TestCaseRunResultService.cs");
            if (!File.Exists(sourcePath))
                Assert.Ignore($"TestCaseRunResultService.cs not found at {sourcePath}");

            string source = File.ReadAllText(sourcePath);

            // The INSERT statement must list DiagnosticReport in the target column
            // list AND in the SELECT source column list.
            source.Should().Contain("insert into [dbo].[LockTestCaseQueryEntity]",
                "LockTestCaseQuery method must have the INSERT statement");
            source.Should().Contain("DiagnosticReport",
                "INSERT SQL must reference DiagnosticReport column so lock records " +
                "preserve the diagnostic report when copying from RunResult to Lock");
        }

        [Test]
        public void Source_LockTestCaseQuerySqlInsert_TargetAndSourceColumnsMatch()
        {
            // Contract: the target column list (after the table name in parentheses)
            // and the source SELECT list must have matching DiagnosticReport entries.
            // A mismatch (target has it but source doesn't, or vice versa) would
            // cause a SQL error or silent NULL overwrites.
            string sourcePath = ResolveServicePath(
                "YiSha.Business", "YiSha.Service", "AIMCPPlaywright",
                "TestCaseRunResultService.cs");
            if (!File.Exists(sourcePath))
                Assert.Ignore($"TestCaseRunResultService.cs not found at {sourcePath}");

            string source = File.ReadAllText(sourcePath);

            // Count occurrences of "DiagnosticReport" in the INSERT statement
            // (the line containing "insert into [dbo].[LockTestCaseQueryEntity]").
            int insertLineIdx = -1;
            string[] lines = source.Split('\n');
            for (int i = 0; i < lines.Length; i++)
            {
                if (lines[i].Contains("insert into [dbo].[LockTestCaseQueryEntity]"))
                {
                    insertLineIdx = i;
                    break;
                }
            }
            insertLineIdx.Should().BeGreaterOrEqualTo(0,
                "INSERT statement must exist in TestCaseRunResultService");

            string insertLine = lines[insertLineIdx];
            int occurrences = CountOccurrences(insertLine, "DiagnosticReport");
            occurrences.Should().Be(2,
                "INSERT SQL line must reference DiagnosticReport exactly twice — " +
                "once in the target column list (insert into ... (... DiagnosticReport)) " +
                "and once in the source SELECT list (select ... DiagnosticReport from ...). " +
                $"Found {occurrences} occurrence(s).");
        }

        #endregion

        // ── Helpers ────────────────────────────────────────────────────────

        private static string ResolveMigrationPath(string migrationFileName)
        {
            string baseDir = AppDomain.CurrentDomain.BaseDirectory;
            string current = baseDir;
            for (int i = 0; i < 8; i++)
            {
                string candidate = Path.Combine(current,
                    "YiSha.Data", "YiSha.Data.EF", "Migrations", migrationFileName);
                if (File.Exists(candidate)) return candidate;

                candidate = Path.Combine(current, "cn_digital_aitesting_mcpplaywright",
                    "YiSha.Data", "YiSha.Data.EF", "Migrations", migrationFileName);
                if (File.Exists(candidate)) return candidate;

                current = Directory.GetParent(current)?.FullName;
                if (current == null) break;
            }
            return Path.Combine(baseDir, "..", "..", "..", "..", "..",
                "YiSha.Data", "YiSha.Data.EF", "Migrations", migrationFileName);
        }

        private static string ResolveModelSnapshotPath()
        {
            return ResolveMigrationPath("SqlServerDbContextModelSnapshot.cs");
        }

        private static string ResolveServicePath(params string[] relativeParts)
        {
            string baseDir = AppDomain.CurrentDomain.BaseDirectory;
            string current = baseDir;
            for (int i = 0; i < 8; i++)
            {
                // Try with cn_digital_aitesting_mcpplaywright prefix
                string candidate = Path.Combine(current, "cn_digital_aitesting_mcpplaywright");
                foreach (var part in relativeParts)
                    candidate = Path.Combine(candidate, part);
                if (File.Exists(candidate)) return candidate;

                // Also try without the prefix (when running from solution root)
                candidate = current;
                foreach (var part in relativeParts)
                    candidate = Path.Combine(candidate, part);
                if (File.Exists(candidate)) return candidate;

                current = Directory.GetParent(current)?.FullName;
                if (current == null) break;
            }
            string[] fallbackParts = new string[relativeParts.Length + 5];
            fallbackParts[0] = baseDir;
            fallbackParts[1] = ".."; fallbackParts[2] = ".."; fallbackParts[3] = "..";
            fallbackParts[4] = "..";
            Array.Copy(relativeParts, 0, fallbackParts, 5, relativeParts.Length);
            return Path.Combine(fallbackParts);
        }

        private static int CountOccurrences(string haystack, string needle)
        {
            if (string.IsNullOrEmpty(haystack) || string.IsNullOrEmpty(needle))
                return 0;
            int count = 0;
            int idx = 0;
            while ((idx = haystack.IndexOf(needle, idx, StringComparison.Ordinal)) >= 0)
            {
                count++;
                idx += needle.Length;
            }
            return count;
        }
    }
}
