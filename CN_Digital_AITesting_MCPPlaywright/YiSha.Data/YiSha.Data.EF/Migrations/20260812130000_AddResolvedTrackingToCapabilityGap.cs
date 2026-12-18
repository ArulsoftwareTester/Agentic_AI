using System;
using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    /// <summary>
    /// P-ResolvedTracking: Add ResolvedBy / ResolvedAt / ResolvedRunGuid columns
    /// to CapabilityGapEntity. Tracks WHO resolved the gap (auto/manual/ai),
    /// WHEN, and in WHICH run — for the frontend "Resolved Items" view that
    /// distinguishes 3 categories of resolved items.
    /// </summary>
    public partial class AddResolvedTrackingToCapabilityGap : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.AddColumn<string>(
                name: "ResolvedBy",
                table: "CapabilityGapEntity",
                type: "nvarchar(16)",
                maxLength: 16,
                nullable: true);

            migrationBuilder.AddColumn<DateTime>(
                name: "ResolvedAt",
                table: "CapabilityGapEntity",
                type: "datetime2",
                nullable: true);

            migrationBuilder.AddColumn<string>(
                name: "ResolvedRunGuid",
                table: "CapabilityGapEntity",
                type: "nvarchar(64)",
                maxLength: 64,
                nullable: true);
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropColumn(
                name: "ResolvedRunGuid",
                table: "CapabilityGapEntity");

            migrationBuilder.DropColumn(
                name: "ResolvedAt",
                table: "CapabilityGapEntity");

            migrationBuilder.DropColumn(
                name: "ResolvedBy",
                table: "CapabilityGapEntity");
        }
    }
}
