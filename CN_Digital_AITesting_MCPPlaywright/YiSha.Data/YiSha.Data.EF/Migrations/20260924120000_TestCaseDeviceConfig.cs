using Microsoft.EntityFrameworkCore.Infrastructure;
using Microsoft.EntityFrameworkCore.Migrations;
using YiSha.Data.EF;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <summary>
    /// Role-level Appium device routing config (spec:
    /// appium-device-routing-by-role-design §3.1-3.2) — creates the
    /// TestCaseDeviceConfig table backing TestCaseDeviceConfigEntity.
    ///
    /// Columns:
    ///   - RoleId             NVARCHAR(200) NOT NULL — mount key (= TestCase.RoleId
    ///                        free string), filtered unique index below
    ///   - AppiumServerUrl    NVARCHAR(500) NOT NULL — e.g. http://127.0.0.1:4733
    ///   - DeviceUdid         NVARCHAR(100) NULL — null = server picks free device
    ///   - DeviceName         NVARCHAR(100) NULL — caps-only, not a routing key
    ///   - PlatformVersion    NVARCHAR(50)  NULL
    ///   - DefaultAppPackage  NVARCHAR(200) NULL — overridden by StartUrl app://
    ///   - ExtraCapabilitiesJson NVARCHAR(MAX) NULL — Role-level free caps (JSON object)
    ///   - IsActive           BIT NOT NULL DEFAULT 1 — inactive = default chain
    ///   - Base* audit columns (BaseExtensionEntity contract)
    ///
    /// Unique index UX_TestCaseDeviceConfig_RoleId is FILTERED on BaseIsDelete = 0
    /// so a soft-deleted config frees its RoleId for reuse.
    ///
    /// Id is BIGINT NOT NULL WITHOUT IDENTITY: YiSha entities get their Id from
    /// IdGeneratorHelper (BaseEntity.DatabaseGenerated=None, entity.Create()) —
    /// an IDENTITY column would make every Repository.Insert fail. The design
    /// doc's "IDENTITY(1,1)" sketch is superseded by the repo-wide convention
    /// (same shape as 20260811120000_AddHarnessBusinessTables).
    ///
    /// Idempotent: CREATE TABLE wrapped in OBJECT_ID check, index wrapped in a
    /// sys.indexes check, mirroring 20260924000000_AddProjectAppSettings.
    /// Down() drops the index then the table (also idempotent).
    /// </summary>
    [DbContext(typeof(SqlServerDbContext))]
    [Migration("20260924120000_TestCaseDeviceConfig")]
    public partial class TestCaseDeviceConfig : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql(@"
        IF OBJECT_ID(N'dbo.TestCaseDeviceConfig', N'U') IS NULL
        BEGIN
            CREATE TABLE [dbo].[TestCaseDeviceConfig] (
                [Id]                    BIGINT         NOT NULL,
                [RoleId]                NVARCHAR(200)  NOT NULL,
                [AppiumServerUrl]       NVARCHAR(500)  NOT NULL,
                [DeviceUdid]            NVARCHAR(100)  NULL,
                [DeviceName]            NVARCHAR(100)  NULL,
                [PlatformVersion]       NVARCHAR(50)   NULL,
                [DefaultAppPackage]     NVARCHAR(200)  NULL,
                [ExtraCapabilitiesJson] NVARCHAR(MAX)  NULL,
                [IsActive]              BIT            NOT NULL CONSTRAINT DF_TestCaseDeviceConfig_IsActive DEFAULT (1),
                [BaseCreateTime]        DATETIME2      NULL,
                [BaseCreatorId]         BIGINT         NULL,
                [BaseVersion]           INT            NULL,
                [BaseModifyTime]        DATETIME2      NULL,
                [BaseModifierId]        BIGINT         NULL,
                [BaseIsDelete]          INT            NOT NULL CONSTRAINT DF_TestCaseDeviceConfig_BaseIsDelete DEFAULT (0),
                CONSTRAINT [PK_TestCaseDeviceConfig] PRIMARY KEY CLUSTERED ([Id] ASC)
            );
        END
        IF NOT EXISTS (
            SELECT 1 FROM sys.indexes
            WHERE name = 'UX_TestCaseDeviceConfig_RoleId'
              AND object_id = OBJECT_ID(N'dbo.TestCaseDeviceConfig')
        )
        BEGIN
            CREATE UNIQUE INDEX UX_TestCaseDeviceConfig_RoleId
                ON [dbo].[TestCaseDeviceConfig] ([RoleId])
                WHERE [BaseIsDelete] = 0;   -- soft-deleted rows do not hold the unique key
        END
        ");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql(@"
        IF OBJECT_ID(N'dbo.TestCaseDeviceConfig', N'U') IS NOT NULL
        BEGIN
            IF EXISTS (
                SELECT 1 FROM sys.indexes
                WHERE name = 'UX_TestCaseDeviceConfig_RoleId'
                  AND object_id = OBJECT_ID(N'dbo.TestCaseDeviceConfig')
            )
            BEGIN
                DROP INDEX [UX_TestCaseDeviceConfig_RoleId] ON [dbo].[TestCaseDeviceConfig];
            END
            DROP TABLE [dbo].[TestCaseDeviceConfig];
        END
        ");
        }
    }
}
