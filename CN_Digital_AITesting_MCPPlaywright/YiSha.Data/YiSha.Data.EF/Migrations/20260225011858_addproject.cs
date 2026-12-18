using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class addproject : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddColumn<int>(
                name: "BatchContainerCount",
                table: "ProjectEntity",
                type: "int",
                nullable: false,
                defaultValue: 0);

            migrationBuilder.AddColumn<bool>(
                name: "IsInUse",
                table: "ProjectEntity",
                type: "bit",
                nullable: false,
                defaultValue: false);

            migrationBuilder.AddColumn<int>(
                name: "ScraperContainerCount",
                table: "ProjectEntity",
                type: "int",
                nullable: false,
                defaultValue: 0);

            migrationBuilder.AddColumn<int>(
                name: "SingleContainerCount",
                table: "ProjectEntity",
                type: "int",
                nullable: false,
                defaultValue: 0);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropColumn(
                name: "BatchContainerCount",
                table: "ProjectEntity");

            migrationBuilder.DropColumn(
                name: "IsInUse",
                table: "ProjectEntity");

            migrationBuilder.DropColumn(
                name: "ScraperContainerCount",
                table: "ProjectEntity");

            migrationBuilder.DropColumn(
                name: "SingleContainerCount",
                table: "ProjectEntity");
        }
    }
}
