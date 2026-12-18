using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class AddCapabilityGapBuilderFailureFields : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddColumn<string>(
                name: "ErrorPattern",
                table: "CapabilityGapEntity",
                type: "nvarchar(256)",
                maxLength: 256,
                nullable: true);

            migrationBuilder.AddColumn<int>(
                name: "GapType",
                table: "CapabilityGapEntity",
                type: "int",
                nullable: false,
                defaultValue: 1);

            migrationBuilder.AddColumn<string>(
                name: "RootCauseCode",
                table: "CapabilityGapEntity",
                type: "nvarchar(64)",
                maxLength: 64,
                nullable: true);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropColumn(
                name: "ErrorPattern",
                table: "CapabilityGapEntity");

            migrationBuilder.DropColumn(
                name: "GapType",
                table: "CapabilityGapEntity");

            migrationBuilder.DropColumn(
                name: "RootCauseCode",
                table: "CapabilityGapEntity");
        }
    }
}
