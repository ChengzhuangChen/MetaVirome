"""Keep the unified installation manual complete, consistent and navigable."""

from pathlib import Path
import re
import unicodedata
import unittest
from urllib.parse import unquote


ROOT = Path(__file__).resolve().parents[1]
GUIDES = (
    "README.md",
    "README.zh-CN.md",
    "docs/INSTALL.md",
    "docs/INSTALL.zh-CN.md",
    "databases/README.md",
    "environments/README.md",
    "examples/README.md",
    "MetaVirome/README.md",
)
TRADITIONAL_GUIDES = tuple(
    p.relative_to(ROOT).as_posix()
    for directory in (".", "docs", "MetaVirome", "examples", "databases", "environments")
    for p in (ROOT / directory).glob("**/*.zh-TW.md" if directory == "MetaVirome" else "*.zh-TW.md")
)
RETIRED_GUIDES = (
    "docs/INSTALL_ADVANCED.md",
    "databases/ADVANCED.md",
    "databases/TAX_DB_BUILD.md",
)


def heading_anchors(content):
    """Collect explicit anchors and GitHub heading IDs outside code fences."""
    anchors = set()
    counts = {}
    in_fence = False
    for line in content.splitlines():
        if line.startswith("```"):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        anchors.update(re.findall(r'<a name="([^"]+)"></a>', line))
        match = re.match(r"^#{1,6} (.+?)\s*#*\s*$", line)
        if not match:
            continue
        title = match.group(1).lower().replace("`", "")
        slug = "".join(
            char for char in title
            if char in "-_" or char.isspace()
            or unicodedata.category(char)[0] in "LMN"
        ).replace(" ", "-")
        count = counts.get(slug, 0)
        counts[slug] = count + 1
        anchors.add(f"{slug}-{count}" if count else slug)
    return anchors


class InstallationDocumentationTests(unittest.TestCase):
    def test_installation_routes_and_inventory(self):
        english = (ROOT / "docs/INSTALL.md").read_text(encoding="utf-8")
        chinese = (ROOT / "docs/INSTALL.zh-CN.md").read_text(encoding="utf-8")
        self.assertIn("[简体中文](INSTALL.zh-CN.md)", english)
        self.assertIn("[English](INSTALL.md)", chinese)
        self.assertIn("[Installation guide](docs/INSTALL.md)", (ROOT / "README.md").read_text(encoding="utf-8"))
        traditional = (ROOT / "docs/INSTALL.zh-TW.md").read_text(encoding="utf-8")
        for guide in (english, chinese):
            self.assertIn("[繁體中文](INSTALL.zh-TW.md)", guide)
        for guide in (english, chinese, traditional):
            for path in (ROOT / "environments").glob("*.yml"):
                self.assertIn(f"../environments/{path.name}", guide)
            for marker in (
                'bash install.sh --prefix "$PREFIX"', 'source "$PREFIX/activate_metavirome.sh"',
                "DEPLOYMENT_STATUS=VALIDATED", "MetaVirome download --plan",
                "DATABASE_INSTALL_STATUS=VALIDATED", "DATABASE_VALIDATION_STATUS=VALIDATED",
                "vConTACT3_db", "METAVIROME_IPHOP_DB_ARCHIVE", "DRAM_INCLUDE_UNIREF",
                "Tax_db_manifest.json", "#SBATCH", "--with-mags", "--profile all",
            ):
                self.assertIn(marker, guide)
        self.assertIn("## Recovery", english)
        self.assertIn("## Storage and time", english)

    def test_quick_install_steps_match_across_languages(self):
        for suffix in (".md", ".zh-CN.md", ".zh-TW.md"):
            readme = (ROOT / ("README" + suffix)).read_text(encoding="utf-8")
            guide = (ROOT / "docs" / ("INSTALL" + suffix)).read_text(encoding="utf-8")
            for text in (readme, guide):
                check = text.index('bash install.sh --prefix "$PREFIX" --stage preflight')
                install = text.index('bash install.sh --prefix "$PREFIX"\n', check)
                self.assertIn("DEPLOYMENT_STATUS=PREFLIGHT_OK", text[check:install])
                activate = text.index('source "$PREFIX/activate_metavirome.sh"', install)
                self.assertIn("DEPLOYMENT_STATUS=VALIDATED", text[install:activate])
            self.assertIn('bash install.sh --prefix "$PREFIX" --stage core', guide)
            self.assertIn('bash environments/install_environments.sh "$ENV_ROOT" MetaVirome --skip-existing', guide)

    def test_traditional_guides_cover_modules_and_preserve_commands(self):
        def commands(text):
            blocks = re.findall(r"```(?:bash|sh)\n(.*?)```", text, flags=re.S)
            return [line.split(" #")[0].strip() for block in blocks
                    for line in block.splitlines() if not line.lstrip().startswith("#")]

        for path in (ROOT / "MetaVirome").glob("*/README.md"):
            self.assertTrue(path.with_name("README.zh-TW.md").is_file(), path)
        for name in ("README.md", "README.zh-CN.md"):
            self.assertIn('href="README.zh-TW.md"', (ROOT / name).read_text(encoding="utf-8"))
        for name in TRADITIONAL_GUIDES:
            original = name.replace(".zh-TW.md", ".md")
            if original in ("README.md", "docs/INSTALL.md"):
                original = original.replace(".md", ".zh-CN.md")
            source = (ROOT / original).read_text(encoding="utf-8")
            self.assertIn(Path(name).name, source, name)
            self.assertEqual(commands(source), commands((ROOT / name).read_text(encoding="utf-8")), name)

    def test_tax_database_guide_uses_download_sources_not_archive_import_steps(self):
        content = (ROOT / "docs/INSTALL.zh-CN.md").read_text(encoding="utf-8")
        self.assertNotIn("### 可选：导入已有冻结数据库", content)
        self.assertNotIn("如果已有可用的 Tax_db", content)
        self.assertNotIn("export METAVIROME_TAX_DB_ARCHIVE=", content)
        self.assertIn("[下载来源配置](../databases/tax_sources.json)", content)
        self.assertIn("无需提前准备已有 Tax_db 或手动打包导入", content)

    def test_installation_guide_uses_current_project_environment_files(self):
        content = (ROOT / "docs/INSTALL.zh-CN.md").read_text(encoding="utf-8")
        self.assertNotIn("viwrap", content.lower())
        self.assertIn("## 环境清单与 YAML 文件", content)
        for name in ("INSTALL.md", "INSTALL.zh-CN.md", "INSTALL.zh-TW.md"):
            guide = (ROOT / "docs" / name).read_text(encoding="utf-8")
            for private_name in ("miniforge__", "vcontact3_nobuild.yaml"):
                self.assertNotIn(private_name, guide, name)

    def test_all_local_document_links_and_anchors_resolve(self):
        for name in GUIDES + TRADITIONAL_GUIDES:
            path = ROOT / name
            content = path.read_text(encoding="utf-8")
            self.assertEqual(content.count("```") % 2, 0, name)
            for target in re.findall(r"\]\(([^)]+)\)", content):
                if "://" in target or target.startswith("mailto:"):
                    continue
                relative, _, fragment = unquote(target).partition("#")
                linked = path.parent / relative if relative else path
                self.assertTrue(linked.exists(), f"{name}: broken link {target}")
                if fragment and linked.suffix == ".md":
                    self.assertIn(
                        fragment,
                        heading_anchors(linked.read_text(encoding="utf-8")),
                        f"{name}: broken heading {target}",
                    )

    def test_recommended_path_defines_independent_installation_roots(self):
        content = (ROOT / "docs/INSTALL.zh-CN.md").read_text(encoding="utf-8")
        self.assertIn('ENV_ROOT="/path/to/MetaVirome_conda_environments"', content)
        self.assertIn('DB_ROOT="/path/to/MetaVirome_db"', content)
        self.assertIn("同一磁盘", content)
        self.assertIn('MetaVirome set_up_env --conda_env_dir "$ENV_ROOT"', content)
        self.assertIn('MetaVirome download --db_dir "$DB_ROOT" --conda_env_dir "$ENV_ROOT"', content)
        self.assertIn("DATABASE_INSTALL_STATUS=VALIDATED", content)
        self.assertIn("19 个环境", content)
        for forbidden_path in ("/fastdisk", "/largedisk"):
            self.assertNotIn(forbidden_path, content)

    def test_workflow_diagram_shows_separate_paths_and_recovery(self):
        content = (ROOT / "docs/INSTALL.zh-CN.md").read_text(encoding="utf-8")
        self.assertIn("```mermaid", content)
        self.assertIn("flowchart TD", content)
        self.assertIn("ENV_ROOT：", content)
        self.assertIn("DB_ROOT：", content)
        self.assertIn("D --> G", content)
        self.assertIn("F --> G", content)
        self.assertIn("K --> G", content)
        self.assertIn("文字版", content)
        self.assertIn("```mermaid", (ROOT / "README.md").read_text(encoding="utf-8"))

    def test_chinese_manual_retains_installation_and_recovery_details(self):
        content = (ROOT / "docs/INSTALL.zh-CN.md").read_text(encoding="utf-8")
        for detail in (
            "## Step 1：", "## Step 2：", "## Step 3：", "## Step 4：",
            "## 空间和时间估算", "## 故障恢复",
            "## Slurm 数据库准备示例", "## 分批准备与本地输入",
            "## 维护者：参考数据的构建、迁移与发布",
            "--profile main-run", "--with-mags", "--check-only", "--plan",
            "DRAM_INCLUDE_UNIREF", "METAVIROME_PHABOX_DB_ARCHIVE",
            "VOG_marker_table.txt", "Tax_db_manifest.json",
            "Virome-GTDB-Tk.yml", "Virome-iPHoP",
        ):
            self.assertIn(detail, content)
        for name in RETIRED_GUIDES:
            self.assertFalse((ROOT / name).exists(), name)
        for name in GUIDES:
            text = (ROOT / name).read_text(encoding="utf-8")
            for retired in RETIRED_GUIDES:
                self.assertNotIn(Path(retired).name, text, name)

    def test_directory_readmes_link_both_languages(self):
        for name in ("databases/README.md", "environments/README.md"):
            content = (ROOT / name).read_text(encoding="utf-8")
            self.assertIn("../docs/INSTALL.md", content)
            self.assertIn("../docs/INSTALL.zh-CN.md", content)
            self.assertNotIn("```bash", content)
        content = (ROOT / "databases/README.md").read_text(encoding="utf-8")
        self.assertIn("空间和时间估算", content)
        self.assertNotIn("--tax-archive", content)
        self.assertNotIn("export METAVIROME_TAX", content)


if __name__ == "__main__":
    unittest.main()
