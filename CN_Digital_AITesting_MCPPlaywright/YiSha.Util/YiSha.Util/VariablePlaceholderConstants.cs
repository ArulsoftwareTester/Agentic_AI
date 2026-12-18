using System.Text.RegularExpressions;

namespace YiSha.Util
{
    public static class VariablePlaceholderConstants
    {
        public const string EscapedOpen = "\x0001OPEN\x0002";
        public const string EscapedClose = "\x0001CLOSE\x0002";

        public static string EscapeDoubleBraces(string input)
        {
            if (string.IsNullOrEmpty(input)) return input;
            var result = Regex.Replace(input, @"\{\{(.+?)\}\}", m => EscapedOpen + m.Groups[1].Value + EscapedClose, RegexOptions.Singleline);
            result = result.Replace("{{", EscapedOpen);
            return result;
        }

        public static string UnescapeDoubleBraces(string input)
        {
            if (string.IsNullOrEmpty(input)) return input;
            return input.Replace(EscapedOpen, "{{").Replace(EscapedClose, "}}");
        }
    }
}
