using NUnit.Framework;
using FluentAssertions;
using YiSha.Service.AIMCPPlaywright;
using System.Collections.Generic;

namespace YiSha.BusinessTest
{
    [TestFixture]
    public class CategoryDTests
    {
        [TestCase("browser.click('#{btn}')", "btn", "submit", "browser.click('#submit')", TestName = "D-201_BasicLock_SingleVar")]
        [TestCase("browser.type('#{field}', '{value}')", "field", "username", "browser.type('#username', '{value}')", TestName = "D-202_BasicLock_FirstVar")]
        [TestCase("browser.click('#{btn}')", "btn", "login", "browser.click('#login')", TestName = "D-203_BasicLock_LoginBtn")]
        [TestCase("browser.navigate('{url}')", "url", "https://example.com", "browser.navigate('https://example.com')", TestName = "D-204_BasicLock_Navigate")]
        [TestCase("browser.wait('{duration}')", "duration", "5000", "browser.wait('5000')", TestName = "D-205_BasicLock_Wait")]
        [TestCase("browser.assert_text('#{el}', '{text}')", "el", "title", "browser.assert_text('#title', '{text}')", TestName = "D-206_BasicLock_AssertEl")]
        [TestCase("browser.select('#{dropdown}', '{option}')", "dropdown", "country", "browser.select('#country', '{option}')", TestName = "D-207_BasicLock_Select")]
        [TestCase("browser.hover('#{menu}')", "menu", "nav-item", "browser.hover('#nav-item')", TestName = "D-208_BasicLock_Hover")]
        [TestCase("browser.scroll_to('#{section}')", "section", "footer", "browser.scroll_to('#footer')", TestName = "D-209_BasicLock_Scroll")]
        [TestCase("browser.screenshot('{name}')", "name", "homepage", "browser.screenshot('homepage')", TestName = "D-210_BasicLock_Screenshot")]
        [TestCase("browser.click('#{btn1}')\nbrowser.click('#{btn2}')", "btn1", "ok", "browser.click('#ok')\nbrowser.click('#{btn2}')", TestName = "D-211_BasicLock_MultiLine")]
        [TestCase("result = browser.get_text('#{el}')", "el", "output", "result = browser.get_text('#output')", TestName = "D-212_BasicLock_GetText")]
        [TestCase("browser.fill('#{input}', '{data}')", "input", "email", "browser.fill('#email', '{data}')", TestName = "D-213_BasicLock_Fill")]
        [TestCase("browser.check('#{checkbox}')", "checkbox", "agree", "browser.check('#agree')", TestName = "D-214_BasicLock_Check")]
        [TestCase("browser.uncheck('#{checkbox}')", "checkbox", "newsletter", "browser.uncheck('#newsletter')", TestName = "D-215_BasicLock_Uncheck")]
        [TestCase("browser.drag('#{src}', '#{dst}')", "src", "item", "browser.drag('#item', '#{dst}')", TestName = "D-216_BasicLock_Drag")]
        [TestCase("browser.double_click('#{el}')", "el", "icon", "browser.double_click('#icon')", TestName = "D-217_BasicLock_DoubleClick")]
        [TestCase("browser.right_click('#{el}')", "el", "context", "browser.right_click('#context')", TestName = "D-218_BasicLock_RightClick")]
        [TestCase("browser.press_key('#{el}', '{key}')", "el", "search", "browser.press_key('#search', '{key}')", TestName = "D-219_BasicLock_PressKey")]
        [TestCase("browser.upload('#{input}', '{file}')", "input", "avatar", "browser.upload('#avatar', '{file}')", TestName = "D-220_BasicLock_Upload")]
        [TestCase("browser.evaluate('return {expr}')", "expr", "document.title", "browser.evaluate('return document.title')", TestName = "D-226_BasicLock_Evaluate")]
        [TestCase("browser.set_viewport({width}, {height})", "width", "1920", "browser.set_viewport(1920, {height})", TestName = "D-227_BasicLock_Viewport")]
        [TestCase("browser.emulate('{device}')", "device", "iPhone 12", "browser.emulate('iPhone 12')", TestName = "D-228_BasicLock_Emulate")]
        [TestCase("browser.goto('{url}')", "url", "https://test.com", "browser.goto('https://test.com')", TestName = "D-229_BasicLock_Goto")]
        [TestCase("browser.type('#{sel}', '{val}')", "sel", "search-box", "browser.type('#search-box', '{val}')", TestName = "D-230_BasicLock_Type")]
        [TestCase("browser.clear('#{input}')", "input", "email-field", "browser.clear('#email-field')", TestName = "D-231_BasicLock_Clear")]
        [TestCase("browser.submit('#{form}')", "form", "login-form", "browser.submit('#login-form')", TestName = "D-232_BasicLock_Submit")]
        [TestCase("browser.focus('#{el}')", "el", "username", "browser.focus('#username')", TestName = "D-233_BasicLock_Focus")]
        [TestCase("browser.blur('#{el}')", "el", "search", "browser.blur('#search')", TestName = "D-234_BasicLock_Blur")]
        [TestCase("browser.assert_visible('#{el}')", "el", "modal", "browser.assert_visible('#modal')", TestName = "D-235_BasicLock_AssertVisible")]
        [TestCase("browser.drag_and_drop('#{src}', '#{dst}')", "src", "item-1", "browser.drag_and_drop('#item-1', '#{dst}')", TestName = "D-401_BasicLock_DragDrop")]
        [TestCase("browser.set_attribute('#{el}', 'disabled', 'true')", "el", "btn-save", "browser.set_attribute('#btn-save', 'disabled', 'true')", TestName = "D-402_BasicLock_SetAttribute")]
        [TestCase("browser.wait_for_selector('#{sel}')", "sel", "modal", "browser.wait_for_selector('#modal')", TestName = "D-403_BasicLock_WaitForSelector")]
        [TestCase("browser.assert_url('{url}')", "url", "https://done.com", "browser.assert_url('https://done.com')", TestName = "D-404_BasicLock_AssertUrl")]
        [TestCase("browser.close_tab('{title}')", "title", "popup", "browser.close_tab('popup')", TestName = "D-405_BasicLock_CloseTab")]
        public void D1_BasicLockMode_SingleVariableReplacement(string template, string varName, string varValue, string expected)
        {
            var variables = new Dictionary<string, string> { { varName, varValue } };
            var result = VariableReplacementHelper.ReplaceVariables(template, variables);
            result.Should().Be(expected);
        }

        [TestCase("browser.click('#{project}')", "project", "proj-{datetime}", TestName = "D-221_LockComposite_DatetimeInValue")]
        [TestCase("browser.navigate('{baseurl}/{page}')", "baseurl", "https://api-{datetime}.com", TestName = "D-222_LockComposite_BuiltinInUrl")]
        [TestCase("browser.fill('#{field}', '{prefix}-{timestamp}')", "field", "input-name", TestName = "D-223_LockComposite_TimestampInValue")]
        [TestCase("browser.click('#{btn}')", "btn", "btn-{guid}", TestName = "D-224_LockComposite_GuidInValue")]
        [TestCase("browser.type('#{el}', '{val}-{random}')", "el", "text-field", TestName = "D-225_LockComposite_RandomInValue")]
        [TestCase("browser.click('#{btn}')", "btn", "btn-{date}", TestName = "D-406_LockComposite_DateInValue")]
        [TestCase("browser.navigate('{baseurl}/{page}')", "baseurl", "https://{time}.example.com", TestName = "D-407_LockComposite_TimeInUrl")]
        [TestCase("browser.fill('#{field}', '{prefix}-{uuid}')", "field", "input-id", TestName = "D-408_LockComposite_UuidInValue")]
        [TestCase("browser.type('#{el}', '{val}-{timestamp_ms}')", "el", "log-entry", TestName = "D-409_LockComposite_TimestampMsInValue")]
        [TestCase("browser.click('#{btn}')", "btn", "submit-{random}", TestName = "D-410_LockComposite_RandomSuffix")]
        [TestCase("browser.navigate('{proto}://{host}')", "proto", "https-{datetime}", TestName = "D-411_LockComposite_DatetimeInProto")]
        [TestCase("browser.fill('#{f}', 'test-{guid}-data')", "f", "unique-field", TestName = "D-412_LockComposite_GuidInMiddle")]
        [TestCase("browser.type('#{el}', '{date}_{time}')", "el", "timestamp-field", TestName = "D-413_LockComposite_DateTimeCombo")]
        [TestCase("browser.click('#{btn}')", "btn", "btn-{timestamp}", TestName = "D-414_LockComposite_TimestampInBtn")]
        [TestCase("browser.navigate('{url}')", "url", "https://app-{uuid}.io", TestName = "D-415_LockComposite_UuidInUrl")]
        public void D2_LockComposite_BuiltinInVariableValue(string template, string varName, string varValue)
        {
            var variables = new Dictionary<string, string> { { varName, varValue } };
            var result = VariableReplacementHelper.ReplaceVariables(template, variables);
            result.Should().NotContain($"{{{varName}}}");
            result.Should().Contain(varValue.Split('-')[0]);
        }

        [TestCase("browser.click('#{btn}')",
                  new[] { "btn" }, new[] { "submit" },
                  "browser.click('#submit')", TestName = "D-241_LockCrossCase_SingleVar")]
        [TestCase("browser.type('#{field}', '{value}')",
                  new[] { "field", "value" }, new[] { "username", "admin" },
                  "browser.type('#username', 'admin')", TestName = "D-242_LockCrossCase_TwoVars")]
        [TestCase("browser.navigate('{url}')\nbrowser.click('#{btn}')",
                  new[] { "url", "btn" }, new[] { "https://a.com", "go" },
                  "browser.navigate('https://a.com')\nbrowser.click('#go')", TestName = "D-243_LockCrossCase_MultiLine")]
        [TestCase("browser.fill('#{f1}', '{v1}')\nbrowser.fill('#{f2}', '{v2}')",
                  new[] { "f1", "v1", "f2", "v2" }, new[] { "name", "John", "email", "john@test.com" },
                  "browser.fill('#name', 'John')\nbrowser.fill('#email', 'john@test.com')", TestName = "D-244_LockCrossCase_FourVars")]
        [TestCase("browser.assert_text('#{el}', '{expected}')",
                  new[] { "el", "expected" }, new[] { "result", "Success" },
                  "browser.assert_text('#result', 'Success')", TestName = "D-245_LockCrossCase_Assert")]
        [TestCase("browser.click('#{btn}')",
                  new[] { "btn" }, new[] { "confirm" },
                  "browser.click('#confirm')", TestName = "D-251_LockCrossCase_SingleConfirm")]
        [TestCase("browser.navigate('{url}')",
                  new[] { "url" }, new[] { "https://test.org" },
                  "browser.navigate('https://test.org')", TestName = "D-252_LockCrossCase_SingleUrl")]
        [TestCase("browser.fill('#{f}', '{v}')",
                  new[] { "f", "v" }, new[] { "city", "Boston" },
                  "browser.fill('#city', 'Boston')", TestName = "D-253_LockCrossCase_CityFill")]
        [TestCase("browser.select('#{dd}', '{opt}')",
                  new[] { "dd", "opt" }, new[] { "lang", "Python" },
                  "browser.select('#lang', 'Python')", TestName = "D-254_LockCrossCase_SelectLang")]
        [TestCase("browser.type('#{f1}', '{v1}')\nbrowser.type('#{f2}', '{v2}')",
                  new[] { "f1", "v1", "f2", "v2" }, new[] { "first", "Alice", "last", "Smith" },
                  "browser.type('#first', 'Alice')\nbrowser.type('#last', 'Smith')", TestName = "D-255_LockCrossCase_NameFill")]
        [TestCase("browser.click('#{btn1}')\nbrowser.click('#{btn2}')",
                  new[] { "btn1", "btn2" }, new[] { "next", "finish" },
                  "browser.click('#next')\nbrowser.click('#finish')", TestName = "D-256_LockCrossCase_TwoClicks")]
        [TestCase("browser.navigate('{url}')\nbrowser.fill('#{f}', '{v}')",
                  new[] { "url", "f", "v" }, new[] { "https://form.io", "email", "a@b.com" },
                  "browser.navigate('https://form.io')\nbrowser.fill('#email', 'a@b.com')", TestName = "D-257_LockCrossCase_NavAndFill")]
        [TestCase("browser.fill('#{f1}', '{v1}')\nbrowser.fill('#{f2}', '{v2}')\nbrowser.fill('#{f3}', '{v3}')",
                  new[] { "f1", "v1", "f2", "v2", "f3", "v3" }, new[] { "name", "Bob", "phone", "555", "zip", "02101" },
                  "browser.fill('#name', 'Bob')\nbrowser.fill('#phone', '555')\nbrowser.fill('#zip', '02101')", TestName = "D-258_LockCrossCase_ThreeFills")]
        [TestCase("browser.click('#{cb1}')\nbrowser.click('#{cb2}')\nbrowser.click('#{cb3}')",
                  new[] { "cb1", "cb2", "cb3" }, new[] { "terms", "privacy", "newsletter" },
                  "browser.click('#terms')\nbrowser.click('#privacy')\nbrowser.click('#newsletter')", TestName = "D-259_LockCrossCase_ThreeChecks")]
        [TestCase("browser.navigate('{url}')\nbrowser.fill('#{f1}', '{v1}')\nbrowser.click('#{btn}')",
                  new[] { "url", "f1", "v1", "btn" }, new[] { "https://login.io", "user", "admin", "signin" },
                  "browser.navigate('https://login.io')\nbrowser.fill('#user', 'admin')\nbrowser.click('#signin')", TestName = "D-260_LockCrossCase_LoginFlow")]
        [TestCase("browser.select('#{dd1}', '{opt1}')\nbrowser.select('#{dd2}', '{opt2}')",
                  new[] { "dd1", "opt1", "dd2", "opt2" }, new[] { "country", "US", "state", "CA" },
                  "browser.select('#country', 'US')\nbrowser.select('#state', 'CA')", TestName = "D-261_LockCrossCase_LocationSelect")]
        [TestCase("browser.assert_text('#{el1}', '{exp1}')\nbrowser.assert_text('#{el2}', '{exp2}')",
                  new[] { "el1", "exp1", "el2", "exp2" }, new[] { "msg", "Saved", "status", "OK" },
                  "browser.assert_text('#msg', 'Saved')\nbrowser.assert_text('#status', 'OK')", TestName = "D-262_LockCrossCase_TwoAssertions")]
        [TestCase("browser.fill('#{f1}', '{v1}')\nbrowser.fill('#{f2}', '{v2}')\nbrowser.fill('#{f3}', '{v3}')\nbrowser.fill('#{f4}', '{v4}')",
                  new[] { "f1", "v1", "f2", "v2", "f3", "v3", "f4", "v4" }, new[] { "fn", "Jane", "ln", "Doe", "em", "j@d.com", "ph", "555" },
                  "browser.fill('#fn', 'Jane')\nbrowser.fill('#ln', 'Doe')\nbrowser.fill('#em', 'j@d.com')\nbrowser.fill('#ph', '555')", TestName = "D-263_LockCrossCase_FourFieldForm")]
        [TestCase("browser.navigate('{url1}')\nbrowser.click('#{btn}')\nbrowser.navigate('{url2}')",
                  new[] { "url1", "btn", "url2" }, new[] { "https://a.com", "go", "https://b.com" },
                  "browser.navigate('https://a.com')\nbrowser.click('#go')\nbrowser.navigate('https://b.com')", TestName = "D-264_LockCrossCase_MultiNav")]
        [TestCase("browser.type('#{f1}', '{v1}')\nbrowser.type('#{f2}', '{v2}')\nbrowser.submit('#{form}')",
                  new[] { "f1", "v1", "f2", "v2", "form" }, new[] { "user", "root", "pass", "secret", "login" },
                  "browser.type('#user', 'root')\nbrowser.type('#pass', 'secret')\nbrowser.submit('#login')", TestName = "D-265_LockCrossCase_LoginSubmit")]
        [TestCase("browser.fill('#{f1}', '{v1}')\nbrowser.fill('#{f2}', '{v2}')\nbrowser.fill('#{f3}', '{v3}')\nbrowser.fill('#{f4}', '{v4}')",
                  new[] { "f1", "v1", "f2", "v2", "f3", "v3", "f4", "v4" }, new[] { "addr1", "123 St", "addr2", "Apt 4", "city", "Boston", "zip", "02101" },
                  "browser.fill('#addr1', '123 St')\nbrowser.fill('#addr2', 'Apt 4')\nbrowser.fill('#city', 'Boston')\nbrowser.fill('#zip', '02101')", TestName = "D-416_LockCrossCase_AddressForm")]
        [TestCase("browser.navigate('{url}')\nbrowser.fill('#{f1}', '{v1}')\nbrowser.fill('#{f2}', '{v2}')\nbrowser.click('#{btn}')",
                  new[] { "url", "f1", "v1", "f2", "v2", "btn" }, new[] { "https://reg.io", "email", "a@b.com", "pass", "secret", "signup" },
                  "browser.navigate('https://reg.io')\nbrowser.fill('#email', 'a@b.com')\nbrowser.fill('#pass', 'secret')\nbrowser.click('#signup')", TestName = "D-417_LockCrossCase_RegistrationFlow")]
        [TestCase("browser.click('#{tab}')\nbrowser.fill('#{search}', '{query}')\nbrowser.click('#{go}')",
                  new[] { "tab", "search", "query", "go" }, new[] { "search-tab", "q", "test", "search-btn" },
                  "browser.click('#search-tab')\nbrowser.fill('#q', 'test')\nbrowser.click('#search-btn')", TestName = "D-418_LockCrossCase_SearchFlow")]
        [TestCase("browser.select('#{dd1}', '{opt1}')\nbrowser.select('#{dd2}', '{opt2}')\nbrowser.select('#{dd3}', '{opt3}')",
                  new[] { "dd1", "opt1", "dd2", "opt2", "dd3", "opt3" }, new[] { "country", "US", "state", "CA", "city", "SF" },
                  "browser.select('#country', 'US')\nbrowser.select('#state', 'CA')\nbrowser.select('#city', 'SF')", TestName = "D-419_LockCrossCase_LocationCascade")]
        [TestCase("browser.click('#{cb1}')\nbrowser.click('#{cb2}')\nbrowser.click('#{cb3}')\nbrowser.click('#{cb4}')",
                  new[] { "cb1", "cb2", "cb3", "cb4" }, new[] { "terms", "privacy", "cookies", "newsletter" },
                  "browser.click('#terms')\nbrowser.click('#privacy')\nbrowser.click('#cookies')\nbrowser.click('#newsletter')", TestName = "D-420_LockCrossCase_FourChecks")]
        [TestCase("browser.navigate('{url1}')\nbrowser.fill('#{f}', '{v}')\nbrowser.click('#{btn}')\nbrowser.navigate('{url2}')",
                  new[] { "url1", "f", "v", "btn", "url2" }, new[] { "https://a.com", "user", "admin", "go", "https://b.com" },
                  "browser.navigate('https://a.com')\nbrowser.fill('#user', 'admin')\nbrowser.click('#go')\nbrowser.navigate('https://b.com')", TestName = "D-421_LockCrossCase_MultiStepNav")]
        [TestCase("browser.type('#{f1}', '{v1}')\nbrowser.type('#{f2}', '{v2}')\nbrowser.type('#{f3}', '{v3}')",
                  new[] { "f1", "v1", "f2", "v2", "f3", "v3" }, new[] { "card", "4111111111111111", "exp", "12/26", "cvv", "123" },
                  "browser.type('#card', '4111111111111111')\nbrowser.type('#exp', '12/26')\nbrowser.type('#cvv', '123')", TestName = "D-422_LockCrossCase_PaymentForm")]
        [TestCase("browser.assert_text('#{el1}', '{exp1}')\nbrowser.assert_text('#{el2}', '{exp2}')\nbrowser.assert_text('#{el3}', '{exp3}')",
                  new[] { "el1", "exp1", "el2", "exp2", "el3", "exp3" }, new[] { "title", "Welcome", "subtitle", "Dashboard", "status", "Active" },
                  "browser.assert_text('#title', 'Welcome')\nbrowser.assert_text('#subtitle', 'Dashboard')\nbrowser.assert_text('#status', 'Active')", TestName = "D-423_LockCrossCase_ThreeAssertions")]
        [TestCase("browser.fill('#{f1}', '{v1}')\nbrowser.select('#{dd}', '{opt}')\nbrowser.click('#{btn}')",
                  new[] { "f1", "v1", "dd", "opt", "btn" }, new[] { "name", "Test Product", "category", "Electronics", "save" },
                  "browser.fill('#name', 'Test Product')\nbrowser.select('#category', 'Electronics')\nbrowser.click('#save')", TestName = "D-424_LockCrossCase_ProductCreate")]
        [TestCase("browser.navigate('{url}')\nbrowser.hover('#{menu}')\nbrowser.click('#{item}')",
                  new[] { "url", "menu", "item" }, new[] { "https://shop.io", "nav-menu", "electronics" },
                  "browser.navigate('https://shop.io')\nbrowser.hover('#nav-menu')\nbrowser.click('#electronics')", TestName = "D-425_LockCrossCase_MenuNavigation")]
        [TestCase("browser.fill('#{f1}', '{v1}')\nbrowser.fill('#{f2}', '{v2}')\nbrowser.submit('#{form}')\nbrowser.assert_text('#{el}', '{exp}')",
                  new[] { "f1", "v1", "f2", "v2", "form", "el", "exp" }, new[] { "user", "admin", "pass", "pwd123", "login", "msg", "Success" },
                  "browser.fill('#user', 'admin')\nbrowser.fill('#pass', 'pwd123')\nbrowser.submit('#login')\nbrowser.assert_text('#msg', 'Success')", TestName = "D-426_LockCrossCase_LoginWithAssert")]
        [TestCase("browser.click('#{tab1}')\nbrowser.click('#{tab2}')\nbrowser.assert_text('#{el}', '{exp}')",
                  new[] { "tab1", "tab2", "el", "exp" }, new[] { "settings", "profile", "name", "Admin" },
                  "browser.click('#settings')\nbrowser.click('#profile')\nbrowser.assert_text('#name', 'Admin')", TestName = "D-427_LockCrossCase_TabNavigation")]
        [TestCase("browser.navigate('{url}')\nbrowser.screenshot('{name}')\nbrowser.assert_visible('#{el}')",
                  new[] { "url", "name", "el" }, new[] { "https://app.io", "homepage-check", "hero" },
                  "browser.navigate('https://app.io')\nbrowser.screenshot('homepage-check')\nbrowser.assert_visible('#hero')", TestName = "D-428_LockCrossCase_VisitAndVerify")]
        [TestCase("browser.fill('#{f1}', '{v1}')\nbrowser.fill('#{f2}', '{v2}')\nbrowser.fill('#{f3}', '{v3}')\nbrowser.fill('#{f4}', '{v4}')\nbrowser.submit('#{form}')",
                  new[] { "f1", "v1", "f2", "v2", "f3", "v3", "f4", "v4", "form" }, new[] { "fn", "Jane", "ln", "Doe", "em", "j@d.com", "ph", "555", "register" },
                  "browser.fill('#fn', 'Jane')\nbrowser.fill('#ln', 'Doe')\nbrowser.fill('#em', 'j@d.com')\nbrowser.fill('#ph', '555')\nbrowser.submit('#register')", TestName = "D-429_LockCrossCase_FullRegistration")]
        [TestCase("browser.navigate('{url}')\nbrowser.fill('#{f1}', '{v1}')\nbrowser.fill('#{f2}', '{v2}')\nbrowser.click('#{btn}')\nbrowser.assert_text('#{el}', '{exp}')",
                  new[] { "url", "f1", "v1", "f2", "v2", "btn", "el", "exp" }, new[] { "https://login.io", "email", "a@b.com", "pass", "secret", "signin", "welcome", "Hi" },
                  "browser.navigate('https://login.io')\nbrowser.fill('#email', 'a@b.com')\nbrowser.fill('#pass', 'secret')\nbrowser.click('#signin')\nbrowser.assert_text('#welcome', 'Hi')", TestName = "D-430_LockCrossCase_CompleteLoginFlow")]
        public void D3_LockCrossCase_MultipleVariables(string template, string[] varNames, string[] varValues, string expected)
        {
            var variables = new Dictionary<string, string>();
            for (int i = 0; i < varNames.Length; i++)
                variables[varNames[i]] = varValues[i];
            var result = VariableReplacementHelper.ReplaceVariables(template, variables);
            result.Should().Be(expected);
        }
    }
}
