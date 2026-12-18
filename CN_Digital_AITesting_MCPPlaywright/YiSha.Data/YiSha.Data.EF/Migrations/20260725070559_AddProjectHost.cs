using System;
using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    /// <summary>
    /// AddProjectHost — creates 3 tables for AI Native Project Host:
    ///   ProjectHostEntity            — project master record (Wave 1..5 + Post-Wave lifecycle)
    ///   ProjectHostStepEntity        — 6 steps per project (one row per Wave step)
    ///   ProjectHostStepOutputEntity  — AI / TC output submissions per step
    /// Spec: rebuild-home-and-add-ai-native-project-host/spec.md Section 2 / 3 / 4.
    /// </summary>
    public partial class AddProjectHost : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            // 1. ProjectHostEntity — project master
            migrationBuilder.CreateTable(
                name: "ProjectHostEntity",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    Name = table.Column<string>(type: "nvarchar(200)", maxLength: 200, nullable: true),
                    CurrentWave = table.Column<int>(type: "int", nullable: false),
                    OverallProgress = table.Column<int>(type: "int", nullable: false),
                    Status = table.Column<int>(type: "int", nullable: false),
                    GoalAProgress = table.Column<int>(type: "int", nullable: false),
                    GoalBProgress = table.Column<int>(type: "int", nullable: false),
                    GoalCProgress = table.Column<int>(type: "int", nullable: false),
                    CasesTotal = table.Column<int>(type: "int", nullable: false),
                    CasesGenerated = table.Column<int>(type: "int", nullable: false),
                    CasesExecuted = table.Column<int>(type: "int", nullable: false),
                    PassRate = table.Column<int>(type: "int", nullable: false),
                    CoverageRate = table.Column<int>(type: "int", nullable: false),
                    SignOffDecision = table.Column<string>(type: "nvarchar(32)", maxLength: 32, nullable: true),
                    SignOffNotes = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_ProjectHostEntity", x => x.Id);
                });

            // 2. ProjectHostStepEntity — 6 steps per project
            migrationBuilder.CreateTable(
                name: "ProjectHostStepEntity",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    ProjectHostId = table.Column<long>(type: "bigint", nullable: false),
                    StepId = table.Column<string>(type: "nvarchar(64)", maxLength: 64, nullable: true),
                    Wave = table.Column<int>(type: "int", nullable: false),
                    Name = table.Column<string>(type: "nvarchar(200)", maxLength: 200, nullable: true),
                    Responsibility = table.Column<int>(type: "int", nullable: false),
                    Status = table.Column<int>(type: "int", nullable: false),
                    Inputs = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Outputs = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Blockers = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    StartedAt = table.Column<DateTime>(type: "datetime2", nullable: true),
                    CompletedAt = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_ProjectHostStepEntity", x => x.Id);
                });

            // Index for FK lookups: ProjectHostId
            migrationBuilder.Sql(@"
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_ProjectHostStepEntity_ProjectHostId' AND object_id = OBJECT_ID('dbo.ProjectHostStepEntity'))
BEGIN
    CREATE INDEX IX_ProjectHostStepEntity_ProjectHostId
    ON dbo.ProjectHostStepEntity (ProjectHostId)
    WHERE BaseIsDelete = 0;
END");

            // 3. ProjectHostStepOutputEntity — output submissions
            migrationBuilder.CreateTable(
                name: "ProjectHostStepOutputEntity",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    StepId = table.Column<long>(type: "bigint", nullable: false),
                    ProjectHostId = table.Column<long>(type: "bigint", nullable: false),
                    OutputJson = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    SubmittedAt = table.Column<DateTime>(type: "datetime2", nullable: true),
                    SubmittedBy = table.Column<string>(type: "nvarchar(64)", maxLength: 64, nullable: true),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_ProjectHostStepOutputEntity", x => x.Id);
                });

            // Index for FK lookups: StepId
            migrationBuilder.Sql(@"
IF NOT EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_ProjectHostStepOutputEntity_StepId' AND object_id = OBJECT_ID('dbo.ProjectHostStepOutputEntity'))
BEGIN
    CREATE INDEX IX_ProjectHostStepOutputEntity_StepId
    ON dbo.ProjectHostStepOutputEntity (StepId)
    WHERE BaseIsDelete = 0;
END");
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.Sql(@"
IF EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_ProjectHostStepOutputEntity_StepId' AND object_id = OBJECT_ID('dbo.ProjectHostStepOutputEntity'))
BEGIN
    DROP INDEX IX_ProjectHostStepOutputEntity_StepId ON dbo.ProjectHostStepOutputEntity;
END");

            migrationBuilder.DropTable(
                name: "ProjectHostStepOutputEntity");

            migrationBuilder.Sql(@"
IF EXISTS (SELECT 1 FROM sys.indexes WHERE name = 'IX_ProjectHostStepEntity_ProjectHostId' AND object_id = OBJECT_ID('dbo.ProjectHostStepEntity'))
BEGIN
    DROP INDEX IX_ProjectHostStepEntity_ProjectHostId ON dbo.ProjectHostStepEntity;
END");

            migrationBuilder.DropTable(
                name: "ProjectHostStepEntity");

            migrationBuilder.DropTable(
                name: "ProjectHostEntity");
        }
    }
}
