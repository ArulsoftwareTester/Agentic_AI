using System;
using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class AddTableTerminologyEntity : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.CreateTable(
                name: "TerminologyEntity",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    ProjectId = table.Column<long>(type: "bigint", nullable: false),
                    Word = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Explaination = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    IsTool = table.Column<bool>(type: "bit", nullable: false),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_TerminologyEntity", x => x.Id);
                });
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropTable(
                name: "TerminologyEntity");
        }
    }
}
