using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Cache.Factory;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Service.AIMCPPlaywright;

namespace YiSha.Business.Cache
{
    public class TerminologyCache : BaseBusinessCache<TerminologyEntity>
    {
        private TerminologyService terminologyService = new TerminologyService();

        public override string CacheKey => this.GetType().Name;

        public async Task<List<TerminologyEntity>> GetList(List<char> firstCharList)
        {
            var entityList = await GetList();
            var result = entityList.Where(e => firstCharList.Contains(e.FirstChar)).ToList();
            return result;
        }

        public override async Task<List<TerminologyEntity>> GetList()
        {
            var cacheList = CacheFactory.Cache.GetCache<List<TerminologyEntity>>(CacheKey);
            if (cacheList == null)
            {
                var result = await terminologyService.GetList(null);
                CacheFactory.Cache.SetCache(CacheKey, result, ExpiredTime());
                return result;
            }
            else
            {
                return cacheList;
            }
        }
    }
}
