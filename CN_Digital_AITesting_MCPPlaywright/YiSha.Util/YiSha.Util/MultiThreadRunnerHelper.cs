using Newtonsoft.Json;
using System;
using System.Collections.Generic;
using System.Threading;
using System.Threading.Tasks;

namespace YiSha.Util
{
    public class MultiThreadRunner<T> where T : MultiTheadBaseKey
    {
        private readonly int _maxConcurrent;
        private readonly Func<T, Task<object>> _processor;
        private readonly List<T> _items;

        public Dictionary<string, object> Results = new Dictionary<string, object>();

        public MultiThreadRunner(int maxConcurrent, Func<T, Task<object>> processor, List<T> items)
        {
            _maxConcurrent = maxConcurrent;
            _processor = processor;
            _items = items;
        }

        public async Task ExecuteAsync(CancellationToken ct = default)
        {
            try
            {
                LogHelper.Info($"MultiThreadRunner Create MultiThreadRunner {_maxConcurrent}");
                LogHelper.Info($"MultiThreadRunner Processor:{_processor?.Method.Name}");
                LogHelper.Info($"MultiThreadRunner Items:{JsonConvert.SerializeObject(_items)}");
            }
            catch (Exception ex)
            {
                LogHelper.Error(ex);
            }

            using var semaphore = new SemaphoreSlim(_maxConcurrent);
            var tasks = new List<Task>();

            foreach (var item in _items)
            {
                if (ct.IsCancellationRequested) break;
                await semaphore.WaitAsync(ct);
                tasks.Add(ProcessItemAsync(item, semaphore, ct));
            }

            await Task.WhenAll(tasks);
            LogHelper.Info($"MultiThreadRunner Processor:{_processor?.Method.Name} Result:{JsonConvert.SerializeObject(Results)}");
        }

        private async Task ProcessItemAsync(T item, SemaphoreSlim semaphore, CancellationToken ct)
        {
            try
            {
                LogHelper.Info($"MultiThreadRunner Processing Item key:{item.Key}");
                var result = await _processor(item);
                Results.Add(item.Key, result);
            }
            catch (Exception ex)
            {
                Results.Add(item.Key, $"ExceptionMessage:{ex.Message} StackTrace:{ex.StackTrace}");
            }
            finally
            {
                semaphore.Release();
            }
        }
    }
    public class MultiTheadBaseKey
    {
        public string Key { get; set; }
    }
}
