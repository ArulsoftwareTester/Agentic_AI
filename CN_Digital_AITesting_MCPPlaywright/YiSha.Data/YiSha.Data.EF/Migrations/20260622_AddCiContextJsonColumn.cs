using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    public partial class AddCiContextJsonColumn : Migration
    {
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            // 仅当 CiContextJson 列不存在时才添加
            migrationBuilder.Sql(@"IF NOT EXISTS (SELECT 1 FROM sys.columns WHERE object_id = OBJECT_ID(N'[BatchRunEntity]') AND name = N'CiContextJson')
            BEGIN
                ALTER TABLE [BatchRunEntity] ADD [CiContextJson] nvarchar(max) NULL;
            END");
        }

        protected override void Down(MigrationBuilder migrationBuilder)
        {
            // 空实现，不删除列
        }
    }
}
