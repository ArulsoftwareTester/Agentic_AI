using System;
using System.Collections.Generic;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading.Tasks;

namespace YiSha.Util
{
    public class SecurityHelper
    {
        /// <summary>
        /// 用MD5加密字符串，可选择生成16位或者32位的加密字符串
        /// </summary>
        /// <param name="str">待加密的字符串</param>
        /// <param name="bit">位数，一般取值16 或 32</param>
        /// <returns>返回的加密后的字符串</returns>
        public static string MD5Encrypt(string str, int bit = 32)
        {
            using (MD5 md5 = MD5.Create())
            {
                byte[] hashedDataBytes;
                hashedDataBytes = md5.ComputeHash(Encoding.UTF8.GetBytes(str));
                StringBuilder sb = new StringBuilder();
                foreach (byte i in hashedDataBytes)
                {
                    sb.Append(i.ToString("x2"));
                }
                if (bit == 16)
                {
                    return sb.ToString().Substring(8, 16).ToLower();
                }
                else
                {
                    return sb.ToString().ToLower();
                }
            }
        }

        public static string GetGuid()
        {
            return Guid.NewGuid().ToString().Replace("-", string.Empty).ToLower();
        }

        public static bool IsSafeSqlParam(string value)
        {
            return !Regex.IsMatch(value, @"[-|;|,|\/|\(|\)|\[|\]|\}|\{|%|@|\*|!|\']");
        }

        public static bool IsBase64String(string str)
        {
            if (string.IsNullOrEmpty(str) || str.Length % 4 != 0)
                return false;

            try
            {
                Convert.FromBase64String(str);
                return true;
            }
            catch
            {
                return false;
            }
        }

        public static string Base64Decoded(string base64Encoded)
        {
            // P-Fix-NullActualResult (v8): Protect against null/empty Base64 input.
            // RunResult records may have ActualResult=null or "" for not-yet-executed
            // or skipped steps (e.g., step that didn't run because prior step failed).
            // Convert.FromBase64String(null) throws ArgumentNullException(s);
            // Convert.FromBase64String("") throws FormatException. Both bubble up
            // and break GetTestCaseRunResult API → frontend shows no run result.
            if (string.IsNullOrEmpty(base64Encoded))
            {
                return string.Empty;
            }
            try
            {
                byte[] data = Convert.FromBase64String(base64Encoded);
                string decodedString = Encoding.UTF8.GetString(data);
                return decodedString;
            }
            catch (FormatException)
            {
                // Not a valid Base64 string (e.g., raw text stored by older code).
                // Return the original input so the UI can display it as-is.
                return base64Encoded;
            }
        }

        public static string Base64Encoded(string str)
        {
            byte[] data = Encoding.UTF8.GetBytes(str);
            string base64Encoded = Convert.ToBase64String(data);
            return base64Encoded;
        }

        private static readonly string[] SensitiveNamePatterns =
            { "_KEY", "_TOKEN", "_SECRET", "_PASSWORD", "_PWD", "APIKEY", "APITOKEN" };

        public static string MaskIfSensitive(string variableName, string value)
        {
            if (string.IsNullOrEmpty(value))
                return value;
            if (SensitiveNamePatterns.Any(p => variableName.Contains(p, StringComparison.OrdinalIgnoreCase)))
                return "***";
            return value;
        }
    }
}
