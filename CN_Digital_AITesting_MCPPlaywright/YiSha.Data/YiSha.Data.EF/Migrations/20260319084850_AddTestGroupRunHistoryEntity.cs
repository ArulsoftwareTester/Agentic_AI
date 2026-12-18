using System;
using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class AddTestGroupRunHistoryEntity : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropTable(
                name: "TestGroupRelationshipEntity");

            migrationBuilder.AddColumn<int>(
                name: "GroupDesc",
                table: "TestGroupEntity",
                type: "int",
                nullable: false,
                defaultValue: 0);

            migrationBuilder.CreateTable(
                name: "TestGroupCaseMappingEntity",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    TestGroupId = table.Column<long>(type: "bigint", nullable: false),
                    TestcaseId = table.Column<long>(type: "bigint", nullable: false),
                    SortOrder = table.Column<int>(type: "int", nullable: false),
                    Status = table.Column<int>(type: "int", nullable: false),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_TestGroupCaseMappingEntity", x => x.Id);
                });

            migrationBuilder.CreateTable(
                name: "TestGroupRunHistoryEntity",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    TestGroupId = table.Column<long>(type: "bigint", nullable: false),
                    ProjectId = table.Column<long>(type: "bigint", nullable: false),
                    EnvironmentId = table.Column<long>(type: "bigint", nullable: false),
                    RunGuid = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    RunStatus = table.Column<int>(type: "int", nullable: false),
                    RunResult = table.Column<int>(type: "int", nullable: false),
                    StartRunTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    EndRunTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    TotalCaseCount = table.Column<int>(type: "int", nullable: false),
                    CurrentSortOrder = table.Column<int>(type: "int", nullable: false),
                    ContinueOnFailure = table.Column<int>(type: "int", nullable: false),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_TestGroupRunHistoryEntity", x => x.Id);
                });
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropTable(
                name: "TestGroupCaseMappingEntity");

            migrationBuilder.DropTable(
                name: "TestGroupRunHistoryEntity");

            migrationBuilder.DropColumn(
                name: "GroupDesc",
                table: "TestGroupEntity");

            migrationBuilder.CreateTable(
                name: "TestGroupRelationshipEntity",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    Incount = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Outcount = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Sequence = table.Column<int>(type: "int", nullable: false),
                    Status = table.Column<int>(type: "int", nullable: false),
                    TestGroupId = table.Column<long>(type: "bigint", nullable: false),
                    TestcaseId = table.Column<long>(type: "bigint", nullable: false)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_TestGroupRelationshipEntity", x => x.Id);
                });
        }
    }
}
