using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    /// <summary>
    /// Spec: MCPPlaywright-RunGuid-Stability-Spec.md (Option C)
    /// 为 TestCaseRunHistoryEntity / TestCaseRunResultEntity / LockTestCaseQueryEntity 添加 LogicalRunGuid 字段。
    /// LogicalRunGuid 在记录创建时生成，按 (TestCaseId+EnvironmentId+SuiteId) 三元组稳定不变，
    /// 用于前端查询、locked step GenPhase 保留等"用例身份"场景。
    /// 旧数据 LogicalRunGuid 为 NULL，本 migration 用 NEWID() 回填默认值（用户要求：默认值由 EF 处理）。
    /// </summary>
    public partial class AddLogicalRunGuid : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            // TestCaseRunHistoryEntity: 添加 LogicalRunGuid 列
            migrationBuilder.AddColumn<string>(
                name: "LogicalRunGuid",
                table: "TestCaseRunHistoryEntity",
                type: "nvarchar(50)",
                maxLength: 50,
                nullable: true);

            // TestCaseRunResultEntity: 添加 LogicalRunGuid 列
            migrationBuilder.AddColumn<string>(
                name: "LogicalRunGuid",
                table: "TestCaseRunResultEntity",
                type: "nvarchar(50)",
                maxLength: 50,
                nullable: true);

            // LockTestCaseQueryEntity: 添加 LogicalRunGuid 列（继承自 BaseTestCaseRunResultEntity）
            migrationBuilder.AddColumn<string>(
                name: "LogicalRunGuid",
                table: "LockTestCaseQueryEntity",
                type: "nvarchar(50)",
                maxLength: 50,
                nullable: true);

            // Spec: Option C — 旧数据默认值回填（用户要求：默认值由 EF migration 处理，禁止手动 SQL 脚本）
            // 旧记录 LogicalRunGuid 为 NULL，用 NEWID() 回填，保证字段不为空。
            // 旧数据的 LogicalRunGuid 不会跨表关联（各自独立 NewGuid），但代码层查询时会用 TestCaseId 兜底，不影响功能。
            migrationBuilder.Sql(@"UPDATE [TestCaseRunHistoryEntity] SET [LogicalRunGuid] = CONVERT(NVARCHAR(50), NEWID()) WHERE [LogicalRunGuid] IS NULL");
            migrationBuilder.Sql(@"UPDATE [TestCaseRunResultEntity] SET [LogicalRunGuid] = CONVERT(NVARCHAR(50), NEWID()) WHERE [LogicalRunGuid] IS NULL");
            migrationBuilder.Sql(@"UPDATE [LockTestCaseQueryEntity] SET [LogicalRunGuid] = CONVERT(NVARCHAR(50), NEWID()) WHERE [LogicalRunGuid] IS NULL");

            // 索引：加速按 LogicalRunGuid 查询 RunHistory
            migrationBuilder.CreateIndex(
                name: "IX_TestCaseRunHistoryEntity_LogicalRunGuid",
                table: "TestCaseRunHistoryEntity",
                column: "LogicalRunGuid");

            // 索引：加速按 LogicalRunGuid 查询 RunResult（前端查询主路径）
            migrationBuilder.CreateIndex(
                name: "IX_TestCaseRunResultEntity_LogicalRunGuid",
                table: "TestCaseRunResultEntity",
                column: "LogicalRunGuid");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropIndex(
                name: "IX_TestCaseRunResultEntity_LogicalRunGuid",
                table: "TestCaseRunResultEntity");

            migrationBuilder.DropIndex(
                name: "IX_TestCaseRunHistoryEntity_LogicalRunGuid",
                table: "TestCaseRunHistoryEntity");

            migrationBuilder.DropColumn(
                name: "LogicalRunGuid",
                table: "TestCaseRunResultEntity");

            migrationBuilder.DropColumn(
                name: "LogicalRunGuid",
                table: "TestCaseRunHistoryEntity");

            migrationBuilder.DropColumn(
                name: "LogicalRunGuid",
                table: "LockTestCaseQueryEntity");
        }
    }
}
