-- ============================================================
-- Progressive Step Lock - Database Migration
-- Date: 2026-04-26
-- Description: Add AutoStepLock, IsStepLock, StepNo fields
-- ============================================================

-- 1. TestCaseEntity: Add AutoStepLock column
IF NOT EXISTS (SELECT 1 FROM sys.columns WHERE object_id = OBJECT_ID('dbo.TestCaseEntity') AND name = 'AutoStepLock')
BEGIN
    ALTER TABLE [dbo].[TestCaseEntity] ADD [AutoStepLock] BIT NOT NULL DEFAULT 0;
END
GO

-- 2. LockTestCaseQueryEntity: Add IsStepLock column
IF NOT EXISTS (SELECT 1 FROM sys.columns WHERE object_id = OBJECT_ID('dbo.LockTestCaseQueryEntity') AND name = 'IsStepLock')
BEGIN
    ALTER TABLE [dbo].[LockTestCaseQueryEntity] ADD [IsStepLock] BIT NOT NULL DEFAULT 1;
END
GO

-- 3. LockTestCaseQueryEntity: Add StepNo column
IF NOT EXISTS (SELECT 1 FROM sys.columns WHERE object_id = OBJECT_ID('dbo.LockTestCaseQueryEntity') AND name = 'StepNo')
BEGIN
    ALTER TABLE [dbo].[LockTestCaseQueryEntity] ADD [StepNo] INT NOT NULL DEFAULT 0;
END
GO
