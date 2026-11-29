(() => {
  "use strict";

  const root = document.documentElement;
  const themeButton = document.getElementById("theme-toggle");
  const menuButton = document.getElementById("menu-toggle");
  const sidebar = document.getElementById("sidebar");
  const searchDialog = document.getElementById("search-dialog");
  const searchInput = document.getElementById("search-input");
  const searchResults = document.getElementById("search-results");
  const searchTriggers = document.querySelectorAll("[data-search-open]");
  let activeResult = -1;

  try {
    const savedTheme = localStorage.getItem("noedit-theme");
    if (savedTheme === "dark" || savedTheme === "light") {
      root.dataset.theme = savedTheme;
    }
  } catch (_) {
    // 隐私模式可能禁用存储；默认主题仍可正常工作。
  }

  function updateThemeButton() {
    const dark = root.dataset.theme === "dark";
    themeButton.setAttribute("aria-label", dark ? "切换到浅色主题" : "切换到深色主题");
    themeButton.setAttribute("title", dark ? "切换到浅色主题" : "切换到深色主题");
  }

  updateThemeButton();

  themeButton.addEventListener("click", () => {
    root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
    try {
      localStorage.setItem("noedit-theme", root.dataset.theme);
    } catch (_) {
      // 主题持久化不是必需功能。
    }
    updateThemeButton();
  });

  function closeMenu() {
    if (!sidebar || !menuButton) return;
    sidebar.classList.remove("open");
    menuButton.setAttribute("aria-expanded", "false");
    menuButton.setAttribute("aria-label", "打开文档导航");
  }

  if (sidebar && menuButton) {
    menuButton.addEventListener("click", () => {
      const open = sidebar.classList.toggle("open");
      menuButton.setAttribute("aria-expanded", String(open));
      menuButton.setAttribute("aria-label", open ? "关闭文档导航" : "打开文档导航");
    });
    sidebar.querySelectorAll("a").forEach((link) => link.addEventListener("click", closeMenu));
    document.addEventListener("click", (event) => {
      if (!sidebar.contains(event.target) && !menuButton.contains(event.target)) closeMenu();
    });
  }

  function renderSearch(query) {
    searchResults.replaceChildren();
    activeResult = -1;
    const terms = query.trim().toLocaleLowerCase().replace(/[-_]/g, " ").split(/\s+/).filter(Boolean);
    const entries = window.DOC_SEARCH_INDEX || [];
    const matches = terms.length === 0
      ? entries.slice(0, 6)
      : entries.filter((entry) => {
          const haystack = [entry.title, entry.description, entry.section, entry.keywords]
            .join(" ").toLocaleLowerCase().replace(/[-_]/g, " ");
          return terms.every((term) => haystack.includes(term));
        });

    if (matches.length === 0) {
      const empty = document.createElement("p");
      empty.className = "search-hint";
      empty.textContent = `没有找到“${query}”相关内容，试试“保存”或“快捷键”。`;
      searchResults.append(empty);
      return;
    }

    if (terms.length === 0) {
      const heading = document.createElement("p");
      heading.className = "search-hint";
      heading.textContent = "常用文档";
      searchResults.append(heading);
    }

    matches.slice(0, 12).forEach((entry) => {
      const link = document.createElement("a");
      link.className = "search-result";
      link.href = entry.url;

      const title = document.createElement("strong");
      appendHighlighted(title, entry.title, terms);
      const detail = document.createElement("span");
      detail.textContent = `${entry.section} · ${entry.description}`;
      link.append(title, detail);
      searchResults.append(link);
    });
  }

  function selectSearchResult(direction) {
    const results = [...searchResults.querySelectorAll(".search-result")];
    if (results.length === 0) return;
    if (activeResult >= 0) results[activeResult].classList.remove("selected");
    activeResult = (activeResult + direction + results.length) % results.length;
    results[activeResult].classList.add("selected");
    results[activeResult].scrollIntoView({ block: "nearest" });
  }

  function appendHighlighted(element, text, terms) {
    if (terms.length === 0) {
      element.textContent = text;
      return;
    }
    const lower = text.toLocaleLowerCase();
    const ranges = [];
    terms.forEach((term) => {
      let from = 0;
      while (from < lower.length) {
        const index = lower.indexOf(term, from);
        if (index === -1) break;
        ranges.push([index, index + term.length]);
        from = index + term.length;
      }
    });
    ranges.sort((a, b) => a[0] - b[0]);
    const merged = [];
    ranges.forEach((range) => {
      const previous = merged[merged.length - 1];
      if (previous && range[0] <= previous[1]) previous[1] = Math.max(previous[1], range[1]);
      else merged.push(range);
    });
    let cursor = 0;
    merged.forEach(([start, end]) => {
      element.append(document.createTextNode(text.slice(cursor, start)));
      const mark = document.createElement("mark");
      mark.textContent = text.slice(start, end);
      element.append(mark);
      cursor = end;
    });
    element.append(document.createTextNode(text.slice(cursor)));
  }

  function openSearch() {
    closeMenu();
    renderSearch(searchInput.value);
    if (!searchDialog.open) searchDialog.showModal();
    searchInput.focus();
  }

  searchTriggers.forEach((button) => button.addEventListener("click", openSearch));
  searchInput.addEventListener("input", () => renderSearch(searchInput.value));
  searchInput.addEventListener("keydown", (event) => {
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      selectSearchResult(event.key === "ArrowDown" ? 1 : -1);
    }
    if (event.key === "Enter") {
      const results = searchResults.querySelectorAll(".search-result");
      const selected = results[activeResult >= 0 ? activeResult : 0];
      if (selected) {
        event.preventDefault();
        selected.click();
      }
    }
  });
  document.getElementById("search-close").addEventListener("click", () => searchDialog.close());
  searchDialog.addEventListener("click", (event) => {
    if (event.target === searchDialog) {
      const bounds = searchDialog.getBoundingClientRect();
      if (event.clientX < bounds.left || event.clientX > bounds.right ||
          event.clientY < bounds.top || event.clientY > bounds.bottom) searchDialog.close();
    }
  });

  document.addEventListener("keydown", (event) => {
    const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(event.target.tagName) || event.target.isContentEditable;
    if ((event.key === "/" && !typing) || ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k")) {
      event.preventDefault();
      openSearch();
    }
    if (event.key === "Escape" && sidebar && sidebar.classList.contains("open")) closeMenu();
  });

  document.querySelectorAll(".copy-button").forEach((button) => {
    button.addEventListener("click", async () => {
      const code = button.parentElement.querySelector("code").textContent;
      try {
        if (navigator.clipboard && window.isSecureContext) {
          await navigator.clipboard.writeText(code);
        } else {
          const textarea = document.createElement("textarea");
          textarea.value = code;
          textarea.style.position = "fixed";
          textarea.style.opacity = "0";
          document.body.append(textarea);
          textarea.select();
          const copied = document.execCommand("copy");
          textarea.remove();
          if (!copied) throw new Error("copy failed");
        }
        button.classList.add("done");
        button.setAttribute("aria-label", "已复制");
        window.setTimeout(() => {
          button.classList.remove("done");
          button.setAttribute("aria-label", "复制代码");
        }, 1800);
      } catch (_) {
        button.setAttribute("aria-label", "复制失败，请手动选择代码");
      }
    });
  });

  const tocLinks = [...document.querySelectorAll(".toc a")];
  if (tocLinks.length > 0 && "IntersectionObserver" in window) {
    const headings = tocLinks.map((link) => document.querySelector(link.getAttribute("href"))).filter(Boolean);
    const observer = new IntersectionObserver((entries) => {
      const visible = entries.filter((entry) => entry.isIntersecting).sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
      if (visible.length === 0) return;
      tocLinks.forEach((link) => link.classList.toggle("active", link.getAttribute("href") === `#${visible[0].target.id}`));
    }, { rootMargin: "-90px 0px -65% 0px" });
    headings.forEach((heading) => observer.observe(heading));
  }
})();
