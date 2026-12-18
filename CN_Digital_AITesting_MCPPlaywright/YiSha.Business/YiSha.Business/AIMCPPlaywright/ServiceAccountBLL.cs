using System;
using System.Collections.Generic;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Threading.Tasks;
using YiSha.Util;
using YiSha.Util.Extension;
using YiSha.Util.Model;
using YiSha.Entity.AIMCPPlaywright;
using YiSha.Model.APIInput.ServiceAccount;
using YiSha.Service.AIMCPPlaywright;

namespace YiSha.Business.AIMCPPlaywright
{
    public class ServiceAccountBLL
    {
        private ServiceAccountService _serviceAccountService = new ServiceAccountService();

        private const string API_KEY_PREFIX = "mcp_sk_";
        private const int API_KEY_HEX_LENGTH = 32;

        #region Get Data
        public async Task<TData<List<ServiceAccountEntity>>> GetListAsync(ServiceAccountListParam param)
        {
            TData<List<ServiceAccountEntity>> obj = new TData<List<ServiceAccountEntity>>();
            var list = await _serviceAccountService.GetList(param);
            foreach (var item in list)
            {
                item.ApiKeyHash = null;
            }
            obj.Data = list;
            obj.Total = list.Count;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData<ServiceAccountEntity>> GetEntityAsync(long id)
        {
            TData<ServiceAccountEntity> obj = new TData<ServiceAccountEntity>();
            obj.Data = await _serviceAccountService.GetEntity(id);
            if (obj.Data != null)
            {
                obj.Data.ApiKeyHash = null;
                obj.Tag = 1;
            }
            return obj;
        }
        #endregion

        #region Submit Data
        public async Task<TData<string>> CreateServiceAccountAsync(ServiceAccountCreateInput input)
        {
            TData<string> obj = new TData<string>();

            string apiKey = GenerateApiKey();
            string apiKeyPrefix = apiKey.Substring(0, 11);
            string apiKeyHash = ComputeSha256Hash(apiKey);

            var entity = new ServiceAccountEntity
            {
                Name = input.Name,
                ApiKeyHash = apiKeyHash,
                ApiKeyPrefix = apiKeyPrefix,
                ProjectId = input.ProjectId,
                RoleIds = input.RoleIds,
                ExpiresAt = input.ExpiresAt,
                Description = input.Description,
                IsRevoked = false
            };

            await _serviceAccountService.SaveForm(entity);

            obj.Data = apiKey;
            obj.Tag = 1;
            obj.Message = "Service account created. The API key will only be shown once.";
            return obj;
        }

        public async Task<TData<ServiceAccountEntity>> ValidateApiKeyAsync(string apiKey)
        {
            TData<ServiceAccountEntity> obj = new TData<ServiceAccountEntity>();

            if (string.IsNullOrEmpty(apiKey) || !apiKey.StartsWith(API_KEY_PREFIX) || apiKey.Length < 12)
            {
                obj.Tag = 0;
                obj.Message = "Invalid API key format";
                return obj;
            }

            string apiKeyPrefix = apiKey.Substring(0, 11);
            var entity = await _serviceAccountService.GetByApiKeyPrefixAsync(apiKeyPrefix);
            if (entity == null)
            {
                obj.Tag = 0;
                obj.Message = "Service account not found";
                return obj;
            }

            string apiKeyHash = ComputeSha256Hash(apiKey);
            if (entity.ApiKeyHash != apiKeyHash)
            {
                obj.Tag = 0;
                obj.Message = "Invalid API key";
                return obj;
            }

            if (entity.IsRevoked)
            {
                obj.Tag = 0;
                obj.Message = "Service account has been revoked";
                return obj;
            }

            if (entity.ExpiresAt.HasValue && entity.ExpiresAt.Value < DateTime.Now)
            {
                obj.Tag = 0;
                obj.Message = "Service account has expired";
                return obj;
            }

            await _serviceAccountService.UpdateLastUsedAtAsync(entity.Id.Value);

            obj.Data = entity;
            obj.Tag = 1;
            return obj;
        }

        public async Task<TData> RevokeServiceAccountAsync(long id)
        {
            TData obj = new TData();
            var entity = await _serviceAccountService.GetEntity(id);
            if (entity == null)
            {
                obj.Tag = 0;
                obj.Message = "Service account not found";
                return obj;
            }

            entity.IsRevoked = true;
            entity.RevokedAt = DateTime.Now;
            await _serviceAccountService.SaveForm(entity);

            obj.Tag = 1;
            obj.Message = "Service account revoked";
            return obj;
        }

        public async Task<TData> DeleteServiceAccountAsync(string ids)
        {
            TData obj = new TData();
            await _serviceAccountService.DeleteForm(ids);
            obj.Tag = 1;
            return obj;
        }
        #endregion

        #region Private Methods
        private string GenerateApiKey()
        {
            byte[] bytes = new byte[API_KEY_HEX_LENGTH / 2];
            using (var rng = RandomNumberGenerator.Create())
            {
                rng.GetBytes(bytes);
            }
            string hex = BitConverter.ToString(bytes).Replace("-", "").ToLower();
            return API_KEY_PREFIX + hex;
        }

        private string ComputeSha256Hash(string input)
        {
            using (var sha256 = SHA256.Create())
            {
                byte[] bytes = sha256.ComputeHash(Encoding.UTF8.GetBytes(input));
                return BitConverter.ToString(bytes).Replace("-", "").ToLower();
            }
        }
        #endregion
    }
}
