using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class _0521 : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            // 仅当列不存在时才添加
            migrationBuilder.Sql(@"IF NOT EXISTS (SELECT 1 FROM sys.columns WHERE object_id = OBJECT_ID(N'[BatchRunEntity]') AND name = N'CiContextJson')
            BEGIN
                ALTER TABLE [BatchRunEntity] ADD [CiContextJson] nvarchar(1000) NULL;
            END");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            // 此迁移不应删除列，因为实体类需要 CiContextJson 字段
            // 空实现避免破坏数据库
        }
    }
}
