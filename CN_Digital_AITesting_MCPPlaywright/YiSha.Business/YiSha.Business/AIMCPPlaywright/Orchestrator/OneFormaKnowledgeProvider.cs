using System.Threading.Tasks;

namespace YiSha.Business.AIMCPPlaywright.Orchestrator
{
    /// <summary>
    /// OneForma 项目知识库 - 硬编码实现（已验证的页面结构）
    ///
    /// 为什么 OneForma 用硬编码而不是数据库:
    ///   1. OneForma 是最早接入的项目，页面结构经过大量测试验证，稳定可靠
    ///   2. 硬编码避免了数据库查询延迟，标准化阶段直接使用
    ///   3. 作为基线参考，其他项目可以参照此格式在数据库中维护
    ///
    /// 知识库内容来源: 最初从 Dify 平台的知识库配置中提取，与 Dify 标准化工作流使用同一份知识
    ///
    /// 如果 OneForma 页面结构有变化:
    ///   - 小改动: 直接修改本文件中的 CONTEXT 常量
    ///   - 大改动: 建议迁移到数据库 TermKnowledgeEntity 表，通过 DatabaseKnowledgeProvider 加载
    /// </summary>
    internal class OneFormaKnowledgeProvider : IProjectKnowledgeProvider
    {
        /// <summary>
        /// OneForma 项目的页面结构知识库
        /// 包含所有页面的 URL 和导航路径，用于 AI 标准化测试步骤时理解页面结构
        /// </summary>
        private const string CONTEXT =
@"# Home Page
## Page Basic Information
- Page URL: https://ch-prestg-web.oneforma2.com/webapp/pm/dashboardPage
- Description: Main dashboard after login
## Steps to Access the Page
1. After logging in successfully, Go to home page.
***
# Dashboard Page
## Page Basic Information
- Page URL: https://ch-prestg-web.oneforma2.com/webapp/pm/dashboardPage
## Steps to Access the Page
1. After logging in, click the `PROJECT` navigation menu
2. Select the `Dashboard` item from the dropdown menu to enter the Dashboard page
***
# Jobs Page
## Page Basic Information
- Page URL: https://ch-prestg-web.oneforma2.com/webapp/rm/
## Steps to Access the Page
1. After logging in, click the `RECRUITMENT` navigation menu
2. Select the `Jobs` item from the dropdown menu to enter the Jobs page
***
# Projects Page
## Page Basic Information
- Page URL: https://ch-prestg-web.oneforma2.com/webapp/pm/
## Steps to Access the Page
1. After logging in, click the `PROJECT` navigation menu
2. Select the `Projects` item from the dropdown menu to enter the Projects page
***
# Applicants Page
## Page Basic Information
- Page URL: https://ch-prestg-web.oneforma2.com/webapp/rm/applicants
## Steps to Access the Page
1. After logging in, click the `RECRUITMENT` navigation menu
2. Select the `Applicants` item from the dropdown menu to enter the Applicants page
***
# Certification Management Page
## Page Basic Information
- Page URL: https://ch-prestg-web.oneforma2.com/webapp/rm/certifications
## Steps to Access the Page
1. After logging in, click the `RECRUITMENT` navigation menu
2. Select the `Certifications` item from the dropdown menu, Select the `Certification Management` to enter the Certification Management page
***
# Manual Grading Page
## Page Basic Information
- Page URL: https://ch-prestg-web.oneforma2.com/webapp/rm/manual-grading-sme
## Steps to Access the Page
1. After logging in, click the `RECRUITMENT` navigation menu
2. Select the `Certifications` item from the dropdown menu, Select the `Manual Grading` to enter the Manual Grading page
***
# Manual Grading Assignment Page
## Page Basic Information
- Page URL: https://ch-prestg-web.oneforma2.com/webapp/rm/manual-grading-assignment
## Steps to Access the Page
1. After logging in, click the `RECRUITMENT` navigation menu
2. Select the `Certifications` item from the dropdown menu, Select the `Manual Grading Assignment` to enter the Manual Grading page
***
# Question Bank Page
## Page Basic Information
- Page URL: https://ch-prestg-web.oneforma2.com/webapp/rm/questionsBank
## Steps to Access the Page
1. After logging in, click the `RECRUITMENT` navigation menu
2. Select the `Certifications` item from the dropdown menu, Select the `Question Bank` to enter the Question Bank page
***
# Surveys Page
## Page Basic Information
- Page URL: https://ch-prestg-web.oneforma2.com/webapp/rm/survey
## Steps to Access the Page
1. After logging in, click the `RECRUITMENT` navigation menu
2. Select the `Surveys` item from the dropdown menu to enter the Surveys page
***
# Resources Management Page
## Page Basic Information
- Page URL: https://ch-prestg-web.oneforma2.com/webapp/rm/vendor
## Steps to Access the Page
1. After logging in, click the `RECRUITMENT` navigation menu
2. Select the `Resources` item from the dropdown menu, Select the `Resources Management` to enter the Resources Management page
***
# Service Management Page
## Page Basic Information
- Page URL: https://ch-prestg-web.oneforma2.com/webapp/rm/serviceOffering
## Steps to Access the Page
1. After logging in, click the `RECRUITMENT` navigation menu
2. Select the `Resources` item from the dropdown menu, Select the `Service Management` to enter the Service Management page
***
# Payments Page
## Page Basic Information
- Page URL: https://ch-prestg-web.oneforma2.com/webapp/pym/
## Steps to Access the Page
1. After logging in, click the `PAYMENTS` navigation menu
***
# Groups and Roles Page
## Page Basic Information
- Page URL: https://ch-prestg-web.oneforma2.com/webapp/um/groupsAndRoles
## Steps to Access the Page
1. After logging in, click the `ADMINISTRATION` navigation menu
2. Select the `Groups and Roles` item from the dropdown menu to enter the Groups and Roles page
***
# Users Page
## Page Basic Information
- Page URL: https://ch-prestg-web.oneforma2.com/webapp/um/users
## Steps to Access the Page
1. After logging in, click the `ADMINISTRATION` navigation menu
2. Select the `Users` item from the dropdown menu to enter the Users page
***
# Template Management Page
## Page Basic Information
- Page URL: https://ch-prestg-web.oneforma2.com/webapp/um/template-management
## Steps to Access the Page
1. After logging in, click the `ADMINISTRATION` navigation menu
2. Select the `Template Management` item from the dropdown menu to enter the Template Management page
***
# Whitelist Management Page
## Page Basic Information
- Page URL: https://ch-prestg-web.oneforma2.com/webapp/um/whitelist
## Steps to Access the Page
1. After logging in, click the `ADMINISTRATION` navigation menu
2. Select the `Whitelist Management` item from the dropdown menu to enter the Whitelist Management page
***
# TASKS Page
## Page Basic Information
- Page URL: https://ch-prestg-web.oneforma2.com/webapp/emt/
## Steps to Access the Page
1. After logging in, click the `TASKS` navigation menu
***
# Login Page
## Page Basic Information
- Page URL: https://ch-prestg-web.oneforma2.com/center/login
## Steps to Access the Page
1. Open oneforma url";

        /// <summary>
        /// 获取 OneForma 项目的知识库文本
        /// </summary>
        /// <param name="projectId">项目ID（OneForma 项目忽略此参数，使用硬编码知识库）</param>
        public Task<string> GetKnowledgeAsync(long projectId)
        {
            return Task.FromResult(CONTEXT);
        }
    }
}
