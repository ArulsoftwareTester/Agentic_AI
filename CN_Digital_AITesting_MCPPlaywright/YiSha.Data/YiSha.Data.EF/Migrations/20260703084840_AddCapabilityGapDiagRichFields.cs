using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class AddCapabilityGapDiagRichFields : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddColumn<string>(
                name: "DomSummary",
                table: "CapabilityGapEntity",
                type: "nvarchar(max)",
                nullable: true);

            migrationBuilder.AddColumn<string>(
                name: "FailedScript",
                table: "CapabilityGapEntity",
                type: "nvarchar(max)",
                nullable: true);

            migrationBuilder.AddColumn<string>(
                name: "PageUrl",
                table: "CapabilityGapEntity",
                type: "nvarchar(512)",
                maxLength: 512,
                nullable: true);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropColumn(
                name: "DomSummary",
                table: "CapabilityGapEntity");

            migrationBuilder.DropColumn(
                name: "FailedScript",
                table: "CapabilityGapEntity");

            migrationBuilder.DropColumn(
                name: "PageUrl",
                table: "CapabilityGapEntity");
        }
    }
}
