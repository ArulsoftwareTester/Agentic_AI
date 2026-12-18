using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class _0521001 : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            // 添加新字段（不删除 CiContextJson，因为实体类需要它）
            migrationBuilder.Sql(@"IF NOT EXISTS (SELECT 1 FROM sys.columns WHERE object_id = OBJECT_ID(N'[TestCaseVariableEntity]') AND name = N'ResolvedValueSource')
            BEGIN
                ALTER TABLE [TestCaseVariableEntity] ADD [ResolvedValueSource] int NOT NULL DEFAULT 0;
            END");

            migrationBuilder.Sql(@"IF NOT EXISTS (SELECT 1 FROM sys.columns WHERE object_id = OBJECT_ID(N'[TestCaseVariableEntity]') AND name = N'ResolvedValueVersion')
            BEGIN
                ALTER TABLE [TestCaseVariableEntity] ADD [ResolvedValueVersion] int NOT NULL DEFAULT 0;
            END");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            // 仅当列存在时才删除
            migrationBuilder.Sql(@"IF EXISTS (SELECT 1 FROM sys.columns WHERE object_id = OBJECT_ID(N'[TestCaseVariableEntity]') AND name = N'ResolvedValueSource')
            BEGIN
                ALTER TABLE [TestCaseVariableEntity] DROP COLUMN [ResolvedValueSource];
            END");

            migrationBuilder.Sql(@"IF EXISTS (SELECT 1 FROM sys.columns WHERE object_id = OBJECT_ID(N'[TestCaseVariableEntity]') AND name = N'ResolvedValueVersion')
            BEGIN
                ALTER TABLE [TestCaseVariableEntity] DROP COLUMN [ResolvedValueVersion];
            END");
        }
    }
}
