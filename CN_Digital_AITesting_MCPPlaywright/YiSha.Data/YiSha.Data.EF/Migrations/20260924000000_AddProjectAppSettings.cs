using Microsoft.EntityFrameworkCore.Infrastructure;
using Microsoft.EntityFrameworkCore.Migrations;
using YiSha.Data.EF;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <summary>
    /// 项目级 App 渠道配置 (spec: app-ux-journey-design §3.3/P0-2):
    /// adds the nullable AppSettingsJson column to ProjectEntity so the
    /// project-level default platform / Appium server config can be stored
    /// per project (source of the create-case drawer default platform).
    ///
    /// Column on ProjectEntity:
    ///   - AppSettingsJson  NVARCHAR(MAX) NULL
    ///     JSON shape: {"appPlatform":"web|android|ios","appiumServerUrl":"..."}
    ///
    /// Kept separate from SemanticSnapshotJson (versioned semantic snapshot
    /// with its own version-increment contract) — do not merge the two.
    ///
    /// Idempotent: ADD COLUMN wrapped in an INFORMATION_SCHEMA check,
    /// mirroring 20260908020000_AddRoleHandleFieldsToTestCaseEntity.
    /// Down() drops the column (also idempotent via IF EXISTS check).
    /// </summary>
    [DbContext(typeof(SqlServerDbContext))]
    [Migration("20260924000000_AddProjectAppSettings")]
    public partial class AddProjectAppSettings : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            // ProjectEntity.AppSettingsJson (NVARCHAR(MAX), NULL)
            migrationBuilder.Sql(@"
        IF NOT EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'ProjectEntity'
              AND COLUMN_NAME = 'AppSettingsJson'
        )
        BEGIN
            ALTER TABLE [dbo].[ProjectEntity]
            ADD AppSettingsJson NVARCHAR(MAX) NULL;
        END
        ");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            // Drop ProjectEntity.AppSettingsJson
            migrationBuilder.Sql(@"
        IF EXISTS (
            SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
            WHERE TABLE_NAME = 'ProjectEntity'
              AND COLUMN_NAME = 'AppSettingsJson'
        )
        BEGIN
            ALTER TABLE [dbo].[ProjectEntity] DROP COLUMN AppSettingsJson;
        END
        ");
        }
    }
}
