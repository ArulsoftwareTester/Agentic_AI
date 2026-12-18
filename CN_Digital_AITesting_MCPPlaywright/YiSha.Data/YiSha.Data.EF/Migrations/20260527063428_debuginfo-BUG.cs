using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class debuginfoBUG : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            // 如果列不存在，先创建它；如果存在，修改它的长度为 max
            migrationBuilder.Sql(@"IF NOT EXISTS (SELECT 1 FROM sys.columns WHERE object_id = OBJECT_ID(N'[BatchRunEntity]') AND name = N'CiContextJson')
            BEGIN
                ALTER TABLE [BatchRunEntity] ADD [CiContextJson] nvarchar(max) NULL;
            END
            ELSE
            BEGIN
                DECLARE @var1 sysname;
                SELECT @var1 = [d].[name]
                FROM [sys].[default_constraints] [d]
                INNER JOIN [sys].[columns] [c] ON [d].[parent_column_id] = [c].[column_id] AND [d].[parent_object_id] = [c].[object_id]
                WHERE ([d].[parent_object_id] = OBJECT_ID(N'[BatchRunEntity]') AND [c].[name] = N'CiContextJson');
                IF @var1 IS NOT NULL EXEC(N'ALTER TABLE [BatchRunEntity] DROP CONSTRAINT [' + @var1 + '];');
                ALTER TABLE [BatchRunEntity] ALTER COLUMN [CiContextJson] nvarchar(max) NULL;
            END");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            // 保持列不变，因为实体类需要它
            // 空实现避免破坏数据库
        }
    }
}
