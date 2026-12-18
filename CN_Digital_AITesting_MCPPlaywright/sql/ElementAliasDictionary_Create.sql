-- ============================================================================
-- ElementAliasDictionary (EAD) 表创建脚本
-- 版本: P1
-- 日期: 2026-06-23
-- 用途: auto-healing — 存储测试人员输入的术语与实际 UI 标签的映射关系
-- ============================================================================

IF NOT EXISTS (SELECT 1 FROM sys.tables WHERE name = 'ElementAliasDictionaryEntity')
BEGIN
    CREATE TABLE [dbo].[ElementAliasDictionaryEntity] (
        [Id]              BIGINT         NOT NULL PRIMARY KEY,
        [ProjectId]       BIGINT         NOT NULL,
        [Alias]           NVARCHAR(200)  NOT NULL,
        [ActualLabel]     NVARCHAR(200)  NOT NULL,
        [Context]         NVARCHAR(200)  NULL,
        [DomSignature]    NVARCHAR(1000) NULL,
        [HitCount]        INT            NOT NULL DEFAULT 0,
        [SuccessCount]    INT            NOT NULL DEFAULT 0,
        [FailureCount]    INT            NOT NULL DEFAULT 0,
        [IsManual]        INT            NOT NULL DEFAULT 0,
        [Source]          NVARCHAR(20)   NULL,
        [Remark]          NVARCHAR(500)  NULL,
        [BaseCreateTime]  DATETIME       NULL,
        [BaseCreatorId]   BIGINT         NULL,
        [BaseVersion]     INT            NULL,
        [BaseModifyTime]  DATETIME       NULL,
        [BaseModifierId]  BIGINT         NULL,
        [BaseIsDelete]    INT            NOT NULL DEFAULT 0
    );

    -- 唯一索引：同项目同别名同上下文只允许一条记录
    CREATE UNIQUE INDEX [UX_ElementAliasDictionary_Project_Alias_Context]
        ON [dbo].[ElementAliasDictionaryEntity] ([ProjectId], [Alias], [Context])
        WHERE [BaseIsDelete] = 0;

    -- 查询索引：按项目 + 别名查询（硬覆盖时使用）
    CREATE INDEX [IX_ElementAliasDictionary_Project_Alias]
        ON [dbo].[ElementAliasDictionaryEntity] ([ProjectId], [Alias])
        WHERE [BaseIsDelete] = 0;

    PRINT 'ElementAliasDictionaryEntity 表创建成功';
END
ELSE
BEGIN
    PRINT 'ElementAliasDictionaryEntity 表已存在，跳过创建';
END
GO
