using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class SeedOneFormaNavigationRules : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            // P1-NVR: Seed OneForma 项目导航型按钮规则
            // OneForma ProjectId=852574561168793600
            // 这些按钮点击后应该触发 URL 导航（跳转到新建表单页等）
            // 通过 ProjectIntentHintOverride 表配置，避免污染共通 Prompt
            //
            // Pattern 使用 glob 匹配（* 表示任意字符序列），匹配 step.Action 小写化后的字符串
            // 例如 step.Action="Click 'ADD NEW PROJECT' button" → 匹配 "*add new project*"
            //
            // Idempotent: 使用 IF NOT EXISTS 确保可重复执行

            var oneformaProjectId = 852574561168793600L;

            // 规则列表：(Pattern, Description)
            var rules = new[]
            {
                ("*add new project*", "ADD NEW PROJECT 按钮 → 跳转到新建项目页面"),
                ("*create new*", "CREATE NEW 按钮 → 跳转到创建表单页面"),
                ("*add new*button*", "ADD NEW 按钮 → 跳转到新建页面"),
                ("*new project*button*", "NEW PROJECT 按钮 → 跳转到新项目页面"),
            };

            foreach (var (pattern, description) in rules)
            {
                var id = $"{oneformaProjectId}_{pattern}".GetHashCode();
                if (id < 0) id = -id;
                var idLong = (long)id + oneformaProjectId; // 确保唯一性

                migrationBuilder.Sql($@"
IF NOT EXISTS (SELECT 1 FROM [ProjectIntentHintOverride]
               WHERE [ProjectId] = {oneformaProjectId} AND [Pattern] = N'{pattern}')
BEGIN
    INSERT INTO [ProjectIntentHintOverride]
        ([Id], [ProjectId], [Pattern], [OverrideContext], [OverrideTargetType],
         [OverrideWaitNavigation], [Priority], [Enabled], [Description],
         [BaseCreateTime], [BaseCreatorId], [BaseVersion], [BaseIsDelete])
    VALUES
        ({idLong}, {oneformaProjectId}, N'{pattern}', NULL, NULL,
         1, 100, 1, N'{description}',
         GETDATE(), 0, 1, 0)
END
GO
");
            }
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            var oneformaProjectId = 852574561168793600L;
            migrationBuilder.Sql($@"
DELETE FROM [ProjectIntentHintOverride]
WHERE [ProjectId] = {oneformaProjectId}
  AND [Pattern] IN (N'*add new project*', N'*create new*', N'*add new*button*', N'*new project*button*')
GO
");
        }
    }
}
