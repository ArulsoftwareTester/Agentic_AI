using Microsoft.AspNetCore.Mvc;
using System.Collections.Generic;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.APIInput.ServiceAccount;
using YiSha.Util.Model;

namespace YiSha.Admin.WebApi.Controllers
{
    [Route("[controller]/[action]")]
    [ApiController]
    public class ServiceAccountController : ControllerBase
    {
        private readonly ServiceAccountBLL _serviceAccountBLL;

        public ServiceAccountController(ServiceAccountBLL serviceAccountBLL)
        {
            _serviceAccountBLL = serviceAccountBLL;
        }

        [HttpPost]
        public async Task<TData<string>> Create(ServiceAccountCreateInput input)
        {
            return await _serviceAccountBLL.CreateServiceAccountAsync(input);
        }

        [HttpGet]
        public async Task<TData<List<ServiceAccountEntity>>> List([FromQuery] ServiceAccountListParam param)
        {
            return await _serviceAccountBLL.GetListAsync(param);
        }

        [HttpPost]
        public async Task<TData> Revoke([FromQuery] long id)
        {
            return await _serviceAccountBLL.RevokeServiceAccountAsync(id);
        }

        [HttpPost]
        public async Task<TData> Delete([FromQuery] string ids)
        {
            return await _serviceAccountBLL.DeleteServiceAccountAsync(ids);
        }
    }
}
