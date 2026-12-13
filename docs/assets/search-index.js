window.DOC_SEARCH_INDEX = [
  {
    title: "快速开始",
    description: "安装、构建、命令行参数、环境变量与常见问题。",
    section: "入门",
    keywords: "安装 下载 构建 make build 运行 SSH TTY TERM 鼠标 Windows PowerShell NOEDIT_MOUSE NO_COLOR",
    url: "getting-started.html"
  },
  {
    title: "安装与运行",
    description: "下载预编译二进制，或从源码构建 noedit。",
    section: "快速开始",
    keywords: "release macOS Linux Windows amd64 arm64 clang Nolang chmod PowerShell 安装 运行",
    url: "getting-started.html#install"
  },
  {
    title: "命令行与环境变量",
    description: "文件参数、--mouse、NOEDIT_MOUSE、NOEDIT_FOCUS、NOEDIT_SYNC 和 NO_COLOR。",
    section: "快速开始",
    keywords: "CLI 参数 auto on off 环境变量 颜色 焦点 同步输出",
    url: "getting-started.html#cli"
  },
  {
    title: "快捷键",
    description: "文件、编辑、移动、选区、标签、查找和提示栏的默认键位。",
    section: "使用指南",
    keywords: "keymap Ctrl-S Ctrl-Q Ctrl-W Ctrl-F Ctrl-H F3 Shift Enter Backspace Delete 快捷键",
    url: "keybindings.html"
  },
  {
    title: "文件与标签",
    description: "新建、打开、保存、另存为、关闭标签和退出。",
    section: "快捷键",
    keywords: "文件 标签 保存 打开 新建 关闭 quit save saveas open new",
    url: "keybindings.html#files"
  },
  {
    title: "编辑与选区",
    description: "非模态输入、方向键、Shift 选区、撤销、重做和内部剪贴板。",
    section: "快捷键",
    keywords: "编辑 移动 选区 undo redo copy paste cut Ctrl-C Ctrl-V Ctrl-X Ctrl-A",
    url: "keybindings.html#editing"
  },
  {
    title: "查找与替换",
    description: "字面量查找、大小写选项和全部替换。",
    section: "快捷键",
    keywords: "搜索 查找 替换 find replace icase F3 大小写",
    url: "keybindings.html#search"
  },
  {
    title: "命令栏",
    description: "通过 Ctrl-E 执行 save、open、wrap、numbers、mouse 等命令。",
    section: "快捷键",
    keywords: "命令 command palette Ctrl-E reload wrap numbers mouse icase replace",
    url: "keybindings.html#commands"
  },
  {
    title: "架构总览",
    description: "编辑器、文档模型、TUI、渲染、文件与平台边界的分层设计。",
    section: "开发",
    keywords: "architecture 架构 模块 分层 数据流 事件循环 renderer buffer input",
    url: "architecture.html"
  },
  {
    title: "事件循环",
    description: "终端输入解码、编辑器事件处理、差异渲染与退出恢复。",
    section: "架构",
    keywords: "event loop 事件循环 main.no input parser render frame terminal",
    url: "architecture.html#event-loop"
  },
  {
    title: "代码地图",
    description: "主要源码文件、模块职责与稳定测试导出。",
    section: "架构",
    keywords: "源码 目录 editor.no buffer.no files.no renderer.no keymap.no layout.no",
    url: "architecture.html#code-map"
  },
  {
    title: "开发与测试",
    description: "本地构建、格式检查、vet、单元测试、PTY 集成测试和基准。",
    section: "开发",
    keywords: "开发 测试 make test scripts/test.py PTY ConPTY vet fmt benchmark CI",
    url: "development.html"
  },
  {
    title: "测试策略",
    description: "独立构建的语言单元测试与覆盖终端恢复的 PTY 测试。",
    section: "开发",
    keywords: "单元测试 集成测试 Python pty ctypes ConPTY 断言 harness 测试计数 退出码",
    url: "development.html#testing"
  },
  {
    title: "持续集成与发布",
    description: "六目标 CI、预编 AST 包、annotated tag 保护、产物白名单、校验和与版本注入。",
    section: "开发",
    keywords: "CI release 发布 six targets AST zip Zig clang linux darwin windows checksums v0.1.10 tag",
    url: "development.html#ci-release"
  },
  {
    title: "安全保存",
    description: "安全加载、UTF-8 校验、大文件确认、原子保存与冲突检测。",
    section: "进阶",
    keywords: "安全 保存 fsync rename ReplaceFileW ADS 只读 硬链接 Unicode 原子 权限 符号链接 外部修改 冲突 持久化",
    url: "safety.html"
  },
  {
    title: "加载保护",
    description: "普通文件、UTF-8 与 64 MiB 大文件确认。",
    section: "安全保存",
    keywords: "加载 UTF-8 FIFO 设备 目录 大文件 64 MiB 限制",
    url: "safety.html#loading"
  },
  {
    title: "保存保证与边界",
    description: "同目录临时文件、二次检查、rename 和目录同步的失败语义。",
    section: "安全保存",
    keywords: "持久化 写入 EINTR 短写 xattr 硬链接 符号链接 原子保存 目录 fsync",
    url: "safety.html#saving"
  },
  {
    title: "平台与 Unicode",
    description: "macOS/Linux/Windows 原生支持、码点坐标、Tab、Unicode 16 字素簇与功能边界。",
    section: "进阶",
    keywords: "平台 Windows Unicode emoji ZWJ 组合字符 Tab 4 语法高亮 LSP 插件 分屏",
    url: "safety.html#limits"
  }
];
