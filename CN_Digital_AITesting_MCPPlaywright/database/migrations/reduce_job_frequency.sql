-- ============================================================
-- Phase P2: Reduce Job Frequency - Database Migration
-- Date: 2026-05-27
-- Description: Lower CronExpression frequency to reduce DB contention
-- ============================================================

BEGIN TRANSACTION
GO

-- 1. Update 更新TestCase运行结果: 0/5 → 0/30 (every 5s → every 30s)
UPDATE [dbo].[SysAutoJob]
SET [CronExpression] = '0/30 * * * * ?'
WHERE [JobName] = N'更新TestCase运行结果'
  AND [CronExpression] = '0/5 * * * * ?';
GO

-- 2. Update 运行TestCase: 0/1 → 0/2 (every 1min → every 2min)
UPDATE [dbo].[SysAutoJob]
SET [CronExpression] = '0 0/2 * * * ?'
WHERE [JobName] = N'运行TestCase'
  AND [CronExpression] = '0 0/1 * * * ?';
GO

-- 3. Update CaseArchive: 0/1 → 0/5 (every 1min → every 5min)
UPDATE [dbo].[SysAutoJob]
SET [CronExpression] = '0 0/5 * * * ?'
WHERE [JobName] = N'CaseArchive'
  AND [CronExpression] = '0 0/1 * * * ?';
GO

-- 4. Update ParameterCommentsProcessingJob: */10 → 0 * (every 10s → every 1min)
UPDATE [dbo].[SysAutoJob]
SET [CronExpression] = '0 * * * * ?'
WHERE [JobName] = N'ParameterCommentsProcessingJob'
  AND [CronExpression] = '*/10 * * * * ?';
GO

-- Verification query
SELECT [JobName], [CronExpression], [JobStatus]
FROM [dbo].[SysAutoJob]
WHERE [JobName] IN (N'更新TestCase运行结果', N'运行TestCase', N'CaseArchive', N'ParameterCommentsProcessingJob');
GO

-- Rollback script (save separately):
-- UPDATE [dbo].[SysAutoJob] SET [CronExpression] = '0/5 * * * * ?' WHERE [JobName] = N'更新TestCase运行结果';
-- UPDATE [dbo].[SysAutoJob] SET [CronExpression] = '0 0/1 * * * ?' WHERE [JobName] = N'运行TestCase';
-- UPDATE [dbo].[SysAutoJob] SET [CronExpression] = '0 0/1 * * * ?' WHERE [JobName] = N'CaseArchive';
-- UPDATE [dbo].[SysAutoJob] SET [CronExpression] = '*/10 * * * * ?' WHERE [JobName] = N'ParameterCommentsProcessingJob';

COMMIT
GO