using System;
using System.Collections.Generic;
using System.Threading.Tasks;
using YiSha.Cache.Factory;
using YiSha.Util;

namespace YiSha.Business.Cache
{
    public abstract class BaseBusinessCache<T>
    {
        public abstract string CacheKey { get; }
        public DateTime ExpiredTime()
        {
            var minutes = GlobalContext.SystemConfig.ExpiredMinutes > 0 ? GlobalContext.SystemConfig.ExpiredMinutes : 30;
            return DateTime.Now.AddMinutes(minutes);

        }
        public virtual bool Remove()
        {
            return CacheFactory.Cache.RemoveCache(CacheKey);
        }

        public virtual Task<List<T>> GetList()
        {
            throw new Exception("请在子类实现");
        }
    }
}
