"""App 用例端到端冒烟演示 — spec ``adapt-appium-to-harness`` Task 9.4.

Runs the FULL app-platform chain against the standard-library FakeAppiumServer
(no device, no real Appium install needed):

    minimal app case (platform="app", StartUrl="app://main")
      1. census        — run_appium_census → runtime_dom_inventory.json /
                         test_points.json (execution_engine="appium")
      2. dry_run       — mobile_dry_run_cases → 12-action chain over real
                         HTTP round-trips to the fake server, report passed
      3. precheck      — AppiumConnectivityPrecheck (GET /status + optional
                         session smoke) → "passed", precheck_results.json
      4. import 标记    — is_app_case()==True (platform 字段 + app:// 兜底),
                         _absolute_start_url("app://main") 原样保留（no urljoin）
      5. 执行分流证明   — nl_tools_registry platform>0 → appium_executor
                         直调分支存在（只读源码断言；本环境 mcp 2.x 无法
                         import mcp.server.fastmcp，故不做 import 级验证）

Usage:
    python scripts/semantic_harness/_90_pipeline/_demo_appium_e2e.py

Exit code 0 = 端到端链路 ✅；任何一步失败立即raise（loud，无静默跳过）。
Artifacts are written under a throwaway temp dir (printed, not kept).
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "scripts"))
sys.path.insert(0, str(REPO_ROOT / "src"))
sys.path.insert(0, str(REPO_ROOT))

from semantic_harness._12_runtime_probe.appium_census import (  # noqa: E402
    run_appium_census,
)
from semantic_harness._65_dryrun.appium_dry_run import (  # noqa: E402
    mobile_dry_run_cases,
    resolve_appium_server_url as dry_run_resolve_url,
)
from semantic_harness._80_precheck.appium_connectivity_precheck import (  # noqa: E402
    fold_appium_results,
    run_appium_connectivity_precheck,
)
from semantic_harness._90_pipeline.case_importer import (  # noqa: E402
    _absolute_start_url,
    is_app_case,
)
from tests.appium_server.fake_appium_server import FakeAppiumServer  # noqa: E402

PROJECT = "demo_app"


def _hint(action: str, strategy: str, value: str, label: str, **extra) -> dict:
    """Appium 12 词表 hint：target.value 携带 {strategy, value} locator。"""
    return {
        "action": action,
        "target": {
            "type": "element",
            "value": {"strategy": strategy, "value": value},
            "semantic_locator": {"label": label},
        },
        "label": label,
        "llm_fallback_eligible": False,
        **extra,
    }


def build_demo_case() -> dict:
    """最小 App 项目 case：platform="app" + StartUrl="app://main" + 2 steps."""
    return {
        "case_name": "demo_app_main_smoke",
        "platform": "app",
        "start_url": "app://main",
        "scenario_id": "scn-demo-1",
        "page_name": "Main",
        "steps": [
            {
                "step_no": 1,
                "action": "click 登录按钮",
                "intent_hint": _hint("click", "accessibility_id", "login", "登录按钮"),
            },
            {
                "step_no": 2,
                "action": "verify 欢迎文案",
                "intent_hint": _hint("verify", "id", "com.example:id/login", "欢迎文案"),
            },
        ],
    }


def main() -> None:
    demo_dir = Path(tempfile.mkdtemp(prefix="appium_e2e_demo_"))
    case = build_demo_case()
    print(f"[demo] artifacts dir: {demo_dir}")
    print(f"[demo] case: platform={case['platform']!r} "
          f"start_url={case['start_url']!r} steps={len(case['steps'])}")

    # 无设备模式：FAKE_APPIUM_URL 指向 FakeAppiumServer（解析序
    # FAKE_APPIUM_URL > APPIUM_SERVER_URL > 默认，三个 stage 共用）。
    server = FakeAppiumServer()
    base_url = server.start()
    import os

    os.environ["FAKE_APPIUM_URL"] = base_url
    try:
        # ── Step 1: census ──────────────────────────────────────────────
        (demo_dir / "mobile_pages.json").write_text(
            json.dumps({"pages": [{"page": "Main", "deep_link": "app://main"}]}),
            encoding="utf-8",
        )
        config = SimpleNamespace(project_name=PROJECT, output_dir=str(demo_dir))
        inventory = run_appium_census(config)
        inv_on_disk = json.loads(
            (demo_dir / "runtime_dom_inventory.json").read_text(encoding="utf-8")
        )
        assert inventory["execution_engine"] == "appium", inventory
        assert inv_on_disk["execution_engine"] == "appium"
        assert set(inv_on_disk["pages"]) == {"Main"}
        tp_on_disk = json.loads(
            (demo_dir / "test_points.json").read_text(encoding="utf-8")
        )
        assert tp_on_disk["execution_engine"] == "appium"
        assert tp_on_disk["total_test_points"] >= 1
        deep_link_hits = [
            r for r in server.requests_log
            if r["method"] == "POST" and "execute/sync" in r["path"]
        ]
        print(f"[1/5 census] ✅ execution_engine=appium, pages={list(inv_on_disk['pages'])}, "
              f"elements={len(inv_on_disk['pages']['Main']['elements'])}, "
              f"test_points={tp_on_disk['total_test_points']}, "
              f"deep_link_roundtrips={len(deep_link_hits)}")

        # ── Step 2: dry_run（12-action 链，真实 HTTP 往返）───────────────
        assert dry_run_resolve_url() == base_url  # FAKE_APPIUM_URL 生效
        report = mobile_dry_run_cases([case], project=PROJECT)
        assert report["total_cases"] == 1 and report["passed"] == 1, report
        cr = report["case_results"][0]
        assert cr["passed"] is True and cr["execution_engine"] == "appium"
        assert cr["mock_run_result"]["engine"] == "appium"
        executed = [
            v for k, v in cr["script_results"].items() if not v.get("skipped")
        ]
        assert {e["action"] for e in executed} == {"tap", "find_element"}
        http_hits = [
            r for r in server.requests_log
            if r["method"] == "POST" and re.search(r"/element(/|$)", r["path"])
        ]
        assert http_hits, "dry_run 应产生真实 find_element HTTP 往返"
        print(f"[2/5 dry_run] ✅ passed=1/1, engine=appium, "
              f"actions={[e['action'] for e in executed]}, "
              f"element_http_roundtrips={len(http_hits)}, "
              f"server={cr['server_url']}")

        # ── Step 3: precheck（GET /status + session smoke 建连）──────────
        # 生产接线（run_pipeline Stage 7.5）：run_appium_connectivity_precheck
        # 产出 per-case verdicts → fold_appium_results 落盘 precheck_results.json
        #（纯 App 批次：无 Web runner 文件 → 写完整 app payload）。
        precheck = run_appium_connectivity_precheck(
            [case], project=PROJECT, session_smoke=True,
        )
        assert len(precheck) == 1
        pr = precheck[0]
        assert pr["precheck_result"] == "passed", pr
        assert pr["execution_engine"] == "appium"
        assert pr["precheck_kind"] == "appium_connectivity"
        assert pr["verify_template_fingerprint"] == "appium_no_template"
        fold_appium_results(
            demo_dir / "precheck_results.json", precheck, project=PROJECT,
        )
        pc_on_disk = json.loads(
            (demo_dir / "precheck_results.json").read_text(encoding="utf-8")
        )
        assert pc_on_disk["execution_engine"] == "appium"
        assert pc_on_disk["summary"]["passed"] == 1
        print(f"[3/5 precheck] ✅ verdict=passed (status probe + session smoke), "
              f"kind={pr['precheck_kind']}, artifact=precheck_results.json "
              f"(execution_engine=appium, summary={pc_on_disk['summary']})")

        # ── Step 4: import 标记（is_app_case / app:// 原样保留）──────────
        assert is_app_case(case) is True          # platform 字段通道
        assert is_app_case({"start_url": "app://main"}) is True  # app:// 兜底通道
        assert is_app_case({"platform": "web", "start_url": "/home"}) is False  # 对照
        # conn=None：app case 在触及 Environment 查询前就原样返回
        resolved = _absolute_start_url(None, 0, case)
        assert resolved == "app://main", resolved
        print(f"[4/5 import 标记] ✅ is_app_case=True（platform 字段 + app:// 兜底均命中）, "
              f"_absolute_start_url('app://main') 原样保留（无 urljoin / 无 Environment 查询）")

        # ── Step 5: 执行分流证明（nl_tools_registry platform>0 分流）─────
        # 本环境 mcp 2.x 缺 mcp.server.fastmcp（29 个预存收集错误的同一根因），
        # 无法 import nl_tools_registry —— 按任务允许做只读源码断言。
        registry_src = (REPO_ROOT / "src" / "mcp_server" / "nl_tools_registry.py").read_text(
            encoding="utf-8"
        )
        lines = registry_src.splitlines()
        dispatch_hits = [
            (i + 1, ln.strip())
            for i, ln in enumerate(lines)
            if "_platform > 0" in ln or "appium_execute_intent(_client, parsed)" in ln
        ]
        assert any("_platform > 0" in s for _, s in dispatch_hits), dispatch_hits
        assert any("appium_execute_intent" in s for _, s in dispatch_hits), dispatch_hits
        print(f"[5/5 执行分流] ✅ nl_tools_registry platform>0 → appium_executor 直调分支存在，"
              f"证据行: {dispatch_hits}")

    finally:
        server.stop()
        os.environ.pop("FAKE_APPIUM_URL", None)

    print("端到端链路 ✅")


if __name__ == "__main__":
    main()
