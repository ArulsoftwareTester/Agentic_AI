using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class updatePageCrawlingInformationEntity : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddColumn<string>(
                name: "PageContentDescriptionCN",
                table: "PageCrawlingInformationEntity",
                type: "nvarchar(max)",
                nullable: true);

            migrationBuilder.AddColumn<string>(
                name: "PageContentDescriptionEN",
                table: "PageCrawlingInformationEntity",
                type: "nvarchar(max)",
                nullable: true);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropColumn(
                name: "PageContentDescriptionCN",
                table: "PageCrawlingInformationEntity");

            migrationBuilder.DropColumn(
                name: "PageContentDescriptionEN",
                table: "PageCrawlingInformationEntity");
        }
    }
}
