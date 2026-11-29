#!/usr/bin/env python3
"""检查静态文档的页面、资源、内部链接、锚点和搜索条目。"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
REQUIRED_PAGES = {
    "index.html",
    "getting-started.html",
    "keybindings.html",
    "safety.html",
    "architecture.html",
    "development.html",
}
EXTERNAL_SCHEMES = {"http", "https", "mailto", "tel"}
REQUIRED_IDS = {
    "main",
    "theme-toggle",
    "search-dialog",
    "search-input",
    "search-results",
    "search-close",
}
REQUIRED_ASSETS = {
    "assets/style.css",
    "assets/search-index.js",
    "assets/app.js",
}


class DocumentParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.ids: list[str] = []
        self.references: list[tuple[str, str]] = []
        self.has_main = False
        self.has_language = False
        self.has_search_trigger = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = dict(attrs)
        element_id = values.get("id")
        if element_id:
            self.ids.append(element_id)
        if tag == "main":
            self.has_main = True
        if "data-search-open" in values:
            self.has_search_trigger = True
        if tag == "html" and values.get("lang") == "zh-CN":
            self.has_language = True
        for attribute in ("href", "src"):
            value = values.get(attribute)
            if value:
                self.references.append((attribute, value))


def local_target(reference: str, source: Path) -> Path | None:
    parsed = urlsplit(reference)
    if parsed.scheme or parsed.netloc or reference.startswith("//"):
        return None
    path = unquote(parsed.path)
    if not path:
        return source
    return (source.parent / path).resolve()


def validate_search_index(errors: list[str]) -> None:
    index_path = DOCS / "assets" / "search-index.js"
    text = index_path.read_text(encoding="utf-8")
    entries = re.findall(r'url:\s*"([^"]+)"', text)
    if not entries:
        errors.append("搜索索引没有可用条目")
    for entry in entries:
        page, separator, anchor = entry.partition("#")
        target = DOCS / page
        if not target.is_file():
            errors.append(f"搜索索引指向不存在的页面: {entry}")
        elif separator:
            parser = DocumentParser()
            parser.feed(target.read_text(encoding="utf-8"))
            if anchor not in parser.ids:
                errors.append(f"搜索索引锚点不存在: {entry}")


def main() -> int:
    errors: list[str] = []
    pages = sorted(DOCS.glob("*.html"))
    found_pages = {page.name for page in pages}
    for missing in sorted(REQUIRED_PAGES - found_pages):
        errors.append(f"缺少文档页面: {missing}")

    parsed_pages: dict[Path, DocumentParser] = {}
    for page in pages:
        parser = DocumentParser()
        parser.feed(page.read_text(encoding="utf-8"))
        parsed_pages[page.resolve()] = parser
        if not parser.has_main:
            errors.append(f"页面缺少 main 元素: {page.relative_to(ROOT)}")
        if not parser.has_language:
            errors.append(f"页面缺少 lang=zh-CN: {page.relative_to(ROOT)}")
        if not parser.has_search_trigger:
            errors.append(f"页面缺少搜索入口: {page.name}")
        for element_id in sorted(REQUIRED_IDS - set(parser.ids)):
            errors.append(f"页面缺少交互元素: {page.name}#{element_id}")
        references = {reference for _, reference in parser.references}
        for asset in sorted(REQUIRED_ASSETS - references):
            errors.append(f"页面缺少资源引用: {page.name}: {asset}")
        seen: set[str] = set()
        for element_id in parser.ids:
            if element_id in seen:
                errors.append(f"页面锚点重复: {page.name}#{element_id}")
            seen.add(element_id)

        for attribute, reference in parser.references:
            parsed = urlsplit(reference)
            if parsed.scheme and parsed.scheme not in EXTERNAL_SCHEMES:
                errors.append(f"不支持的链接协议: {page.name}: {reference}")
            if reference.startswith("/"):
                errors.append(f"内部链接不能使用绝对路径: {page.name}: {reference}")
            target = local_target(reference, page)
            if target is None:
                continue
            if not target.exists():
                errors.append(f"链接目标不存在: {page.name}: {reference}")
                continue
            if target.suffix == ".html" and parsed.fragment:
                target_parser = parsed_pages.get(target)
                if target_parser is None:
                    target_parser = DocumentParser()
                    target_parser.feed(target.read_text(encoding="utf-8"))
                if parsed.fragment not in target_parser.ids:
                    errors.append(f"锚点不存在: {page.name}: {reference}")

    validate_search_index(errors)

    node = shutil.which("node")
    if node:
        for script in sorted((DOCS / "assets").glob("*.js")):
            result = subprocess.run(
                [node, "--check", str(script)],
                capture_output=True,
                text=True,
                check=False,
            )
            if result.returncode != 0:
                errors.append(f"JavaScript 语法错误: {script.name}\n{result.stderr.strip()}")

    if errors:
        print("文档检查失败:", file=sys.stderr)
        for error in errors:
            print(f"- {error}", file=sys.stderr)
        return 1

    syntax_note = "，JavaScript 语法通过" if node else ""
    file_count = sum(path.is_file() for path in DOCS.rglob("*"))
    print(f"文档检查通过：{len(pages)} 个页面，{file_count} 个文件{syntax_note}。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
