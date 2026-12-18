using Microsoft.EntityFrameworkCore.Migrations;

namespace YiSha.Data.EF.Migrations
{
    public partial class ChangeAutoStepLockDefaultToTrue : Migration
    {
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("UPDATE TestCaseEntity SET AutoStepLock = 1 WHERE AutoStepLock = 0 OR AutoStepLock IS NULL");
        }

        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql("UPDATE TestCaseEntity SET AutoStepLock = 0 WHERE AutoStepLock = 1");
        }
    }
}
