"""Unit tests for be_probe.py — Phase 1B validation rule extraction +
BE→FE field mapping (Task 1.14).

Covers:
  - Controller.cs inline validation patterns:
    * string.IsNullOrEmpty(entity.X) → required
    * entity.X == 0 → required
    * Regex.IsMatch(entity.X, pattern) → format
    * existing != null + "已存在" message → unique
  - BLL.cs validation patterns (same patterns, source="bll")
  - api_contracts structure (endpoint, method, validation_rules)
  - BE→FE field mapping (Task 1.14):
    * Match: BE field `UserName` + FE field_name `userName` → fe_label populated
    * Mismatch: BE field `ApiKey` + no FE match → manual_mapping_needed=true
    * Case-insensitive match (BE `UserName`, FE `username`)
  - Message extraction (`Message = "..."` near the validation check)
  - Python FastAPI route extraction (*.py routers, DealForce backend style):
    * @router.get/post/put/delete decorators → route_handlers
    * Path params (`/deals/{deal_id}/analyze`), api_router/app receivers
    * controller = py file stem; action/parameters/return_type from signature
    * *.cs and *.py coexist under the same be_src_path
"""
from __future__ import annotations

import pytest
from pathlib import Path

from semantic_harness._10_source_probe.be_probe import (
    _extract_field_name,
    _extract_method_body,
    _extract_validation_rules_from_block,
    build_api_contracts,
    extract_bll_validation,
    extract_controller_validation,
    extract_route_handlers,
    map_be_to_fe_fields,
)
from semantic_harness._10_source_probe.static_probe import (
    ApiContract,
    LabelEntry,
    RouteHandler,
    ValidationRule,
)


# ── Fixtures: synthetic Controller.cs + BLL.cs source files ────────────────

ACCOUNT_CONTROLLER_CS = '''using System;
using System.Threading.Tasks;
using YiSha.Util.Model;

namespace YiSha.Admin.WebApi.Controllers
{
    [Route("[controller]/[action]")]
    [ApiController]
    public class AccountController
    {
        AccountBLL _bll = new AccountBLL();

        [HttpPost]
        public async Task<TData<string>> SaveForm(AccountEntity entity)
        {
            if (string.IsNullOrEmpty(entity.UserName))
            {
                return new TData<string> { Tag = 0, Message = "UserName cannot be empty" };
            }
            if (string.IsNullOrWhiteSpace(entity.Email))
            {
                return new TData<string> { Tag = 0, Message = "Email cannot be empty" };
            }
            if (entity.Age == 0)
            {
                return new TData<string> { Tag = 0, Message = "Age cannot be zero" };
            }
            var existing = await _bll.QueryAsync(entity.UserName);
            if (existing != null)
            {
                return new TData<string> { Tag = 0, Message = "UserName already exists" };
            }
            return await _bll.SaveForm(entity);
        }

        [HttpGet]
        public async Task<TData<AccountEntity>> Get(long id)
        {
            return await _bll.GetEntity(id);
        }
    }
}
'''

ACCOUNT_BLL_CS = '''using System;
using System.Threading.Tasks;
using YiSha.Util.Model;

namespace YiSha.Business.AIMCPPlaywright
{
    public class AccountBLL
    {
        public async Task<TData<string>> SaveForm(AccountEntity entity)
        {
            if (string.IsNullOrEmpty(entity.UserName))
            {
                return new TData<string> { Tag = 0, Message = "UserName cannot be empty ( BLL )" };
            }
            var dup = await QueryAsync(entity.UserName);
            if (dup != null)
            {
                return new TData<string> { Tag = 0, Message = "已存在相同 UserName" };
            }
            return new TData<string> { Tag = 1 };
        }

        public async Task<TData<AccountEntity>> GetEntity(long id)
        {
            return new TData<AccountEntity> { Tag = 1 };
        }

        public async Task<AccountEntity> QueryAsync(string userName)
        {
            return null;
        }
    }
}
'''


@pytest.fixture
def be_src_dir(tmp_path) -> Path:
    """Create a synthetic BE source tree with Controllers + BLL subdirs.

    Structure:
      tmp_path/
      ├── Controllers/AccountController.cs
      └── Business/AccountBLL.cs
    """
    controllers = tmp_path / "Controllers"
    controllers.mkdir()
    (controllers / "AccountController.cs").write_text(ACCOUNT_CONTROLLER_CS, encoding="utf-8")

    business = tmp_path / "Business"
    business.mkdir()
    (business / "AccountBLL.cs").write_text(ACCOUNT_BLL_CS, encoding="utf-8")
    return controllers


# ── Test: extract_field_name helper ────────────────────────────────────────

class TestExtractFieldName:
    """Helper: normalize raw field reference (entity.X → X)."""

    def test_entity_prefix_stripped(self):
        assert _extract_field_name("entity.UserName") == "UserName"

    def test_input_prefix_stripped(self):
        assert _extract_field_name("input.Email") == "Email"

    def test_no_prefix_unchanged(self):
        assert _extract_field_name("UserName") == "UserName"

    def test_nested_path_kept_after_prefix(self):
        assert _extract_field_name("entity.User.Name") == "User.Name"

    def test_empty_input(self):
        assert _extract_field_name("") == ""


# ── Test: extract_method_body helper ───────────────────────────────────────

class TestExtractMethodBody:
    """Helper: extract body between matching braces, accounting for nesting."""

    def test_simple_method_body(self):
        content = "public void Foo() { return 1; }"
        body, start, end = _extract_method_body(content, 0)
        assert "return 1" in body
        assert end > start

    def test_nested_braces_in_body(self):
        content = "public void Foo() { if (x) { return 1; } return 2; }"
        body, start, end = _extract_method_body(content, 0)
        assert "if (x) { return 1; }" in body
        assert "return 2" in body

    def test_no_opening_brace_returns_empty(self):
        content = "public void Foo()"
        body, start, end = _extract_method_body(content, 0)
        assert body == ""
        assert start == 0
        assert end == 0


# ── Test: Controller.cs validation rule extraction ─────────────────────────

class TestControllerValidationExtraction:
    """Phase 1B Task 1.6: extract validation rules from Controller.cs."""

    def test_required_rule_from_isnullorempty(self, be_src_dir):
        """`string.IsNullOrEmpty(entity.UserName)` → required rule."""
        handlers = extract_route_handlers(be_src_dir)
        ctrl_validation = extract_controller_validation(be_src_dir, handlers)

        # AccountController.SaveForm should have validation rules
        key = ("AccountController", "SaveForm")
        assert key in ctrl_validation, f"Expected key {key} in {list(ctrl_validation.keys())}"
        rules = ctrl_validation[key]

        # Find required rule for UserName
        user_name_rules = [r for r in rules if r.field == "UserName" and r.rule == "required"]
        assert len(user_name_rules) >= 1, f"Expected required rule for UserName, got: {rules}"
        rule = user_name_rules[0]
        assert rule.source == "controller"
        assert rule.controller == "AccountController"
        assert rule.action == "SaveForm"
        assert "UserName" in rule.message or "empty" in rule.message.lower()

    def test_required_rule_from_isnullorwhitespace(self, be_src_dir):
        """`string.IsNullOrWhiteSpace(entity.Email)` → required rule."""
        handlers = extract_route_handlers(be_src_dir)
        ctrl_validation = extract_controller_validation(be_src_dir, handlers)
        rules = ctrl_validation[("AccountController", "SaveForm")]

        email_rules = [r for r in rules if r.field == "Email" and r.rule == "required"]
        assert len(email_rules) >= 1, f"Expected required rule for Email, got: {rules}"

    def test_required_rule_from_zero_compare(self, be_src_dir):
        """`entity.Age == 0` → required rule."""
        handlers = extract_route_handlers(be_src_dir)
        ctrl_validation = extract_controller_validation(be_src_dir, handlers)
        rules = ctrl_validation[("AccountController", "SaveForm")]

        age_rules = [r for r in rules if r.field == "Age" and r.rule == "required"]
        assert len(age_rules) >= 1, f"Expected required rule for Age, got: {rules}"

    def test_unique_rule_with_already_exists_message(self, be_src_dir):
        """`existing != null` + `already exists` message → unique rule."""
        handlers = extract_route_handlers(be_src_dir)
        ctrl_validation = extract_controller_validation(be_src_dir, handlers)
        rules = ctrl_validation[("AccountController", "SaveForm")]

        unique_rules = [r for r in rules if r.rule == "unique"]
        assert len(unique_rules) >= 1, f"Expected unique rule, got: {rules}"
        # The unique rule should reference UserName (from QueryAsync call)
        unique_fields = [r.field for r in unique_rules]
        assert "UserName" in unique_fields or "existing" in unique_fields, \
            f"Expected UserName or existing in unique fields, got: {unique_fields}"

    def test_source_file_and_line_populated(self, be_src_dir):
        """Each rule has source_file (absolute path) and source_line > 0."""
        handlers = extract_route_handlers(be_src_dir)
        ctrl_validation = extract_controller_validation(be_src_dir, handlers)
        rules = ctrl_validation[("AccountController", "SaveForm")]

        for r in rules:
            assert r.source_file, f"Rule {r} has empty source_file"
            assert r.source_line > 0, f"Rule {r} has invalid source_line={r.source_line}"
            assert "AccountController.cs" in r.source_file


# ── Test: BLL.cs validation rule extraction ────────────────────────────────

class TestBllValidationExtraction:
    """Phase 1B Task 1.6: extract validation rules from BLL.cs."""

    def test_bll_required_rule_extracted(self, be_src_dir):
        """BLL `string.IsNullOrEmpty(entity.X)` → required rule, source=bll."""
        be_root = be_src_dir.parent
        bll_rules = extract_bll_validation(be_root)

        # AccountBLL.SaveForm should have at least 1 rule
        save_form_rules = [r for r in bll_rules if r.action == "SaveForm"]
        assert len(save_form_rules) >= 1, f"Expected SaveForm rules, got: {bll_rules}"

        required_rules = [r for r in save_form_rules if r.rule == "required"]
        assert len(required_rules) >= 1
        assert all(r.source == "bll" for r in required_rules)

    def test_bll_unique_rule_with_chinese_message(self, be_src_dir):
        """BLL `已存在相同 UserName` (Chinese) → unique rule (ALREADY_EXISTS regex)."""
        be_root = be_src_dir.parent
        bll_rules = extract_bll_validation(be_root)

        save_form_rules = [r for r in bll_rules if r.action == "SaveForm"]
        unique_rules = [r for r in save_form_rules if r.rule == "unique"]
        assert len(unique_rules) >= 1, f"Expected unique rule, got: {save_form_rules}"
        # Message should contain Chinese "已存在"
        assert any("已存在" in r.message for r in unique_rules), \
            f"Expected 已存在 in unique rule message, got: {[r.message for r in unique_rules]}"

    def test_bll_controller_field_empty(self, be_src_dir):
        """BLL rules have controller='' (BLL has no controller)."""
        be_root = be_src_dir.parent
        bll_rules = extract_bll_validation(be_root)
        for r in bll_rules:
            assert r.controller == "", f"BLL rule should have empty controller, got {r.controller}"


# ── Test: api_contracts structure (Task 1.7) ──────────────────────────────

class TestApiContractsStructure:
    """Phase 1B Task 1.7: build api_contracts with endpoint/method/parameters/
    validation_rules.
    """

    def test_api_contract_basic_structure(self, be_src_dir):
        """Each contract has endpoint, method, path, controller, action,
        parameters, validation_rules."""
        handlers = extract_route_handlers(be_src_dir)
        ctrl_validation = extract_controller_validation(be_src_dir, handlers)
        bll_validation = extract_bll_validation(be_src_dir.parent)
        contracts = build_api_contracts(
            route_handlers=handlers,
            controller_validation=ctrl_validation,
            bll_validation=bll_validation,
            fe_labels=[],
        )
        assert len(contracts) >= 2, f"Expected >=2 contracts, got {len(contracts)}"

        save_form = next(c for c in contracts if c.action == "SaveForm")
        assert save_form.method == "POST"
        assert save_form.controller == "AccountController"
        assert "SaveForm" in save_form.path
        assert save_form.endpoint.startswith("POST")
        assert "entity" in save_form.parameters or any("entity" in p for p in save_form.parameters)
        assert len(save_form.validation_rules) > 0

    def test_api_contract_dedupes_controller_and_bll_rules(self, be_src_dir):
        """Same rule (field=UserName, rule=required) from controller AND BLL
        → appears only once in the merged validation_rules list."""
        handlers = extract_route_handlers(be_src_dir)
        ctrl_validation = extract_controller_validation(be_src_dir, handlers)
        bll_validation = extract_bll_validation(be_src_dir.parent)
        contracts = build_api_contracts(
            route_handlers=handlers,
            controller_validation=ctrl_validation,
            bll_validation=bll_validation,
            fe_labels=[],
        )
        save_form = next(c for c in contracts if c.action == "SaveForm")

        user_name_required = [
            r for r in save_form.validation_rules
            if r.field == "UserName" and r.rule == "required"
        ]
        # Controller emits 1, BLL emits 1 → dedupe to 1
        assert len(user_name_required) == 1, \
            f"Expected 1 deduped UserName required rule, got {len(user_name_required)}"

    def test_api_contract_no_validation_rules_when_none_found(self, be_src_dir):
        """Endpoint without validation (e.g. AccountController.Get) → empty
        validation_rules list."""
        handlers = extract_route_handlers(be_src_dir)
        ctrl_validation = extract_controller_validation(be_src_dir, handlers)
        bll_validation = extract_bll_validation(be_src_dir.parent)
        contracts = build_api_contracts(
            route_handlers=handlers,
            controller_validation=ctrl_validation,
            bll_validation=bll_validation,
            fe_labels=[],
        )
        get_contract = next(c for c in contracts if c.action == "Get")
        assert get_contract.validation_rules == []


# ── Test: BE→FE field mapping (Task 1.14) ──────────────────────────────────

class TestBeToFeFieldMapping:
    """Phase 1B Task 1.14: name-based BE→FE field mapping (case-insensitive)."""

    def test_match_be_field_to_fe_label(self):
        """BE field `UserName` + FE field_name `userName` label="用户名"
        → fe_label="用户名", manual_mapping_needed=False."""
        rules = [ValidationRule(field="UserName", rule="required")]
        fe_labels = [
            LabelEntry(
                page_name="AccountPage",
                label="用户名",
                label_type="form_label",
                element_type="form_field",
                field_name="userName",
            )
        ]
        map_be_to_fe_fields(rules, fe_labels)
        assert rules[0].fe_label == "用户名"
        assert rules[0].manual_mapping_needed is False

    def test_no_fe_match_sets_manual_mapping_needed(self):
        """BE field `ApiKey` + no FE field_name match → fe_label="", manual_mapping_needed=True."""
        rules = [ValidationRule(field="ApiKey", rule="required")]
        fe_labels = [
            LabelEntry(
                page_name="AccountPage",
                label="用户名",
                label_type="form_label",
                element_type="form_field",
                field_name="userName",
            )
        ]
        map_be_to_fe_fields(rules, fe_labels)
        assert rules[0].fe_label == ""
        assert rules[0].manual_mapping_needed is True

    def test_case_insensitive_match(self):
        """BE `UserName` + FE field_name `username` (all lowercase) → match succeeds."""
        rules = [ValidationRule(field="UserName", rule="required")]
        fe_labels = [
            LabelEntry(
                page_name="AccountPage",
                label="User Name",
                label_type="form_label",
                element_type="form_field",
                field_name="username",
            )
        ]
        map_be_to_fe_fields(rules, fe_labels)
        assert rules[0].fe_label == "User Name"
        assert rules[0].manual_mapping_needed is False

    def test_skip_non_form_field_elements(self):
        """FE entries with element_type != form_field are ignored (no false match)."""
        rules = [ValidationRule(field="UserName", rule="required")]
        fe_labels = [
            LabelEntry(
                page_name="AccountPage",
                label="UserName button",
                label_type="button",
                element_type="button",
                field_name="userName",  # button with field_name (should be ignored)
            )
        ]
        map_be_to_fe_fields(rules, fe_labels)
        assert rules[0].fe_label == ""
        assert rules[0].manual_mapping_needed is True

    def test_skip_fe_entries_without_field_name(self):
        """FE form_field entries with empty field_name are ignored."""
        rules = [ValidationRule(field="UserName", rule="required")]
        fe_labels = [
            LabelEntry(
                page_name="AccountPage",
                label="用户名",
                label_type="form_label",
                element_type="form_field",
                field_name="",  # empty
            )
        ]
        map_be_to_fe_fields(rules, fe_labels)
        assert rules[0].manual_mapping_needed is True

    def test_first_match_wins_on_duplicate_field_names(self):
        """Two FE entries with same field_name → first one wins."""
        rules = [ValidationRule(field="UserName", rule="required")]
        fe_labels = [
            LabelEntry(
                page_name="AccountPage",
                label="First Label",
                label_type="form_label",
                element_type="form_field",
                field_name="userName",
            ),
            LabelEntry(
                page_name="AccountPage",
                label="Second Label",
                label_type="form_label",
                element_type="form_field",
                field_name="userName",
            ),
        ]
        map_be_to_fe_fields(rules, fe_labels)
        assert rules[0].fe_label == "First Label"

    def test_nested_be_field_path_stripped_for_matching(self):
        """BE field `User.Name` → strip to `Name` for matching against FE field_name."""
        rules = [ValidationRule(field="User.Name", rule="required")]
        fe_labels = [
            LabelEntry(
                page_name="AccountPage",
                label="Name",
                label_type="form_label",
                element_type="form_field",
                field_name="name",
            )
        ]
        map_be_to_fe_fields(rules, fe_labels)
        assert rules[0].fe_label == "Name"
        assert rules[0].manual_mapping_needed is False

    def test_build_api_contracts_applies_mapping(self, be_src_dir):
        """build_api_contracts calls map_be_to_fe_fields internally →
        api_contracts[i].validation_rules[j].fe_label populated when FE match exists."""
        handlers = extract_route_handlers(be_src_dir)
        ctrl_validation = extract_controller_validation(be_src_dir, handlers)
        bll_validation = extract_bll_validation(be_src_dir.parent)
        fe_labels = [
            LabelEntry(
                page_name="AccountPage",
                label="用户名",
                label_type="form_label",
                element_type="form_field",
                field_name="userName",
            ),
            LabelEntry(
                page_name="AccountPage",
                label="邮箱",
                label_type="form_label",
                element_type="form_field",
                field_name="email",
            ),
            # NOTE: no field_name match for Age → manual_mapping_needed=True
        ]
        contracts = build_api_contracts(
            route_handlers=handlers,
            controller_validation=ctrl_validation,
            bll_validation=bll_validation,
            fe_labels=fe_labels,
        )
        save_form = next(c for c in contracts if c.action == "SaveForm")

        user_name_rules = [r for r in save_form.validation_rules if r.field == "UserName"]
        email_rules = [r for r in save_form.validation_rules if r.field == "Email"]
        age_rules = [r for r in save_form.validation_rules if r.field == "Age"]

        assert user_name_rules and user_name_rules[0].fe_label == "用户名"
        assert user_name_rules[0].manual_mapping_needed is False

        assert email_rules and email_rules[0].fe_label == "邮箱"
        assert email_rules[0].manual_mapping_needed is False

        assert age_rules and age_rules[0].fe_label == ""
        assert age_rules[0].manual_mapping_needed is True


# ── Test: Regex format + MaxLength patterns ────────────────────────────────

class TestFormatAndMaxLengthPatterns:
    """Phase 1B Task 1.6: regex format + maxlength validation patterns."""

    def test_regex_format_rule_extracted(self, tmp_path):
        """`Regex.IsMatch(entity.X, @"pattern")` → format rule with value=pattern."""
        ctrl_cs = '''using System;
using System.Text.RegularExpressions;

namespace YiSha.Admin.WebApi.Controllers
{
    [Route("[controller]/[action]")]
    [ApiController]
    public class ValidationController
    {
        [HttpPost]
        public async Task<TData<string>> SaveForm(AccountEntity entity)
        {
            if (!Regex.IsMatch(entity.Email, @"^[^@]+@[^@]+\\\\.[^@]+$"))
            {
                return new TData<string> { Tag = 0, Message = "Invalid email format" };
            }
            return new TData<string> { Tag = 1 };
        }
    }
}
'''
        controllers = tmp_path / "Controllers"
        controllers.mkdir()
        (controllers / "ValidationController.cs").write_text(ctrl_cs, encoding="utf-8")

        handlers = extract_route_handlers(controllers)
        ctrl_validation = extract_controller_validation(controllers, handlers)

        rules = ctrl_validation[("ValidationController", "SaveForm")]
        format_rules = [r for r in rules if r.rule == "format"]
        assert len(format_rules) >= 1, f"Expected format rule, got: {rules}"
        assert format_rules[0].field == "Email"
        assert "@" in format_rules[0].value or "^[^@]" in format_rules[0].value
        assert "Invalid email" in format_rules[0].message or "format" in format_rules[0].message.lower()

    def test_maxlength_rule_extracted(self, tmp_path):
        """`entity.X.Length > 50` → maxlength rule with value=50."""
        ctrl_cs = '''using System;
using System.Threading.Tasks;
using YiSha.Util.Model;

namespace YiSha.Admin.WebApi.Controllers
{
    [Route("[controller]/[action]")]
    [ApiController]
    public class MaxLengthController
    {
        [HttpPost]
        public async Task<TData<string>> SaveForm(AccountEntity entity)
        {
            if (entity.UserName.Length > 50)
            {
                return new TData<string> { Tag = 0, Message = "UserName exceeds 50 chars" };
            }
            return new TData<string> { Tag = 1 };
        }
    }
}
'''
        controllers = tmp_path / "Controllers"
        controllers.mkdir()
        (controllers / "MaxLengthController.cs").write_text(ctrl_cs, encoding="utf-8")

        handlers = extract_route_handlers(controllers)
        ctrl_validation = extract_controller_validation(controllers, handlers)

        rules = ctrl_validation[("MaxLengthController", "SaveForm")]
        max_rules = [r for r in rules if r.rule == "maxlength"]
        assert len(max_rules) >= 1, f"Expected maxlength rule, got: {rules}"
        assert max_rules[0].field == "UserName"
        assert max_rules[0].value == "50"


# ── Test: spec example — AccountController → /Account/SaveForm with 3+ rules ──

class TestSpecExampleAccountSaveForm:
    """Spec SubTask 1.7.2: AccountController → /Account/SaveForm endpoint
    with 3+ validation rules.
    """

    def test_save_form_has_at_least_3_validation_rules(self, be_src_dir):
        """AccountController.SaveForm must extract >=3 validation rules
        (UserName required, Email required, Age required, UserName unique)."""
        handlers = extract_route_handlers(be_src_dir)
        ctrl_validation = extract_controller_validation(be_src_dir, handlers)
        bll_validation = extract_bll_validation(be_src_dir.parent)
        contracts = build_api_contracts(
            route_handlers=handlers,
            controller_validation=ctrl_validation,
            bll_validation=bll_validation,
            fe_labels=[],
        )
        save_form = next(c for c in contracts if c.action == "SaveForm")
        assert len(save_form.validation_rules) >= 3, \
            f"Expected >=3 rules for SaveForm, got {len(save_form.validation_rules)}: {save_form.validation_rules}"

    def test_save_form_endpoint_format(self, be_src_dir):
        """Endpoint format: 'POST Account/SaveForm' (METHOD path)."""
        handlers = extract_route_handlers(be_src_dir)
        ctrl_validation = extract_controller_validation(be_src_dir, handlers)
        bll_validation = extract_bll_validation(be_src_dir.parent)
        contracts = build_api_contracts(
            route_handlers=handlers,
            controller_validation=ctrl_validation,
            bll_validation=bll_validation,
            fe_labels=[],
        )
        save_form = next(c for c in contracts if c.action == "SaveForm")
        assert save_form.endpoint == "POST Account/SaveForm", \
            f"Expected 'POST Account/SaveForm', got '{save_form.endpoint}'"


# ── Fixtures: synthetic FastAPI router .py source files ───────────────────

DEALS_ROUTER_PY = '''from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends

from dealforce.api.deps import get_auth
from dealforce.platform.auth.context import AuthContext

router = APIRouter(prefix="/api/v1/deals", tags=["deals"])


@router.get("/deals")
async def list_deals(
    page: int = 1,
    auth: AuthContext = Depends(get_auth),
) -> list[DealView]:
    return []


@router.post("/deals/{deal_id}/analyze")
async def analyze_deal(
    deal_id: uuid.UUID,
    payload: AnalyzeInput,
) -> AnalyzeAccepted:
    return AnalyzeAccepted(job_id=uuid.uuid4())


@router.put("/deals/{deal_id}")
async def update_deal(deal_id: uuid.UUID, payload: UpdateInput) -> DealView:
    return DealView()


@router.delete("/deals/{deal_id}")
async def delete_deal(deal_id: uuid.UUID) -> None:
    return None
'''

# Receiver named `api_router` / `app` (also allowed by the extractor regex),
# plus a default with a nested comma (`Query(1, ge=0)`) that must not split.
API_APP_ROUTER_PY = '''from __future__ import annotations

from fastapi import APIRouter, FastAPI

api_router = APIRouter()


@api_router.patch("/shares/{share_id}")
async def update_share(share_id: str, fields: dict = Query(1, ge=0)) -> ShareView:
    return ShareView()


app = FastAPI()


@app.post("/intake")
async def intake(payload: IntakeInput) -> IntakeView:
    return IntakeView()
'''


# ── Test: Python FastAPI route extraction ─────────────────────────────────

class TestFastApiRouteExtraction:
    """Python FastAPI branch: extract route handlers from *.py routers."""

    @staticmethod
    def _write_routers(tmp_path: Path, *files) -> Path:
        routers = tmp_path / "routers"
        routers.mkdir()
        for name, text in files:
            (routers / name).write_text(text, encoding="utf-8")
        return routers

    def test_extracts_methods_paths_and_count(self, tmp_path):
        """get/post/put/delete/patch decorators (+ path params) → handlers
        with the right HTTP method and route; total count matches."""
        routers = self._write_routers(
            tmp_path,
            ("deals.py", DEALS_ROUTER_PY),
            ("shares.py", API_APP_ROUTER_PY),
        )
        handlers = extract_route_handlers(routers)

        assert len(handlers) == 6
        endpoints = {(h.http_method, h.path) for h in handlers}
        assert ("GET", "/deals") in endpoints
        assert ("POST", "/deals/{deal_id}/analyze") in endpoints
        assert ("PUT", "/deals/{deal_id}") in endpoints
        assert ("DELETE", "/deals/{deal_id}") in endpoints
        assert ("PATCH", "/shares/{share_id}") in endpoints
        assert ("POST", "/intake") in endpoints

    def test_controller_is_py_file_stem(self, tmp_path):
        """controller field = py file stem (deals / shares)."""
        routers = self._write_routers(
            tmp_path,
            ("deals.py", DEALS_ROUTER_PY),
            ("shares.py", API_APP_ROUTER_PY),
        )
        handlers = extract_route_handlers(routers)
        assert {h.controller for h in handlers} == {"deals", "shares"}

    def test_action_parameters_return_type_from_signature(self, tmp_path):
        """action / parameters / return_type parsed from the def signature
        after the decorator (incl. nested Depends(...) parens)."""
        routers = self._write_routers(tmp_path, ("deals.py", DEALS_ROUTER_PY))
        handlers = extract_route_handlers(routers)
        by_endpoint = {(h.http_method, h.path): h for h in handlers}

        analyze = by_endpoint[("POST", "/deals/{deal_id}/analyze")]
        assert analyze.action == "analyze_deal"
        assert "deal_id" in analyze.parameters
        assert "payload" in analyze.parameters
        assert analyze.return_type == "AnalyzeAccepted"

        listing = by_endpoint[("GET", "/deals")]
        assert listing.action == "list_deals"
        assert "page" in listing.parameters
        assert "auth" in listing.parameters
        assert listing.return_type == "list[DealView]"

    def test_nested_comma_default_does_not_split_params(self, tmp_path):
        """`Query(1, ge=0)` default → single parameter `fields` (comma inside
        parens must not split the parameter list)."""
        routers = self._write_routers(tmp_path, ("shares.py", API_APP_ROUTER_PY))
        handlers = extract_route_handlers(routers)
        patch_handler = next(h for h in handlers if h.http_method == "PATCH")
        assert patch_handler.parameters == ["share_id", "fields"]

    def test_empty_path_decorator_captured(self, tmp_path):
        """DealForce exec_summary.py style: @router.get("") (prefix root
        route) is captured with an empty path, not silently skipped."""
        router_py = '''from fastapi import APIRouter

router = APIRouter(prefix="/api/v1/exec-summary")


@router.get("", response_model=ExecSummary)
async def exec_summary(
    session: AsyncSession = Depends(get_session),
) -> ExecSummary:
    return await container.exec_summary.build(session, auth)
'''
        routers = self._write_routers(tmp_path, ("exec_summary.py", router_py))
        handlers = extract_route_handlers(routers)
        assert len(handlers) == 1
        assert handlers[0].http_method == "GET"
        assert handlers[0].path == ""
        assert handlers[0].controller == "exec_summary"
        assert handlers[0].action == "exec_summary"
        assert handlers[0].return_type == "ExecSummary"

    def test_fastapi_handlers_flow_into_api_contracts(self, tmp_path):
        """FastAPI handlers are isomorphic to C# handlers — they flow into
        build_api_contracts with the same field semantics."""
        routers = self._write_routers(tmp_path, ("deals.py", DEALS_ROUTER_PY))
        handlers = extract_route_handlers(routers)
        contracts = build_api_contracts(
            route_handlers=handlers,
            controller_validation={},
            bll_validation=[],
            fe_labels=[],
        )
        assert len(contracts) == 4

        analyze = next(c for c in contracts if c.path == "/deals/{deal_id}/analyze")
        assert analyze.endpoint == "POST /deals/{deal_id}/analyze"
        assert analyze.controller == "deals"
        assert analyze.action == "analyze_deal"
        assert analyze.validation_rules == []

    def test_cs_and_py_coexist(self, be_src_dir):
        """*.cs and *.py under the same be_src_path are both scanned."""
        (be_src_dir / "deals.py").write_text(DEALS_ROUTER_PY, encoding="utf-8")
        handlers = extract_route_handlers(be_src_dir)

        cs_handlers = [h for h in handlers if h.controller == "AccountController"]
        py_handlers = [h for h in handlers if h.controller == "deals"]
        assert len(cs_handlers) == 2  # C# branch: SaveForm + Get
        assert len(py_handlers) == 4  # py branch: deals.py routes

    def test_cs_only_tree_unchanged(self, be_src_dir):
        """Pure C# source tree: py branch is a no-op, C# results identical."""
        handlers = extract_route_handlers(be_src_dir)
        assert len(handlers) == 2
        assert all(h.controller == "AccountController" for h in handlers)
        assert {h.action for h in handlers} == {"SaveForm", "Get"}
