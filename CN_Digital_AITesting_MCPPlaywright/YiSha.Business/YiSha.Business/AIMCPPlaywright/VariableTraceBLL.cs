using System.Collections.Generic;
using System.Threading.Tasks;
using YiSha.Service.AIMCPPlaywright;
using YiSha.Util.Model;

namespace YiSha.Business.AIMCPPlaywright
{
    public class VariableTraceBLL
    {
        private VariableTraceService _variableTraceService = new VariableTraceService();

        public async Task<TData<List<VariableTraceInfo>>> GetVariableTraceAsync(long suiteId)
        {
            TData<List<VariableTraceInfo>> obj = new TData<List<VariableTraceInfo>>();
            obj.Data = await _variableTraceService.GetVariableTraceAsync(suiteId);
            obj.Tag = 1;
            return obj;
        }
    }
}
