# Agent 指南 — noedit

本文件面向 AI 编码代理：说明本工作区的结构与约定。动手前先按下面的路由读取
`.agents/skills/` 中对应 skill，再开始写代码。

> 本工作区由 [nobootstrap](https://github.com/lizongying/nobootstrap) 生成。
> `.agents/` 是唯一权威来源；其余工具目录通过软链接指向它，不要直接修改链接里的内容。

## 1. 目录结构

| 路径 | 职责 |
| --- | --- |
| `workspace.noml` | 工作区根定义，登记各包路径 |
| `noedit/` | 同名 Nolang 包：`main.no` 入口、`lib.no` 导出、`src/`、`tests/` |
| `.agents/rules/` | 项目红线与通用规则 |
| `.agents/skills/` | 语言 / 编译器深度知识（按需加载） |
| `.agents/plans/` `.agents/specs/` | AI 实施计划与需求 / 技术规格落盘 |
| `scripts/sync-agents.sh` | 把 `.agents/` 同步到各工具目录（幂等） |

## 2. 常用命令

```sh
make build                  # 构建 tmp/noedit
make test                   # 单元测试 + PTY 集成测试
make bench                  # 基准；make bench BENCH_ARGS=--large 运行大文件矩阵
make vet                     # no vet --strict
make fmt                     # no fmt -w noedit
no run noedit               # 构建并运行
sh scripts/sync-agents.sh           # 重新同步 .agents 软链接
```

未安装编译器时：`curl -fsSL https://raw.githubusercontent.com/lizongying/nolang/main/install.sh | sh`

## 3. Agent Skills 路由

| skill | 何时用 |
| --- | --- |
| `nolang-app` | 写 / 改 `noedit/**/*.no` 业务代码、std API、包 / workspace、FFI、并发 |
| `nolang-core` | 语言语义 / 语法 / std 签名查询，以及代码评审；由角色 skill 依赖 |
| `nolang-compiler` | 仅当本工作区同时维护 `no` 编译器源码（`src/**/*.go`）时加载 |

优先级：实测 > `AGENTS.md` > `.agents/rules/` > 角色 skill > `nolang-core`。
单次加载正文上限 1200 行：先看 `SKILL.md` 路由，再按需读取子模块，不要整目录硬读。

## 4. 约定

- `;` 是**行注释**，不是语句分隔符；每条语句独占一行。
- Nolang 切片写作 `[]T`，数组写作 `[N]T`。
- `no fmt` 是 `.no` 与 `.noml` 风格的唯一权威；4 空格缩进。
- 新增 `.no` 文件放在 `noedit/src/`；入口保持在 `noedit/main.no`。

## 5. noedit 模块边界

- `src/model/buffer.no`：UTF-8 文本、惰性行元数据、码点坐标、选区、操作级撤销/重做、查找替换和外部修改指纹。
- `src/tui/input.no`：有界增量输入解码；`keymap.no`、`mouse.no`、`layout.no` 分别负责键位、鼠标状态和可视行映射。长行布局必须按字节游标线性扫描，禁止反复使用码点下标。
- `src/render/renderer.no`：纯网格行生成、上一帧 diff、ANSI 样式和控制字符可视化。
- `src/io/files.no`：安全加载、UTF-8 校验、大小限制确认和保存错误映射。
- `src/platform/terminal_posix.c`：唯一允许直接使用 termios、poll、signal、stat、mkstemp、fsync、rename 和 xattr 的位置。
- `main.no`：唯一事件循环；所有退出路径必须经过 `terminal.leave-screen` 和 `terminal.leave`。

## 6. 测试约束

- 每个 `noedit/tests/*.no` 独立构建和运行，由 `scripts/test.sh` 驱动。
- `package.noml` 的 `compiler.link-libs` 只能声明平台库名 `noedit_platform`；直接运行 `no test` 时必须设置 `LIBRARY_PATH=../tmp/build`，或使用 `scripts/cc.sh`。
- 测试失败必须更新计数并以非零退出码结束；公共断言位于 `noedit/testutil/harness.no`。
- PTY 测试只能使用 Python 标准库，位于 `noedit/tests/pty/test_tui.py`；必须覆盖保存冲突、大文件确认和终端恢复。
- 修改 C 边界后先运行 `clang -std=c11 -Wall -Wextra -Werror`，再运行完整测试。
- 禁止字符串/文本索引赋值、手写 `free` 和裸指针业务逻辑；平台常量不得散落到 `.no` 文件。
