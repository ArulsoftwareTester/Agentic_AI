using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class AddColumnSiteAwareSyncLogEntityCrawledQuantityRoleId : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddColumn<long>(
                name: "CrawledQuantity",
                table: "SiteAwareSyncLogEntity",
                type: "bigint",
                nullable: true);

            migrationBuilder.AddColumn<string>(
                name: "RoleId",
                table: "SiteAwareSyncLogEntity",
                type: "nvarchar(max)",
                nullable: true);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropColumn(
                name: "CrawledQuantity",
                table: "SiteAwareSyncLogEntity");

            migrationBuilder.DropColumn(
                name: "RoleId",
                table: "SiteAwareSyncLogEntity");
        }
    }
}
