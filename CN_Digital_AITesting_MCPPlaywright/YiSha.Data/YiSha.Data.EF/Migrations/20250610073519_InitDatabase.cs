using System;
using Microsoft.EntityFrameworkCore.Migrations;

#nullable disable

namespace YiSha.Data.EF.Migrations
{
    /// <inheritdoc />
    public partial class InitDatabase : Migration
    {
        /// <inheritdoc />
        protected override void Up(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.CreateTable(
                name: "AccountEntity",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    URL = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Role = table.Column<string>(type: "nvarchar(200)", maxLength: 200, nullable: true),
                    SiteMap = table.Column<string>(type: "nvarchar(200)", maxLength: 200, nullable: true),
                    SiteMapPath = table.Column<string>(type: "nvarchar(200)", maxLength: 200, nullable: true),
                    AccountName = table.Column<string>(type: "nvarchar(200)", maxLength: 200, nullable: true),
                    Password = table.Column<string>(type: "nvarchar(200)", maxLength: 200, nullable: true),
                    OTPKey = table.Column<string>(type: "nvarchar(200)", maxLength: 200, nullable: true),
                    WorkFlowId = table.Column<long>(type: "bigint", nullable: false),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_AccountEntity", x => x.Id);
                });

            migrationBuilder.CreateTable(
                name: "AIWorkFlowEntity",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    Name = table.Column<string>(type: "nvarchar(200)", maxLength: 200, nullable: true),
                    Description = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    BaseUrl = table.Column<string>(type: "nvarchar(500)", maxLength: 500, nullable: true),
                    ApiKey = table.Column<string>(type: "nvarchar(200)", maxLength: 200, nullable: true),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_AIWorkFlowEntity", x => x.Id);
                });

            migrationBuilder.CreateTable(
                name: "EmailSenderAccountEntity",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    Host = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Account = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    PassWord = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Port = table.Column<int>(type: "int", nullable: false),
                    DisplayName = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_EmailSenderAccountEntity", x => x.Id);
                });

            migrationBuilder.CreateTable(
                name: "EmailSendListEntity",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    SenderAccountId = table.Column<long>(type: "bigint", nullable: false),
                    To = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    CC = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Subject = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Content = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    IsHtml = table.Column<int>(type: "int", nullable: false),
                    Attachment = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    IsSend = table.Column<int>(type: "int", nullable: false),
                    IsSuccess = table.Column<int>(type: "int", nullable: false),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_EmailSendListEntity", x => x.Id);
                });

            migrationBuilder.CreateTable(
                name: "EmailSendLogEntity",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    EmailId = table.Column<long>(type: "bigint", nullable: false),
                    SendStatus = table.Column<int>(type: "int", nullable: false),
                    Message = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_EmailSendLogEntity", x => x.Id);
                });

            migrationBuilder.CreateTable(
                name: "FileUploadEntity",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    ProjectId = table.Column<long>(type: "bigint", nullable: false),
                    OriginalFileName = table.Column<string>(type: "nvarchar(200)", maxLength: 200, nullable: true),
                    NewFileName = table.Column<string>(type: "nvarchar(200)", maxLength: 200, nullable: true),
                    FilePath = table.Column<string>(type: "nvarchar(500)", maxLength: 500, nullable: true),
                    UploadStatus = table.Column<bool>(type: "bit", nullable: false),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_FileUploadEntity", x => x.Id);
                });

            migrationBuilder.CreateTable(
                name: "LibraryEntity",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    ProjectId = table.Column<long>(type: "bigint", nullable: false),
                    AccountId = table.Column<long>(type: "bigint", nullable: false),
                    Name = table.Column<string>(type: "nvarchar(200)", maxLength: 200, nullable: true),
                    Description = table.Column<string>(type: "nvarchar(500)", maxLength: 500, nullable: true),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_LibraryEntity", x => x.Id);
                });

            migrationBuilder.CreateTable(
                name: "LockTestCaseQueryEntity",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true),
                    TestCaseId = table.Column<long>(type: "bigint", nullable: false),
                    RunGuid = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Scheme = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    TestCase = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Certificate = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    TestSteps = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    ExpectResult = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    TestScript = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    ActualResult = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Url = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    TokenConsume = table.Column<int>(type: "int", nullable: false),
                    DomeFileUrl = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    ScreenShortUrl = table.Column<string>(type: "nvarchar(max)", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_LockTestCaseQueryEntity", x => x.Id);
                });

            migrationBuilder.CreateTable(
                name: "MetaData",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    SuiteEntityId = table.Column<long>(type: "bigint", nullable: false),
                    Name = table.Column<string>(type: "nvarchar(200)", maxLength: 200, nullable: true),
                    Value = table.Column<string>(type: "nvarchar(200)", maxLength: 200, nullable: true),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_MetaData", x => x.Id);
                });

            migrationBuilder.CreateTable(
                name: "ProjectEntity",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    Name = table.Column<string>(type: "nvarchar(200)", maxLength: 200, nullable: true),
                    Description = table.Column<string>(type: "nvarchar(500)", maxLength: 500, nullable: true),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_ProjectEntity", x => x.Id);
                });

            migrationBuilder.CreateTable(
                name: "SuiteEntity",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    ProjectId = table.Column<long>(type: "bigint", nullable: false),
                    Name = table.Column<string>(type: "nvarchar(200)", maxLength: 200, nullable: true),
                    Description = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Maxmum = table.Column<int>(type: "int", nullable: false),
                    TestCaseIds = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_SuiteEntity", x => x.Id);
                });

            migrationBuilder.CreateTable(
                name: "SysArea",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    AreaCode = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    ParentAreaCode = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    AreaName = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    ZipCode = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    AreaLevel = table.Column<int>(type: "int", nullable: true),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_SysArea", x => x.Id);
                });

            migrationBuilder.CreateTable(
                name: "SysAutoJob",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    JobGroupName = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    JobName = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    JobStatus = table.Column<int>(type: "int", nullable: true),
                    CronExpression = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    StartTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    EndTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    NextStartTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    Remark = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    IsRunning = table.Column<int>(type: "int", nullable: false),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_SysAutoJob", x => x.Id);
                });

            migrationBuilder.CreateTable(
                name: "SysAutoJobLog",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    JobGroupName = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    JobName = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    LogStatus = table.Column<int>(type: "int", nullable: true),
                    Remark = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_SysAutoJobLog", x => x.Id);
                });

            migrationBuilder.CreateTable(
                name: "SysDataDict",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    DictType = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    DictSort = table.Column<int>(type: "int", nullable: true),
                    Remark = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_SysDataDict", x => x.Id);
                });

            migrationBuilder.CreateTable(
                name: "SysDataDictDetail",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    DictType = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    DictSort = table.Column<int>(type: "int", nullable: true),
                    DictKey = table.Column<int>(type: "int", nullable: true),
                    DictValue = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    ListClass = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    DictStatus = table.Column<int>(type: "int", nullable: true),
                    IsDefault = table.Column<int>(type: "int", nullable: true),
                    Remark = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_SysDataDictDetail", x => x.Id);
                });

            migrationBuilder.CreateTable(
                name: "SysDepartment",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    ParentId = table.Column<long>(type: "bigint", nullable: true),
                    DepartmentName = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Telephone = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Fax = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Email = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    PrincipalId = table.Column<long>(type: "bigint", nullable: true),
                    DepartmentSort = table.Column<int>(type: "int", nullable: true),
                    Remark = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_SysDepartment", x => x.Id);
                });

            migrationBuilder.CreateTable(
                name: "SysLogApi",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    LogStatus = table.Column<int>(type: "int", nullable: true),
                    Remark = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    ExecuteUrl = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    ExecuteParam = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    ExecuteResult = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    ExecuteTime = table.Column<int>(type: "int", nullable: true),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_SysLogApi", x => x.Id);
                });

            migrationBuilder.CreateTable(
                name: "SysLogLogin",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    LogStatus = table.Column<int>(type: "int", nullable: true),
                    IpAddress = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    IpLocation = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Browser = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    OS = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Remark = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    ExtraRemark = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_SysLogLogin", x => x.Id);
                });

            migrationBuilder.CreateTable(
                name: "SysLogOperate",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    LogStatus = table.Column<int>(type: "int", nullable: true),
                    IpAddress = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    IpLocation = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Remark = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    LogType = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    BusinessType = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    ExecuteUrl = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    ExecuteParam = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    ExecuteResult = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    ExecuteTime = table.Column<int>(type: "int", nullable: true),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_SysLogOperate", x => x.Id);
                });

            migrationBuilder.CreateTable(
                name: "SysMenu",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    ParentId = table.Column<long>(type: "bigint", nullable: true),
                    MenuName = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    MenuIcon = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    MenuUrl = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    MenuTarget = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    MenuSort = table.Column<int>(type: "int", nullable: true),
                    MenuType = table.Column<int>(type: "int", nullable: true),
                    MenuStatus = table.Column<int>(type: "int", nullable: true),
                    Authorize = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Remark = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_SysMenu", x => x.Id);
                });

            migrationBuilder.CreateTable(
                name: "SysMenuAuthorize",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    MenuId = table.Column<long>(type: "bigint", nullable: true),
                    AuthorizeId = table.Column<long>(type: "bigint", nullable: true),
                    AuthorizeType = table.Column<int>(type: "int", nullable: true),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_SysMenuAuthorize", x => x.Id);
                });

            migrationBuilder.CreateTable(
                name: "SysNews",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    NewsTitle = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    NewsContent = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    NewsTag = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    ThumbImage = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    NewsAuthor = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    NewsSort = table.Column<int>(type: "int", nullable: true),
                    NewsDate = table.Column<DateTime>(type: "datetime2", nullable: true),
                    NewsType = table.Column<int>(type: "int", nullable: true),
                    ViewTimes = table.Column<int>(type: "int", nullable: true),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true),
                    ProvinceId = table.Column<long>(type: "bigint", nullable: true),
                    CityId = table.Column<long>(type: "bigint", nullable: true),
                    CountyId = table.Column<long>(type: "bigint", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_SysNews", x => x.Id);
                });

            migrationBuilder.CreateTable(
                name: "SysPosition",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    PositionName = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    PositionSort = table.Column<int>(type: "int", nullable: true),
                    PositionStatus = table.Column<int>(type: "int", nullable: true),
                    Remark = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_SysPosition", x => x.Id);
                });

            migrationBuilder.CreateTable(
                name: "SysRole",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    RoleName = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    RoleSort = table.Column<int>(type: "int", nullable: true),
                    RoleStatus = table.Column<int>(type: "int", nullable: true),
                    Remark = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_SysRole", x => x.Id);
                });

            migrationBuilder.CreateTable(
                name: "SysUser",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    UserName = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Password = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Salt = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    RealName = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Gender = table.Column<int>(type: "int", nullable: true),
                    Birthday = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Portrait = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Email = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Mobile = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    QQ = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Wechat = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    LoginCount = table.Column<int>(type: "int", nullable: true),
                    UserStatus = table.Column<int>(type: "int", nullable: true),
                    IsSystem = table.Column<int>(type: "int", nullable: true),
                    IsOnline = table.Column<int>(type: "int", nullable: true),
                    FirstVisit = table.Column<DateTime>(type: "datetime2", nullable: true),
                    PreviousVisit = table.Column<DateTime>(type: "datetime2", nullable: true),
                    LastVisit = table.Column<DateTime>(type: "datetime2", nullable: true),
                    Remark = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    WebToken = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    ApiToken = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    DepartmentId = table.Column<long>(type: "bigint", nullable: true),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_SysUser", x => x.Id);
                });

            migrationBuilder.CreateTable(
                name: "SysUserBelong",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    UserId = table.Column<long>(type: "bigint", nullable: true),
                    BelongId = table.Column<long>(type: "bigint", nullable: true),
                    BelongType = table.Column<int>(type: "int", nullable: true),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_SysUserBelong", x => x.Id);
                });

            migrationBuilder.CreateTable(
                name: "TestCaseCurrentRunningEntity",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    TestCaseId = table.Column<long>(type: "bigint", nullable: false),
                    RunGuid = table.Column<string>(type: "nvarchar(50)", maxLength: 50, nullable: true),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_TestCaseCurrentRunningEntity", x => x.Id);
                });

            migrationBuilder.CreateTable(
                name: "TestCaseEntity",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    IsLockQuery = table.Column<bool>(type: "bit", nullable: false),
                    LockedBatchDetailId = table.Column<long>(type: "bigint", nullable: false),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true),
                    ProjectId = table.Column<long>(type: "bigint", nullable: false),
                    AccountId = table.Column<long>(type: "bigint", nullable: false),
                    LibraryId = table.Column<long>(type: "bigint", nullable: false),
                    FileUploadId = table.Column<long>(type: "bigint", nullable: false),
                    TestId = table.Column<string>(type: "nvarchar(100)", maxLength: 100, nullable: true),
                    TestName = table.Column<string>(type: "nvarchar(200)", maxLength: 200, nullable: true),
                    TestCaseDetail = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Module = table.Column<string>(type: "nvarchar(200)", maxLength: 200, nullable: true),
                    Priority = table.Column<int>(type: "int", nullable: false),
                    Status = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    ExpectedResult = table.Column<string>(type: "nvarchar(500)", maxLength: 500, nullable: true),
                    ActualResult = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    RunResult = table.Column<int>(type: "int", nullable: false),
                    RunStatus = table.Column<int>(type: "int", nullable: false),
                    RunGuid = table.Column<string>(type: "nvarchar(50)", maxLength: 50, nullable: true),
                    PostResult = table.Column<string>(type: "nvarchar(max)", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_TestCaseEntity", x => x.Id);
                });

            migrationBuilder.CreateTable(
                name: "TestCasePreProcessEntity",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    ProjectId = table.Column<long>(type: "bigint", nullable: false),
                    FileUploadId = table.Column<long>(type: "bigint", nullable: false),
                    TestId = table.Column<string>(type: "nvarchar(100)", maxLength: 100, nullable: true),
                    TestName = table.Column<string>(type: "nvarchar(200)", maxLength: 200, nullable: true),
                    Module = table.Column<string>(type: "nvarchar(200)", maxLength: 200, nullable: true),
                    TestCaseDetail = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Priority = table.Column<int>(type: "int", nullable: false),
                    Status = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    ExpectedResult = table.Column<string>(type: "nvarchar(500)", maxLength: 500, nullable: true),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_TestCasePreProcessEntity", x => x.Id);
                });

            migrationBuilder.CreateTable(
                name: "TestCaseRunResultEntity",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true),
                    TestCaseId = table.Column<long>(type: "bigint", nullable: false),
                    RunGuid = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Scheme = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    TestCase = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Certificate = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    TestSteps = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    ExpectResult = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    TestScript = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    ActualResult = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    Url = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    TokenConsume = table.Column<int>(type: "int", nullable: false),
                    DomeFileUrl = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    ScreenShortUrl = table.Column<string>(type: "nvarchar(max)", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_TestCaseRunResultEntity", x => x.Id);
                });

            migrationBuilder.CreateTable(
                name: "TestCaseRunResultVideoEntity",
                columns: table => new
                {
                    Id = table.Column<long>(type: "bigint", nullable: false),
                    RunGuid = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    VideoUrl = table.Column<string>(type: "nvarchar(max)", nullable: true),
                    BaseCreateTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseCreatorId = table.Column<long>(type: "bigint", nullable: true),
                    BaseVersion = table.Column<int>(type: "int", nullable: true),
                    BaseModifyTime = table.Column<DateTime>(type: "datetime2", nullable: true),
                    BaseModifierId = table.Column<long>(type: "bigint", nullable: true),
                    BaseIsDelete = table.Column<int>(type: "int", nullable: true)
                },
                constraints: table =>
                {
                    table.PrimaryKey("PK_TestCaseRunResultVideoEntity", x => x.Id);
                });
        }

        /// <inheritdoc />
        protected override void Down(MigrationBuilder migrationBuilder)
        {
            migrationBuilder.DropTable(
                name: "AccountEntity");

            migrationBuilder.DropTable(
                name: "AIWorkFlowEntity");

            migrationBuilder.DropTable(
                name: "EmailSenderAccountEntity");

            migrationBuilder.DropTable(
                name: "EmailSendListEntity");

            migrationBuilder.DropTable(
                name: "EmailSendLogEntity");

            migrationBuilder.DropTable(
                name: "FileUploadEntity");

            migrationBuilder.DropTable(
                name: "LibraryEntity");

            migrationBuilder.DropTable(
                name: "LockTestCaseQueryEntity");

            migrationBuilder.DropTable(
                name: "MetaData");

            migrationBuilder.DropTable(
                name: "ProjectEntity");

            migrationBuilder.DropTable(
                name: "SuiteEntity");

            migrationBuilder.DropTable(
                name: "SysArea");

            migrationBuilder.DropTable(
                name: "SysAutoJob");

            migrationBuilder.DropTable(
                name: "SysAutoJobLog");

            migrationBuilder.DropTable(
                name: "SysDataDict");

            migrationBuilder.DropTable(
                name: "SysDataDictDetail");

            migrationBuilder.DropTable(
                name: "SysDepartment");

            migrationBuilder.DropTable(
                name: "SysLogApi");

            migrationBuilder.DropTable(
                name: "SysLogLogin");

            migrationBuilder.DropTable(
                name: "SysLogOperate");

            migrationBuilder.DropTable(
                name: "SysMenu");

            migrationBuilder.DropTable(
                name: "SysMenuAuthorize");

            migrationBuilder.DropTable(
                name: "SysNews");

            migrationBuilder.DropTable(
                name: "SysPosition");

            migrationBuilder.DropTable(
                name: "SysRole");

            migrationBuilder.DropTable(
                name: "SysUser");

            migrationBuilder.DropTable(
                name: "SysUserBelong");

            migrationBuilder.DropTable(
                name: "TestCaseCurrentRunningEntity");

            migrationBuilder.DropTable(
                name: "TestCaseEntity");

            migrationBuilder.DropTable(
                name: "TestCasePreProcessEntity");

            migrationBuilder.DropTable(
                name: "TestCaseRunResultEntity");

            migrationBuilder.DropTable(
                name: "TestCaseRunResultVideoEntity");
        }
    }
}
