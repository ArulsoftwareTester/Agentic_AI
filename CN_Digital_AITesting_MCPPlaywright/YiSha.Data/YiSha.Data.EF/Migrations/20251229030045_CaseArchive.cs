using System;
using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class CaseArchive : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddColumn<long>(
                name: "CasetempId",
                table: "TestCaseEntity",
                type: "bigint",
                nullable: false,
                defaultValue: 0L);

            migrationBuilder.AddColumn<long>(
                name: "OptimizeBatchLogId",
                table: "TestCaseEntity",
                type: "bigint",
                nullable: false,
                defaultValue: 0L);

            migrationBuilder.CreateTable(
                name: "CaseArchiveEntity",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    ProjectId = table.Column<long>(type: "bigint", nullable: false),
                    FileUploadId = table.Column<long>(type: "bigint", nullable: false),
                    TestId = table.Column<string>(type: "nvarchar(100)", maxLength: 100, nullable: true),
                    TestName = table.Column<string>(type: "nvarchar(500)", maxLength: 500, nullable: true),
                    TestCaseDetail = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Module = table.Column<string>(type: "nvarchar(200)", maxLength: 200, nullable: true),
                    Priority = table.Column<int>(type: "int", nullable: false),
                    Status = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    ExpectedResult = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Preconditions = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    RoleId = table.Column<string>(type: "nvarchar(200)", maxLength: 200, nullable: true),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_CaseArchiveEntity", x => x.Id);
                });

            migrationBuilder.CreateTable(
                name: "CaseTempEntity",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    ProjectId = table.Column<long>(type: "bigint", nullable: false),
                    FileUploadId = table.Column<long>(type: "bigint", nullable: false),
                    TestId = table.Column<string>(type: "nvarchar(100)", maxLength: 100, nullable: true),
                    TestName = table.Column<string>(type: "nvarchar(500)", maxLength: 500, nullable: true),
                    TestCaseDetail = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Module = table.Column<string>(type: "nvarchar(200)", maxLength: 200, nullable: true),
                    Priority = table.Column<int>(type: "int", nullable: false),
                    ExpectedResult = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Preconditions = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    RoleId = table.Column<string>(type: "nvarchar(200)", maxLength: 200, nullable: true),
                    Status = table.Column<int>(type: "int", nullable: true),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_CaseTempEntity", x => x.Id);
                });

            migrationBuilder.CreateTable(
                name: "OptimizeBatchLogEntity",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    ProjectId = table.Column<long>(type: "bigint", nullable: false),
                    UserName = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_OptimizeBatchLogEntity", x => x.Id);
                });

            migrationBuilder.CreateTable(
                name: "OptimizeInsightEntity",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    CaseTempId = table.Column<long>(type: "bigint", nullable: false),
                    OptimizeBatchLogId = table.Column<long>(type: "bigint", nullable: false),
                    Module = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_OptimizeInsightEntity", x => x.Id);
                });
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropTable(
                name: "CaseArchiveEntity");

            migrationBuilder.DropTable(
                name: "CaseTempEntity");

            migrationBuilder.DropTable(
                name: "OptimizeBatchLogEntity");

            migrationBuilder.DropTable(
                name: "OptimizeInsightEntity");

            migrationBuilder.DropColumn(
                name: "CasetempId",
                table: "TestCaseEntity");

            migrationBuilder.DropColumn(
                name: "OptimizeBatchLogId",
                table: "TestCaseEntity");
        }
    }
}
