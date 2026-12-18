using System;
using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class addBatchRunRelationShip : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropColumn(
                name: "Tester",
                table: "BatchRunEntity");

            migrationBuilder.DropColumn(
                name: "suiteId",
                table: "BatchRunEntity");

            migrationBuilder.CreateTable(
                name: "BatchRunRelationShipEntity",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    BatchRunId = table.Column<long>(type: "bigint", nullable: false),
                    Tester = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    SuiteId = table.Column<long>(type: "bigint", nullable: false),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_BatchRunRelationShipEntity", x => x.Id);
                });
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropTable(
                name: "BatchRunRelationShipEntity");

            migrationBuilder.AddColumn<string>(
                name: "Tester",
                table: "BatchRunEntity",
                type: "nvarchar(max)",
                nullable: true);

            migrationBuilder.AddColumn<long>(
                name: "suiteId",
                table: "BatchRunEntity",
                type: "bigint",
                nullable: false,
                defaultValue: 0L);
        }
    }
}
