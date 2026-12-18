"""FileRepository — 文件仓库管理器

从 manifest.json 加载文件索引，支持多级解析：
  1. 精确匹配 manifest.files[].name
  2. 模糊匹配 aliases
  3. 按扩展名匹配（取该扩展名第一个文件）
  4. 兜底：从 template 复制并重命名为指定扩展名
  4b. 兜底 2 (Fix-H2)：按扩展名白名单程序化生成最小合法占位文件
  5. 绝对路径 fallback：如果 file_name 是已存在的绝对路径，直接返回
"""
import json
import os
import shutil
import logging
import zipfile

logger = logging.getLogger(__name__)


class FileRepository:
    """文件仓库管理器 — 从静态文件仓库解析上传文件路径"""

    # 仓库根目录（相对于本文件位置）
    _REPO_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "file_template", "repository")
    _TEMPLATE_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "file_template")
    _MANIFEST_PATH = os.path.join(_REPO_DIR, "manifest.json")

    _instance = None
    _manifest = None

    def __new__(cls):
        """单例模式 — manifest 只加载一次"""
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._load_manifest()
        return cls._instance

    def _load_manifest(self):
        """加载 manifest.json"""
        try:
            with open(self._MANIFEST_PATH, "r", encoding="utf-8") as f:
                self._manifest = json.load(f)
            logger.info(f"[FileRepository] manifest loaded: {len(self._manifest.get('files', []))} files")
        except Exception as e:
            logger.warning(f"[FileRepository] manifest load failed: {e}, using empty manifest")
            self._manifest = {"version": "1.0", "files": []}

    def resolve(self, file_name: str) -> str:
        """解析文件名 → 本地绝对路径

        解析顺序:
        1. 精确匹配 manifest.files[].name
        2. 模糊匹配 aliases
        3. 按扩展名匹配（取该扩展名第一个文件）
        4. 兜底：从 template 复制并重命名为指定扩展名
        5. 绝对路径 fallback：如果 file_name 是已存在的绝对路径，直接返回

        Raises:
            FileNotFoundError: 所有解析策略都失败
        """
        if not file_name or not str(file_name).strip():
            raise FileNotFoundError("Empty file name provided")

        file_name = str(file_name).strip()

        # Level 5: 绝对路径 fallback
        if os.path.isabs(file_name) and os.path.exists(file_name):
            logger.info(f"[FileRepository] resolved via absolute path: {file_name}")
            return file_name

        # Level 1: 精确匹配 name
        for entry in self._manifest.get("files", []):
            if entry.get("name") == file_name:
                path = os.path.join(self._REPO_DIR, entry.get("category", ""), entry["name"])
                if os.path.exists(path):
                    logger.info(f"[FileRepository] resolved via exact name: {file_name} → {path}")
                    return path

        # Level 2: 模糊匹配 aliases
        # P2-Fix: alias 命中多个时不能返回第一个，必须报错让调用方用精确文件名
        _alias_matches = []
        for entry in self._manifest.get("files", []):
            aliases = entry.get("aliases", [])
            if file_name.lower() in [a.lower() for a in aliases]:
                path = os.path.join(self._REPO_DIR, entry.get("category", ""), entry["name"])
                if os.path.exists(path):
                    _alias_matches.append((entry["name"], path))
        if len(_alias_matches) == 1:
            logger.info(f"[FileRepository] resolved via alias '{file_name}': → {_alias_matches[0][1]}")
            return _alias_matches[0][1]
        elif len(_alias_matches) > 1:
            _ambiguous = ", ".join([f"{n} ({p})" for n, p in _alias_matches])
            raise FileNotFoundError(
                f"Ambiguous alias '{file_name}' matches multiple files: {_ambiguous}. "
                f"Use exact file name instead."
            )

        # Level 3: 按扩展名匹配
        # P2-Fix: 同扩展名多个文件时不能返回第一个，必须报错
        _, ext = os.path.splitext(file_name)
        if ext:
            ext_lower = ext.lower()
            _ext_matches = []
            for entry in self._manifest.get("files", []):
                extensions = [e.lower() for e in entry.get("extensions", [])]
                if ext_lower in extensions:
                    path = os.path.join(self._REPO_DIR, entry.get("category", ""), entry["name"])
                    if os.path.exists(path):
                        _ext_matches.append((entry["name"], path))
            if len(_ext_matches) == 1:
                logger.info(f"[FileRepository] resolved via extension '{ext}': → {_ext_matches[0][1]}")
                return _ext_matches[0][1]
            elif len(_ext_matches) > 1:
                _ambiguous = ", ".join([n for n, _ in _ext_matches])
                raise FileNotFoundError(
                    f"Ambiguous extension '{ext}' matches multiple files: {_ambiguous}. "
                    f"Use exact file name instead."
                )

        # Level 4: 兜底 — 从 template 复制并重命名
        template_path = os.path.join(self._TEMPLATE_DIR, "template")
        if os.path.exists(template_path) and ext:
            target_path = os.path.join(self._TEMPLATE_DIR, f"generated_{file_name}")
            try:
                shutil.copy2(template_path, target_path)
                logger.info(f"[FileRepository] resolved via template copy: {file_name} → {target_path}")
                return target_path
            except Exception as e:
                logger.warning(f"[FileRepository] template copy failed: {e}")

        # Level 4b (Fix-H2): 占位文件生成 — template 缺失/复制失败时的最终兜底。
        # Evidence: batch 8b1c117c H-family (file upload) — fixture 文件与
        # file_template 仓库全缺，Level 1-4 全部落空 → FileNotFoundError →
        # 上传步骤失败。按扩展名白名单程序化生成最小合法文件。
        if ext:
            generated = self._generate_placeholder(file_name, ext)
            if generated:
                logger.info(f"[FileRepository] resolved via placeholder generation: {file_name} → {generated}")
                return generated

        raise FileNotFoundError(
            f"Cannot resolve file '{file_name}': not in manifest, no matching alias/extension, "
            f"template copy failed, extension '{ext}' not in placeholder whitelist"
        )

    # Fix-H2: 扩展名白名单 — 仅生成有把握做到"最小合法"的格式，
    # 其余扩展名诚实抛 FileNotFoundError（不凑通）。
    _PLACEHOLDER_TEXT_EXTS = {".txt", ".csv"}
    _PLACEHOLDER_EXTS = _PLACEHOLDER_TEXT_EXTS | {".tmx", ".pdf", ".xlsx", ".docx"}

    def _generate_placeholder(self, file_name: str, ext: str):
        """按扩展名白名单生成最小合法占位文件，返回路径；不在白名单返回 None。

        Fix-H2 (R6): H 族文件上传步骤的 fixture 文件与 file_template 仓库
        全缺时的最终兜底。生成的文件只需满足"目标页面可接收上传"，内容
        为合法的最小结构（xlsx/docx = 最小 OOXML zip；pdf = 最小 PDF；
        tmx = 合法 XML）。
        """
        ext_lower = ext.lower()
        if ext_lower not in self._PLACEHOLDER_EXTS:
            return None
        target_path = os.path.join(self._TEMPLATE_DIR, f"generated_{file_name}")
        try:
            if ext_lower in self._PLACEHOLDER_TEXT_EXTS:
                content = "placeholder file generated by FileRepository (Fix-H2)\n"
                with open(target_path, "w", encoding="utf-8") as f:
                    f.write(content)
            elif ext_lower == ".tmx":
                tmx_xml = (
                    '<?xml version="1.0" encoding="UTF-8"?>\n'
                    '<tmx version="1.4">'
                    '<header creationtool="FileRepository" segtype="phrase" '
                    'o-tmf="tmx" adminlang="en" srclang="en" datatype="plaintext"/>'
                    '<body><tu><tuv xml:lang="en"><seg>placeholder</seg></tuv></tu></body>'
                    '</tmx>'
                )
                with open(target_path, "w", encoding="utf-8") as f:
                    f.write(tmx_xml)
            elif ext_lower == ".pdf":
                with open(target_path, "wb") as f:
                    f.write(self._MINIMAL_PDF)
            elif ext_lower in (".xlsx", ".docx"):
                entries = (
                    self._MINIMAL_XLSX_ENTRIES if ext_lower == ".xlsx"
                    else self._MINIMAL_DOCX_ENTRIES
                )
                with zipfile.ZipFile(target_path, "w", zipfile.ZIP_DEFLATED) as zf:
                    for arcname, data in entries:
                        zf.writestr(arcname, data)
            else:
                return None
            return target_path
        except Exception as e:
            logger.warning(f"[FileRepository] placeholder generation failed for {file_name}: {e}")
            return None

    # 最小合法 PDF：单页空白，结构完整（header/obj/xref/trailer/EOF）
    _MINIMAL_PDF = (
        b"%PDF-1.4\n"
        b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
        b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n"
        b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] >>\nendobj\n"
        b"xref\n0 4\n0000000000 65535 f \n"
        b"0000000009 00000 n \n0000000058 00000 n \n0000000115 00000 n \n"
        b"trailer\n<< /Size 4 /Root 1 0 R >>\nstartxref\n190\n%%EOF\n"
    )

    # 最小合法 xlsx：5 个 OOXML entry（ContentTypes/rels/workbook/rels/sheet）
    _MINIMAL_XLSX_ENTRIES = (
        ("[Content_Types].xml",
         '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
         '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
         '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
         '<Default Extension="xml" ContentType="application/xml"/>'
         '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
         '<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
         "</Types>"),
        ("_rels/.rels",
         '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
         '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
         '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
         "</Relationships>"),
        ("xl/workbook.xml",
         '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
         '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
         'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
         '<sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets></workbook>'),
        ("xl/_rels/workbook.xml.rels",
         '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
         '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
         '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>'
         "</Relationships>"),
        ("xl/worksheets/sheet1.xml",
         '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
         '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
         "<sheetData/></worksheet>"),
    )

    # 最小合法 docx：3 个 OOXML entry
    _MINIMAL_DOCX_ENTRIES = (
        ("[Content_Types].xml",
         '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
         '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
         '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
         '<Default Extension="xml" ContentType="application/xml"/>'
         '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
         "</Types>"),
        ("_rels/.rels",
         '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
         '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
         '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
         "</Relationships>"),
        ("word/document.xml",
         '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
         '<document xmlns="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
         "<body><p><r><t>placeholder</t></r></p></body></document>"),
    )

    def list_by_category(self, category: str) -> list:
        """按类别列出文件"""
        result = []
        for entry in self._manifest.get("files", []):
            if entry.get("category") == category:
                path = os.path.join(self._REPO_DIR, category, entry["name"])
                result.append({
                    "name": entry["name"],
                    "path": path,
                    "exists": os.path.exists(path),
                    "size": os.path.getsize(path) if os.path.exists(path) else 0,
                })
        return result

    def ensure_exists(self, file_name: str) -> bool:
        """检查文件是否存在（通过 resolve 尝试解析）"""
        try:
            path = self.resolve(file_name)
            return os.path.exists(path)
        except FileNotFoundError:
            return False

    def reload(self):
        """重新加载 manifest（测试用）"""
        self._load_manifest()
