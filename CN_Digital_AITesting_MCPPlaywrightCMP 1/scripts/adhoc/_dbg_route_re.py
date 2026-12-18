import sys
import tempfile
from pathlib import Path

sys.path.insert(0, r'd:\EDGE\AI\codenew\CN_Digital_AITesting_MCPPlaywrightCMP\scripts')
from semantic_harness._10_source_probe.fe_probe import probe_frontend
from semantic_harness._10_source_probe.static_probe import run_probe
from semantic_harness._00_config.project_config import ProjectConfig

src = Path(tempfile.mkdtemp()) / "src"
src.mkdir()
(src / "App.tsx").write_text("export default function App() { return null; }", encoding="utf-8")
routes_config = src / "routes.config.tsx"
routes_config.write_text(
    "const Home = lazy(() => import('./pages/Home/Home'));\n"
    "export default [{ path: 'home', element: <Home /> }];\n",
    encoding="utf-8",
)
res = probe_frontend(
    routes_config_path=routes_config,
    layout_path=Path(),
    fe_src_path=src,
)
print('probe_frontend routes:', [r.page_name for r in res.route_inventory])

config = ProjectConfig(
    project_name="platform_app",
    fe_src_path=src,
    routes_config_path=routes_config,
    layout_path=Path(),
)
results = run_probe(config)
print('run_probe routes:', [r.page_name for r in results.route_inventory])
