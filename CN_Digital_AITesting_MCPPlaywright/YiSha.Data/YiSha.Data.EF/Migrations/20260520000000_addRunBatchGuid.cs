using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class addRunBatchGuid : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            // 仅当列不存在时才添加
            migrationBuilder.Sql(@"IF NOT EXISTS (SELECT 1 FROM sys.columns WHERE object_id = OBJECT_ID(N'[TestCaseRunHistoryEntity]') AND name = N'IsRunFromStart')
            BEGIN
                ALTER TABLE [TestCaseRunHistoryEntity] ADD [IsRunFromStart] bit NOT NULL DEFAULT 0;
            END");

            migrationBuilder.Sql(@"IF NOT EXISTS (SELECT 1 FROM sys.columns WHERE object_id = OBJECT_ID(N'[TestCaseRunHistoryEntity]') AND name = N'RunBatchGuid')
            BEGIN
                ALTER TABLE [TestCaseRunHistoryEntity] ADD [RunBatchGuid] nvarchar(50) NULL;
            END");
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
        }
    }
}