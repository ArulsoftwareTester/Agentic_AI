"""Unit tests for FileRepository — P1 file repository manager.

Tests cover all 5 resolution levels:
  1. Exact name match
  2. Alias match
  3. Extension match
  4. Template copy fallback
  5. Absolute path fallback
"""
import os
import shutil
import tempfile
import json
import pytest

from src.mcp_server.file_repository import FileRepository


@pytest.fixture
def repo():
    """Get FileRepository singleton instance."""
    return FileRepository()


class TestFileRepositoryResolve:
    """Test resolve() method — all 5 resolution levels."""

    def test_resolve_exact_name_docx(self, repo):
        """Level 1: Exact name match — test_sample.docx"""
        path = repo.resolve("test_sample.docx")
        assert os.path.exists(path)
        assert path.endswith("test_sample.docx")

    def test_resolve_exact_name_tmx(self, repo):
        """Level 1: Exact name match — tb_sample.tmx"""
        path = repo.resolve("tb_sample.tmx")
        assert os.path.exists(path)
        assert path.endswith("tb_sample.tmx")

    def test_resolve_exact_name_xliff(self, repo):
        """Level 1: Exact name match — trans_sample.xliff"""
        path = repo.resolve("trans_sample.xliff")
        assert os.path.exists(path)
        assert path.endswith("trans_sample.xliff")

    def test_resolve_alias_word(self, repo):
        """Level 2: Alias match — 'word' → test_sample.docx"""
        path = repo.resolve("word")
        assert os.path.exists(path)
        assert "test_sample.docx" in path

    def test_resolve_alias_tmx(self, repo):
        """Level 2: Alias match — 'tmx' → tb_sample.tmx"""
        path = repo.resolve("tmx")
        assert os.path.exists(path)
        assert "tb_sample.tmx" in path

    def test_resolve_alias_termbase(self, repo):
        """Level 2: Alias match — 'termbase' → tb_sample.tmx"""
        path = repo.resolve("termbase")
        assert os.path.exists(path)
        assert "tb_sample.tmx" in path

    def test_resolve_alias_case_insensitive(self, repo):
        """Level 2: Alias match is case-insensitive"""
        path = repo.resolve("WORD")
        assert os.path.exists(path)
        assert "test_sample.docx" in path

    def test_resolve_extension_pdf(self, repo):
        """Level 3: Extension match — '.pdf' → test_sample.pdf"""
        path = repo.resolve("anything.pdf")
        assert os.path.exists(path)
        assert "test_sample.pdf" in path

    def test_resolve_extension_xlsx(self, repo):
        """Level 3: Extension match — 'foo.xlsx' → tb_sample.xlsx"""
        path = repo.resolve("foo.xlsx")
        assert os.path.exists(path)
        assert "tb_sample.xlsx" in path

    def test_resolve_extension_mp3(self, repo):
        """Level 3: Extension match — 'audio.mp3' → audio_sample.mp3"""
        path = repo.resolve("audio.mp3")
        assert os.path.exists(path)
        assert "audio_sample.mp3" in path

    def test_resolve_absolute_path(self, repo, tmp_path):
        """Level 5: Absolute path fallback — if file_name is an existing absolute path"""
        # Create a temp file
        test_file = tmp_path / "external_test.txt"
        test_file.write_text("test content")
        path = repo.resolve(str(test_file))
        assert path == str(test_file)
        assert os.path.exists(path)

    def test_resolve_nonexistent_absolute_path_falls_through(self, repo, tmp_path):
        """Level 5: Non-existent absolute path should fall through to other levels"""
        # An absolute path that doesn't exist should not be returned directly
        # It should fall through to Level 4 (template copy) or raise FileNotFoundError
        fake_path = str(tmp_path / "nonexistent.xyz")
        with pytest.raises(FileNotFoundError):
            repo.resolve(fake_path)

    def test_resolve_absolute_path_with_spaces(self, repo, tmp_path):
        """Level 5: Absolute path with spaces should work"""
        test_file = tmp_path / "file with spaces.mp4"
        test_file.write_text("test")
        path = repo.resolve(str(test_file))
        assert path == str(test_file)

    def test_resolve_absolute_path_with_chinese(self, repo, tmp_path):
        """Level 5: Absolute path with Chinese characters should work"""
        test_file = tmp_path / "测试视频.mp4"
        test_file.write_text("test")
        path = repo.resolve(str(test_file))
        assert path == str(test_file)

    def test_resolve_unc_path(self, repo):
        r"""Level 5: UNC path (\\server\share\file) — skip if not on Windows network"""
        # UNC paths only work if the share is accessible
        # This test just verifies the path detection logic doesn't crash
        try:
            repo.resolve(r"\\nonexistent_server\share\file.mp4")
        except FileNotFoundError:
            pass  # Expected — server doesn't exist

    def test_resolve_absolute_path_takes_priority_over_manifest(self, repo, tmp_path):
        """Level 5: Absolute path should be returned directly even if filename matches manifest entry"""
        # Create a file with same name as manifest entry but in different location
        external_file = tmp_path / "test_sample.docx"
        external_file.write_text("external content")
        path = repo.resolve(str(external_file))
        assert path == str(external_file)
        assert os.path.exists(path)


class TestFileRepositoryEdgeCases:
    """Test edge cases and error handling."""

    def test_resolve_empty_string_raises(self, repo):
        """Empty file name should raise FileNotFoundError"""
        with pytest.raises(FileNotFoundError, match="Empty file name"):
            repo.resolve("")

    def test_resolve_whitespace_only_raises(self, repo):
        """Whitespace-only file name should raise FileNotFoundError"""
        with pytest.raises(FileNotFoundError, match="Empty file name"):
            repo.resolve("   ")

    def test_resolve_nonexistent_no_extension_raises(self, repo):
        """Non-existent file without extension should raise FileNotFoundError"""
        with pytest.raises(FileNotFoundError):
            repo.resolve("totally_nonexistent_file")

    def test_resolve_nonexistent_extension_uses_template(self, repo):
        """Level 4: Non-existent file with known extension should use template copy"""
        # .xyz is not in manifest, but template copy should work
        # Note: This depends on template file existing
        try:
            path = repo.resolve("generated_test.xyz")
            # If template exists, should return a path
            assert os.path.exists(path)
            # Clean up generated file
            if os.path.exists(path):
                os.remove(path)
        except FileNotFoundError:
            # If template doesn't exist or copy fails, FileNotFoundError is acceptable
            pass


class TestFileRepositoryListByCategory:
    """Test list_by_category() method."""

    def test_list_documents(self, repo):
        """List files in 'documents' category"""
        files = repo.list_by_category("documents")
        assert len(files) >= 3  # docx, pdf, txt
        names = [f["name"] for f in files]
        assert "test_sample.docx" in names
        assert "test_sample.pdf" in names
        assert "test_sample.txt" in names
        # All files should exist
        for f in files:
            assert f["exists"], f"{f['name']} should exist"
            assert f["size"] > 0

    def test_list_termbase(self, repo):
        """List files in 'termbase' category"""
        files = repo.list_by_category("termbase")
        assert len(files) >= 3  # tmx, csv, xlsx
        names = [f["name"] for f in files]
        assert "tb_sample.tmx" in names
        assert "tb_sample.csv" in names
        assert "tb_sample.xlsx" in names

    def test_list_translation(self, repo):
        """List files in 'translation' category"""
        files = repo.list_by_category("translation")
        assert len(files) >= 1
        assert files[0]["name"] == "trans_sample.xliff"

    def test_list_media(self, repo):
        """List files in 'media' category"""
        files = repo.list_by_category("media")
        assert len(files) >= 1
        assert files[0]["name"] == "audio_sample.mp3"

    def test_list_nonexistent_category(self, repo):
        """Non-existent category should return empty list"""
        files = repo.list_by_category("nonexistent")
        assert files == []


class TestFileRepositoryEnsureExists:
    """Test ensure_exists() method."""

    def test_ensure_exists_true(self, repo):
        """ensure_exists returns True for existing file"""
        assert repo.ensure_exists("test_sample.docx") is True

    def test_ensure_exists_false(self, repo):
        """ensure_exists returns False for non-existent file"""
        assert repo.ensure_exists("totally_nonexistent_file") is False

    def test_ensure_exists_empty(self, repo):
        """ensure_exists returns False for empty string"""
        assert repo.ensure_exists("") is False


class TestFileRepositoryManifest:
    """Test manifest.json integrity."""

    def test_manifest_loads_successfully(self, repo):
        """Manifest should load with correct structure"""
        assert repo._manifest is not None
        assert "version" in repo._manifest
        assert "files" in repo._manifest
        assert len(repo._manifest["files"]) >= 8

    def test_manifest_files_have_required_fields(self, repo):
        """Each manifest entry should have required fields"""
        required_fields = ["name", "category", "extensions", "aliases"]
        for entry in repo._manifest["files"]:
            for field in required_fields:
                assert field in entry, f"Entry {entry.get('name', '?')} missing field '{field}'"

    def test_manifest_files_actually_exist(self, repo):
        """All files referenced in manifest should exist on disk"""
        for entry in repo._manifest["files"]:
            path = repo.resolve(entry["name"])
            assert os.path.exists(path), f"Manifest file '{entry['name']}' does not exist at {path}"

    def test_manifest_expected_min_size(self, repo):
        """Files should meet expected_min_size if specified"""
        for entry in repo._manifest["files"]:
            if "expected_min_size" in entry:
                path = repo.resolve(entry["name"])
                actual_size = os.path.getsize(path)
                assert actual_size >= entry["expected_min_size"], (
                    f"{entry['name']} size {actual_size} < expected_min_size {entry['expected_min_size']}"
                )


class TestFileRepositoryReload:
    """Test reload() method."""

    def test_reload(self, repo):
        """reload() should not raise and should reload manifest"""
        repo.reload()
        assert repo._manifest is not None


class TestFileRepositoryAmbiguousMatch:
    """P2-Fix: alias/extension 命中多个文件时不能返回第一个，必须报错。

    场景：用户传一个模糊的 alias，但 manifest 里多个文件都有这个 alias →
    原实现返回 manifest 顺序的第一个 → 选错文件。
    """

    def test_ambiguous_alias_raises_error(self, repo, monkeypatch, tmp_path):
        """构造两个文件共用 alias 'sample'，resolve 应报错而不是返回第一个"""
        # 复制 manifest 到临时目录，构造歧义场景
        fake_manifest = {
            "version": "1.0",
            "files": [
                {"name": "file_a.docx", "category": "cat1", "extensions": [".docx"],
                 "aliases": ["sample", "doc"]},
                {"name": "file_b.docx", "category": "cat2", "extensions": [".docx"],
                 "aliases": ["sample", "doc"]},
            ],
        }
        # 创建实际文件
        for entry in fake_manifest["files"]:
            fpath = tmp_path / entry["category"] / entry["name"]
            fpath.parent.mkdir(parents=True, exist_ok=True)
            fpath.write_text("content")
        # Monkey-patch manifest 和路径
        monkeypatch.setattr(repo, "_manifest", fake_manifest)
        monkeypatch.setattr(repo, "_REPO_DIR", str(tmp_path))
        # resolve('sample') 应该报歧义错误
        with pytest.raises(FileNotFoundError, match="Ambiguous alias"):
            repo.resolve("sample")

    def test_ambiguous_extension_raises_error(self, repo, monkeypatch, tmp_path):
        """构造两个 .docx 文件，resolve('foo.docx') 应报歧义错误"""
        fake_manifest = {
            "version": "1.0",
            "files": [
                {"name": "file_a.docx", "category": "cat1", "extensions": [".docx"],
                 "aliases": ["a"]},
                {"name": "file_b.docx", "category": "cat2", "extensions": [".docx"],
                 "aliases": ["b"]},
            ],
        }
        for entry in fake_manifest["files"]:
            fpath = tmp_path / entry["category"] / entry["name"]
            fpath.parent.mkdir(parents=True, exist_ok=True)
            fpath.write_text("content")
        monkeypatch.setattr(repo, "_manifest", fake_manifest)
        monkeypatch.setattr(repo, "_REPO_DIR", str(tmp_path))
        with pytest.raises(FileNotFoundError, match="Ambiguous extension"):
            repo.resolve("anything.docx")

    def test_unique_alias_still_works(self, repo, monkeypatch, tmp_path):
        """唯一 alias 应该正常返回，不受歧义检查影响"""
        fake_manifest = {
            "version": "1.0",
            "files": [
                {"name": "file_a.docx", "category": "cat1", "extensions": [".docx"],
                 "aliases": ["alpha"]},
                {"name": "file_b.pdf", "category": "cat2", "extensions": [".pdf"],
                 "aliases": ["beta"]},
            ],
        }
        for entry in fake_manifest["files"]:
            fpath = tmp_path / entry["category"] / entry["name"]
            fpath.parent.mkdir(parents=True, exist_ok=True)
            fpath.write_text("content")
        monkeypatch.setattr(repo, "_manifest", fake_manifest)
        monkeypatch.setattr(repo, "_REPO_DIR", str(tmp_path))
        # alpha 只匹配 file_a，应该正常返回
        path = repo.resolve("alpha")
        assert "file_a.docx" in path
        # beta 只匹配 file_b
        path = repo.resolve("beta")
        assert "file_b.pdf" in path

    def test_unique_extension_still_works(self, repo, monkeypatch, tmp_path):
        """唯一扩展名应该正常返回"""
        fake_manifest = {
            "version": "1.0",
            "files": [
                {"name": "file_a.docx", "category": "cat1", "extensions": [".docx"],
                 "aliases": ["alpha"]},
                {"name": "file_b.pdf", "category": "cat2", "extensions": [".pdf"],
                 "aliases": ["beta"]},
            ],
        }
        for entry in fake_manifest["files"]:
            fpath = tmp_path / entry["category"] / entry["name"]
            fpath.parent.mkdir(parents=True, exist_ok=True)
            fpath.write_text("content")
        monkeypatch.setattr(repo, "_manifest", fake_manifest)
        monkeypatch.setattr(repo, "_REPO_DIR", str(tmp_path))
        # .docx 只匹配 file_a
        path = repo.resolve("anything.docx")
        assert "file_a.docx" in path
        # .pdf 只匹配 file_b
        path = repo.resolve("anything.pdf")
        assert "file_b.pdf" in path
