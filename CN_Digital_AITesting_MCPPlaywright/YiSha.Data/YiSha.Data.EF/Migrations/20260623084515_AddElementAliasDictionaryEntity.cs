using System;
using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class AddElementAliasDictionaryEntity : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            // IsRunFromStart 字段在 Flow_test 库已存在，跳过添加
            // migrationBuilder.AddColumn<bool>(
            //     name: "IsRunFromStart",
            //     table: "TestCaseRunHistoryEntity",
            //     type: "bit",
            //     nullable: false,
            //     defaultValue: false);

            migrationBuilder.AlterColumn<string>(
                name: "TestCaseName",
                table: "DebugInfoEntity",
                type: "nvarchar(1000)",
                maxLength: 1000,
                nullable: true,
                oldClrType: typeof(string),
                oldType: "nvarchar(500)",
                oldMaxLength: 500,
                oldNullable: true);

            migrationBuilder.AlterColumn<string>(
                name: "ProviderTestCaseName",
                table: "DebugInfoEntity",
                type: "nvarchar(1000)",
                maxLength: 1000,
                nullable: true,
                oldClrType: typeof(string),
                oldType: "nvarchar(500)",
                oldMaxLength: 500,
                oldNullable: true);

            migrationBuilder.AlterColumn<string>(
                name: "ExpectedValue",
                table: "DebugInfoEntity",
                type: "nvarchar(1000)",
                maxLength: 1000,
                nullable: true,
                oldClrType: typeof(string),
                oldType: "nvarchar(500)",
                oldMaxLength: 500,
                oldNullable: true);



            migrationBuilder.CreateTable(
                name: "ElementAliasDictionaryEntity",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    ProjectId = table.Column<long>(type: "bigint", nullable: false),
                    Alias = table.Column<string>(type: "nvarchar(200)", maxLength: 200, nullable: true),
                    ActualLabel = table.Column<string>(type: "nvarchar(200)", maxLength: 200, nullable: true),
                    Context = table.Column<string>(type: "nvarchar(200)", maxLength: 200, nullable: true),
                    DomSignature = table.Column<string>(type: "nvarchar(1000)", maxLength: 1000, nullable: true),
                    HitCount = table.Column<int>(type: "int", nullable: false),
                    SuccessCount = table.Column<int>(type: "int", nullable: false),
                    FailureCount = table.Column<int>(type: "int", nullable: false),
                    IsManual = table.Column<int>(type: "int", nullable: false),
                    Source = table.Column<string>(type: "nvarchar(20)", maxLength: 20, nullable: true),
                    Remark = table.Column<string>(type: "nvarchar(500)", maxLength: 500, nullable: true),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_ElementAliasDictionaryEntity", x => x.Id);
                });
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropTable(
                name: "ElementAliasDictionaryEntity");

            migrationBuilder.DropColumn(
                name: "IsRunFromStart",
                table: "TestCaseRunHistoryEntity");

            migrationBuilder.AlterColumn<string>(
                name: "TestCaseName",
                table: "DebugInfoEntity",
                type: "nvarchar(500)",
                maxLength: 500,
                nullable: true,
                oldClrType: typeof(string),
                oldType: "nvarchar(1000)",
                oldMaxLength: 1000,
                oldNullable: true);

            migrationBuilder.AlterColumn<string>(
                name: "ProviderTestCaseName",
                table: "DebugInfoEntity",
                type: "nvarchar(500)",
                maxLength: 500,
                nullable: true,
                oldClrType: typeof(string),
                oldType: "nvarchar(1000)",
                oldMaxLength: 1000,
                oldNullable: true);

            migrationBuilder.AlterColumn<string>(
                name: "ExpectedValue",
                table: "DebugInfoEntity",
                type: "nvarchar(500)",
                maxLength: 500,
                nullable: true,
                oldClrType: typeof(string),
                oldType: "nvarchar(1000)",
                oldMaxLength: 1000,
                oldNullable: true);

        }
    }
}
