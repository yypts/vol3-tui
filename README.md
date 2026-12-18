# vol3-tui

用 Textual 构建的 **Volatility 3 终端界面**：在 Linux 终端里离线分析内存镜像，直接调用 Volatility 3 的 Python API 和插件，不解析 CLI 输出，不重写插件逻辑。

- 只读打开镜像，不需要 root
- 插件发现、参数表单、后台执行、进度与取消
- 结果表格支持列排序、全字段过滤/高亮、十六进制+ASCII、单元格复制、行详情、CSV/JSON 导出
- 自动探测 OS 类型，提示/管理本地 ISF 符号表
- 默认离线；可用 `--download-symbols` 显式允许联网下载 Volatility 支持的符号
- 默认只使用本地符号目录，缺失时给出可操作提示

当前版本 `0.2.1`，面向 Linux。已用 Python 3.13.5、Volatility 3 2.28.2、Textual 8.2.8 开发与测试。

> 需要真实镜像验收 Windows/Linux 常用插件的用户，请提供镜像和对应符号表；本仓库没有附带真实内存镜像或完整的操作系统符号表。验证范围见[测试与验证](#测试与验证)。

## 安装

### 推荐：pipx

```bash
git clone <this-repo> vol3-tui
cd vol3-tui
pipx install .
vol3-tui --help
```

`pipx` 会把应用装进独立虚拟环境并把 `vol3-tui` 放到 `~/.local/bin`。通常执行一次 `pipx ensurepath` 后重开终端即可。

### uv

```bash
uv tool install .
vol3-tui --help
```

### 开发安装

```bash
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/pytest
```

项目没有发布到 PyPI；安装命令里的 `.` 指当前源码目录。首次安装依赖需要能访问 Python 包索引；程序默认离线，只有显式启用符号下载时才会联网获取 Volatility 支持的符号。

依赖版本范围写在 [`pyproject.toml`](pyproject.toml)：

- Python `>=3.10`
- Volatility 3 `>=2.28,<3`（实测 2.28.2）
- Textual `>=8.0,<9`（实测 8.2.8）
- Python 3.10 会额外安装 `tomli` 用于读取配置

终端需要 UTF-8 和能够显示中文的字体；界面标签为中文，插件名、列名和插件说明沿用 Volatility 原文。

## 快速开始

```bash
vol3-tui /path/to/memory.raw
vol3-tui /path/to/memory.lime --symbol-dirs ~/symbols --symbol-dirs /data/isf
vol3-tui /path/to/memory.lime --symbol-dirs '~/symbols;/data/isf'
vol3-tui /path/to/memory.avml --config /path/to/config.toml
vol3-tui /path/to/windows.raw --download-symbols --symbol-dirs ~/vol3-symbols
```

打开后：

1. 等待左侧加载插件（约 2 秒，取决于环境）。
2. 在“快捷”或“全部”标签中选择插件。`全部` 标签支持按名称/描述过滤和按分类过滤。
3. 按 `F5` 打开参数表单并运行；`F6` 取消。
4. 点击结果表头排序，`Ctrl+F` 聚焦结果过滤框；输入文本即时过滤并高亮。用方向键或鼠标选择单元格，`F4` 复制完整字段。
5. `F2` 导出；默认导出一个新的时间戳文件名，已有文件需要再次确认才会覆盖。

镜像格式是通过文件签名给出提示，实际解析由 Volatility 3 的 layer stacker 完成，支持 raw/dd、LiME、AVML、ELF core、Windows crash dump 等 Volatility 能处理的格式。UI 还可能把 gzip/xz 头识别为压缩容器；这不代表 Volatility 一定能自动解开它。

### 启用符号下载

符号联网下载**默认关闭**。如果你明确需要它，有两种启用方式：

```bash
# 仅本次运行允许；不会写入配置
vol3-tui /path/to/windows.raw --download-symbols

# 或者持久开启配置文件中的 [network] download_symbols = true
vol3-tui /path/to/windows.raw
```

- 建议同时用 `--symbol-dirs ~/vol3-symbols` 指向一个可写目录，这样下载并转换出的 ISF 会保存在你控制的位置。
- `--download-symbols` 只影响本次运行，**不会**把设置写进配置；配置中的 `download_symbols = true` 才会持久开启。
- `--no-download-symbols` 可以临时覆盖配置中的开启状态，强制本次离线。
- 自动下载目前只由 Volatility 3 支持 **Windows PDB → ISF**；Linux/macOS 仍需要与镜像 banner 匹配的本地 ISF。具体说明见[符号表](#符号表isf)。

## 快捷键

| 按键 | 操作 |
| --- | --- |
| `F5` | 打开当前插件参数表单并运行 |
| `F6` | 取消正在运行的插件任务（终止子进程） |
| `F4` | 复制当前选中的结果单元格（完整值） |
| `F2` | 导出当前结果 |
| `Ctrl+F` | 聚焦结果过滤框 |
| `F1` | 帮助 |
| `F3` | 管理额外符号目录 |
| `Ctrl+L` | 显示/隐藏日志面板（会记住） |
| `Ctrl+Q` | 退出；运行中的任务会被终止 |
| `Ctrl+C` | 任务运行时取消；空闲时复制当前选中单元格 |
| `↑` / `↓` / `←` / `→` | 在结果表格中选择行和单元格，详情随行更新 |
| `Esc` | 关闭对话框或取消表单 |

也可以在结果表格上点击列标题排序。切换排序不会丢弃过滤条件。复制使用终端 **OSC 52** 写入剪贴板：需要终端支持；在 tmux 中可能还需要 `set -g set-clipboard on`。如果复制后没有效果，使用 `F2` 导出到文件。

## 界面说明

- **镜像信息**：路径、大小、识别格式、启发式 OS 结果、下载模式、符号候选数量、已发现插件数。OS 和符号数只是初始提示：OS 可由插件成功执行后确认，ISF 是否真正匹配由插件运行时决定；下载模式会明确显示“禁用（离线）”或“允许（仅 Windows PDB）”。
- **快捷插件**：按识别到的 OS 列出常用入口，例如 `windows.pslist`、`windows.pstree`、`windows.netscan`、`windows.cmdline`、`linux.pslist`、`linux.bash`、`linux.sockstat`。OS 未知时列出全部快捷入口；任意插件的完整列表始终在“全部”标签中。
- **全部插件**：按名称/描述搜索，按功能分类过滤，例如“Windows / 进程”“Linux / 网络”“Windows / 凭据与安全”。未加载的插件通常是缺少可选依赖，日志会说明。
- **参数表单**：根据插件 requirement 自动生成；支持布尔开关、文本、整数、下拉选项、逗号分隔列表。必填项没有默认值时不能为空。复杂、嵌套、符号表/翻译层等内部 requirement 不显示，由 Volatility automagic 负责满足。
- **结果**：单元格已转换为适合终端和 JSON 的形态，例如 Hex 显示为 `0x...`、bytes 显示为文本或十六进制、缺失值显示为 `N/A` 或 `-`。`HexBytes` 字段按每行 16 字节显示十六进制，并在右侧显示 ASCII（不可打印字节为 `.`）；例如 LSADump 的 Secret 会呈现为类似 Volatility 2 的十六进制+ASCII 形式。表格内长单元格最多显示 300 字符 / 6 行并带省略号，详情和 `F4` 复制使用完整值。表格一次最多渲染前 5000 行，但过滤、排序、详情和导出基于完整结果。
- **复制**：用方向键或鼠标选择结果表格中的单元格，按 `F4` 复制完整值；没有任务运行时 `Ctrl+C` 也可以复制。有任务运行时 `Ctrl+C` 仍用于取消任务。
- **详情**：下方显示当前行的完整字段，Field 名和值均来自 plugin 的 TreeGrid。
- **日志**：显示任务状态、插件日志、错误与符号表提示；过长内容可滚动。
- **进度**：显示插件 progress callback 的百分比与描述。进度 callback 由 Volatility 插件决定频率。

## 符号表（ISF）

Volatility 3 需要匹配目标内核的 Intermediate Symbol Format 文件。`vol3-tui` 默认只检查本地目录并把这些目录配置给 Volatility；只有显式开启下载时，才会允许 Volatility 的联网符号流程。

默认符号搜索路径包括：

- Volatility 3 安装目录下的 `symbols/`
- `volatility3/framework/symbols/`
- Volatility 的缓存符号目录，通常为 `~/.cache/volatility3/symbols/`
- 你在配置文件中保存的目录
- 通过 `--symbol-dirs` 或 `F3` 添加的目录

### 推荐目录布局

```text
~/vol3-symbols/
├── windows/
│   └── ntkrnlmp.pdb/
│       └── <GUID>-<age>.json.xz
├── linux/
│   └── kernel.json
└── mac/
    └── kernel.json
```

- **Windows**：ISF 来自目标内核的 PDB。Volatility 会根据 PDB 名、GUID 和 age 的元数据匹配，并不只依赖文件名。可将 `pdbconv` 输出的 `.json` / `.json.xz` 放在 `<符号目录>/windows/` 下。
- **Linux/macOS**：ISF 中必须带有与镜像内核 **banner 逐字符相同** 的标识，包括版本、编译时间、编译器信息等。文件名本身不决定匹配，但建议按内核名组织以便管理。
- 支持纯 JSON 和 `.json.gz` / `.json.xz` / `.json.bz2`。Volatility 还支持 ZIP 中的 ISF；当前符号状态计数不展开 ZIP，所以显示的数量可能偏少。

### Windows：自动下载（需显式开启）

Windows 是 Volatility 3 目前唯一能自动获取符号的主要场景：当本地找不到匹配的内核 ISF 时，Volatility 可以根据镜像中的 PDB 签名访问 Microsoft Symbol Server，下载对应 PDB 并转换为 ISF。

```bash
vol3-tui /evidence/windows.raw \
  --download-symbols \
  --symbol-dirs ~/vol3-symbols
```

- 默认仍然离线。只加 `--download-symbols` 时，本次运行允许下载；退出后不会保存这个开关。
- 要持久开启，在配置文件中设置 `[network] download_symbols = true`，或用 `--no-download-symbols` 在单个会话中强制关闭。
- 下载要求网络可达，并且符号搜索目录中至少有一个可写目录。强烈建议用 `--symbol-dirs` 指定专用可写目录；否则 Volatility 可能写入它能找到的第一个可写符号目录（可能是安装目录或缓存目录）。
- 下载成功后，Volatility 会生成并缓存 ISF；之后的会话即使关闭下载，也可以直接复用这些本地文件。
- Linux/macOS 不会因为这个开关自动获得 ISF；它们仍需要下方的手动流程。详见 [FAQ](#faq)。

### Windows：从本地 PDB 生成 ISF

你也可以完全离线地准备符号。先获得匹配的 PDB，再转换：

```bash
python -m volatility3.framework.symbols.windows.pdbconv \
  -f /path/to/ntkrnlmp.pdb \
  -o /path/to/ntkrnlmp.json.xz
```

把生成的 ISF 放到 `~/vol3-symbols/windows/` 下，然后：

```bash
vol3-tui /evidence/memory.raw --symbol-dirs ~/vol3-symbols
```

也可以在界面中按 `F3` 添加目录并保存。运行日志中如果出现 `pdbconv.py -p <name> -g <guid>`，说明 Volatility 已从镜像定位到特定 PDB 需求，可以帮助你选择要准备的 PDB。

### Linux：生成匹配的 ISF

使用 `dwarf2json`（Volatility 官方文档推荐）从带调试信息的内核生成：

```bash
dwarf2json linux --elf /path/to/vmlinux > kernel.json
```

System.map 对部分内核是推荐的补充信息，具体参数以 `dwarf2json` 和 Volatility 官方文档为准。把 JSON 放到 `<符号目录>/linux/`。

banner 不匹配时 Volatility 不会加载该 ISF。先在“全部”标签运行 `banners.Banners`（或使用 Volatility CLI）取得镜像的完整 banner，再寻找对应内核的调试包。`vol3-tui` 的启发式 OS 探测也会尝试从镜像里提取 Linux banner，但只有运行时才会验证符号表与 banner 的精确匹配。

### 来自 Volatility 的提示

当插件因为需求未满足而失败时，日志会显示：

- 期望的 OS / 版本或 Linux banner
- 实际搜索过的目录
- 已发现的候选 ISF 数量
- `pdbconv` / `dwarf2json` 的放置方法
- 用命令行或 `F3` 指定目录的方法

同时会说明当前的网络下载状态：默认提示如何用 `--download-symbols` 或配置开启；开启时提示 Linux/macOS 仍需本地文件。

官方参考：[Using Volatility 3 as a Library](https://volatility3.readthedocs.io/en/latest/using-as-a-library.html) 与 [Creating New Symbol Tables](https://volatility3.readthedocs.io/en/latest/symbol-tables.html)。

## 配置

默认路径：

```text
~/.config/vol3-tui/config.toml
```

如果设置了 `XDG_CONFIG_HOME`，则使用 `$XDG_CONFIG_HOME/vol3-tui/config.toml`。可以用 `--config PATH` 指定其他文件。

```toml
# vol3-tui configuration
[general]
symbol_dirs = ["/home/user/vol3-symbols"]
export_dir = "/home/user/vol3-tui-exports"
last_image = "/evidence/memory.raw"

[ui]
show_logs = true

[network]
# 默认 false。只在明确需要 Windows PDB 自动下载时设为 true。
download_symbols = false
```

行为说明：

- 保存符号目录、导出目录、上次镜像路径、日志面板可见性和 `download_symbols` 设置。
- 默认导出目录是 `~/vol3-tui-exports`。
- `[network].download_symbols` 默认为 `false`；设为 `true` 才会持久允许符号联网下载。
- 命令行 `--download-symbols` / `--no-download-symbols` 只覆盖**本次运行**，不会改写配置中的值。
- 开启下载不会改变 Linux/macOS 的符号要求；自动下载主要只支持 Windows PDB。
- `--symbol-dirs` 可以重复指定，一次传入多个目录时用分号分隔；它会**替换**当前配置里的额外符号目录，并在退出时记住。这些目录排在 Volatility 内置目录之前。
- `F3` 只编辑“额外目录”；Volatility 内置目录始终保留，不能在这里删除。
- 使用界面导出后，配置的导出目录会更新为本次导出文件所在目录，供下次默认使用。
- 未提供 `--symbol-dirs` 时保留已配置的符号目录。
- `last_image` 记录上次打开的镜像；当前 CLI 仍要求显式传入镜像。

配置损坏或包含错误类型时，程序不会崩溃；CLI 会提示并使用默认配置。配置写入采用同目录临时文件加原子替换。

## 导出

- **CSV**：第一行是列名，UTF-8，无 BOM；值按原始结果写出，换行会被 CSV 引号规则保留。
- **JSON**：结构为：

```json
{
  "format": "vol3-tui-table-v1",
  "metadata": {
    "tool": "vol3-tui 0.2.1",
    "plugin": "windows.pslist.PsList",
    "image": "/evidence/memory.raw",
    "exported_at": "2026-...",
    "filtered_only": false,
    "filter_text": "",
    "row_count": 1234
  },
  "columns": ["PID", "Name"],
  "rows": [{"PID": 4, "Name": "System"}]
}
```

`F2` 打开导出对话框：

- 默认文件名由插件名和时间戳组成，并自动避开已存在的文件。
- 格式可选 CSV / JSON。
- 如果当前有过滤条件，默认勾选“仅导出当前过滤结果”；取消勾选可导出全部。
- 导出会保留当前排序。
- 路径由你在对话框中确认；若目标文件已存在，需要**再次点击“导出”**才会覆盖，修改路径会取消覆盖确认。
- 写文件采用同目录临时文件加原子替换；失败会记录错误，不会让应用退出。

**插件产生的文件**（例如启用 `dump` 这类参数时）不由 F2 导出，而是由插件在运行时写到配置的导出目录。文件名会自动去重；如果导出目录与镜像目录相同，日志会给出警告。默认配置不会将任何文件写入镜像目录。插件文件写完后会在日志里显示保存路径。

## 权限与安全

- 镜像只用读方式打开；本工具不会写入镜像文件，也不会修改镜像所在目录，除非你明确通过配置把导出目录指向那里，或通过 F2 选择该目录中的路径。
- 不要求 root，不申请设备或内核权限。
- 不构造 shell 命令。插件通过 Volatility 3 Python API 执行；后台子进程由 `subprocess` 以参数列表启动同一个 Python 解释器的 `-m vol3_tui.worker`，不经过 shell。
- 符号表默认只从本地读取。执行进程设置 Volatility 的离线模式，并禁用了会回退到 Microsoft Symbol Server 的 `PDBUtility.download_pdb_isf` 入口。
- 只有显式传入 `--download-symbols` 或把配置 `[network].download_symbols` 设为 `true`，才会恢复 Volatility 的 PDB 下载入口并清除离线标志。下载使用 Volatility 官方路径，可能访问 Microsoft Symbol Server；目前仅 Windows PDB 自动下载有效。
- 启动时不会因为开启下载就主动联网；只有运行插件且 Volatility 需要且本地缺失符号时才可能下载。`--download-symbols` 不持久化，配置中的开启状态会持久化。
- 没有统一的“下载全部符号”按钮；Linux/macOS 的 ISF 仍需本地生成。切换下载模式不会修改镜像或导出目录。
- 过滤、日志和详情显示前会清理终端控制字符，避免镜像中的恶意字符串直接驱动终端。
- 子进程在独立会话中运行；取消会终止整个子进程组。Linux 上下文中还会设置父进程死亡信号，避免 TUI 异常退出后留下长时间运行的插件子进程。

## 测试与验证

运行测试：

```bash
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/pytest
```

当前仓库的测试覆盖：

- 参数 requirement 元数据提取、必填校验、类型转换、列表、布尔、选项
- TreeGrid 到 `TableData` 的转换，Hex/bytes/DateTime/缺失值归一化
- CSV/JSON 内容、原子写入、覆盖保护、默认文件名
- OS 启发式探测、镜像格式识别、符号目录解析、缺失提示
- 子进程 worker 的进度/日志/结果/错误协议、异常退出处理、真实取消
- Textual 启动、插件表单、结果过滤/排序、详情、HexBytes 十六进制+ASCII 行、可变行高、单元格选择、F4/Ctrl+C 复制、F2 UI 导出、F6 UI 取消
- 结果表格中的字面 `[`、`]` 不被当作 Rich markup 解析；复制始终保留完整字段
- CLI 帮助/错误退出、`--symbol-dirs` 在镜像参数之前或之后的位置解析
- 插件产生文件的导出目录隔离、不覆盖已有文件、离线 PDB 下载入口禁用
- `--download-symbols` / `--no-download-symbols` 与配置优先级；允许下载时恢复原始 PDB 下载入口
- 下载状态下的缺失提示会区分 Windows PDB 自动下载与 Linux/macOS 本地 ISF 要求

本环境中的手工验证还包括：

- 用 `1 MiB` 合成镜像启动真实 TUI，识别为 Linux 并加载 181 个插件
- 通过真实子进程运行 Volatility 自带 `frameworkinfo.FrameworkInfo`，得到 438 行结果，并从界面导出 CSV
- 通过界面运行 `linux.pslist.PsList`，确认在缺少匹配 ISF 时显示可操作提示且不崩溃
- 用合成 HexBytes 结果在真实 tmux 中核对 hex+ASCII 行布局、表格行高和 F4 复制通知，并确认复制内容包含表格中因行数上限未显示的后几行
- 在真实 tmux 会话中用 `pipx install` 安装后的 `vol3-tui` 入口启动、选择插件并退出
- 在真实 tmux 会话中以 `--download-symbols` 启动，确认启动通知、镜像信息中的下载模式和日志都显示允许；退出后配置仍为 `download_symbols = false`（该命令行开关不持久化）
- 分别以允许/禁止下载的 `PluginJob` 运行 `frameworkinfo.FrameworkInfo`，确认开关被传入子进程并进入对应的 Volatility 网络模式
- `vol3-tui --help`、干净虚拟环境安装后的控制台入口检查

**没有完成真实 Windows/Linux 内存镜像的成功插件验收**：当前环境没有用户镜像和匹配的 OS 符号表。Windows/Linux 常用插件是否成功取决于真实镜像和 ISF；请不要把合成镜像上的结果当作真实系统结论。`frameworkinfo` 的成功只验证了服务层、子进程协议和界面链路，不验证具体 OS 插件的语义。也没有在真实 Windows 内核镜像上触发 Microsoft PDB 的下载与转换，也没有在真实 Windows 镜像上运行 LSADump；已验证的是显式开关传递、离线/允许模式切换、允许时恢复 Volatility 原始 PDB 下载入口、LSADump 插件加载，以及用合成 HexBytes 数据验证十六进制+ASCII 渲染和复制。实际 `lsadump` 的凭据语义仍取决于真实镜像、符号表和 `pycryptodome`。

## 已知限制与未实现功能

MVP 范围与原因：

- **真实镜像验收缺失**：需要用户提供镜像和符号表；仓库不附带真实内存镜像。当前自动化测试不依赖真实镜像。
- **OS 自动识别是启发式**：Volatility 3 没有全局 OS 探测 API；本工具读取镜像前缀匹配内核字符串。压缩镜像、签名不在前缀内或混合内容可能返回未知。插件成功执行后会用插件所属 OS 确认；识别结果不应作为鉴定结论。
- **自动下载需显式开启，且只支持 Windows PDB**：默认离线。可用 `--download-symbols`（仅本次）或配置 `[network].download_symbols = true`（持久）开启；没有界面按钮或下载向导弹窗，这是刻意的显式触发设计。Linux/macOS 的 ISF 仍需与 banner 匹配的本地文件，不能由当前自动流程获得。
- **下载行为与目标目录由 Volatility 控制**：不会显示单独的下载进度/取消条；网络错误会出现在插件日志。建议用 `--symbol-dirs` 指定可写目录，否则可能写入 Volatility 找到的第一个可写符号目录。
- **表格可视行数上限 5000**：MVP 为稳定性和响应速度保留该上限。过滤、排序、详情和导出仍处理完整结果；分页/虚拟滚动留待后续。
- **参数表单仅覆盖顶层简单 requirement**：复杂/嵌套 requirement、SymbolTableRequirement、TranslationLayerRequirement 等由 automagic 管理，不生成表单。不是所有 Volatility CLI 选项都有 UI。
- **符号状态是候选计数**：不解析 ISF 验证 banner/PDB GUID 是否匹配，也不展开 ZIP 内 ISF。实际匹配由 Volatility 运行时决定，这也是缺少匹配符号时仍看到“候选 ISF”的原因。
- **没有多镜像会话/多标签、运行历史、结果缓存、参数预设、命令面板、主题切换、Renderer 插件模式**：均为需求中列出的 MVP 后增强项，本次不做。
- **没有分页与虚拟滚动**：与 5000 行限制配套，属于后续增强。
- **仅 Linux**：进程会话、信号和父进程死亡信号逻辑面向 Linux；非 Linux 平台不承诺可用。
- **文件产物较大时占用导出目录空间**：dump 类插件由 Volatility 直接写文件；取消时可能遗留隐藏的 `.vol3-tui-*.part` 临时文件，需要手动清理。当前不提供产物索引或大小提示。
- **结果整体放在内存中**：大插件（如 filescan）可能产生大量行，受内存限制。MVP 不做流式表格。
- **CSV/JSON 序列化和写盘在 UI 线程同步完成**：非常大的结果在导出时可能短暂冻结界面；插件执行本身在子进程中。导出进度/取消留待后续。
- **终端需支持中文字体**：界面标签为中文；如果终端字体不包含 CJK 字形会出现方框或错位。

## FAQ

### 如何启用符号下载？

默认关闭，且不会在启动时联网。临时开启：

```bash
vol3-tui /path/to/windows.raw --download-symbols --symbol-dirs ~/vol3-symbols
```

这个选项只影响本次运行，退出后不会保存。要持久开启，在配置文件中设置：

```toml
[network]
download_symbols = true
```

需要临时强制离线时使用 `--no-download-symbols`。自动下载目前只支持 Windows PDB；Linux/macOS 仍需本地 ISF。建议用 `--symbol-dirs` 指向可写目录，以控制下载/转换文件的保存位置。

### 为什么 Windows 插件提示缺少符号，而不是自动下载？

下载默认关闭，需要显式用 `--download-symbols` 或配置开启（见上一问）。如果已经开启但仍失败，检查：

- 网络能否访问 Microsoft Symbol Server；
- 符号目录中是否有可写路径，建议显式用 `--symbol-dirs` 指定；
- 日志是否显示 PDB 下载或转换错误；
- 镜像是否确实是 Volatility 能识别 PDB 签名的 Windows 内核内存。

也可以离线准备匹配的 PDB，用上文 `pdbconv` 转换后放到本地符号目录，再通过 `--symbol-dirs` 或 `F3` 指定目录。

### 日志里说已发现 Linux ISF，为什么插件仍提示缺少符号？

Linux ISF 必须与镜像 banner 逐字符一致（发行版、编译时间、编译器信息都可能不同）。发现文件只说明有候选；真正匹配在运行时校验。请用 `banners.Banners` 获取准确 banner，找对应调试内核重新生成 ISF。

### 为什么 MS 符号目录/Volatility 自带符号没有自动生效？

`vol3-tui` 使用 Volatility 的默认搜索目录，但默认不会下载新符号。Windows 开启下载后，Volatility 也只有在能识别所需 PDB 且网络可用时才会获取；Linux/macOS 的自动下载不受支持，必须由你提供匹配的 ISF。`F3` 显示的是额外目录；Volatility 安装目录和缓存目录仍然存在。

### 为什么插件列表少了十多个？

某些插件依赖 YARA、pycryptodome 等可选库，Volatility 在导入时会忽略失败模块。日志会列出未加载插件。安装对应可选依赖到同一环境后重新启动；例如在 pipx 环境可用 `pipx inject vol3-tui <package>`。缺少可选依赖不影响核心进程/网络/文件插件。

### 如何确认 `--symbol-dirs` 是否生效？

运行后查看“镜像信息”的搜索目录数，或按 `F3` 查看已保存的额外目录。插件失败时的日志会列出实际搜索目录。也可以在“全部”标签运行 `isfinfo.IsfInfo` 查看 Volatility 认识的 ISF（大目录下可能较慢）。

### 导出会覆盖镜像吗？

不会对镜像路径或镜像内容自动写入。F2 导出默认在 `~/vol3-tui-exports` 生成带时间戳的新文件；覆盖已有导出文件需要二次确认。插件 dump 文件使用配置的导出目录；如果导出目录被设置成镜像目录，日志会警告。请始终核对导出路径。

### 为什么排序后详情第二行不见了？

每轮排序、过滤都会重建当前视图，并把光标和详情更新到新视图第一行。详情面板标题里的“第 N 行”是原始未过滤结果中的行号，不是屏幕上的可见序号。

### 如何录制演示？

```bash
asciinema rec vol3-tui.cast --overwrite
vol3-tui /path/to/memory.raw
# 演示：选择插件、F5、F6 取消、Ctrl+F 过滤、F2 导出
exit
```

本仓库不包含录屏文件或真实镜像截图。

## 架构

```text
vol3_tui/
├── app.py                 Textual App、快捷键、会话状态与布局
├── cli.py                 vol3-tui 命令入口
├── config.py              TOML 配置、原子写入
├── volatility_service.py  插件发现、requirement/参数、执行、TableData
├── plugin_catalog.py      分类、快捷插件、过滤
├── symbol_manager.py      镜像只读探测、ISF 搜索与缺失提示
├── workers.py             子进程任务、协议、取消、错误封装
├── worker.py              子进程协议入口
├── exporters.py           CSV/JSON 原子导出
└── widgets/
    ├── results_table.py   结果表格过滤/排序/详情消息
    ├── parameter_form.py  动态参数表单
    ├── export_screen.py   导出对话框与覆盖确认
    ├── symbol_dirs.py     符号目录编辑器
    ├── help_screen.py     快捷键/符号表帮助
    ├── details.py         行详情
    ├── log_panel.py       日志
    ├── progress.py        进度
    └── image_info.py      镜像信息
```

关键设计：

- 插件通过 `contexts.Context`、`automagic.available/choose_automagic`、`framework_plugins.construct_plugin` 和插件 `run()` 执行；参数写入 `plugins.<PluginClass>.<name>`。
- 用户态插件参数只从顶层简单 `Requirement` 生成；配置名使用 Volatility 的 `path_join`。
- 结果统一转换为 `TableData(columns, rows)`；值在服务层转成 JSON 安全标量，UI 负责显示格式。
- 插件运行在独立子进程中。父进程使用 JSON Lines 协议接收 `progress` / `log` / `result` / `error` 事件；取消通过进程组信号完成，不使用协作式“下次回调才退出”的限制。每次任务的显式下载开关随 payload 传给子进程，仅在子进程内按该任务设置离线或允许下载。
- 未使用 shell 拼接；镜像和输出都通过 Python 文件 API 传递路径。

## 路线图

- 真实样本 CI：Windows/Linux/macOS 镜像 + 匹配 ISF，覆盖成功插件验收
- 虚拟滚动/分页、流式结果和导出进度
- 基于 Volatility SQLite 符号缓存做 banner/PDB 精确匹配提示
- 下载模式的会话内切换（带二次确认）、下载进度/取消与更明确的错误分类
- 多镜像会话、历史、参数预设、缓存
- 更好的 OS 探测（结合 `banners` 和 layer 信息）
- 可选主题和 Renderer 接入

## 许可

MIT。见 [`LICENSE`](LICENSE)。
