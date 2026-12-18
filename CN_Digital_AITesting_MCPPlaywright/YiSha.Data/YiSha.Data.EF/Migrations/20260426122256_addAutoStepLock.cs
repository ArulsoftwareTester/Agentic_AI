using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class addAutoStepLock : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddColumn<bool>(
                name: "AutoStepLock",
                table: "TestCaseEntity",
                type: "bit",
                nullable: false,
                defaultValue: false);

            migrationBuilder.AddColumn<bool>(
                name: "IsStepLock",
                table: "LockTestCaseQueryEntity",
                type: "bit",
                nullable: false,
                defaultValue: false);

            migrationBuilder.AddColumn<int>(
                name: "StepNo",
                table: "LockTestCaseQueryEntity",
                type: "int",
                nullable: false,
                defaultValue: 0);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropColumn(
                name: "AutoStepLock",
                table: "TestCaseEntity");

            migrationBuilder.DropColumn(
                name: "IsStepLock",
                table: "LockTestCaseQueryEntity");

            migrationBuilder.DropColumn(
                name: "StepNo",
                table: "LockTestCaseQueryEntity");
        }
    }
}
