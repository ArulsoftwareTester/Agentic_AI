# Generates: Testing-Co-Worker-Ecolab-Solution.pptx (14 slides, bilingual CN/EN)
# Positioning (rev 2, 2026-09-15): GIVE-first narrative — lead with what
# Testing-Co-Worker DELIVERS (executable baselines, self-healing cases,
# audit-grade verdicts, traceable numbers), not with the customer's pain.
# All metrics cited are real DealForce reference-run artifacts:
#   notes/dealforce/harness/{stage_funnel,case_import_report,ontology_freshness_report,
#   suite_final_ledger}.json + fetch_platform_execution.py (203 executed, 200 passed, 98.52%).
# Style framework reused from gen_pipeline_ppt.py (OneForma palette).
from pathlib import Path

from pptx import Presentation
from pptx.util import Inches, Pt
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import PP_ALIGN, MSO_ANCHOR
from pptx.oxml.ns import qn

# ── Palette (OneForma-inspired, matches app theme) ──
NAVY = RGBColor(0x00, 0x35, 0x9B)
NAVY_DARK = RGBColor(0x00, 0x2A, 0x7A)
MAGENTA = RGBColor(0xE6, 0x00, 0x7E)
TEAL = RGBColor(0x0D, 0x94, 0x88)
AMBER = RGBColor(0xD9, 0x77, 0x06)
RED = RGBColor(0xB9, 0x1C, 0x1C)
INK = RGBColor(0x1F, 0x29, 0x37)
GRAY = RGBColor(0x4B, 0x55, 0x63)
GRAY3 = RGBColor(0x6B, 0x72, 0x80)
GRAY4 = RGBColor(0x9C, 0xA3, 0xAF)
BG = RGBColor(0xF4, 0xF6, 0xF8)
CARD = RGBColor(0xFF, 0xFF, 0xFF)
BORDER = RGBColor(0xE5, 0xE7, 0xEB)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
TEAL_BG = RGBColor(0xE6, 0xF5, 0xF3)
AMBER_BG = RGBColor(0xFE, 0xF3, 0xE2)
NAVY_BG = RGBColor(0xE8, 0xEE, 0xF9)
MAGENTA_BG = RGBColor(0xFD, 0xE7, 0xF2)
RED_BG = RGBColor(0xFD, 0xEC, 0xEC)
GREEN_BG = RGBColor(0xEC, 0xFD, 0xF3)
GREEN = RGBColor(0x04, 0x78, 0x57)

EMU_W, EMU_H = 13.333, 7.5

def set_run(r, text, size, color, bold=False, italic=False, mono=False):
    r.text = text
    f = r.font
    f.size = Pt(size)
    f.bold = bold
    f.italic = italic
    f.color.rgb = color
    f.name = "Consolas" if mono else "Segoe UI"
    rPr = r._r.get_or_add_rPr()
    ea = rPr.find(qn("a:ea"))
    if ea is None:
        ea = rPr.makeelement(qn("a:ea"), {})
        rPr.append(ea)
    ea.set("typeface", "Microsoft YaHei")

def add_box(slide, x, y, w, h, fill=None, line=None, radius=None, shape=MSO_SHAPE.ROUNDED_RECTANGLE):
    sp = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    if fill is None:
        sp.fill.background()
    else:
        sp.fill.solid()
        sp.fill.fore_color.rgb = fill
    if line is None:
        sp.line.fill.background()
    else:
        sp.line.color.rgb = line
        sp.line.width = Pt(1)
    try:
        if radius is not None and shape == MSO_SHAPE.ROUNDED_RECTANGLE:
            sp.adjustments[0] = radius
    except Exception:
        pass
    sp.shadow.inherit = False
    return sp

def add_text(slide, x, y, w, h, lines, anchor=MSO_ANCHOR.TOP, align=PP_ALIGN.LEFT):
    tb = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = anchor
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    for i, para in enumerate(lines):
        if isinstance(para, dict):
            runs = para.get("_runs", [])
            p_align = para.get("_align", align)
            p_after = para.get("_after", 0)
            p_before = para.get("_before", 0)
            p_spacing = para.get("_spacing", 1.12)
        else:
            runs = para
            p_align, p_after, p_before, p_spacing = align, 0, 0, 1.12
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = p_align
        p.space_after = Pt(p_after)
        p.space_before = Pt(p_before)
        p.line_spacing = p_spacing
        for rd in runs:
            r = p.add_run()
            set_run(r, rd["t"], rd.get("s", 11), rd.get("c", INK),
                    rd.get("b", False), rd.get("i", False), rd.get("mono", False))
    return tb

def P(*runs, after=0, before=0, spacing=1.12, align=None):
    d = {"_runs": list(runs), "_after": after, "_before": before, "_spacing": spacing}
    if align:
        d["_align"] = align
    return d

prs = Presentation()
prs.slide_width = Inches(EMU_W)
prs.slide_height = Inches(EMU_H)
BLANK = prs.slide_layouts[6]

PAGE_NO = [0]

def new_slide(bg=BG):
    s = prs.slides.add_slide(BLANK)
    add_box(s, 0, 0, EMU_W, EMU_H, fill=bg, shape=MSO_SHAPE.RECTANGLE)
    PAGE_NO[0] += 1
    return s

def header(s, cn, en, color=NAVY):
    add_box(s, 0.55, 0.42, 0.09, 0.62, fill=color, shape=MSO_SHAPE.RECTANGLE)
    add_text(s, 0.78, 0.36, 11.9, 0.5, [P({"t": cn, "s": 21, "c": INK, "b": True})])
    add_text(s, 0.78, 0.78, 11.9, 0.3, [P({"t": en, "s": 11.5, "c": GRAY3, "b": False})])

def footer(s, note="Testing-Co-Worker × Ecolab"):
    add_text(s, 0.55, 7.14, 9.0, 0.26, [P({"t": note + "  ·  2026-09", "s": 8.5, "c": GRAY4})])
    add_text(s, 12.45, 7.14, 0.5, 0.26, [P({"t": str(PAGE_NO[0]), "s": 9, "c": GRAY4, "b": True}, align=PP_ALIGN.RIGHT)])

def principle_banner(s, y, need, do, get, h=1.06):
    add_box(s, 0.55, y, 12.23, h, fill=NAVY, radius=0.10)
    cols = [("WE NEED 您提供", need), ("WE DO 我们做", do), ("YOU GET 您得到", get)]
    cw = 3.95
    for i, (tag, body) in enumerate(cols):
        x = 0.75 + i * (cw + 0.13)
        add_text(s, x, y + 0.10, cw, 0.24, [P({"t": tag, "s": 9, "c": RGBColor(0xA9, 0xC4, 0xF2), "b": True})])
        add_text(s, x, y + 0.36, cw, h - 0.44, [P({"t": body, "s": 10, "c": WHITE, "spacing": 1.1})])

def card(s, x, y, w, h, title_cn, title_en, body_lines, color=NAVY, bg=CARD, title_size=13):
    add_box(s, x, y, w, h, fill=bg, line=BORDER, radius=0.07)
    add_box(s, x, y, w, 0.07, fill=color, shape=MSO_SHAPE.RECTANGLE)
    add_text(s, x + 0.18, y + 0.17, w - 0.36, 0.3,
             [P({"t": title_cn, "s": title_size, "c": INK, "b": True},
                {"t": "  " + title_en, "s": 9.5, "c": GRAY3})])
    paras = []
    for ln in body_lines:
        if isinstance(ln, dict):
            paras.append(P(*ln["runs"], after=ln.get("after", 4)))
        else:
            paras.append(P(*ln, after=4))
    add_text(s, x + 0.18, y + 0.52, w - 0.36, h - 0.62, paras)

# ══════════════════════════════════ S1 · Title ══════════════════════════════════
s = new_slide(NAVY)
add_box(s, 0, 0, EMU_W, EMU_H, fill=NAVY, shape=MSO_SHAPE.RECTANGLE)
add_box(s, 0.9, 1.52, 0.12, 1.30, fill=MAGENTA, shape=MSO_SHAPE.RECTANGLE)
add_text(s, 1.22, 1.42, 11.2, 0.75, [P({"t": "Testing-Co-Worker", "s": 40, "c": WHITE, "b": True})])
add_text(s, 1.22, 2.16, 11.2, 0.7, [
    P({"t": "为 Ecolab 300-400 套存量业务系统交付可执行回归基线 —— 无需文档输入", "s": 19, "c": RGBColor(0xC7, 0xD6, 0xF5)})])
add_text(s, 1.22, 2.72, 11.2, 0.4, [
    P({"t": "Executable Regression Baselines for 300-400 Legacy Systems — Zero Documentation Input Required", "s": 12, "c": RGBColor(0x8F, 0xAA, 0xE0)})])
add_box(s, 1.22, 3.55, 10.9, 0.012, fill=RGBColor(0x2A, 0x4F, 0xA8), shape=MSO_SHAPE.RECTANGLE)
kpis = [("17", "Stage 流水线 / 4 Phase"), ("233", "DealForce 实测生成用例"), ("98.52%", "平台套件通过率（参考运行）"), ("0.0%", "Ontology UI 漂移率")]
for i, (num, lab) in enumerate(kpis):
    x = 1.22 + i * 2.78
    add_text(s, x, 3.95, 2.6, 0.55, [P({"t": num, "s": 27, "c": WHITE, "b": True})])
    add_text(s, x, 4.52, 2.6, 0.55, [P({"t": lab, "s": 10.5, "c": RGBColor(0xA9, 0xC4, 0xF2)})])
add_text(s, 1.22, 5.9, 11.0, 0.35, [
    P({"t": "底层技术底座：Source-to-Database 流水线 ｜ 参考基线：DealForce 项目真实运行数据", "s": 11, "c": RGBColor(0x8F, 0xAA, 0xE0)})])
add_text(s, 1.22, 6.25, 11.0, 0.35, [
    P({"t": "所有数字均来自平台实测产物（stage_funnel / case_import_report / ontology_freshness_report / suite_final_ledger），可现场溯源。", "s": 9.5, "c": RGBColor(0x6E, 0x8C, 0xC8)})])

# ═══════════════════════ S2 · What you get (GIVE-first, replaces pain slide) ═══════════════════════
s = new_slide()
header(s, "我们交付什么：六大可直接使用的成果", "What You Get: Six Concrete, Usable Deliverables")
gets = [
    ("可执行回归基线", "Executable Baseline", NAVY, [
        ("无需文档输入，直接产出可执行用例套件 + 语义快照", GRAY, False),
        ("变更后一键回归，存量业务是否被破坏即刻可见", GRAY, False)]),
    ("自愈型用例资产", "Self-Healing Cases", MAGENTA, [
        ("业务意图兜底定位，UI 改版不等于用例全废", GRAY, False),
        ("选择器漂移自动修复并固化为映射规则，同类漂移全量自愈", GRAY, False)]),
    ("审计级判决口径", "Audit-Grade Verdicts", TEAL, [
        ("五分类判决：功能 / 权限墙 / 阻塞 / 空洞 / 其他", GRAY, False),
        ("每个结果都有业务含义，满足合规追溯举证粒度", GRAY, False)]),
    ("可溯源的全部数字", "Traceable Numbers", AMBER, [
        ("每个指标可现场点开原始 JSON 验证，不做黑箱承诺", GRAY, False),
        ("233 例全链路证据留档：步骤截图 + 解码 ActualResult", GRAY, False)]),
    ("常态化增量机制", "Routine Increment", NAVY, [
        ("幂等导入支持每日重跑：11 新增 / 222 更新 / 0 错误", GRAY, False),
        ("系统迭代后基线自动增量更新，资产越跑越准", GRAY, False)]),
    ("组织知识资产", "Knowledge Assets", TEAL, [
        ("CQ 能力问题 + 语义快照 + 用例基线沉淀为组织资产", GRAY, False),
        ("业务知识结构化留存，支撑传承与审计举证", GRAY, False)]),
]
for i, (cn, en, c, body) in enumerate(gets):
    xx = 0.55 + (i % 3) * 4.12
    yy = 1.30 if i < 3 else 3.36
    card(s, xx, yy, 3.98, 1.92, cn, en, [[{"t": t, "s": 9.6, "c": c2, "b": b}] for t, c2, b in body], color=c, title_size=12)
add_box(s, 0.55, 5.52, 12.23, 0.92, fill=NAVY, radius=0.10)
add_text(s, 0.85, 5.66, 11.7, 0.66, [
    P({"t": "您得到的是一套可持续运行的测试防护体系 —— 而不是一份一次性交付报告。", "s": 12.5, "c": WHITE, "b": True}),
    P({"t": "You get a continuously running protection system — not a one-off deliverable report.", "s": 9.5, "c": RGBColor(0xA9, 0xC4, 0xF2)}, after=0)])
footer(s)

# ═══════════════════════ S3 · Positioning + funnel ═══════════════════════
s = new_slide()
header(s, "我们的交付方式：四阶段流水线，直接产出基线", "How We Deliver: A 4-Phase Pipeline Producing Your Baseline")
add_text(s, 0.55, 1.22, 5.6, 0.9, [
    P({"t": "您只需提供源码访问与测试账号。", "s": 13.5, "c": INK, "b": True}),
    P({"t": "其余全部由流水线完成：反向挖掘系统真实业务能力 → AI 语义建模 → 多层漏斗生成验证 → 落库执行，交付可执行、可溯源、可自愈的测试基线。", "s": 11.5, "c": GRAY}, after=6)])
cards3 = [
    ("反向挖掘", "Reverse Engineering", NAVY, [
        ("从代码与运行时真值构建业务能力模型，不依赖文档", GRAY, False),
        ("静态看「声明应该有什么」，运行时看「实际渲染什么」", GRAY, False)]),
    ("过滤即质量", "Filter-as-Quality-Gate", AMBER, [
        ("17 个 stage 层层漏斗校验，AI 原始输出不直接当基线", GRAY, False),
        ("每一层只放行可信、可验证的测试资产", GRAY, False)]),
    ("资产化沉淀", "Assets, Not One-offs", TEAL, [
        ("语义快照 / CQ 能力问题 / 用例基线沉淀为组织资产", GRAY, False),
        ("知识不随人员流失，支撑合规审计举证", GRAY, False)]),
]
for i, (cn, en, c, body) in enumerate(cards3):
    card(s, 0.55, 2.62, 5.55, 1.32, cn, en, [[{"t": t, "s": 9.8, "c": c2, "b": b}] for t, c2, b in body], color=c, title_size=12.5) if False else None
yc = 2.62
for i, (cn, en, c, body) in enumerate(cards3):
    card(s, 0.55, yc, 5.55, 1.32, cn, en, [[{"t": t, "s": 9.8, "c": c2, "b": b}] for t, c2, b in body], color=c, title_size=12.5)
    yc += 1.47
# Right: funnel
add_text(s, 6.55, 1.30, 6.2, 0.3, [P({"t": "四阶段漏斗 · 每 Phase 都是质量闸门", "s": 12.5, "c": INK, "b": True},
                                      {"t": "  4-Phase Funnel", "s": 9.5, "c": GRAY3})])
fun = [
    ("PHASE 1 · UNDERSTAND 理解应用", NAVY, "闸门：元素注册表缺失 → 下游全流程中止；登录失败 → 普查中止，绝不伪造数据"),
    ("PHASE 2 · SEMANTIC 语义建模", MAGENTA, "闸门：定型失败阻断生成；UI 漂移率 > 10% → 流水线直接中止"),
    ("PHASE 3 · GENERATE 生成与验证", AMBER, "闸门：CQ 不合格拦截；静态校验违例禁入；dry-run 熔断器同型失败即回溯上游"),
    ("PHASE 4 · LAND 落库与执行", TEAL, "闸门：幂等导入 0 错误；预检 Blocked 不计失败率；五分类判决可审计"),
]
yf = 1.72
widths = [6.2, 5.75, 5.3, 4.85]
for i, (t, c, gate) in enumerate(fun):
    w = widths[i]
    add_box(s, 6.55, yf, w, 0.62, fill=c, radius=0.12)
    add_text(s, 6.85, yf + 0.14, w - 0.5, 0.36, [P({"t": t, "s": 12, "c": WHITE, "b": True})])
    add_text(s, 6.55, yf + 0.68, w + 0.3, 0.56, [P({"t": gate, "s": 9, "c": GRAY})])
    yf += 1.30
footer(s)

# ═══════════════════════ S4 · 17-stage pipeline map ═══════════════════════
s = new_slide()
header(s, "17-Stage 流水线全景（真实实现，非概念图）", "17-Stage Source-to-Database Pipeline (Production Implementation)")
STAGES = [
    (1, "UNDERSTAND", NAVY, [
        ("01", "Source Probe 静态源探测", False), ("02", "Entity Classification 实体分类", False),
        ("03", "CQ Seed 能力问题种子 🚫", True), ("04", "Runtime Census 运行时普查", False)]),
    (2, "SEMANTIC", MAGENTA, [
        ("05", "Semantic Builder 语义构建", False), ("06", "Semantic Finalize 定型 🔒", True),
        ("07", "Ontology Audit 漂移审计 🚫", True), ("07+", "快照版本冻结 sha256", False)]),
    (3, "GENERATE", AMBER, [
        ("08", "Case Generator 用例生成", False), ("09", "Scenario Coverage 场景补扫", False),
        ("10", "Standardize 意图提示 IntentHint", False), ("11", "Resolver URL/菜单解析", False),
        ("12", "Whole-Case Validation 🚫", True), ("13", "Validation dry-run ⚡熔断", True),
        ("14", "CapabilityGap 缺口报告", False), ("15", "Precheck 真实预检", False)]),
    (4, "LAND", TEAL, [
        ("16", "Import 幂等入库", False), ("17", "Auto-Execute 五分类判决", False),
        ("+", "Canary 门控先验 1 例", False), ("+", "失败 decode-first 根因分析", False)]),
]
for i, (ph, name, color, rows) in enumerate(STAGES):
    x = 0.55 + i * 3.13
    add_box(s, x, 1.30, 2.98, 0.5, fill=color, radius=0.10)
    add_text(s, x + 0.15, 1.39, 2.7, 0.32, [P({"t": f"PHASE {ph} · {name}", "s": 11.5, "c": WHITE, "b": True})])
    # adaptive row height: Phase 3 has 8 rows — compress to avoid legend overlap
    n_rows = len(rows)
    row_h = 0.52 if n_rows <= 4 else 0.44
    row_gap = 0.60 if n_rows <= 4 else 0.49
    yy = 1.94
    for num, t, gate in rows:
        add_box(s, x, yy, 2.98, row_h, fill=CARD, line=BORDER, radius=0.10)
        add_text(s, x + 0.12, yy + (0.13 if n_rows <= 4 else 0.09), 0.42, 0.3, [P({"t": num, "s": 10, "c": color, "b": True})])
        add_text(s, x + 0.55, yy + (0.055 if n_rows <= 4 else 0.03), 2.36, row_h - 0.06, [P({"t": t, "s": 9.3, "c": INK, "b": gate, "spacing": 0.95})])
        yy += row_gap
add_text(s, 0.55, 6.10, 12.2, 0.32, [
    P({"t": "🚫 拦截闸门（不合格直接中止/回退）   🔒 版本冻结（可复现、可溯源）   ⚡ 熔断器（同型批量失败→回溯上游，不逐例浪费）", "s": 10, "c": GRAY})])
add_text(s, 0.55, 6.48, 12.2, 0.32, [
    P({"t": "您拿到的每一条用例都经过多层闸门校验 —— 快速失败、就地拦截，AI 原始输出绝不直接当基线交付。", "s": 11, "c": INK, "b": True})])
footer(s)

# ═══════════════════════ S5 · Phase 1 ═══════════════════════
s = new_slide()
header(s, "Phase 1 · 理解应用：双源获取真相，不依赖文档", "Phase 1 UNDERSTAND: Two Sources of Truth, Zero Docs Needed", NAVY)
card(s, 0.55, 1.30, 6.0, 2.20, "静态源 · Source Probe", "what code DECLARES", [
    [{"t": "扫描前端源码：路由、侧边栏、DOM → 导航清单 + 元素注册表（page, label, type, selector）", "s": 9.8, "c": GRAY}],
    [{"t": "从零散材料蒸馏业务规则 / 操作 / 约束注册表", "s": 9.8, "c": GRAY}],
    [{"t": "产出应用完整 UI/元素基线 —— 注册表缺失则下游全部中止", "s": 9.8, "c": NAVY, "b": True}]], color=NAVY)
card(s, 6.78, 1.30, 6.0, 2.20, "运行时 · Runtime Census", "what production RENDERS", [
    [{"t": "真实浏览器登录应用，遍历全部菜单页面，记录元素可见/可用状态", "s": 9.8, "c": GRAY}],
    [{"t": "拿到生产环境实际渲染的真值，用于交叉校验与漂移检测", "s": 9.8, "c": GRAY}],
    [{"t": "登录失败直接中止，绝不伪造普查数据", "s": 9.8, "c": NAVY, "b": True}]], color=TEAL)
add_box(s, 0.55, 3.66, 12.23, 0.56, fill=NAVY_BG, radius=0.09)
add_text(s, 0.85, 3.78, 11.7, 0.36, [
    P({"t": "交叉校验 Cross-Validation：静态是「理论应然」，运行时是「生产实然」—— 两源比对才能发现幽灵菜单、僵尸元素、权限差异。", "s": 11, "c": NAVY, "b": True})])
card(s, 0.55, 4.40, 6.0, 1.35, "实体分类 · Entity Classification", "cut scope by business value", [
    [{"t": "四层实体模型：业务实体（商机、报价）vs 技术实体（布局组件、调试面板）", "s": 9.8, "c": GRAY}],
    [{"t": "提前裁剪无业务价值的 UI 琐碎用例，控制产出规模", "s": 9.8, "c": GRAY}]], color=NAVY)
card(s, 6.78, 4.40, 6.0, 1.35, "CQ 种子 · Capability Questions", "every case traces to a question", [
    [{"t": "CQ 是全部用例的语义种子，R1-R8 规则质检，不合格直接拦截", "s": 9.8, "c": GRAY}],
    [{"t": "杜绝无业务意义的随机 AI 生成用例", "s": 9.8, "c": NAVY, "b": True}]], color=NAVY)
principle_banner(s, 5.94,
                 "源码访问 + 测试账号 —— 仅此两项输入，无需任何文档",
                 "静态声明 + 运行时真值双源交叉，业务实体四层裁剪，CQ 质检兜底",
                 "直接获得可信、可裁剪、可溯源的测试输入基线", h=0.92)
footer(s)

# ═══════════════════════ S6 · Phase 2 + real incident ═══════════════════════
s = new_slide()
header(s, "Phase 2 · 语义建模：冻结快照 + 漂移闸门", "Phase 2 SEMANTIC: Frozen World Model + Drift Gate", MAGENTA)
card(s, 0.55, 1.30, 6.0, 2.35, "语义快照内容（DealForce 实测）", "Semantic snapshot contents", [
    [{"t": "12 个页面模型 · 3 表单 / 5 表格组件 · 17 个共享选择器", "s": 9.8, "c": GRAY}],
    [{"t": "每页结构化：可写字段、业务动作、权限墙", "s": 9.8, "c": GRAY}],
    [{"t": "模板指纹 sha256 —— 版本锁定，可复现", "s": 9.8, "c": GRAY}],
    [{"t": "三输入：元素注册表 + 运行普查 + 业务规则；三编译器：意图提取 + AST 规则 + 语义模型", "s": 9.8, "c": GRAY}]], color=MAGENTA)
card(s, 6.78, 1.30, 6.0, 2.35, "为什么必须冻结", "Why frozen snapshots", [
    [{"t": "下游只读冻结模型，拒绝在漂移的模型上生成用例", "s": 9.8, "c": GRAY}],
    [{"t": "用例 = 模板拼装，不是 LLM 自由发挥 → 稳定可复现", "s": 9.8, "c": GRAY}],
    [{"t": "任何用例可溯源到哪一版语义模型", "s": 9.8, "c": MAGENTA, "b": True}],
    [{"t": "定型失败 → 直接阻断生成（快速失败）", "s": 9.8, "c": MAGENTA, "b": True}]], color=MAGENTA)
add_box(s, 0.55, 3.82, 12.23, 1.50, fill=GREEN_BG, line=RGBColor(0xBB, 0xE7, 0xC8), radius=0.08)
add_text(s, 0.85, 3.96, 11.7, 0.32, [P({"t": "UI 变更防护承诺（DealForce 实测）｜ BUILT-IN DRIFT PROTECTION", "s": 12, "c": GREEN, "b": True})])
add_text(s, 0.85, 4.32, 11.7, 0.9, [
    P({"t": "生成前强制 Ontology 新鲜度审计：静态注册表 vs 最新运行普查，漂移率 > 10% 流水线直接中止 —— UI 变更永远拦截在生成之前，您拿到的用例始终对准当前系统。", "s": 10.5, "c": INK}),
    P({"t": "DealForce 实测漂移率 0.0%，确认元素 101/101；语义快照 sha256 版本冻结，每条基线可回答「产自哪一版模型」。", "s": 10.5, "c": INK})])
principle_banner(s, 5.52,
                 "系统当前源码与测试账号，无需历史文档或用例",
                 "快照版本冻结 + 生成前漂移审计，UI 变更拦截在生成之前",
                 "杜绝静默失效；每条基线都可溯源到明确的模型版本", h=0.92)
footer(s)

# ═══════════════════════ S7 · Phase 3 funnel numbers ═══════════════════════
s = new_slide()
header(s, "Phase 3 · 生成与验证：多层漏斗（DealForce 实测）", "Phase 3 GENERATE: Multi-Layer Funnel, Measured", AMBER)
steps7 = [
    ("03 CQ 种子", "47 → 45 通过质检", "不合格种子直接拦截，不浪费生成资源", NAVY),
    ("08 用例生成", "233 例 · 全部带意图脚本", "CQ × 场景模板展开，0 拒绝；DNA 握手：每例自带业务意图 + 执行脚本", AMBER),
    ("09 场景补扫", "8 类易漏边界场景", "空状态 / 权限 / 搜索边界等自动补齐，补不齐标记人工复核", AMBER),
    ("10-11 标准化 + 解析", "IntentHint + 精确 URL", "每步附加语义意图；菜单路径精确化，模糊跳转清零", AMBER),
    ("12 静态校验", "A-D 维度契约校验", "schema / 步骤结构 / 断言 / 权限预期，违例禁入 dry-run", AMBER),
    ("13 dry-run 熔断", "230 / 233 通过", "3 例 mock 拒绝；同型批量失败 → 熔断器停止逐例调试，回溯上游", AMBER),
    ("14 能力缺口", "0 缺口", "模型无法表达的动作 → 扩展源头模板而非逐例打补丁", AMBER),
    ("15 预检", "Blocked ≠ 失败", "真实环境探测，无法执行的标记 Blocked 入库进修复环，不污染质量指标", TEAL),
]
xx, yy = 0.55, 1.30
for i, (t, num, d, c) in enumerate(steps7):
    if i == 4:
        xx, yy = 6.78, 1.30
    add_box(s, xx, yy, 6.0, 1.10, fill=CARD, line=BORDER, radius=0.08)
    add_box(s, xx, yy, 0.07, 1.10, fill=c, shape=MSO_SHAPE.RECTANGLE)
    add_text(s, xx + 0.22, yy + 0.10, 5.6, 0.3, [P({"t": t, "s": 11.5, "c": INK, "b": True},
                                                    {"t": "   " + num, "s": 11, "c": c, "b": True})])
    add_text(s, xx + 0.22, yy + 0.44, 5.6, 0.6, [P({"t": d, "s": 9.3, "c": GRAY})])
    yy += 1.22
add_text(s, 0.55, 6.42, 12.2, 0.35, [
    P({"t": "过滤即质量：交付给您的 233 例全部经过 8 层校验 —— 拦截在生成之前，而不是失败在执行之后。", "s": 11.5, "c": INK, "b": True})])
footer(s)

# ═══════════════════════ S8 · IntentHint self-healing ═══════════════════════
s = new_slide()
header(s, "差异化能力 · IntentHint 自愈：用例跟着业务意图走", "Differentiator: Intent Hints Make Cases Self-Healing", MAGENTA)
mech8 = [
    ("① 录制：选择器 + 业务意图 双记录", ["每步不只记录 DOM 选择器，同时记录 label / action / context 语义意图", "已录制的意图永不被 LLM 覆盖（数据一致性铁律）"], MAGENTA),
    ("② 执行：语义意图优先定位", ["FastPath 优先使用录制意图而非裸选择器", "选择器失效时按业务意图重新定位元素"], MAGENTA),
    ("③ 固化：element_remap 漂移映射", ["确认的漂移写入 live_ui_overrides 映射表，同类漂移全量自愈", "形成「漂移 → 确认 → 固化 → 复用」闭环"], MAGENTA),
]
xx = 0.55
for t, body, c in mech8:
    add_box(s, xx, 1.32, 4.0, 1.72, fill=CARD, line=BORDER, radius=0.08)
    add_text(s, xx + 0.2, 1.46, 3.6, 0.35, [P({"t": t, "s": 11.5, "c": c, "b": True})])
    add_text(s, xx + 0.2, 1.84, 3.6, 1.1, [P({"t": b, "s": 9.5, "c": GRAY}, after=3) for b in body])
    xx += 4.11
add_box(s, 0.55, 3.30, 12.23, 1.55, fill=GREEN_BG, line=RGBColor(0xBB, 0xE7, 0xC8), radius=0.08)
add_text(s, 0.85, 3.44, 11.7, 0.32, [P({"t": "真实自愈案例（DealForce，2026-09-14）｜ REAL SELF-HEALING CASE", "s": 12, "c": GREEN, "b": True})])
add_text(s, 0.85, 3.80, 11.7, 0.95, [
    P({"t": "应用升级后搜索框占位符变更：'Search RFP name…' → 'Search RFP Name, Opportunity Name or deal ID…'", "s": 10.5, "c": INK, "mono": False}),
    P({"t": "Canary 门控当即捕获标签漂移 → fix_stale_element_label 同步修正用例数据 → element_remap 写入映射规则 → 受影响用例修复后全部通过，且规则对后续同类漂移持续生效。", "s": 10.5, "c": INK})])
add_box(s, 0.55, 5.05, 12.23, 0.92, fill=NAVY, radius=0.10)
add_text(s, 0.85, 5.19, 11.7, 0.66, [
    P({"t": "客户收益：UI 改版不再等于「用例全废」。选择器漂移由业务意图兜底自愈，维护成本大幅下降。", "s": 12.5, "c": WHITE, "b": True}),
    P({"t": "UI redesign no longer invalidates the suite — recorded intent heals selector drift automatically.", "s": 9.5, "c": RGBColor(0xA9, 0xC4, 0xF2)})])
footer(s)

# ═══════════════════════ S9 · Phase 4 ═══════════════════════
s = new_slide()
header(s, "Phase 4 · 落库与执行：幂等、门控、可判决", "Phase 4 LAND: Idempotent Import, Gated Execution, Verdicts", TEAL)
card(s, 0.55, 1.30, 6.0, 2.0, "16 幂等导入 Import", "DealForce: 234 processed / 0 errors", [
    [{"t": "重跑流水线就地更新：11 新增 / 222 更新 / 0 导入错误", "s": 9.8, "c": GRAY}],
    [{"t": "不会重复新增冗余用例，支持每日增量运行", "s": 9.8, "c": GRAY}],
    [{"t": "解决「AI 重复生成垃圾数据」的规模化顾虑", "s": 9.8, "c": TEAL, "b": True}]], color=TEAL)
card(s, 6.78, 1.30, 6.0, 2.0, "17 自动执行 · Canary 门控", "auto-execute with canary gating", [
    [{"t": "先执行 1 例金丝雀验证环境与登录，通过后放量全量", "s": 9.8, "c": GRAY}],
    [{"t": "避免环境故障污染整批结果（真实踩坑后固化的机制）", "s": 9.8, "c": GRAY}],
    [{"t": "结果回写平台，步骤级截图与解码证据留档", "s": 9.8, "c": TEAL, "b": True}]], color=TEAL)
card(s, 0.55, 3.48, 6.0, 1.45, "失败即解码 · Decode-First Triage", "every failure is decodable evidence", [
    [{"t": "失败步骤的 ActualResult 是 base64 JSON：error + 运行时 intent_hint", "s": 9.8, "c": GRAY}],
    [{"t": "自动解码 → 解析步骤文本 → 交叉核对标签 → 分类定级根因假设", "s": 9.8, "c": GRAY}],
    [{"t": "铁律：没有解码证据，不许提「加超时/加重试」", "s": 9.8, "c": TEAL, "b": True}]], color=TEAL)
card(s, 6.78, 3.48, 6.0, 1.45, "每日增量 · 常态化机制", "routine re-runs after changes", [
    [{"t": "系统迭代 → 重跑流水线 → 增量更新语义快照与基线", "s": 9.8, "c": GRAY}],
    [{"t": "Ontology 审计及时发现 UI 漂移，发布前回归验证", "s": 9.8, "c": GRAY}]], color=TEAL)
principle_banner(s, 5.14,
                 "固定的重跑节奏 —— 系统变更后触发即可",
                 "幂等导入 + Canary 门控 + 预检 Blocked 单列 + 五分类判决",
                 "资产越跑越准，指标真实可信，可审计可举证", h=0.92)
footer(s)

# ═══════════════════════ S10 · Five-category verdicts ═══════════════════════
s = new_slide()
header(s, "五分类判决：拒绝二元 pass/fail 的粗糙口径", "Five-Category Verdicts: Audit-Grade, Not Binary", TEAL)
cats = [
    ("功能通过", "functional_pass", GREEN, GREEN_BG, "业务动作真实执行并验证通过"),
    ("权限墙成立", "wall_held", NAVY, NAVY_BG, "被 RBAC 正确拦截 = 权限防护验证通过，不是失败"),
    ("环境阻塞", "blocked", AMBER, AMBER_BG, "环境 / 数据不可用，进入修复环，不计入失败率"),
    ("空洞通过", "vacuous_pass", RED, RED_BG, "表面通过但无实质断言 —— 识别假阳性通过"),
    ("其他", "other", GRAY3, BG, "无法归类的长尾，人工复核"),
]
xx = 0.55
for cn, en, c, bgc, d in cats:
    add_box(s, xx, 1.32, 2.38, 1.75, fill=bgc, line=BORDER, radius=0.09)
    add_box(s, xx, 1.32, 2.38, 0.07, fill=c, shape=MSO_SHAPE.RECTANGLE)
    add_text(s, xx + 0.16, 1.50, 2.1, 0.32, [P({"t": cn, "s": 13, "c": INK, "b": True})])
    add_text(s, xx + 0.16, 1.84, 2.1, 0.28, [P({"t": en, "s": 9, "c": c, "b": True, "mono": True})])
    add_text(s, xx + 0.16, 2.14, 2.1, 0.85, [P({"t": d, "s": 9, "c": GRAY})])
    xx += 2.47
add_box(s, 0.55, 3.36, 12.23, 1.72, fill=CARD, line=BORDER, radius=0.08)
add_text(s, 0.85, 3.50, 11.7, 0.32, [P({"t": "同一套执行、两个诚实口径（DealForce 参考运行，203 例）", "s": 12.5, "c": INK, "b": True},
                                        {"t": "  One execution, two honest numbers", "s": 9.5, "c": GRAY3})])
add_text(s, 0.85, 3.88, 5.7, 1.1, [
    P({"t": "98.52%", "s": 26, "c": GREEN, "b": True}),
    P({"t": "平台套件通过率：200 / 203 执行成功（权限墙正确拦截计入通过）", "s": 9.8, "c": GRAY}, after=0)])
add_text(s, 6.85, 3.88, 5.7, 1.1, [
    P({"t": "50.25%", "s": 26, "c": NAVY, "b": True}),
    P({"t": "纯功能通过率：102 / 203（46 例权限墙用例单列复核）", "s": 9.8, "c": GRAY}, after=0)])
add_box(s, 0.55, 5.28, 12.23, 0.86, fill=NAVY, radius=0.10)
add_text(s, 0.85, 5.40, 11.7, 0.64, [
    P({"t": "二元工具把「权限正确拦截」记成失败 → 大量假失败、假通过混杂。五分类让每个结果都有业务含义，满足合规追溯。", "s": 11.5, "c": WHITE, "b": True}),
    P({"t": "Binary tools miscode RBAC blocks as failures. Verdicts give every outcome business meaning.", "s": 9.5, "c": RGBColor(0xA9, 0xC4, 0xF2)})])
footer(s)

# ═══════════════════════ S11 · DealForce dashboard ═══════════════════════
s = new_slide()
header(s, "DealForce 参考运行：全部数字可现场溯源", "DealForce Reference Run: Every Number Traceable", NAVY)
nums = [
    ("233", "用例生成", "全部带意图脚本 · 0 拒绝", NAVY),
    ("234", "入库处理", "11 新增 / 222 更新 / 0 错误", NAVY),
    ("203", "用例执行", "平台参考运行", NAVY),
    ("98.52%", "平台套件通过率", "200 / 203（权限墙计入通过）", GREEN),
    ("45", "CQ 种子质检通过", "47 生成 → 100% 可执行率", MAGENTA),
    ("230/233", "dry-run 沙箱通过", "3 例 mock 拒绝 · 熔断器待命", AMBER),
    ("0.0%", "Ontology UI 漂移率", "确认元素 101 / 101", MAGENTA),
    ("5类", "执行判决分类", "功能 / 权限墙 / 阻塞 / 空洞 / 其他", TEAL),
]
xx, yy = 0.55, 1.35
for i, (n, t, d, c) in enumerate(nums):
    if i == 4:
        xx, yy = 0.55, 3.30
    add_box(s, xx, yy, 3.02, 1.78, fill=CARD, line=BORDER, radius=0.08)
    add_box(s, xx, yy, 3.02, 0.07, fill=c, shape=MSO_SHAPE.RECTANGLE)
    add_text(s, xx + 0.2, yy + 0.22, 2.7, 0.6, [P({"t": n, "s": 27, "c": c, "b": True})])
    add_text(s, xx + 0.2, yy + 0.86, 2.7, 0.3, [P({"t": t, "s": 11.5, "c": INK, "b": True})])
    add_text(s, xx + 0.2, yy + 1.18, 2.7, 0.5, [P({"t": d, "s": 9, "c": GRAY})])
    xx += 3.11
add_text(s, 0.55, 5.35, 12.2, 0.35, [
    P({"t": "数据来源：stage_funnel / case_import_report / ontology_freshness_report / suite_final_ledger / fetch_platform_execution —— 演示时可逐项点开原始 JSON。", "s": 9.5, "c": GRAY3})])
add_box(s, 0.55, 5.75, 12.23, 0.80, fill=TEAL_BG, radius=0.09)
add_text(s, 0.85, 5.87, 11.7, 0.56, [
    P({"t": "成功指标是业务价值：变更回归耗时下降、线上故障减少、业务知识留存 —— 而不是「生成了多少条用例」。", "s": 12, "c": TEAL, "b": True})])
footer(s)

# ═══════════════════════ S12 · Roadmap ═══════════════════════
s = new_slide()
header(s, "实施路线：分阶段、不承诺一次性全量", "Rollout: Phased, Prioritized, No Big-Bang", NAVY)
phases12 = [
    ("阶段一 · POC 试点", "1-2 个月 · 3-5 套系统", NAVY, [
        "挑选无文档、在线运行、有真实变更需求的存量系统",
        "部署完整 Source-to-Database 流水线全链路",
        "客户专家审核 CQ / 能力缺口 / 候选用例",
        "产出：可执行基线 + 漏斗指标 + 适配性结论"]),
    ("阶段二 · 规模化推广", "3-6 个月 · 分批接入", MAGENTA, [
        "基于 POC 制定接入筛选标准，分批接入核心系统",
        "常态化机制：变更后重跑流水线，幂等增量更新",
        "基线回归嵌入版本发布流程",
        "沉淀内部操作规范：如何解读 CQ / 缺口 / 漂移报告"]),
    ("阶段三 · 持续治理", "长期运营 · 风险梯队", TEAL, [
        "按风险梯队分批覆盖剩余几百套系统",
        "定期本体新鲜度审计，持续发现 UI 漂移",
        "基线 / CQ / 语义快照作为组织资产留存",
        "支撑知识传承与合规审计举证"]),
]
xx = 0.55
for t, sub, c, items in phases12:
    add_box(s, xx, 1.32, 4.0, 3.55, fill=CARD, line=BORDER, radius=0.08)
    add_box(s, xx, 1.32, 4.0, 0.62, fill=c, radius=0.10)
    add_text(s, xx + 0.2, 1.40, 3.6, 0.3, [P({"t": t, "s": 13, "c": WHITE, "b": True})])
    add_text(s, xx + 0.2, 1.66, 3.6, 0.26, [P({"t": sub, "s": 9.5, "c": WHITE})])
    add_text(s, xx + 0.2, 2.10, 3.6, 2.7, [P({"t": "· " + it, "s": 9.8, "c": GRAY}, after=5) for it in items])
    xx += 4.11
add_box(s, 0.55, 5.12, 12.23, 0.92, fill=NAVY_BG, radius=0.09)
add_text(s, 0.85, 5.24, 11.7, 0.68, [
    P({"t": "人 + AI 流水线协同：流水线负责扫描 / 建模 / 生成 / 过滤；客户团队负责业务校验、确认 CQ、审核最终基线 —— 不替代团队，放大团队。", "s": 11.5, "c": NAVY, "b": True}),
    P({"t": "AI pipeline does the heavy lifting; your experts keep the business judgment.", "s": 9.5, "c": GRAY3})])
footer(s)

# ═══════════════════════ S13 · Commitments & collaboration (GIVE-first) ═══════════════════════
s = new_slide()
header(s, "我们的承诺与协作模式", "Our Commitments & How We Work Together", TEAL)
commits = [
    ("承诺 · 诚实口径分层", "平台通过率与纯功能通过率分开呈现；权限墙、阻塞、空洞通过单独统计，绝不混淆数字", TEAL),
    ("承诺 · 审计级可溯源", "每个指标可现场点开原始 JSON；候选资产与最终基线标识分明，步骤截图全量留档", TEAL),
    ("承诺 · 漂移透明", "Ontology 审计主动报告 UI 漂移与能力缺口，绝不静默失败；漂移映射规则全量复用", TEAL),
    ("您提供 · 仅两项输入", "源码访问 + 测试账号 —— 试点选型时确认即可，无需历史文档、无需历史用例", NAVY),
    ("协作 · 专家保留业务判断", "CQ 确认、能力缺口评估、最终基线定版由客户专家审核签认 —— AI 干重活，专家做决策", NAVY),
    ("节奏 · 分批推进", "按风险梯队分批覆盖 300-400 套系统；先高影响、高频变更系统，每批都有可验证产出", NAVY),
]
xx, yy = 0.55, 1.35
for i, (t, d, c) in enumerate(commits):
    if i == 3:
        xx, yy = 6.78, 1.35
    add_box(s, xx, yy, 6.0, 1.42, fill=CARD, line=BORDER, radius=0.08)
    add_box(s, xx, yy, 0.07, 1.42, fill=c, shape=MSO_SHAPE.RECTANGLE)
    add_text(s, xx + 0.24, yy + 0.14, 5.6, 0.32, [P({"t": t, "s": 12, "c": INK, "b": True})])
    add_text(s, xx + 0.24, yy + 0.50, 5.6, 0.85, [P({"t": d, "s": 9.8, "c": GRAY})])
    yy += 1.56
add_box(s, 0.55, 6.10, 12.23, 0.80, fill=TEAL_BG, radius=0.09)
add_text(s, 0.85, 6.24, 11.7, 0.56, [
    P({"t": "清晰的承诺 + 清晰的分工 —— 让 AI 测试在可预期的轨道上落地，每一步都有据可查。", "s": 11.5, "c": TEAL, "b": True})])
footer(s)

# ═══════════════════════ S14 · Live demo menu + next steps ═══════════════════════
s = new_slide(NAVY)
add_box(s, 0, 0, EMU_W, EMU_H, fill=NAVY, shape=MSO_SHAPE.RECTANGLE)
add_box(s, 0.55, 0.42, 0.09, 0.62, fill=MAGENTA, shape=MSO_SHAPE.RECTANGLE)
add_text(s, 0.78, 0.36, 11.9, 0.5, [P({"t": "现场演示 Live Demo —— 平台真实系统，非原型", "s": 21, "c": WHITE, "b": True})])
add_text(s, 0.78, 0.78, 11.9, 0.3, [P({"t": "Everything below is the production platform running the DealForce baseline", "s": 11.5, "c": RGBColor(0xA9, 0xC4, 0xF2)})])
demos = [
    ("D1", "项目全景看板", "漏斗 / 生命周期 / Ontology 使用一页尽览 —— 管理层视角的全链路质量", "/project-overview"),
    ("D2", "测试基线浏览", "用例库 + IntentHints 覆盖率 + Drift Reason 列 —— 基线是带业务语义的资产", "/library"),
    ("D3", "套件执行详情", "步骤级 run result 与截图留档 —— 每一步可回放、可举证", "/suite"),
    ("D4", "失败根因解码", "失败用例 AI Analysis：解码 ActualResult → intent_hint → 分类定级 —— 失败是证据不是红字", "AI Analysis 弹窗"),
    ("D5", "漂移与自愈", "Ontology 审计报告（drift 0.0%）+ element_remap 映射 + 'Search RFP' 真实自愈故事", "ontology_freshness_report"),
    ("D6", "五分类判决台账", "wall_held / blocked / vacuous_pass 判决明细 —— 合规举证粒度", "suite_final_ledger"),
]
yy = 1.35
for d, t, desc, where in demos:
    add_box(s, 0.55, yy, 12.23, 0.78, fill=RGBColor(0x0A, 0x40, 0xA8), radius=0.09)
    add_text(s, 0.85, yy + 0.10, 0.62, 0.4, [P({"t": d, "s": 15, "c": MAGENTA, "b": True})])
    add_text(s, 1.55, yy + 0.09, 3.1, 0.35, [P({"t": t, "s": 12.5, "c": WHITE, "b": True})])
    add_text(s, 1.55, yy + 0.42, 3.1, 0.3, [P({"t": where, "s": 8.5, "c": RGBColor(0x8F, 0xAA, 0xE0), "mono": True})])
    add_text(s, 4.85, yy + 0.10, 7.7, 0.62, [P({"t": desc, "s": 10.5, "c": RGBColor(0xD5, 0xE0, 0xF8)})], anchor=MSO_ANCHOR.MIDDLE)
    yy += 0.88
add_text(s, 0.55, 6.80, 12.2, 0.5, [
    P({"t": "下一步议题：① 哪 3-5 套系统进入 POC？② POC 验收标准如何定义？③ 源码与测试账号何时就位？④ CQ / 基线定版由谁审核？⑤ 回归如何嵌入发布流程？", "s": 10.5, "c": WHITE})])

out = Path(r"d:\EDGE\AI\codenew\CN_Digital_AITesting_MCPPlaywrightCMP\docs\Testing-Co-Worker-Ecolab-Solution.pptx")
prs.save(out)
print(f"saved: {out}")
print(f"slides: {len(prs.slides._sldIdLst)}")
