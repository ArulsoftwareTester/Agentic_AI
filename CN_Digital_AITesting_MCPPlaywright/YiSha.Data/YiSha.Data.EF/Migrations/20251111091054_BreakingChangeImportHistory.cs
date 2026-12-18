using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class BreakingChangeImportHistory : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AlterColumn<int>(
                name: "CompareStatus",
                table: "BreakingChangeImportHistoryEntity",
                type: "int",
                nullable: true,
                oldClrType: typeof(string),
                oldType: "nvarchar(max)",
                oldNullable: true);

            migrationBuilder.AddColumn<string>(
                name: "ChangeName",
                table: "BreakingChangeImportHistoryEntity",
                type: "nvarchar(max)",
                nullable: true);

            migrationBuilder.AddColumn<int>(
                name: "ChangeStatus",
                table: "BreakingChangeImportHistoryEntity",
                type: "int",
                nullable: true);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropColumn(
                name: "ChangeName",
                table: "BreakingChangeImportHistoryEntity");

            migrationBuilder.DropColumn(
                name: "ChangeStatus",
                table: "BreakingChangeImportHistoryEntity");

            migrationBuilder.AlterColumn<string>(
                name: "CompareStatus",
                table: "BreakingChangeImportHistoryEntity",
                type: "nvarchar(max)",
                nullable: true,
                oldClrType: typeof(int),
                oldType: "int",
                oldNullable: true);
        }
    }
}
