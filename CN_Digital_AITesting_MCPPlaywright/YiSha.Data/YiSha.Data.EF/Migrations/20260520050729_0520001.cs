using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class _0520001 : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            // 仅当列存在时才删除
            migrationBuilder.Sql(@"IF EXISTS (SELECT 1 FROM sys.columns WHERE object_id = OBJECT_ID(N'[DebugInfoEntity]') AND name = N'IsRunFromStart')
            BEGIN
                DECLARE @var0 sysname;
                SELECT @var0 = [d].[name]
                FROM [sys].[default_constraints] [d]
                INNER JOIN [sys].[columns] [c] ON [d].[parent_column_id] = [c].[column_id] AND [d].[parent_object_id] = [c].[object_id]
                WHERE ([d].[parent_object_id] = OBJECT_ID(N'[DebugInfoEntity]') AND [c].[name] = N'IsRunFromStart');
                IF @var0 IS NOT NULL EXEC(N'ALTER TABLE [DebugInfoEntity] DROP CONSTRAINT [' + @var0 + '];');
                ALTER TABLE [DebugInfoEntity] DROP COLUMN [IsRunFromStart];
            END");

            migrationBuilder.Sql(@"IF EXISTS (SELECT 1 FROM sys.columns WHERE object_id = OBJECT_ID(N'[DebugInfoEntity]') AND name = N'RunBatchGuid')
            BEGIN
                ALTER TABLE [DebugInfoEntity] DROP COLUMN [RunBatchGuid];
            END");

            migrationBuilder.AddColumn<bool>(
                name: "IsRunFromStart",
                table: "TestCaseRunHistoryEntity",
                type: "bit",
                nullable: false,
                defaultValue: false);

            migrationBuilder.AddColumn<string>(
                name: "RunBatchGuid",
                table: "TestCaseRunHistoryEntity",
                type: "nvarchar(50)",
                maxLength: 50,
                nullable: true);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            // 仅当列存在时才删除
            migrationBuilder.Sql(@"IF EXISTS (SELECT 1 FROM sys.columns WHERE object_id = OBJECT_ID(N'[TestCaseRunHistoryEntity]') AND name = N'IsRunFromStart')
            BEGIN
                ALTER TABLE [TestCaseRunHistoryEntity] DROP COLUMN [IsRunFromStart];
            END");

            migrationBuilder.Sql(@"IF EXISTS (SELECT 1 FROM sys.columns WHERE object_id = OBJECT_ID(N'[TestCaseRunHistoryEntity]') AND name = N'RunBatchGuid')
            BEGIN
                ALTER TABLE [TestCaseRunHistoryEntity] DROP COLUMN [RunBatchGuid];
            END");

            // 仅当列不存在时才添加
            migrationBuilder.Sql(@"IF NOT EXISTS (SELECT 1 FROM sys.columns WHERE object_id = OBJECT_ID(N'[DebugInfoEntity]') AND name = N'IsRunFromStart')
            BEGIN
                ALTER TABLE [DebugInfoEntity] ADD [IsRunFromStart] bit NOT NULL DEFAULT 0;
            END");

            migrationBuilder.Sql(@"IF NOT EXISTS (SELECT 1 FROM sys.columns WHERE object_id = OBJECT_ID(N'[DebugInfoEntity]') AND name = N'RunBatchGuid')
            BEGIN
                ALTER TABLE [DebugInfoEntity] ADD [RunBatchGuid] nvarchar(50) NULL;
            END");
        }
    }
}
