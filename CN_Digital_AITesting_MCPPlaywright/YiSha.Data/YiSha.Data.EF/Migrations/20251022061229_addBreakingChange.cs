using System;
using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class addBreakingChange : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.CreateTable(
                name: "BreakingChangeAndTestCaseMappingEntity",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    BreakingChangeID = table.Column<long>(type: "bigint", nullable: false),
                    TestCaseID = table.Column<long>(type: "bigint", nullable: false),
                    Effect = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Status = table.Column<int>(type: "int", nullable: false),
                    Type = table.Column<int>(type: "int", nullable: false),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_BreakingChangeAndTestCaseMappingEntity", x => x.Id);
                });

            migrationBuilder.CreateTable(
                name: "BreakingChangeEntity",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    ChangeName = table.Column<string>(type: "nvarchar(200)", maxLength: 200, nullable: true),
                    ChangeDescription = table.Column<string>(type: "nvarchar(200)", maxLength: 200, nullable: true),
                    ChangeStatus = table.Column<int>(type: "int", nullable: false),
                    ReleaseVersion = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    ChangeID = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Module = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    ChangeType = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    ChangeTitle = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    CompareStatus = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_BreakingChangeEntity", x => x.Id);
                });

            migrationBuilder.CreateTable(
                name: "BreakingChangeImportHistoryEntity",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    ReleaseVersion = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    ChangeID = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Module = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    ChangeType = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    ChangeTitle = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    ChangeDescription = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    CompareStatus = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    ImportTime = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    ImportUser = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_BreakingChangeImportHistoryEntity", x => x.Id);
                });

            migrationBuilder.CreateTable(
                name: "TestCaseTempEntity",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    ProjectId = table.Column<long>(type: "bigint", nullable: false),
                    AccountId = table.Column<long>(type: "bigint", nullable: false),
                    LibraryId = table.Column<long>(type: "bigint", nullable: false),
                    FileUploadId = table.Column<long>(type: "bigint", nullable: false),
                    TestId = table.Column<string>(type: "nvarchar(100)", maxLength: 100, nullable: true),
                    TestName = table.Column<string>(type: "nvarchar(200)", maxLength: 200, nullable: true),
                    TestCaseDetail = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Module = table.Column<string>(type: "nvarchar(200)", maxLength: 200, nullable: true),
                    Priority = table.Column<int>(type: "int", nullable: false),
                    Status = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    ExpectedResult = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    ActualResult = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    RunResult = table.Column<int>(type: "int", nullable: false),
                    RunStatus = table.Column<int>(type: "int", nullable: false),
                    RunGuid = table.Column<string>(type: "nvarchar(50)", maxLength: 50, nullable: true),
                    PostResult = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    IsLockQuery = table.Column<bool>(type: "bit", nullable: false),
                    MD5 = table.Column<string>(type: "nvarchar(50)", maxLength: 50, nullable: true),
                    IsMonitor = table.Column<bool>(type: "bit", nullable: false),
                    StartRunTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    EndRunTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    Tag = table.Column<string>(type: "nvarchar(200)", maxLength: 200, nullable: true),
                    TestStepComplete = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    TestPhase = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_TestCaseTempEntity", x => x.Id);
                });
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropTable(
                name: "BreakingChangeAndTestCaseMappingEntity");

            migrationBuilder.DropTable(
                name: "BreakingChangeEntity");

            migrationBuilder.DropTable(
                name: "BreakingChangeImportHistoryEntity");

            migrationBuilder.DropTable(
                name: "TestCaseTempEntity");
        }
    }
}
