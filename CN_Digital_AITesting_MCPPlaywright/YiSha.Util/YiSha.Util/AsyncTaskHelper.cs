using Microsoft.AspNetCore.Http;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using System.Web;

namespace YiSha.Util
{
    public class AsyncTaskHelper
    {
        /// <summary>
        /// Start async task (fire-and-forget) with exception guarding.
        /// P-Fix-UnobservedTask: wrap task body in try-catch to prevent
        /// unobserved task exceptions from crashing the process.
        /// Previous version: Task.Start() without ContinueWith → PK violation
        /// in LogApiBLL.SaveForm → unobserved exception → process termination.
        /// </summary>
        public static void StartTask(Action action)
        {
            try
            {
                Action guardedAction = () =>
                {
                    try
                    {
                        action();
                    }
                    catch (Exception ex)
                    {
                        LogHelper.Error(ex);
                    }
                };
                Task task = new Task(guardedAction);
                task.Start();
            }
            catch (Exception ex)
            {
                LogHelper.Error(ex);
            }
        }

        /// <summary>
        /// 开始异步任务（支持 async Task，正确处理异常）
        /// </summary>
        public static void StartTask(Func<Task> action)
        {
            Task.Run(async () =>
            {
                try
                {
                    await action();
                }
                catch (Exception ex)
                {
                    LogHelper.Error(ex);
                }
            });
        }
    }
}
