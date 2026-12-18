using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class AddFirstCharColumnToTableTerminology : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddColumn<string>(
                name: "FirstChar",
                table: "TerminologyEntity",
                type: "nvarchar(1)",
                nullable: false,
                defaultValue: "");
            migrationBuilder.CreateIndex("IX_FirstChar", "TerminologyEntity", "FirstChar");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropColumn(
                name: "FirstChar",
                table: "TerminologyEntity");
        }
    }
}
