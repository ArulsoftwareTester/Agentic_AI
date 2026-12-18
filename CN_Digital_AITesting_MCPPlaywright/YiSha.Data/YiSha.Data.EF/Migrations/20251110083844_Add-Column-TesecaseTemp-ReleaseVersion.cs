using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class AddColumnTesecaseTempReleaseVersion : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            // 使用原始SQL来检查表列是否存在，避免重复添加导致的错误
            migrationBuilder.Sql(@"
                IF NOT EXISTS (SELECT * FROM sys.columns 
                              WHERE Name = 'ReleaseVersion' 
                              AND Object_ID = Object_ID('TestCaseTempEntity'))
                BEGIN
                    ALTER TABLE [TestCaseTempEntity] ADD [ReleaseVersion] nvarchar(max) NULL;
                END
            ");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            // 使用原始SQL来检查表列是否存在，避免不存在时删除导致的错误
            migrationBuilder.Sql(@"
                IF EXISTS (SELECT * FROM sys.columns 
                          WHERE Name = 'ReleaseVersion' 
                          AND Object_ID = Object_ID('TestCaseTempEntity'))
                BEGIN
                    ALTER TABLE [TestCaseTempEntity] DROP COLUMN [ReleaseVersion];
                END
            ");
        }
    }
}
