using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class updateproject : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.RenameColumn(
                name: "SingleContainerCount",
                table: "ProjectEntity",
                newName: "SiteAwareContainers");

            migrationBuilder.RenameColumn(
                name: "ScraperContainerCount",
                table: "ProjectEntity",
                newName: "SingleDebugRunContainers");

            migrationBuilder.RenameColumn(
                name: "BatchContainerCount",
                table: "ProjectEntity",
                newName: "BatchRunContainers");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.RenameColumn(
                name: "SiteAwareContainers",
                table: "ProjectEntity",
                newName: "SingleContainerCount");

            migrationBuilder.RenameColumn(
                name: "SingleDebugRunContainers",
                table: "ProjectEntity",
                newName: "ScraperContainerCount");

            migrationBuilder.RenameColumn(
                name: "BatchRunContainers",
                table: "ProjectEntity",
                newName: "BatchContainerCount");
        }
    }
}
