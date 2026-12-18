using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class AddMD5ColumnToTestCaseTable : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddColumn<bool>(
                name: "IsRepeated",
                table: "TestCasePreProcessEntity",
                type: "bit",
                nullable: false,
                defaultValue: false);

            migrationBuilder.AddColumn<string>(
                name: "MD5",
                table: "TestCasePreProcessEntity",
                type: "nvarchar(50)",
                maxLength: 50,
                nullable: true);

            migrationBuilder.AddColumn<string>(
                name: "MD5",
                table: "TestCaseEntity",
                type: "nvarchar(50)",
                maxLength: 50,
                nullable: true);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropColumn(
                name: "IsRepeated",
                table: "TestCasePreProcessEntity");

            migrationBuilder.DropColumn(
                name: "MD5",
                table: "TestCasePreProcessEntity");

            migrationBuilder.DropColumn(
                name: "MD5",
                table: "TestCaseEntity");
        }
    }
}
