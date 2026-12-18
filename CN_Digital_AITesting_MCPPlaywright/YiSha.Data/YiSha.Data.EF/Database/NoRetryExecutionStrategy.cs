using System;
using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Storage;

namespace YiSha.Data.EF
{
    /// <summary>
    /// P-Fix-TransientRetry: an execution strategy that satisfies EF's
    /// "user-initiated transactions must run inside an execution-strategy scope"
    /// requirement WITHOUT retrying. Used by Repository.ExecuteTransAsync.
    ///
    /// Why no retry for transactional units: CommitTrans/RollbackTrans dispose
    /// the shared DbContext (Close), so an automatic delegate re-run after a
    /// transient error would hit ObjectDisposedException and mask the original
    /// exception. With RetriesOnFailure=false the transactional path keeps its
    /// exact pre-retry semantics (rollback + rethrow) while non-transactional
    /// paths get the full automatic transient retry from
    /// SqlServerDbContext.EnableRetryOnFailure.
    /// </summary>
    public class NoRetryExecutionStrategy : ExecutionStrategy
    {
        public NoRetryExecutionStrategy(DbContext context)
            : base(context, maxRetryCount: 0, maxRetryDelay: TimeSpan.Zero)
        {
        }

        public override bool RetriesOnFailure => false;

        protected override bool ShouldRetryOn(Exception exception) => false;
    }
}
