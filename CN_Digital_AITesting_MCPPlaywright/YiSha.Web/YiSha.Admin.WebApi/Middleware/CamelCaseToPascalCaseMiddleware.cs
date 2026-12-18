using Microsoft.AspNetCore.Http;
using Newtonsoft.Json.Linq;
using System.IO;
using System.Text;
using System.Threading.Tasks;

namespace YiSha.Admin.WebApi.Middleware
{
    public class CamelCaseToPascalCaseMiddleware
    {
        private readonly RequestDelegate _next;

        public CamelCaseToPascalCaseMiddleware(RequestDelegate next)
        {
            _next = next;
        }

        public async Task InvokeAsync(HttpContext context)
        {
            if (context.Request.ContentType != null
                && context.Request.ContentType.Contains("application/json")
                && (context.Request.Method == "POST" || context.Request.Method == "PUT" || context.Request.Method == "PATCH"))
            {
                context.Request.EnableBuffering();

                using var reader = new StreamReader(context.Request.Body, Encoding.UTF8, leaveOpen: true);
                var body = await reader.ReadToEndAsync();
                context.Request.Body.Position = 0;

                if (!string.IsNullOrWhiteSpace(body))
                {
                    try
                    {
                        var token = JToken.Parse(body);
                        var normalized = NormalizeKeys(token);
                        var newBody = normalized.ToString();
                        var bytes = Encoding.UTF8.GetBytes(newBody);
                        context.Request.Body = new MemoryStream(bytes);
                        context.Request.ContentLength = bytes.Length;
                    }
                    catch
                    {
                        context.Request.Body.Position = 0;
                    }
                }
            }

            await _next(context);
        }

        private static JToken NormalizeKeys(JToken token)
        {
            if (token is JObject obj)
            {
                var result = new JObject();
                foreach (var prop in obj.Properties())
                {
                    var pascalName = ToPascalCase(prop.Name);
                    result[pascalName] = NormalizeKeys(prop.Value);
                }
                return result;
            }

            if (token is JArray arr)
            {
                var result = new JArray();
                foreach (var item in arr)
                {
                    result.Add(NormalizeKeys(item));
                }
                return result;
            }

            return token;
        }

        private static string ToPascalCase(string name)
        {
            if (string.IsNullOrEmpty(name) || char.IsUpper(name[0]))
                return name;

            return char.ToUpper(name[0]) + name.Substring(1);
        }
    }
}
