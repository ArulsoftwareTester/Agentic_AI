using System;
using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class AddSuiteEnableLoginMutex : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddColumn<string>(
                name: "DeferredReason",
                table: "TestCaseRunHistoryEntity",
                type: "nvarchar(50)",
                maxLength: 50,
                nullable: true);

            migrationBuilder.AddColumn<bool>(
                name: "EnableLoginMutex",
                table: "SuiteEntity",
                type: "bit",
                nullable: true);

            // Fix: 先截断超长数据，避免 AlterColumn 缩窄列宽时报 Error 2628 (String or binary data would be truncated)
            migrationBuilder.Sql("UPDATE [DebugInfoEntity] SET [ActualValue] = LEFT([ActualValue], 1000) WHERE [ActualValue] IS NOT NULL AND LEN([ActualValue]) > 1000");

            migrationBuilder.AlterColumn<string>(
                name: "ActualValue",
                table: "DebugInfoEntity",
                type: "nvarchar(1000)",
                maxLength: 1000,
                nullable: true,
                oldClrType: typeof(string),
                oldType: "nvarchar(max)",
                oldNullable: true);

            migrationBuilder.CreateTable(
                name: "TestCaseLoginMutexChain",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    ProjectId = table.Column<long>(type: "bigint", nullable: false),
                    SuiteId = table.Column<long>(type: "bigint", nullable: false),
                    RunBatchGuid = table.Column<string>(type: "nvarchar(100)", maxLength: 100, nullable: true),
                    TestCaseId = table.Column<long>(type: "bigint", nullable: false),
                    PredecessorTestCaseId = table.Column<long>(type: "bigint", nullable: false),
                    ChainOrder = table.Column<int>(type: "int", nullable: false),
                    LoginKey = table.Column<string>(type: "nvarchar(200)", maxLength: 200, nullable: true),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_TestCaseLoginMutexChain", x => x.Id);
                });
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropTable(
                name: "TestCaseLoginMutexChain");

            migrationBuilder.DropColumn(
                name: "DeferredReason",
                table: "TestCaseRunHistoryEntity");

            migrationBuilder.DropColumn(
                name: "EnableLoginMutex",
                table: "SuiteEntity");

            migrationBuilder.AlterColumn<string>(
                name: "ActualValue",
                table: "DebugInfoEntity",
                type: "nvarchar(max)",
                nullable: true,
                oldClrType: typeof(string),
                oldType: "nvarchar(1000)",
                oldMaxLength: 1000,
                oldNullable: true);
        }
    }
}
