using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    /// <summary>
    /// P-TodoCollector: Add SuggestedFix column to CapabilityGapEntity.
    /// Stores AI/rule-generated fix suggestions for the frontend
    /// Action Items card (e.g., "Inspect *.py.tpl templates..." from
    /// failure_classification_report.json).
    /// </summary>
    public partial class AddSuggestedFixToCapabilityGap : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddColumn<string>(
                name: "SuggestedFix",
                table: "CapabilityGapEntity",
                type: "nvarchar(max)",
                nullable: true);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropColumn(
                name: "SuggestedFix",
                table: "CapabilityGapEntity");
        }
    }
}
