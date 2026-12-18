using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class AddCiContextJsonToBatchRun : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            // 添加 CiContextJson 列（如果不存在）
            migrationBuilder.Sql(@"IF NOT EXISTS (SELECT 1 FROM sys.columns WHERE object_id = OBJECT_ID(N'[BatchRunEntity]') AND name = N'CiContextJson')
            BEGIN
                ALTER TABLE [BatchRunEntity] ADD [CiContextJson] nvarchar(max) NULL;
            END");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            // 空实现，保持数据库状态
        }
    }
}
