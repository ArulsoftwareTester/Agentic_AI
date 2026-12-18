using NUnit.Framework;
using FluentAssertions;
using YiSha.Service.AIMCPPlaywright;
using System.Collections.Generic;

namespace YiSha.BusinessTest
{
    [TestFixture]
    public class CategoryBTests
    {
        private Dictionary<string, string> _variablePool;

        [SetUp]
        public void SetUp()
        {
            _variablePool = new Dictionary<string, string>();
        }

        private void SimulateOutVariable(string varName, string value)
        {
            _variablePool[varName] = value;
        }

        private string ResolveInVariable(string stepTemplate)
        {
            return VariableReplacementHelper.ReplaceVariables(stepTemplate, _variablePool);
        }

        [TestCase("click {url}", "url", "https://a.com", "click https://a.com", TestName = "B-051_TwoCaseChain_C1OutToC2In")]
        [TestCase("navigate {url}", "url", "https://b.com", "navigate https://b.com", TestName = "B-052_TwoCaseChain_C1OutToC2In")]
        [TestCase("enter {username}", "username", "admin", "enter admin", TestName = "B-053_TwoCaseChain_UserVar")]
        [TestCase("type {password}", "password", "secret123", "type secret123", TestName = "B-054_TwoCaseChain_Password")]
        [TestCase("select {option}", "option", "English", "select English", TestName = "B-055_TwoCaseChain_Option")]
        [TestCase("click {button}", "button", "Save", "click Save", TestName = "B-056_TwoCaseChain_Button")]
        [TestCase("open {menu}", "menu", "File", "open File", TestName = "B-057_TwoCaseChain_Menu")]
        [TestCase("search {keyword}", "keyword", "test case", "search test case", TestName = "B-058_TwoCaseChain_Keyword")]
        [TestCase("upload {filename}", "filename", "report.pdf", "upload report.pdf", TestName = "B-059_TwoCaseChain_Filename")]
        [TestCase("download {resource}", "resource", "data.csv", "download data.csv", TestName = "B-060_TwoCaseChain_Resource")]
        [TestCase("verify {title}", "title", "Dashboard", "verify Dashboard", TestName = "B-061_TwoCaseChain_Title")]
        [TestCase("check {status}", "status", "Active", "check Active", TestName = "B-062_TwoCaseChain_Status")]
        [TestCase("wait {duration}", "duration", "5s", "wait 5s", TestName = "B-063_TwoCaseChain_Duration")]
        [TestCase("scroll {direction}", "direction", "down", "scroll down", TestName = "B-064_TwoCaseChain_Direction")]
        [TestCase("hover {element}", "element", "tooltip", "hover tooltip", TestName = "B-065_TwoCaseChain_Hover")]
        [TestCase("drag {source} to {target}", "source", "item1", "drag item1 to {target}", TestName = "B-066_TwoCaseChain_PartialReplace")]
        [TestCase("login as {role}", "role", "admin", "login as admin", TestName = "B-067_TwoCaseChain_Role")]
        [TestCase("filter by {category}", "category", "urgent", "filter by urgent", TestName = "B-068_TwoCaseChain_Category")]
        [TestCase("sort by {column}", "column", "date", "sort by date", TestName = "B-069_TwoCaseChain_Column")]
        [TestCase("export {format}", "format", "xlsx", "export xlsx", TestName = "B-070_TwoCaseChain_Format")]
        [TestCase("click {link}", "link", "https://docs.com", "click https://docs.com", TestName = "B-401_TwoCaseChain_Link")]
        [TestCase("open {page}", "page", "settings", "open settings", TestName = "B-402_TwoCaseChain_Page")]
        [TestCase("submit {form}", "form", "registration", "submit registration", TestName = "B-403_TwoCaseChain_Form")]
        [TestCase("choose {item}", "item", "Premium", "choose Premium", TestName = "B-404_TwoCaseChain_Item")]
        [TestCase("toggle {switch}", "switch", "dark-mode", "toggle dark-mode", TestName = "B-405_TwoCaseChain_Switch")]
        [TestCase("resize {panel}", "panel", "sidebar", "resize sidebar", TestName = "B-406_TwoCaseChain_Panel")]
        [TestCase("move {slider}", "slider", "volume", "move volume", TestName = "B-407_TwoCaseChain_Slider")]
        [TestCase("edit {text}", "text", "description", "edit description", TestName = "B-408_TwoCaseChain_EditText")]
        [TestCase("delete {record}", "record", "user-42", "delete user-42", TestName = "B-409_TwoCaseChain_Record")]
        [TestCase("cancel {operation}", "operation", "import", "cancel import", TestName = "B-410_TwoCaseChain_Operation")]
        public void B1_TwoCaseChain_OutToIn(string template, string varName, string varValue, string expected)
        {
            SimulateOutVariable(varName, varValue);
            var result = ResolveInVariable(template);
            result.Should().Be(expected);
        }

        [TestCase("open {url} and login as {username}",
                  new[] { "url", "username" }, new[] { "https://a.com", "admin" },
                  "open https://a.com and login as admin", TestName = "B-071_ThreeCaseChain_TwoVars")]
        [TestCase("navigate {url} enter {username} click {button}",
                  new[] { "url", "username", "button" }, new[] { "https://a.com", "admin", "Login" },
                  "navigate https://a.com enter admin click Login", TestName = "B-072_ThreeCaseChain_ThreeVars")]
        [TestCase("connect {host}:{port}",
                  new[] { "host", "port" }, new[] { "localhost", "8080" },
                  "connect localhost:8080", TestName = "B-073_ThreeCaseChain_HostPort")]
        [TestCase("api {endpoint} with token {token}",
                  new[] { "endpoint", "token" }, new[] { "/users", "abc123" },
                  "api /users with token abc123", TestName = "B-074_ThreeCaseChain_ApiToken")]
        [TestCase("set {field} to {value}",
                  new[] { "field", "value" }, new[] { "name", "John" },
                  "set name to John", TestName = "B-075_ThreeCaseChain_SetField")]
        [TestCase("send {method} to {path}",
                  new[] { "method", "path" }, new[] { "POST", "/api/data" },
                  "send POST to /api/data", TestName = "B-076_ThreeCaseChain_HttpMethod")]
        [TestCase("create {type} named {name}",
                  new[] { "type", "name" }, new[] { "project", "MyProject" },
                  "create project named MyProject", TestName = "B-077_ThreeCaseChain_CreateNamed")]
        [TestCase("update {entity} id={id}",
                  new[] { "entity", "id" }, new[] { "user", "42" },
                  "update user id=42", TestName = "B-078_ThreeCaseChain_UpdateEntity")]
        [TestCase("delete {resource} where {condition}",
                  new[] { "resource", "condition" }, new[] { "record", "id=1" },
                  "delete record where id=1", TestName = "B-079_ThreeCaseChain_DeleteWhere")]
        [TestCase("query {table} filter {filter}",
                  new[] { "table", "filter" }, new[] { "users", "active=true" },
                  "query users filter active=true", TestName = "B-080_ThreeCaseChain_QueryFilter")]
        [TestCase("assign {role} to {user}",
                  new[] { "role", "user" }, new[] { "editor", "alice" },
                  "assign editor to alice", TestName = "B-411_ThreeCaseChain_AssignRole")]
        [TestCase("transfer {amount} from {src} to {dst}",
                  new[] { "amount", "src", "dst" }, new[] { "100", "wallet-a", "wallet-b" },
                  "transfer 100 from wallet-a to wallet-b", TestName = "B-412_ThreeCaseChain_Transfer")]
        [TestCase("rename {old} to {new}",
                  new[] { "old", "new" }, new[] { "draft", "final" },
                  "rename draft to final", TestName = "B-413_ThreeCaseChain_Rename")]
        [TestCase("copy {src} into {dst}",
                  new[] { "src", "dst" }, new[] { "template", "project" },
                  "copy template into project", TestName = "B-414_ThreeCaseChain_CopyInto")]
        [TestCase("merge {branch1} and {branch2} into {target}",
                  new[] { "branch1", "branch2", "target" }, new[] { "feature-a", "feature-b", "main" },
                  "merge feature-a and feature-b into main", TestName = "B-415_ThreeCaseChain_Merge")]
        [TestCase("grant {perm} on {resource}",
                  new[] { "perm", "resource" }, new[] { "read", "document" },
                  "grant read on document", TestName = "B-416_ThreeCaseChain_GrantPerm")]
        [TestCase("schedule {task} at {time}",
                  new[] { "task", "time" }, new[] { "backup", "02:00" },
                  "schedule backup at 02:00", TestName = "B-417_ThreeCaseChain_Schedule")]
        [TestCase("tag {entity} with {label}",
                  new[] { "entity", "label" }, new[] { "issue-5", "bug" },
                  "tag issue-5 with bug", TestName = "B-418_ThreeCaseChain_TagLabel")]
        [TestCase("link {source} to {target} via {connector}",
                  new[] { "source", "target", "connector" }, new[] { "db", "api", "etl" },
                  "link db to api via etl", TestName = "B-419_ThreeCaseChain_LinkVia")]
        [TestCase("encrypt {data} using {algorithm} key {key}",
                  new[] { "data", "algorithm", "key" }, new[] { "payload", "AES", "mykey" },
                  "encrypt payload using AES key mykey", TestName = "B-420_ThreeCaseChain_Encrypt")]
        public void B2_ThreeCaseChain_MultipleVars(string template, string[] varNames, string[] varValues, string expected)
        {
            for (int i = 0; i < varNames.Length; i++)
                SimulateOutVariable(varNames[i], varValues[i]);
            var result = ResolveInVariable(template);
            result.Should().Be(expected);
        }

        [TestCase("click {btn1} then {btn2} then {btn3}",
                  new[] { "btn1", "btn2", "btn3" }, new[] { "A", "B", "C" },
                  "click A then B then C", TestName = "B-091_FiveCaseChain_ThreeButtons")]
        [TestCase("step1:{s1} step2:{s2} step3:{s3} step4:{s4} step5:{s5}",
                  new[] { "s1", "s2", "s3", "s4", "s5" }, new[] { "a", "b", "c", "d", "e" },
                  "step1:a step2:b step3:c step4:d step5:e", TestName = "B-092_FiveCaseChain_FiveSteps")]
        [TestCase("step1:{a} step2:{b} step3:{c} step4:{d}",
                  new[] { "a", "b", "c", "d" }, new[] { "w", "x", "y", "z" },
                  "step1:w step2:x step3:y step4:z", TestName = "B-156_FiveCaseChain_FourSteps")]
        [TestCase("fill {name} email {email} phone {phone} submit {btn}",
                  new[] { "name", "email", "phone", "btn" }, new[] { "Alice", "a@b.com", "555", "Save" },
                  "fill Alice email a@b.com phone 555 submit Save", TestName = "B-157_FiveCaseChain_FormFill")]
        [TestCase("open {url} login {user} click {tab} verify {title}",
                  new[] { "url", "user", "tab", "title" }, new[] { "https://app.io", "admin", "Reports", "Q4" },
                  "open https://app.io login admin click Reports verify Q4", TestName = "B-158_FiveCaseChain_NavLoginTab")]
        [TestCase("call {endpoint} method {method} header {header} body {body}",
                  new[] { "endpoint", "method", "header", "body" }, new[] { "/api", "POST", "json", "payload" },
                  "call /api method POST header json body payload", TestName = "B-159_FiveCaseChain_ApiCall")]
        [TestCase("check {field} value {value} expected {expected} status {status}",
                  new[] { "field", "value", "expected", "status" }, new[] { "age", "25", "25", "pass" },
                  "check age value 25 expected 25 status pass", TestName = "B-160_FiveCaseChain_Validation")]
        [TestCase("a:{a} b:{b} c:{c} d:{d} e:{e}",
                  new[] { "a", "b", "c", "d", "e" }, new[] { "1", "2", "3", "4", "5" },
                  "a:1 b:2 c:3 d:4 e:5", TestName = "B-161_FiveCaseChain_FiveValues")]
        [TestCase("name:{n} email:{e} phone:{p} addr:{a} city:{c}",
                  new[] { "n", "e", "p", "a", "c" }, new[] { "Bob", "b@c.com", "111", "1 St", "NYC" },
                  "name:Bob email:b@c.com phone:111 addr:1 St city:NYC", TestName = "B-162_FiveCaseChain_ContactForm")]
        [TestCase("url:{u} page:{p} tab:{t} frame:{f} element:{el}",
                  new[] { "u", "p", "t", "f", "el" }, new[] { "https://x.com", "home", "main", "nav", "btn" },
                  "url:https://x.com page:home tab:main frame:nav element:btn", TestName = "B-163_FiveCaseChain_Navigation")]
        [TestCase("endpoint:{ep} method:{m} header:{h} body:{b} timeout:{t}",
                  new[] { "ep", "m", "h", "b", "t" }, new[] { "/v1/r", "GET", "auth", "none", "30" },
                  "endpoint:/v1/r method:GET header:auth body:none timeout:30", TestName = "B-164_FiveCaseChain_ApiTest")]
        [TestCase("field:{f1} value:{v1} field:{f2} value:{v2} result:{r}",
                  new[] { "f1", "v1", "f2", "v2", "r" }, new[] { "name", "Tom", "age", "30", "ok" },
                  "field:name value:Tom field:age value:30 result:ok", TestName = "B-165_FiveCaseChain_DataValidation")]
        [TestCase("env:{env} app:{app} ver:{ver} host:{host} port:{port}",
                  new[] { "env", "app", "ver", "host", "port" }, new[] { "staging", "web", "2.0", "srv1", "8080" },
                  "env:staging app:web ver:2.0 host:srv1 port:8080", TestName = "B-166_FiveCaseChain_Deployment")]
        [TestCase("src:{src} transform:{tf} sink:{sink} format:{fmt} mode:{mode}",
                  new[] { "src", "tf", "sink", "fmt", "mode" }, new[] { "db", "etl", "s3", "parquet", "append" },
                  "src:db transform:etl sink:s3 format:parquet mode:append", TestName = "B-167_FiveCaseChain_DataPipeline")]
        [TestCase("project:{proj} branch:{br} build:{bld} test:{tst} deploy:{dep}",
                  new[] { "proj", "br", "bld", "tst", "dep" }, new[] { "myapp", "main", "42", "unit", "k8s" },
                  "project:myapp branch:main build:42 test:unit deploy:k8s", TestName = "B-168_FiveCaseChain_CICD")]
        [TestCase("region:{region} zone:{zone} cluster:{cluster} node:{node} pod:{pod}",
                  new[] { "region", "zone", "cluster", "node", "pod" }, new[] { "us-east", "1a", "c1", "n1", "p1" },
                  "region:us-east zone:1a cluster:c1 node:n1 pod:p1", TestName = "B-421_FiveCaseChain_Infrastructure")]
        [TestCase("org:{org} team:{team} repo:{repo} branch:{branch} commit:{commit}",
                  new[] { "org", "team", "repo", "branch", "commit" }, new[] { "acme", "dev", "api", "main", "abc123" },
                  "org:acme team:dev repo:api branch:main commit:abc123", TestName = "B-422_FiveCaseChain_GitFlow")]
        [TestCase("db:{db} table:{tbl} col:{col} type:{type} constraint:{con}",
                  new[] { "db", "tbl", "col", "type", "con" }, new[] { "mydb", "users", "email", "varchar", "unique" },
                  "db:mydb table:users col:email type:varchar constraint:unique", TestName = "B-423_FiveCaseChain_Schema")]
        [TestCase("queue:{q} topic:{t} partition:{p} offset:{o} key:{k}",
                  new[] { "q", "t", "p", "o", "k" }, new[] { "orders", "created", "3", "1024", "order-1" },
                  "queue:orders topic:created partition:3 offset:1024 key:order-1", TestName = "B-424_FiveCaseChain_Messaging")]
        [TestCase("cloud:{cloud} account:{acct} vpc:{vpc} subnet:{subnet} instance:{inst}",
                  new[] { "cloud", "acct", "vpc", "subnet", "inst" }, new[] { "aws", "prod", "vpc-1", "sub-1", "i-123" },
                  "cloud:aws account:prod vpc:vpc-1 subnet:sub-1 instance:i-123", TestName = "B-425_FiveCaseChain_CloudInfra")]
        [TestCase("product:{prod} version:{ver} module:{mod} feature:{feat} config:{cfg}",
                  new[] { "prod", "ver", "mod", "feat", "cfg" }, new[] { "suite", "3.0", "runner", "debug", "prod.yaml" },
                  "product:suite version:3.0 module:runner feature:debug config:prod.yaml", TestName = "B-426_FiveCaseChain_ProductConfig")]
        [TestCase("client:{cl} session:{sess} request:{req} response:{resp} latency:{lat}",
                  new[] { "cl", "sess", "req", "resp", "lat" }, new[] { "web", "s1", "r1", "200", "45ms" },
                  "client:web session:s1 request:r1 response:200 latency:45ms", TestName = "B-427_FiveCaseChain_ApiMetrics")]
        [TestCase("layer:{layer} service:{svc} method:{mth} input:{inp} output:{out}",
                  new[] { "layer", "svc", "mth", "inp", "out" }, new[] { "api", "user", "create", "dto", "entity" },
                  "layer:api service:user method:create input:dto output:entity", TestName = "B-428_FiveCaseChain_ArchLayer")]
        [TestCase("country:{country} state:{state} city:{city} zip:{zip} street:{street}",
                  new[] { "country", "state", "city", "zip", "street" }, new[] { "US", "CA", "SF", "94102", "Main St" },
                  "country:US state:CA city:SF zip:94102 street:Main St", TestName = "B-429_FiveCaseChain_Address")]
        [TestCase("protocol:{proto} host:{host} port:{port} path:{path} query:{query}",
                  new[] { "proto", "host", "port", "path", "query" }, new[] { "https", "api.io", "443", "/v1/data", "page=1" },
                  "protocol:https host:api.io port:443 path:/v1/data query:page=1", TestName = "B-430_FiveCaseChain_UrlComponents")]
        public void B3_FiveCaseChain_MultipleVars(string template, string[] varNames, string[] varValues, string expected)
        {
            for (int i = 0; i < varNames.Length; i++)
                SimulateOutVariable(varNames[i], varValues[i]);
            var result = ResolveInVariable(template);
            result.Should().Be(expected);
        }

        [TestCase("send to {email1} and {email2}",
                  new[] { "email1", "email2" }, new[] { "a@test.com", "b@test.com" },
                  "send to a@test.com and b@test.com", TestName = "B-111_FanOut_TwoTargets")]
        [TestCase("notify {user1} {user2} {user3}",
                  new[] { "user1", "user2", "user3" }, new[] { "Alice", "Bob", "Charlie" },
                  "notify Alice Bob Charlie", TestName = "B-112_FanOut_ThreeTargets")]
        [TestCase("deploy to {env1} {env2}",
                  new[] { "env1", "env2" }, new[] { "staging", "prod" },
                  "deploy to staging prod", TestName = "B-113_FanOut_TwoEnvs")]
        [TestCase("copy {src} to {dst1} and {dst2}",
                  new[] { "src", "dst1", "dst2" }, new[] { "file.txt", "/a/", "/b/" },
                  "copy file.txt to /a/ and /b/", TestName = "B-114_FanOut_CopyMultiple")]
        [TestCase("log to {log1} {log2} {log3}",
                  new[] { "log1", "log2", "log3" }, new[] { "console", "file", "db" },
                  "log to console file db", TestName = "B-115_FanOut_MultipleLogs")]
        [TestCase("broadcast {msg} to {ch1} {ch2} {ch3}",
                  new[] { "msg", "ch1", "ch2", "ch3" }, new[] { "alert", "email", "sms", "push" },
                  "broadcast alert to email sms push", TestName = "B-431_FanOut_Broadcast")]
        [TestCase("sync {data} with {replica1} and {replica2}",
                  new[] { "data", "replica1", "replica2" }, new[] { "db-main", "replica-a", "replica-b" },
                  "sync db-main with replica-a and replica-b", TestName = "B-432_FanOut_SyncReplicas")]
        [TestCase("distribute {package} to {node1} {node2}",
                  new[] { "package", "node1", "node2" }, new[] { "app.tar", "node-a", "node-b" },
                  "distribute app.tar to node-a node-b", TestName = "B-433_FanOut_Distribute")]
        [TestCase("share {document} with {user1} {user2} {user3}",
                  new[] { "document", "user1", "user2", "user3" }, new[] { "report.pdf", "alice", "bob", "carol" },
                  "share report.pdf with alice bob carol", TestName = "B-434_FanOut_ShareDoc")]
        [TestCase("replicate {volume} to {dest1} and {dest2}",
                  new[] { "volume", "dest1", "dest2" }, new[] { "data-vol", "region-a", "region-b" },
                  "replicate data-vol to region-a and region-b", TestName = "B-435_FanOut_Replicate")]
        public void B4_FanOut_OneSourceMultipleTargets(string template, string[] varNames, string[] varValues, string expected)
        {
            for (int i = 0; i < varNames.Length; i++)
                SimulateOutVariable(varNames[i], varValues[i]);
            var result = ResolveInVariable(template);
            result.Should().Be(expected);
        }

        [TestCase("navigate {url} with {token}",
                  new[] { "url", "token" }, new[] { "https://a.com", "abc" },
                  "navigate https://a.com with abc", TestName = "B-121_FanIn_TwoSources")]
        [TestCase("connect {host}:{port} using {cert}",
                  new[] { "host", "port", "cert" }, new[] { "server.com", "443", "mycert" },
                  "connect server.com:443 using mycert", TestName = "B-122_FanIn_ThreeSources")]
        [TestCase("api {endpoint} auth {key} type {apptype}",
                  new[] { "endpoint", "key", "apptype" }, new[] { "/v1/data", "secret", "web" },
                  "api /v1/data auth secret type web", TestName = "B-123_FanIn_ApiAuth")]
        [TestCase("login {user} pass {pass} server {server}",
                  new[] { "user", "pass", "server" }, new[] { "admin", "pwd", "db1" },
                  "login admin pass pwd server db1", TestName = "B-124_FanIn_Login")]
        [TestCase("request {method} {url} header {header}",
                  new[] { "method", "url", "header" }, new[] { "GET", "/api", "Bearer xyz" },
                  "request GET /api header Bearer xyz", TestName = "B-125_FanIn_HttpRequest")]
        [TestCase("ssh {user}@{host} key {keyfile}",
                  new[] { "user", "host", "keyfile" }, new[] { "admin", "server.com", "id_rsa" },
                  "ssh admin@server.com key id_rsa", TestName = "B-436_FanIn_SshConnect")]
        [TestCase("docker run {image} port {port} env {env}",
                  new[] { "image", "port", "env" }, new[] { "nginx", "8080", "prod" },
                  "docker run nginx port 8080 env prod", TestName = "B-437_FanIn_DockerRun")]
        [TestCase("git clone {repo} branch {branch} depth {depth}",
                  new[] { "repo", "branch", "depth" }, new[] { "https://git.io/r", "main", "1" },
                  "git clone https://git.io/r branch main depth 1", TestName = "B-438_FanIn_GitClone")]
        [TestCase("kubectl apply {manifest} namespace {ns} context {ctx}",
                  new[] { "manifest", "ns", "ctx" }, new[] { "deploy.yaml", "prod", "cluster-1" },
                  "kubectl apply deploy.yaml namespace prod context cluster-1", TestName = "B-439_FanIn_Kubectl")]
        [TestCase("aws s3 cp {src} {dst} region {region}",
                  new[] { "src", "dst", "region" }, new[] { "file.txt", "s3://bucket/", "us-east-1" },
                  "aws s3 cp file.txt s3://bucket/ region us-east-1", TestName = "B-440_FanIn_AwsS3")]
        public void B5_FanIn_MultipleSourcesToTarget(string template, string[] varNames, string[] varValues, string expected)
        {
            for (int i = 0; i < varNames.Length; i++)
                SimulateOutVariable(varNames[i], varValues[i]);
            var result = ResolveInVariable(template);
            result.Should().Be(expected);
        }

        [TestCase("click {link} at {datetime}",
                  new[] { "link", "datetime" }, new[] { "https://docs.com", "2026-05-09" },
                  "click https://docs.com at 2026-05-09", TestName = "B-441_MixedDep_LinkWithDatetime")]
        [TestCase("open {page} with {guid}",
                  new[] { "page", "guid" }, new[] { "dashboard", "abc-123-def" },
                  "open dashboard with abc-123-def", TestName = "B-442_MixedDep_PageWithGuid")]
        [TestCase("submit {form} id {timestamp}",
                  new[] { "form", "timestamp" }, new[] { "survey", "1715232000" },
                  "submit survey id 1715232000", TestName = "B-443_MixedDep_FormWithTimestamp")]
        [TestCase("choose {item} from {category} at {time}",
                  new[] { "item", "category", "time" }, new[] { "Pro", "plans", "12:00" },
                  "choose Pro from plans at 12:00", TestName = "B-444_MixedDep_ItemWithTime")]
        [TestCase("toggle {switch} session {uuid}",
                  new[] { "switch", "uuid" }, new[] { "feature-x", "550e8400" },
                  "toggle feature-x session 550e8400", TestName = "B-445_MixedDep_SwitchWithUuid")]
        [TestCase("resize {panel} width {random}",
                  new[] { "panel", "random" }, new[] { "sidebar", "8472" },
                  "resize sidebar width 8472", TestName = "B-446_MixedDep_PanelWithRandom")]
        [TestCase("move {slider} to {position} on {date}",
                  new[] { "slider", "position", "date" }, new[] { "volume", "80", "2026-01-01" },
                  "move volume to 80 on 2026-01-01", TestName = "B-447_MixedDep_SliderWithDate")]
        [TestCase("edit {field} value {val} trace {traceId}",
                  new[] { "field", "val", "traceId" }, new[] { "name", "updated", "trace-999" },
                  "edit name value updated trace trace-999", TestName = "B-448_MixedDep_EditWithTrace")]
        public void B6_MixedDependency_ChainWithBuiltin(string template, string[] varNames, string[] varValues, string expected)
        {
            for (int i = 0; i < varNames.Length; i++)
                SimulateOutVariable(varNames[i], varValues[i]);
            var result = ResolveInVariable(template);
            result.Should().Be(expected);
        }
    }
}
