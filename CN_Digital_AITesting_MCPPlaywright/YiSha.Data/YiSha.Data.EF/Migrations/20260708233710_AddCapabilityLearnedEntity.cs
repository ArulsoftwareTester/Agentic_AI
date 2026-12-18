using System;
using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class AddCapabilityLearnedEntity : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.CreateTable(
                name: "CapabilityLearnedEntity",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    Project = table.Column<string>(type: "nvarchar(64)", maxLength: 64, nullable: true),
                    Context = table.Column<string>(type: "nvarchar(64)", maxLength: 64, nullable: true),
                    Action = table.Column<string>(type: "nvarchar(64)", maxLength: 64, nullable: true),
                    TargetType = table.Column<string>(type: "nvarchar(64)", maxLength: 64, nullable: true),
                    Selector = table.Column<string>(type: "nvarchar(512)", maxLength: 512, nullable: true),
                    SelectorHash = table.Column<string>(type: "nvarchar(16)", maxLength: 16, nullable: true),
                    IntentHintJson = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    ElementFeatures = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    TemplateSnippet = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Confidence = table.Column<decimal>(type: "decimal(18,2)", nullable: false),
                    Source = table.Column<string>(type: "nvarchar(32)", maxLength: 32, nullable: true),
                    HitCount = table.Column<int>(type: "int", nullable: false),
                    OccurrenceCount = table.Column<int>(type: "int", nullable: false),
                    LastUsedAt = table.Column<DateTime>(type: "datetime2", nullable: true),
                    Status = table.Column<string>(type: "nvarchar(16)", maxLength: 16, nullable: true),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_CapabilityLearnedEntity", x => x.Id);
                });

            // Defense line 3: unique index (Project, Context, Action, TargetType, SelectorHash)
            // Filtered by BaseIsDelete = 0 for soft-delete compatibility
            migrationBuilder.Sql(@"
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'UX_CapabilityLearnedEntity_Key' AND object_id = OBJECT_ID('dbo.CapabilityLearnedEntity'))
BEGIN
    CREATE UNIQUE INDEX UX_CapabilityLearnedEntity_Key
    ON dbo.CapabilityLearnedEntity (Project, Context, Action, TargetType, SelectorHash)
    WHERE BaseIsDelete = 0;
END");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql(@"
IF EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'UX_CapabilityLearnedEntity_Key' AND object_id = OBJECT_ID('dbo.CapabilityLearnedEntity'))
BEGIN
    DROP INDEX UX_CapabilityLearnedEntity_Key ON dbo.CapabilityLearnedEntity;
END");

            migrationBuilder.DropTable(
                name: "CapabilityLearnedEntity");
        }
    }
}
