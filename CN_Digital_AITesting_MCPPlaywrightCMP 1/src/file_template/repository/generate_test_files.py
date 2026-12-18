"""Generate minimal valid test files for the file repository.

Each file has minimal but valid content so backend validation won't reject it.
Run: python generate_test_files.py
"""
import os
import struct
import zipfile
from xml.etree import ElementTree as ET

BASE = os.path.join(os.path.dirname(__file__), "")
DOCS = os.path.join(BASE, "documents")
TERM = os.path.join(BASE, "termbase")
TRANS = os.path.join(BASE, "translation")
MEDIA = os.path.join(BASE, "media")

for d in (DOCS, TERM, TRANS, MEDIA):
    os.makedirs(d, exist_ok=True)


def write_docx(path):
    """Minimal valid .docx (Office Open XML) with one paragraph."""
    content_types = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/></Types>'
    rels = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/></Relationships>'
    document = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body><w:p><w:r><w:t>This is a test document for upload testing.</w:t></w:r></w:p></w:body></w:document>'
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", content_types)
        z.writestr("_rels/.rels", rels)
        z.writestr("word/document.xml", document)


def write_pdf(path):
    """Minimal valid PDF with one page."""
    # Minimal PDF structure
    pdf = b"%PDF-1.4\n"
    obj1 = b"1 0 obj\n<< /Type /Catalog /Pages 2 0 R >>\nendobj\n"
    obj2 = b"2 0 obj\n<< /Type /Pages /Kids [3 0 R] /Count 1 >>\nendobj\n"
    obj3 = b"3 0 obj\n<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>\nendobj\n"
    obj4 = b"4 0 obj\n<< /Length 44 >>\nstream\nBT /F1 12 Tf 100 700 Td (Test PDF for upload) Tj ET\nendstream\nendobj\n"
    obj5 = b"5 0 obj\n<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>\nendobj\n"
    body = obj1 + obj2 + obj3 + obj4 + obj5
    xref_offsets = []
    pos = len(pdf)
    for obj in (obj1, obj2, obj3, obj4, obj5):
        xref_offsets.append(pos)
        pos += len(obj)
    pdf += body
    xref_pos = len(pdf)
    pdf += b"xref\n0 6\n0000000000 65535 f \n"
    for off in xref_offsets:
        pdf += f"{off:010d} 00000 n \n".encode()
    pdf += b"trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n"
    pdf += str(xref_pos).encode()
    pdf += b"\n%%EOF"
    with open(path, "wb") as f:
        f.write(pdf)


def write_txt(path):
    """Plain text file."""
    with open(path, "w", encoding="utf-8") as f:
        f.write("This is a test text file for upload testing.\nIt contains multiple lines.\n")


def write_tmx(path):
    """Minimal valid TMX 1.4 file with one term pair."""
    tmx = '''<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE tmx SYSTEM "tmx14.dtd">
<tmx version="1.4">
  <header creationtool="testgen" creationtoolversion="1.0" segtype="sentence" o-tmf="plain" adminlang="en" srclang="en" datatype="plaintext"/>
  <body>
    <tu>
      <tuv xml:lang="en"><seg>hello</seg></tuv>
      <tuv xml:lang="zh"><seg>你好</seg></tuv>
    </tu>
    <tu>
      <tuv xml:lang="en"><seg>world</seg></tuv>
      <tuv xml:lang="zh"><seg>世界</seg></tuv>
    </tu>
  </body>
</tmx>'''
    with open(path, "w", encoding="utf-8") as f:
        f.write(tmx)


def write_csv(path):
    """CSV termbase file."""
    with open(path, "w", encoding="utf-8") as f:
        f.write("en,zh\n")
        f.write("hello,你好\n")
        f.write("world,世界\n")
        f.write("test,测试\n")


def write_xlsx(path):
    """Minimal valid .xlsx (Office Open XML Spreadsheet)."""
    content_types = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>'
    rels = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>'
    workbook = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets></workbook>'
    workbook_rels = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>'
    sheet = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>en</t></is></c><c r="B1" t="inlineStr"><is><t>zh</t></is></c></row><row r="2"><c r="A2" t="inlineStr"><is><t>hello</t></is></c><c r="B2" t="inlineStr"><is><t>你好</t></is></c></row></sheetData></worksheet>'
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", content_types)
        z.writestr("_rels/.rels", rels)
        z.writestr("xl/workbook.xml", workbook)
        z.writestr("xl/_rels/workbook.xml.rels", workbook_rels)
        z.writestr("xl/worksheets/sheet1.xml", sheet)


def write_xliff(path):
    """Minimal valid XLIFF 1.2 file."""
    xliff = '''<?xml version="1.0" encoding="UTF-8"?>
<xliff version="1.2" xmlns="urn:oasis:names:tc:xliff:document:1.2">
  <file source-language="en" target-language="zh" datatype="plaintext" original="test.txt">
    <body>
      <trans-unit id="1">
        <source>hello</source>
        <target>你好</target>
      </trans-unit>
      <trans-unit id="2">
        <source>world</source>
        <target>世界</target>
      </trans-unit>
    </body>
  </file>
</xliff>'''
    with open(path, "w", encoding="utf-8") as f:
        f.write(xliff)


def write_mp3(path):
    """Minimal valid MP3 file (silent frame)."""
    # MP3 frame header: 0xFFFB = MPEG1 Layer3, 128kbps, 44100Hz, stereo
    # Frame size for 128kbps@44100Hz = 417 bytes (with padding) or 418
    header = b"\xff\xfb\x90\x00"
    # Fill rest of frame with zeros (silent content)
    frame_data = header + b"\x00" * 413
    # Write multiple frames for a minimal but valid MP3
    with open(path, "wb") as f:
        # ID3v2 header (minimal)
        f.write(b"ID3\x03\x00\x00\x00\x00\x00\x00")
        # Several silent frames
        for _ in range(10):
            f.write(frame_data)


def main():
    files = [
        (os.path.join(DOCS, "test_sample.docx"), write_docx),
        (os.path.join(DOCS, "test_sample.pdf"), write_pdf),
        (os.path.join(DOCS, "test_sample.txt"), write_txt),
        (os.path.join(TERM, "tb_sample.tmx"), write_tmx),
        (os.path.join(TERM, "tb_sample.csv"), write_csv),
        (os.path.join(TERM, "tb_sample.xlsx"), write_xlsx),
        (os.path.join(TRANS, "trans_sample.xliff"), write_xliff),
        (os.path.join(MEDIA, "audio_sample.mp3"), write_mp3),
    ]
    for path, writer in files:
        writer(path)
        size = os.path.getsize(path)
        print(f"Generated: {os.path.basename(path)} ({size} bytes)")


if __name__ == "__main__":
    main()
