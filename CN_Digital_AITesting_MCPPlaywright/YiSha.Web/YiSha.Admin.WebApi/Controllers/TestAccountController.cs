using Microsoft.AspNetCore.Mvc;
using Microsoft.Identity.Client;
using NPOI.POIFS.FileSystem;
using NPOI.SS.Formula.Functions;
using System.Collections.Generic;
using System.Linq;
using System.Threading.Tasks;
using YiSha.Business.AIMCPPlaywright;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.Param.AIMCPPlaywright;
using YiSha.Util.Extension;
using YiSha.Util.Model;

namespace YiSha.Admin.WebApi.Controllers
{

    /// <summary>
    /// 测试账号管理控制器
    /// </summary>
    [Route("[controller]/[action]")]
    [ApiController]
    public class TestAccountController : ControllerBase
    {
        private AccountBLL accountBLL = new AccountBLL();
        private LibraryBLL libraryBLL = new LibraryBLL();
        private TestCaseBLL TestCaseBLL = new TestCaseBLL();
        /// <summary>
        /// （*）创建和修改测试账号信息
        /// </summary>
        /// <returns></returns>
        [HttpPost]
        public async Task<TData<string>> Create(AccountListParam input)
        {
            // 参数校验
            if (input == null)
                return new TData<string> { Tag = 0, Message = "输入参数不能为空" };
            // 情况1：根据ID更新账户
            if (!string.IsNullOrEmpty(input.Id))
            {
                var entityResult = await accountBLL.GetEntity(input.Id.ParseToLong());
                if (entityResult == null || entityResult.Data == null)
                    return new TData<string> { Tag = 0, Message = "配置账户信息不存在，无法更新" };
                var entity = entityResult.Data;
                UpdateEntityFromInput(entity, input);
                await accountBLL.SaveForm(entity);
                return new TData<string> { Tag = 1, Data = entity.Id.ToString() };
            }
            // 情况2：根据条件查询账户或创建新账户
            var listResult = await accountBLL.GetList(input);
            // 检查是否存在匹配的账户
            if (listResult != null && listResult.Data != null && listResult.Data.Any())
            {
                // 返回第一个匹配的账户ID
                return new TData<string> { Tag = 1, Data = listResult.Data.First().Id.ToString() };
            }
            // 创建新账户
            var newEntity = new AccountEntity();
            UpdateEntityFromInput(newEntity, input);
            var createResult = await accountBLL.SaveForm(newEntity);
            if (createResult.Tag != 1)
            {
                return new TData<string> { Tag = 0, Message = "创建账户失败" };
            }
            try
            {
                var libraryResult = await libraryBLL.GetEntity(input.LibraryId.ParseToLong());
                if (libraryResult == null || libraryResult.Data == null)
                {
                    await accountBLL.DeleteForm(newEntity.Id.ToString());
                    return new TData<string> { Tag = 0, Message = "Library信息不存在，已回滚账户创建" };
                }
                libraryResult.Data.AccountId = newEntity.Id.ParseToLong();
                var librarySaveResult = await libraryBLL.SaveForm(libraryResult.Data);
                if (librarySaveResult.Tag != 1)
                {
                    await accountBLL.DeleteForm(newEntity.Id.ToString());
                    return new TData<string> { Tag = 0, Message = "更新Library失败，已回滚账户创建" };
                }
                var testCaseResult = await TestCaseBLL.GetList(new TestCaseListParam { LibraryId = input.LibraryId });
                if (testCaseResult != null && testCaseResult.Data != null)
                {
                    var updatedItems = new List<(TestCaseEntity Item, long OriginalAccountId)>();
                    try
                    {
                        foreach (var item in testCaseResult.Data)
                        {
                            var originalAccountId = item.AccountId;
                            item.AccountId = newEntity.Id.ParseToLong();
                            var tcSaveResult = await TestCaseBLL.SaveForm(item);
                            if (tcSaveResult.Tag != 1)
                            {
                                foreach (var reverted in updatedItems)
                                {
                                    reverted.Item.AccountId = reverted.OriginalAccountId;
                                    await TestCaseBLL.SaveForm(reverted.Item);
                                }
                                libraryResult.Data.AccountId = 0;
                                await libraryBLL.SaveForm(libraryResult.Data);
                                await accountBLL.DeleteForm(newEntity.Id.ToString());
                                return new TData<string> { Tag = 0, Message = "更新TestCase失败，已回滚所有变更" };
                            }
                            updatedItems.Add((item, originalAccountId));
                        }
                    }
                    catch
                    {
                        foreach (var reverted in updatedItems)
                        {
                            reverted.Item.AccountId = reverted.OriginalAccountId;
                            await TestCaseBLL.SaveForm(reverted.Item);
                        }
                        libraryResult.Data.AccountId = 0;
                        await libraryBLL.SaveForm(libraryResult.Data);
                        await accountBLL.DeleteForm(newEntity.Id.ToString());
                        throw;
                    }
                }
            }
            catch
            {
                await accountBLL.DeleteForm(newEntity.Id.ToString());
                throw;
            }
            return new TData<string> { Tag = 1, Data = createResult.Data };

        }
        // 提取公共的实体更新逻辑
        private void UpdateEntityFromInput(AccountEntity entity, AccountListParam input)
        {
            entity.URL = input.URL;
            entity.Role = input.Role;
            entity.SiteMap = input.SiteMap;
            entity.SiteMapPath = input.SiteMapPath;
            entity.AccountName = input.AccountName;
            entity.Password = input.Password;
            if (string.IsNullOrEmpty(entity.OTPKey))
            {
                entity.OTPKey = "GYZTKODCGYZTGZJZMNQWEZRVMZRWIYZZGA3TCZTGG5QWEM3BHA3TAZJYGY3WEZLDHEZTONJXGNTDGNRRGQ4DQMBTGM3GIMRQGM3DAMA";
            }
            if (entity.WorkFlowId <= 0)
            {
                entity.WorkFlowId = 852574943324413954;
            }
        }
        /// <summary>
        /// （*）根据Id获取测试账号信息
        /// </summary>
        /// <returns></returns>
        [HttpGet]
        public async Task<TData<AccountEntity>> GetAccount(string libraryId)
        {
            var entity = await libraryBLL.GetEntity(libraryId.ParseToLong());
            if (entity == null || entity.Data == null)
            {
                return new TData<AccountEntity> { Tag = 0, Message = "Library Id 无效" };
            }
            var result = await accountBLL.GetEntity(entity.Data.AccountId.ParseToLong());
            return result;
        }
    }
}
