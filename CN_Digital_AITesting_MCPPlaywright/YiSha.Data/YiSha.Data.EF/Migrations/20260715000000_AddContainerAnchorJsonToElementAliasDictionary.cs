using System;
using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    /// <summary>
    /// P-Fix-ContainerAnchor: add ContainerAnchorJson column to ElementAliasDictionaryEntity.
    /// Stores container anchor JSON captured by the recorder for locating no-label controls
    /// (e.g., shadcn Switch) inside a card/section container.
    ///
    /// Idempotent: the column may already exist (added by a manual SQL script before
    /// this migration was created). The Up method checks INFORMATION_SCHEMA first.
    /// </summary>
    public partial class AddContainerAnchorJsonToElementAliasDictionary : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            // Idempotent: only add if the column doesn't already exist.
            // This handles the case where the column was added manually before
            // the EF migration was created.
            migrationBuilder.Sql(@"
IF NOT EXISTS (
    SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
    WHERE TABLE_NAME = 'ElementAliasDictionaryEntity'
      AND COLUMN_NAME = 'ContainerAnchorJson'
)
BEGIN
    ALTER TABLE [dbo].[ElementAliasDictionaryEntity]
    ADD ContainerAnchorJson NVARCHAR(1000) NULL;
END
");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql(@"
IF EXISTS (
    SELECT 1 FROM INFORMATION_SCHEMA.COLUMNS
    WHERE TABLE_NAME = 'ElementAliasDictionaryEntity'
      AND COLUMN_NAME = 'ContainerAnchorJson'
)
BEGIN
    ALTER TABLE [dbo].[ElementAliasDictionaryEntity]
    DROP COLUMN ContainerAnchorJson;
END
");
        }
    }
}
