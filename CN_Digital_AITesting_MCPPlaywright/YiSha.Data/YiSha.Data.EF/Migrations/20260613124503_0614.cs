using System;
using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class _0614 : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AlterColumn<string>(
                name: "UserVarName",
                table: "TestCaseVariableEntity",
                type: "nvarchar(200)",
                maxLength: 200,
                nullable: true,
                oldClrType: typeof(string),
                oldType: "nvarchar(max)",
                oldNullable: true);

            migrationBuilder.CreateTable(
                name: "TestCaseDependencyEdge",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    RunBatchGuid = table.Column<string>(type: "nvarchar(100)", maxLength: 100, nullable: true),
                    TestCaseId = table.Column<long>(type: "bigint", nullable: false),
                    UpstreamCaseId = table.Column<long>(type: "bigint", nullable: false),
                    IsResolved = table.Column<bool>(type: "bit", nullable: false),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_TestCaseDependencyEdge", x => x.Id);
                });

            migrationBuilder.CreateIndex(
                name: "IX_TestCaseVariableEntity_UniqueContract",
                table: "TestCaseVariableEntity",
                columns: new[] { "TestCaseId", "ContractType", "UserVarName", "step_no" },
                unique: true,
                filter: "[ContractType] IS NOT NULL AND [UserVarName] IS NOT NULL AND [step_no] IS NOT NULL");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropTable(
                name: "TestCaseDependencyEdge");

            migrationBuilder.DropIndex(
                name: "IX_TestCaseVariableEntity_UniqueContract",
                table: "TestCaseVariableEntity");

            migrationBuilder.AlterColumn<string>(
                name: "UserVarName",
                table: "TestCaseVariableEntity",
                type: "nvarchar(max)",
                nullable: true,
                oldClrType: typeof(string),
                oldType: "nvarchar(200)",
                oldMaxLength: 200,
                oldNullable: true);
        }
    }
}
