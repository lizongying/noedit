# noedit

[![CI](https://github.com/lizongying/noedit/actions/workflows/ci.yml/badge.svg)](https://github.com/lizongying/noedit/actions/workflows/ci.yml)
[![Docs](https://img.shields.io/badge/docs-GitHub%20Pages-147a47)](https://lizongying.github.io/noedit/)
[![nohub](https://img.shields.io/badge/nohub-noedit-147a47)](https://lizongying.github.io/nohub/?package=noedit:latest@github.com/lizongying/noedit)

noedit 是一个基于 Nolang 的现代终端 TUI 编辑器。它对标 micro，采用非模态交互，键盘为主、鼠标为辅，可在本地终端和 SSH 会话中直接运行。

支持 macOS、Linux 和 Windows 原生控制台的 UTF-8 终端，不提供 GUI、内嵌 SSH/SFTP 或内嵌终端。

完整文档见 [noedit Docs](https://lizongying.github.io/noedit/)。

## 功能

- 多文件、多标签、新建、打开、保存、另存为和关闭。
- Unicode 码点移动、选区、内部复制/剪切/粘贴、撤销/重做。
- 字面量查找、大小写选项、全部替换、下一个/上一个匹配。
- 行号、软换行、水平区域裁剪、状态栏、帮助浮层和内联提示。
- 鼠标点击、拖动选择、双击选词、三击选行、滚轮和标签切换。
- alternate screen、bracketed paste、SGR 鼠标、resize、焦点事件和可选同步输出。
- 真彩色、256 色和无彩色降级。
- 同目录临时文件、短写/EINTR 处理、权限保留、`fsync`、原子 `rename` 和目录同步。

## 安装

noedit 已发布到 [nohub](https://lizongying.github.io/nohub/?package=noedit:latest@github.com/lizongying/noedit)，可通过 `no` 命令安装可执行文件或导入为项目依赖。

安装可执行文件：

```sh
no install noedit:latest@github.com/lizongying/noedit
```

在 Nolang 项目中导入包：

```sh
no add noedit:latest@github.com/lizongying/noedit
```

## 构建

需要 Nolang `v0.4.41` 加仓库内的最小 FFI/链接补丁，以及 C 编译器。Linux/Windows 使用 Zig 0.16.0，macOS 使用 clang。先运行 `python3 scripts/bootstrap-nolang.py`：默认用 Python 标准库下载官方 v0.4.41 源码，也可设置 `NOLANG_SRC` 指向本地源码的 `src`；或设置 `NO` 指向已打补丁的编译器。

```sh
make build
# 等价于：
sh scripts/dev.sh --help
```

正式二进制输出到 `tmp/noedit`（Windows 为 `tmp/noedit.exe`）。平台差异集中在 `noedit/src/platform/terminal_posix.c` 与 `terminal_windows.c`，共享 ABI、UTF-8 和 Unicode 16 宽度表位于 `terminal_common.c`，业务层保持 Nolang 实现。

## 持续集成与发布

- CI 在 Ubuntu、macOS 和 Windows 的六个目标上执行格式检查、严格 vet、完整测试和基准（Windows arm64 为 Zig 交叉编译，不执行本机测试）。
- Release 先验证 annotated tag、源码版本和 Release 不存在，再复用同一验证工作流，只发布已验证的六个二进制、`noedit-ast.zip` 预编 AST 包和校验和。
- 版本通过 `-ld-VERSION=...` 注入，构建过程不改写 `main.no`；已有 `v0.1.0` tag 与资产保持不变。
- `docs/` 变更推送到 `main` 后，Pages 工作流会校验页面、资源、内部链接和搜索索引，并自动部署文档站。

本地复现发布构建：

```sh
NO=/path/to/patched-no python3 scripts/build.py --targets \
  linux/amd64,linux/arm64,darwin/amd64,darwin/arm64,windows/amd64,windows/arm64 \
  --version 0.1.3 --output-dir dist
no pack -o dist/noedit-ast.zip noedit
```

## 文档站

`docs/` 是零外部依赖的静态文档站，支持响应式布局、深色主题、本地搜索和代码复制。

```sh
python3 scripts/check-docs.py  # 校验链接、锚点、资源与搜索索引
sh scripts/preview-docs.sh    # 在 http://localhost:8000 预览
```

仓库 Settings → Pages 的 Source 需设置为 **GitHub Actions**。所有站内链接均使用相对路径，同时兼容本地预览和 `https://lizongying.github.io/noedit/`。

## 运行

```sh
tmp/noedit
tmp/noedit file.txt another.txt
tmp/noedit --mouse=auto
tmp/noedit --mouse=on
tmp/noedit --mouse=off
tmp/noedit --help
tmp/noedit --version
```

开发模式：

```sh
sh scripts/dev.sh file.txt
# 或
no run noedit
```

非 TTY 环境不会输出交互转义序列，并会以退出码 2 提示需要 TTY。`TERM=dumb` 同样会安全拒绝交互编辑。

### SSH

```sh
ssh -t user@host 'cd /remote/dir && /path/to/noedit file.txt'
```

noedit 自身不实现 SSH 或 SFTP。

## 默认快捷键

| 快捷键 | 功能 |
| --- | --- |
| `Ctrl-S` | 保存 |
| `Ctrl-O` | 打开 |
| `Ctrl-N` | 新建 |
| `Ctrl-Q` | 关闭当前标签；最后一个标签时退出 |
| `Ctrl-F` | 查找 |
| `Ctrl-H` | 替换 |
| `Ctrl-G` | 帮助 |
| `Ctrl-E` | 命令栏 |
| `Ctrl-Z` / `Ctrl-Y` | 撤销 / 重做 |
| `Ctrl-C` / `Ctrl-V` / `Ctrl-X` | 内部复制 / 粘贴 / 剪切 |
| `Ctrl-A` | 全选 |
| `Ctrl-Tab` / `Ctrl-Shift-Tab` | 下一个 / 上一个标签 |
| `F3` / `Shift-F3` | 下一个 / 上一个匹配 |
| `Esc` | 关闭帮助、取消提示或清除选区 |

命令栏支持 `save`、`saveas`、`open`、`new`、`reload`、`quit`、`find`、`replace`、`wrap`、`numbers`、`mouse` 和 `icase`。例如 `icase` 可切换查找/替换的大小写敏感性。

## 鼠标

默认使用 SGR `1006` 和 `1002` 拖动协议：

```sh
tmp/noedit --mouse=auto   # 默认；TTY 且能力允许时启用
tmp/noedit --mouse=on
tmp/noedit --mouse=off
NOEDIT_MOUSE=off tmp/noedit file.txt
```

终端常用 `Shift` 进行原生选择，可能与鼠标拖动冲突；此时可使用 `--mouse=off`，所有编辑功能都有等价键盘路径。

## 测试与基准

```sh
make test
# 或
sh scripts/test.sh

make bench
# 完整大文件矩阵：
sh scripts/benchmark.sh --large

make vet
make fmt
```

测试包括独立构建的 Nolang 单元测试和共享 TUI 集成测试。POSIX 使用 `pty`，Windows 使用仅依赖 Python 标准库 `ctypes` 的 ConPTY；测试覆盖编辑保存、鼠标、括号粘贴、resize、焦点、标签、信号退出、终端恢复及平台文件安全语义。

`package.noml` 通过 `compiler.link-libs` 声明平台库名；直接运行裸 `no test`、`no build` 或 `no run` 时，需要把构建出的静态库目录加入链接器搜索路径：

```sh
cd noedit
NOLANG_LINK_DIRS=../tmp/build/darwin-arm64${NOLANG_LINK_DIRS:+:$NOLANG_LINK_DIRS} \
  ../tmp/nolang-v0.4.41/bin/no test
```

`scripts/test.sh` 和 `scripts/cc.sh` 会自动处理该路径，日常验收优先使用 `make test`；直接构建也可使用 `no build -cc scripts/cc.sh ...`。

## 安全保存语义

- 只加载普通文件；目录、FIFO 和设备文件会被拒绝。
- 无效 UTF-8 会被拒绝，不会静默替换字符。
- 默认对超过 64 MiB 的文件显示确认提示，确认后才会加载。
- 保存使用同目录临时文件、循环写入、权限保留、文件 `fsync`、二次外部修改检查、原子替换和目录同步。
- Windows 使用 Wide API 与 UTF-8/UTF-16 转换，拒绝 ADS、硬链接、目录、设备、reparse point 和只读覆盖目标。
- Windows 无可靠目录 fsync 等价物：内容替换后返回持久化未确认警告，同时正确清除 dirty 状态。
- 符号链接解析到目标文件后保存，不会把链接本身替换成普通文件。
- 硬链接和无法安全保留的扩展属性会被保守拒绝，并提示另存为。
- rename 前失败不会改动原文件；rename 成功但目录同步失败会明确提示“内容已替换，但持久化未确认”。
- 外部修改通过文件元数据和流式内容哈希检测，保存前会要求确认覆盖，或使用 `reload` 重新加载。

## 平台与 Unicode 限制

- 支持 macOS、Linux 和 Windows 原生控制台；Windows 发布目标为 amd64。
- Windows 强制终止进程不能保证恢复控制台模式；正常退出和可捕获控制台信号会执行恢复。
- 光标坐标按 Unicode 码点计算；组合字符尽量合并显示，复杂 ZWJ/emoji 字素簇按最佳努力处理。
- Tab 默认宽度为 4。
- 不支持 kitty keyboard protocol、插件、LSP、宏、多光标、分屏或语法高亮引擎。
- `SIGKILL` 无法捕获。如果终端状态残留，请运行：

```sh
reset
# 或
stty sane
```

## 项目结构

```text
noedit/
├── main.no                  # CLI 与唯一事件循环
├── lib.no                   # 稳定测试导出
├── src/model/buffer.no      # 文档、选区、历史、搜索
├── src/tui/                 # 输入、键位、鼠标、布局
├── src/render/              # 差异渲染与颜色降级
├── src/io/files.no          # 安全加载与保存封装
├── src/platform/            # 共享 ABI、Unicode 宽度、POSIX/Windows 后端
└── tests/                   # 单元测试和 PTY/ConPTY 集成测试
```
