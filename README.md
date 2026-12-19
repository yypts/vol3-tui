# vol3-tui

用 Textual 构建的**终端内存分析界面**：在 Linux 终端里离线分析内存镜像，默认直接调用 Volatility 3 的 Python API 和插件，不解析 CLI 输出，不重写插件逻辑；同时可在界面中切换到 Volatility 2 引擎。Linux x86_64 发行包内置官方 Volatility 2 standalone（自带 Python 2.7 运行时和依赖），开箱即可使用 Vol2 插件和 profile，也可外接自定义 Vol2。

- 只读打开镜像，不需要 root
- 左侧顶部切换 Volatility 3 / Volatility 2 引擎；Vol2 模式可输入 profile
- Linux x86_64 包内置官方 Volatility 2 standalone 运行时（含 Python 2.7、pycryptodome、distorm3 等依赖），无需另装 Python 2
- 插件发现、参数表单、后台执行、进度与取消
- 结果表格支持列排序、全字段过滤/高亮、十六进制/ASCII 自动分列、单元格复制、行详情、CSV/JSON 导出
- HexBytes 与 Vol2 已知 Bytes 字段自动展开为 `<列> (hex)` 和 `<列> (ASCII)` 两列，可分别复制、过滤、排序和导出
- 后台 CSV/JSON 导出：进度对话框、行数进度、可取消，保持原子替换与临时文件清理
- 命名参数预设：按引擎与插件保存/加载/删除参数组合，持久化到配置目录的 `presets.json`
- 结果分页浏览（每页 500 行，上页/下页按钮或 Alt+←/Alt+→），过滤/排序/导出仍覆盖全部结果
- Vol2 内置 Profile 选择器与本次会话全局选项表单（dtb/kdbg/kpcr/cookie/shift*/force）
- 有结果时切换引擎先确认；F8 经确认后切换本次会话的 Vol3 符号下载模式；F7 聚焦引擎选择器
- 自动探测 OS 类型，提示/管理本地 ISF 符号表
- 默认离线；可用 `--download-symbols` 显式允许联网下载 Volatility 3 支持的符号
- 默认只使用本地符号目录，缺失时给出可操作提示

当前版本 `0.7.0`，面向 Linux x86_64。已用 Python 3.13.5、Volatility 3 2.28.2、Textual 8.2.8 和官方 Volatility 2.6.1 Linux standalone（运行 `--info` 报 `2.6`）开发与测试。内置 Vol2 是官方未修改的 GPLv2 可执行文件；详见[许可](#许可)。

> 需要真实镜像验收 Windows/Linux 常用插件的用户，请提供镜像和对应符号表；本仓库没有附带真实内存镜像或完整的操作系统符号表。Vol2 自动化已覆盖内置真实运行时的 `--info`、插件加载和 `lsadump` 参数表单，但未完成真实 Windows 镜像上的 `lsadump` 结果验收。验证范围见[测试与验证](#测试与验证)。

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

**Volatility 2 模式**：

- Linux x86_64 源码包/安装包内置官方 Volatility 2.6.1 Linux standalone（位于包内 `vendor/volatility2/`）。它是自包含的 PyInstaller 运行时，包含 Python 2.7 与 `pycryptodome`、`distorm3` 等依赖；`--info` 无导入失败，`lsadump`、`hashdump`、`cachedump`、`apihooks` 等可加载。
- 因此本发行包**不需要**在系统上另装 Python 2 或 Volatility 2。内置运行时仅支持 Linux x86_64。
- 仍可外接自己的 Vol2：`--vol2-command` 指向打包可执行文件，或 `--vol2-python` + `--vol2-path` 指向 Python 2 环境和 `vol.py`/源码目录；外接环境中的可选依赖由你自行安装（例如 `pycryptodome`、`distorm3`）。
- 内置二进制的许可证、源码出处、哈希和说明见包内 `vendor/volatility2/NOTICE.txt` 与 `LICENSE.txt`。Vol2 采用 GPLv2，与 vol3-tui 的 MIT 代码分开授权。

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
3. 按 `F5` 打开参数表单并运行；`F6` 取消。表单顶部的“参数预设”可保存/加载/删除当前插件的参数组合。
4. 点击结果表头排序，`Ctrl+F` 聚焦结果过滤框；输入文本即时过滤并高亮。用方向键或鼠标选择单元格，`F4` 复制完整字段。
5. 结果超过 500 行时分页显示，用上页/下页按钮或 `Alt+←`/`Alt+→` 翻页；过滤、排序、详情和导出仍针对全部结果。
6. `F2` 在后台导出；界面显示行数进度并可取消。默认导出为新的时间戳文件，已有文件需要再次确认才会覆盖。
7. `F7` 聚焦引擎选择器；有结果时切换引擎会先确认。`F8` 经确认后可临时切换本次会话的 Vol3 符号下载模式。
8. Vol2 模式可在左侧点击“内置 Profile…”选择 profile，或点击“全局选项…”设置 `dtb`/`kdbg`/`kpcr`/`cookie`/`shift*`/`force`（仅本次会话）。

镜像格式是通过文件签名给出提示。Vol3 模式下实际解析由 Volatility 3 的 layer stacker 完成，支持 raw/dd、LiME、AVML、ELF core、Windows crash dump 等 Volatility 能处理的格式；Vol2 模式则由 Vol2 运行时根据其自身地址空间支持处理。UI 还可能把 gzip/xz 头识别为压缩容器；这不代表对应引擎一定能自动解开它。

### 使用 Volatility 2 引擎

Linux x86_64 发行包已内置官方 Volatility 2 standalone 运行时，最简单的用法不需要再提供 Vol2 路径：

```bash
vol3-tui /path/to/windows.raw \
  --engine vol2 \
  --vol2-profile Win7SP1x64
```

也可以启动后在左侧顶部切换引擎；把 `[engine] name = "vol2"` 和 `[vol2] profile = "Win7SP1x64"` 写入配置即可常驻。内置运行时的细节：

- 来源是 Volatility 2.6.1 release 的 `volatility_2.6_lin64_standalone.zip`（官方未修改的可执行文件）。它是 PyInstaller onefile，自带 Python 2.7、`pycryptodome`、`distorm3` 等依赖。
- 在当前环境实测：`--info` 无导入失败，版本行报 `Volatility Foundation Volatility Framework 2.6`，共 265 个插件、45 个 profiles；`lsadump`、`hashdump`、`cachedump`、`apihooks` 等均可加载。
- 内置运行时仅支持 Linux x86_64，需要操作系统的 `glibc`；PyInstaller onefile 还会在运行时解包到系统临时目录（若 `/tmp` 是 `noexec` 可能需要改用自定义 Vol2）。
- 源码包以及 `pip`/`pipx` 安装后的包内位于 `src/vol3_tui/vendor/volatility2/`（安装后为 `vol3_tui/vendor/volatility2/`）。出处、SHA-256 和许可证见同目录 `NOTICE.txt`、`LICENSE.txt`；Vol2 是 GPLv2，vol3-tui 自身是 MIT。
- 自动选择顺序：显式 `--vol2-command` → 显式 `--vol2-python` + `--vol2-path` → 内置运行时 → `PATH` 中的 `volatility`。程序会检查路径可执行，并运行 `--info` 要求返回 Volatility 2.x。
- 仍可外接自己的 Vol2；例如：

```bash
# 自己的打包 Vol2 可执行文件（覆盖内置运行时）
vol3-tui /path/to/windows.raw \
  --engine vol2 \
  --vol2-command /opt/volatility2/volatility \
  --vol2-profile Win7SP1x64

# Python 2.7 + Volatility 2 源码；--vol2-path 可以是源码目录或 vol.py
vol3-tui /path/to/windows.raw \
  --engine vol2 \
  --vol2-python /usr/bin/python2.7 \
  --vol2-path /opt/volatility2 \
  --vol2-profile Win7SP1x64
```

- 外接源码模式需要你自己的 Python 2.7 环境和尚未包含的插件依赖；缺少 `pycryptodome` 时 `lsadump`/`hashdump`/`cachedump` 等可能不会出现在列表里，日志会显示 `--info` 的导入失败信息。内置运行时已包含这些依赖。
- 已有结果时切换引擎会先弹出确认；确认后会清空旧结果/详情并重新加载插件，运行任务或初始化期间不能切换。切换到 Vol2 后，左侧显示 Profile 输入框和“内置 Profile…”“全局选项…”按钮；可直接编辑 Profile，配置在退出时保存。
- Vol2 插件列表来自 Vol2 命令的 `--info`，插件参数表单来自 `plugin -h`；执行时调用 `--filename=... --output=json --output-file=<临时文件> --profile=... <plugin> [插件选项]`。因此插件必须实现 Vol2 的 unified output/JSON 渲染；不支持 JSON 的插件会显示错误。
- 插件参数表单显示 Vol2 的插件级选项（例如 LSADump 的 `sys-offset`/`sec-offset`）。`--profile` 在侧栏输入；另外“全局选项…”表单可设置本次会话的 `dtb`、`kdbg`、`kpcr`、`cookie`、`shift`、`physical_shift`、`virtual_shift`、`force`，不会写入配置。`--write`、`--output*`、`--profile` 等仍由程序控制，界面不接受覆盖。
- “内置 Profile…”列出 Vol2 `--info` 返回的 profile，可过滤后按 Enter/点击选择；内置列表外的自定义 profile 仍可手动输入，镜像信息会标记“未在内置列表”。
- Vol2 的 `Bytes` 列（例如 `lsadump`、`malfind`、`clipboard`、`dumpcerts`、`dumpfiles`、`apihooks`、`mbrparser` 的已知列）会自动拆分为 `<列> (hex)` 和 `<列> (ASCII)` 两列；其他地址/十六进制字段按 JSON 中的数值显示。
- Vol2 不使用 Vol3 的 ISF 符号目录、`F3` 符号管理或 `--download-symbols`；这些只属于 Volatility 3。Vol2 的内核匹配由 Profile 决定，缺少 profile 时多数插件会失败，`imageinfo` 等少数可在未设置时运行。
- 内置运行时只作为外部子进程执行，不修改 Vol2 二进制或源码。如果希望把 Vol2 放在容器里，可以自行提供可执行包装脚本作为 `--vol2-command`，由包装脚本负责把镜像和 `--output-file` 临时目录映射进容器；项目不提供该包装器。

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
| `F7` | 聚焦引擎选择器；有结果时切换引擎会弹出确认 |
| `F8` | 经确认后切换本次会话的符号下载模式（仅 Volatility 3） |
| `F4` | 复制当前选中的结果单元格（完整值） |
| `F2` | 后台导出当前结果（显示进度，可取消） |
| `Ctrl+F` | 聚焦结果过滤框 |
| `Alt+←` / `Alt+→` | 结果上一页 / 下一页（每页 500 行） |
| `F1` | 帮助 |
| `F3` | 管理额外符号目录（仅 Volatility 3；Vol2 模式会提示不可用） |
| `Ctrl+L` | 显示/隐藏日志面板（会记住） |
| `Ctrl+Q` | 退出；运行中的任务会被终止 |
| `Ctrl+C` | 任务运行时取消；空闲时复制当前选中单元格 |
| `↑` / `↓` / `←` / `→` | 在结果表格中选择行和单元格，详情随行更新 |
| `Esc` | 关闭对话框或取消表单 |

也可以在结果表格上点击列标题排序。切换排序不会丢弃过滤条件，并会回到第 1 页。复制使用终端 **OSC 52** 写入剪贴板：需要终端支持；在 tmux 中可能还需要 `set -g set-clipboard on`。如果复制后没有效果，使用 `F2` 导出到文件。

## 界面说明

- **镜像信息**：路径、大小、识别格式、当前引擎及其版本；Vol3 模式显示启发式 OS 结果、下载模式、符号候选数量和已发现插件数；Vol2 模式显示当前 Profile、Profile 是否在内置列表、运行时是内置还是外接、活动全局选项数量以及已发现插件数。OS 和符号数只是初始提示：Vol3 的 OS 可由插件成功执行后确认，ISF 是否真正匹配由插件运行时决定；下载模式会明确显示“禁用（离线）”或“允许（仅 Windows PDB）”。
- **引擎与 Profile**：左侧顶部“引擎”下拉框（`F7` 聚焦）可在 Volatility 3 / Volatility 2 之间切换；已有结果时会先弹出确认，确认后清空旧结果并重新加载插件。Vol2 的 Profile 输入框只在该模式显示，接受任意 Vol2 profile 名（例如 `Win7SP1x64`），编辑时会更新镜像信息和快捷列表；配置在退出时保存。旁边的“内置 Profile…”列出 `--info` 返回的 profile，可过滤后按 Enter/点击选择；列表外的自定义 profile 仍可手动输入（镜像信息会标记“未在内置列表”）。
- **快捷插件**：按识别到的 OS（Vol2 模式下按 Profile 前缀，未知/未设置时按镜像启发式 OS 或回退全部）列出常用入口，例如 Vol3 的 `windows.pslist`、`windows.pstree`、`windows.netscan`、`linux.pslist`、`linux.bash`；或 Vol2 的 `pslist`、`pstree`、`netscan`、`lsadump`、`linux_pslist`。任意插件的完整列表始终在“全部”标签中。
- **全部插件**：按名称/描述搜索，按功能分类过滤，例如“Windows / 进程”“Linux / 网络”“Windows / 凭据与安全”。未加载的插件通常是缺少可选依赖，日志会说明；Vol2 的插件列表来自 Vol2 `--info`。
- **参数表单**：Vol3 根据插件 requirement 自动生成，支持布尔开关、文本、整数、下拉选项、逗号分隔列表；必填项没有默认值时不能为空。复杂、嵌套、符号表/翻译层等内部 requirement 不显示，由 Volatility automagic 负责满足。Vol2 模式从 `plugin -h` 的帮助文本生成插件级选项，支持文本和布尔开关；`--profile` 仍在侧栏。Vol2 的“全局选项…”表单提供本次会话的 `dtb`、`kdbg`、`kpcr`、`cookie`、`shift`、`physical_shift`、`virtual_shift` 和 `force`；不写入配置，其他全局/输出选项仍由程序控制。
- **结果**：单元格已转换为适合终端和 JSON 的形态，例如 Hex 显示为 `0x...`、bytes 显示为文本或十六进制、缺失值显示为 `N/A` 或 `-`。`HexBytes` 字段和 Vol2 已知 `Bytes` 字段会自动展开为两列：`<列> (hex)` 与 `<列> (ASCII)`，每列按每 16 字节一行对齐显示（不可打印字节在 ASCII 列显示为 `.`）。两列可以分别过滤、排序、按 `F4` 复制和导出；复制 hex 列只得到十六进制字节，复制 ASCII 列只得到 ASCII 文本。缺失值在 hex 列保留原占位符（如 `N/A`/`-`），ASCII 列为空。表格内长单元格最多显示 300 字符 / 6 行并带省略号，详情使用完整值。结果每页最多渲染 500 行；超过一页时工具栏显示上页/下页按钮和页码，过滤/排序/详情/导出仍基于全部结果。分页会保留原始行号，切换过滤或排序后回到第 1 页。
- **复制**：用方向键或鼠标选择结果表格中的单元格，按 `F4` 复制完整值；没有任务运行时 `Ctrl+C` 也可以复制。有任务运行时 `Ctrl+C` 仍用于取消任务。
- **详情**：下方显示当前行的完整字段，Field 名和值均来自 plugin 的 TreeGrid（Vol2 来自 JSON 行列）。
- **日志**：显示任务状态、插件日志、错误与符号表提示；过长内容可滚动。Vol2 子进程的 stderr 会逐行进入日志，终端控制字符在显示前被清理。
- **进度**：显示插件 progress callback 的百分比与描述。进度 callback 由 Volatility 插件决定频率；Vol2 模式显示启动、JSON 解析等阶段进度。

## 符号表（ISF，仅 Volatility 3）

Volatility 3 需要匹配目标内核的 Intermediate Symbol Format 文件。`vol3-tui` 默认只检查本地目录并把这些目录配置给 Volatility；只有显式开启下载时，才会允许 Volatility 的联网符号流程。Volatility 2 使用自己的 profile 和符号机制，不读取这些 ISF 目录，也不使用本节的下载开关。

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
- 界面中按 `F8` 可在确认后切换**本次会话**的下载模式；不会写入配置，退出后恢复启动设置。Vol2 模式下不可用。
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

[engine]
# "vol3" 使用 Volatility 3 Python API；"vol2" 使用内置/配置的 Volatility 2 CLI。
name = "vol3"

[vol2]
# 留空即使用包内置的 Linux x86_64 Vol2 运行时（推荐）。
# 如要外接自定义 Vol2，二选一：设置 command，或同时设置 python + path。
# 命令行 --vol2-command / --vol2-python / --vol2-path 会覆盖这里并在退出时保存。
command = ""
python = ""
path = ""
# 例如 Win7SP1x64；也可以启动后在界面左侧 Profile 输入框修改。
profile = "Win7SP1x64"
```

行为说明：

- 保存符号目录、导出目录、上次镜像路径、日志面板可见性和 `download_symbols` 设置；也保存 `[engine].name` 以及 `[vol2]` 的 `command`、`python`、`path`、`profile`。
- 默认引擎是 `vol3`。`--engine vol2` 或界面左侧引擎切换会改变当前引擎；界面切换会在退出时保存。命令行 `--vol2-*` 覆盖配置中的对应值。
- 已有结果时切换引擎会先确认，确认后清空旧结果并重新加载插件；插件运行或引擎初始化期间禁止切换，避免把不同引擎的状态混在一起。
- 选择顺序为 `--vol2-command` → `--vol2-python`+`--vol2-path` → 内置运行时 → `PATH` 的 `volatility`。`[vol2]` 相关字段留空时落到内置运行时；源码模式必须同时提供 Python 2 解释器和 `vol.py`/源码目录。
- 默认导出目录是 `~/vol3-tui-exports`。
- `[network].download_symbols` 默认为 `false`；设为 `true` 才会持久允许 Volatility 3 符号联网下载。它对 Vol2 不生效。
- 命令行 `--download-symbols` / `--no-download-symbols` 只覆盖**本次运行**，不会改写配置中的值。
- 开启下载不会改变 Linux/macOS 的符号要求；自动下载主要只支持 Windows PDB。
- `--symbol-dirs` 可以重复指定，一次传入多个目录时用分号分隔；它会**替换**当前配置里的额外符号目录，并在退出时记住。这些目录排在 Volatility 内置目录之前。
- `F3` 只编辑 Vol3 的“额外目录”；Volatility 内置目录始终保留，不能在这里删除。Vol2 模式不扫描 ISF。
- 导出成功后，配置的导出目录会更新为本次导出文件所在目录，供下次默认使用；取消或失败不会改动它。
- 参数预设位于配置文件同目录的 `presets.json`，由表单内的预设区读写，不写入 `config.toml`；预设文件损坏时不会覆盖它。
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
    "tool": "vol3-tui 0.7.0",
    "engine": "vol3",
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
- 导出在后台线程执行，界面保持响应；进度窗口显示格式、目标路径、行数进度，可按 `Esc` 或“取消导出”请求取消。取消/失败会删除临时文件，已有目标文件保持不变，只有完整写入后才原子替换。
- 取消是行间协作检查；退出时若导出仍在进行，会请求取消并最多等待 5 秒。
- JSON 元数据包含 `engine`（`vol3`/`vol2`）；Vol2 模式下还会包含当前 `profile`，如本次会话设置了全局选项则包含 `vol2_global_options`。Vol2 的 `plugin` 字段是命令名（如 `lsadump`）。

**插件产生的文件**（例如启用 `dump` 这类参数时）不由 F2 导出，而是由插件在运行时写到配置的导出目录。文件名会自动去重；如果导出目录与镜像目录相同，日志会给出警告。默认配置不会将任何文件写入镜像目录。插件文件写完后会在日志里显示保存路径。

## 参数预设

带可配置参数的 Vol3 / Vol2 插件表单顶部提供“参数预设”区：

- 下拉列表列出当前引擎、当前插件已保存的预设；默认是“（无预设）”。
- 填写当前参数后输入名称并点击“保存当前参数”；保存前会按当前插件 requirement 检查必填项和类型。同名预设在同引擎/插件下会被覆盖。
- 选中预设后点击“加载”会把所有字段重设为该预设；删除需连续点击两次“删除”确认。
- 预设只保存表单参数的原始值，不保存结果、符号、Vol2 Profile、Vol2 全局选项、镜像路径或导出设置，也不会自动执行插件。
- 作用域是“引擎 + 插件”：Vol3 的 `windows.pslist.PsList` 与 Vol2 的 `pslist` 分开，切换镜像/Vol2 Profile 后同一插件仍共用预设。
- 默认保存到 `<config.toml 所在目录>/presets.json`，即通常是 `~/.config/vol3-tui/presets.json`；使用 `--config` 时跟随该配置文件所在目录。文件采用临时文件加原子替换写入。
- 预设文件损坏或结构不符合预期时，程序会在启动时警告并禁用本次运行的预设区，不会覆盖该文件；修复或删除文件后重启即可。
- 预设文件可能包含你保存的参数值（例如地址或其他分析选项），请按普通用户配置数据保护，不要随意分享。

示例结构：

```json
{
  "version": 1,
  "presets": {
    "vol2": {
      "lsadump": {
        "常用偏移": {"sys-offset": "0x...", "sec-offset": "0x..."}
      }
    }
  }
}
```

Vol2 的“全局选项…”表单、Profile 选择器和临时下载模式不属于参数预设；它们的保存范围分别见上文。

## 权限与安全

- 镜像只用读方式打开；本工具不会写入镜像文件，也不会修改镜像所在目录，除非你明确通过配置把导出目录指向那里，或通过 F2 选择该目录中的路径。Vol2 模式也不传 `--write`，但 Vol2 插件自身实现的文件写行为仍由对应 Vol2 运行时决定。
- 不要求 root，不申请设备或内核权限。
- 不构造 shell 命令。Vol3 插件通过 Volatility 3 Python API 执行；后台子进程由 `subprocess` 以参数列表启动同一个 Python 解释器的 `-m vol3_tui.worker`，不经过 shell。Vol2 模式则在 worker 内以参数列表直接启动内置或配置的 Vol2 命令，同样不经过 shell。
- 内置 Vol2 是官方未修改、GPLv2 许可的 standalone 可执行文件，始终在独立子进程中运行；Python 3 的 TUI/worker 不导入 Vol2 模块。
- Vol2 命令的输入只来自配置的路径、文件名、临时 JSON 输出路径、`profile`、插件 `-h` 解析出的插件级选项，以及全局选项表单白名单中的 `dtb`/`kdbg`/`kpcr`/`cookie`/`shift`/`physical_shift`/`virtual_shift`/`force`。`--write`、`--output`、`--output-file`、`--profile` 等仍由程序控制，表单值不能覆盖；插件名和选项名在构造参数前还会做格式校验。
- Vol3 符号表默认只从本地读取。执行进程设置 Volatility 的离线模式，并禁用了会回退到 Microsoft Symbol Server 的 `PDBUtility.download_pdb_isf` 入口。Vol2 模式不启用本工具的符号扫描/下载，也不向 Vol2 传递相关选项；内置或外接 Vol2 及其插件自身的联网行为由该 Vol2 运行时决定。
- 只有显式传入 `--download-symbols`、在界面按 `F8` 并确认、或把配置 `[network].download_symbols` 设为 `true`，才会恢复 Vol3 的 PDB 下载入口并清除离线标志。`F8` 只影响本次会话，不写配置；下载使用 Volatility 官方路径，可能访问 Microsoft Symbol Server；目前仅 Windows PDB 自动下载有效。
- 启动时不会因为开启下载就主动联网；只有运行插件且 Volatility 需要且本地缺失符号时才可能下载。`--download-symbols` 不持久化，配置中的开启状态会持久化。
- 没有统一的“下载全部符号”按钮；`F8` 只是本次会话的模式开关（有确认），Linux/macOS 的 ISF 仍需本地生成。切换下载模式不会修改镜像或导出目录。
- 过滤、日志和详情显示前会清理终端控制字符，避免镜像中的恶意字符串直接驱动终端；Vol2 的 stderr 同样在进入日志前清理。
- 子进程在独立会话中运行；取消会终止整个子进程组。Linux 上下文中还会设置父进程死亡信号，避免 TUI 异常退出后留下长时间运行的插件子进程；Vol2 子进程位于 worker 进程组内，取消或 worker 退出时也会收到终止信号。
- Vol2 的 JSON 结果和 stdout/stderr 临时文件写在系统临时目录，任务结束或取消后清理；Vol2 插件主动写到 cwd（导出目录）的产物不会自动删除。
- 参数预设以明文 JSON 保存在配置目录，可能包含你保存的目标参数；请按配置数据保护。程序不会自动执行预设，只有显式加载后运行才会使用其中参数。
- F2 导出在本地后台线程中只写用户确认的路径；取消/失败清理同目录临时文件。覆盖已有文件仍需导出对话框中的二次确认。

## 测试与验证

运行测试：

```bash
python3 -m venv .venv
.venv/bin/pip install -e '.[dev]'
.venv/bin/pytest
```

当前仓库的测试覆盖：

- 参数 requirement 元数据提取、必填校验、类型转换、列表、布尔、选项
- TreeGrid 到 `TableData` 的转换，Hex/bytes/DateTime/缺失值归一化；HexBytes/强制 Bytes 列拆分为 hex/ASCII 两列、缺失值和全缺失列
- CSV/JSON 内容、原子写入、覆盖保护、默认文件名、行级进度、取消事件和临时文件清理
- OS 启发式探测、镜像格式识别、符号目录解析、缺失提示
- 子进程 worker 的进度/日志/结果/错误协议、异常退出处理、真实取消
- Textual 启动、插件表单、结果过滤/排序、详情、HexBytes/Vol2 Bytes 的独立 hex/ASCII 列、可变行高、单元格选择、F4/Ctrl+C 复制、F2 UI 导出、F6 UI 取消
- 结果分页（默认每页 500 行）、上页/下页按钮、Alt+←/→、过滤/排序重置页码和摘要
- 后台导出线程与进度弹窗：慢速导出器下验证进度更新、取消按钮、导出状态清理；取消不会生成目标文件
- 参数预设 JSON 存储：作用域隔离、名称/值校验、原子替换、损坏文件拒绝加载、失败回滚
- 参数表单 UI：预设保存、修改字段后加载恢复、删除，以及损坏预设文件时的启动警告
- F7 聚焦引擎选择器、有结果时引擎切换的确认/取消、F8 下载模式的确认/取消与会话状态（不改配置）
- Vol2 内置 Profile 过滤选择器、全局选项表单（dtb/force）、白名单校验、payload 传递和导出元数据
- 结果表格中的字面 `[`、`]` 不被当作 Rich markup 解析；复制始终保留完整字段
- CLI 帮助/错误退出、`--symbol-dirs` 在镜像参数之前或之后的位置解析
- Vol2 配置段、CLI `--engine`/`--vol2-*` 覆盖、引擎与 Profile 配置往返及非法值校验
- Vol2 `--info`/插件 `-h` 文本解析，快捷插件分类，全局选项过滤，命令行构造与注入校验
- Vol2 worker 通过 fake CLI 验证 JSON 结果解析、Bytes→独立 hex/ASCII 列、错误事件和取消
- 内置真实 Vol2 standalone 的自动选择优先级、`--info` 解析、`lsadump`/`hashdump`/`cachedump` 加载以及 `lsadump` 参数选项解析
- Textual 界面从 Vol3 切换到 Vol2、编辑 Profile、异步读取 Vol2 参数、运行插件、导出含 engine/profile 的 JSON、再切回 Vol3；确认 Vol2 不会触发 Vol3 的 OS 确认/符号逻辑
- 插件产生文件的导出目录隔离、不覆盖已有文件、离线 PDB 下载入口禁用
- `--download-symbols` / `--no-download-symbols` 与配置优先级；允许下载时恢复原始 PDB 下载入口
- 下载状态下的缺失提示会区分 Windows PDB 自动下载与 Linux/macOS 本地 ISF 要求

本环境中的手工验证还包括：

- 用 `1 MiB` 合成镜像启动真实 TUI，识别为 Linux 并加载 181 个插件
- 通过真实子进程运行 Volatility 自带 `frameworkinfo.FrameworkInfo`，得到 438 行结果，并从界面导出 CSV
- 通过界面运行 `linux.pslist.PsList`，确认在缺少匹配 ISF 时显示可操作提示且不崩溃
- 在真实 tmux 会话中用 `pipx install` 安装后的 `vol3-tui` 入口启动、选择插件并退出
- 在真实 tmux 会话中以 `--download-symbols` 启动，确认启动通知、镜像信息中的下载模式和日志都显示允许；退出后配置仍为 `download_symbols = false`（该命令行开关不持久化）
- 分别以允许/禁止下载的 `PluginJob` 运行 `frameworkinfo.FrameworkInfo`，确认开关被传入子进程并进入对应的 Volatility 网络模式
- 官方 Volatility 2.6.1 Linux standalone 在包内直接运行：`--info` 无导入失败，解析出 265 个插件、45 个 profile，`lsadump`/`hashdump`/`cachedump`/`apihooks` 可加载；`lsadump` 参数表单解析出 `sys-offset`/`sec-offset`
- 用 Docker 内 Python 2.7 的 Volatility 2.6.1 源码确认 `--info` 与 `plugin -h` 输出结构，并用解析器处理真实输出样本
- 用 `tests/vol2_fake.py` 作为受控 Vol2 CLI，端到端验证工作进程协议、错误与取消、界面引擎切换、Profile 编辑、参数表单和结果导出
- 从 0.6.0 包在干净 Python 3 venv 中重装后，不配置任何 Vol2 路径即自动使用内置运行时；在安装版中打开真实 `lsadump` 参数表单，解析出 `sys-offset`、`sec-offset`，并保存/加载/删除参数预设
- 真实 tmux 会话中启动安装版的 Vol2 引擎，确认显示 265 个 Vol2 插件、标题/状态区和日志标出 `Volatility 2 2.6` 与内置运行时，并打开参数表单
- 0.6.0 安装版界面测试覆盖分页、后台导出进度/取消、参数预设、下载模式确认、Profile 选择器、全局选项表单及引擎切换确认；在干净安装中验证后台导出取消/成功路径，真实 tmux 核对参数预设区和新增状态显示
- 0.7.0 干净安装中验证 HexBytes 与受控 Vol2 `lsadump` 的 hex/ASCII 拆分列、F4 分别复制 hex 与 ASCII、CSV/JSON 两列导出；真实 tmux 核对 `Data (hex)` / `Data (ASCII)` 两列显示
- `vol3-tui --help`、干净虚拟环境安装后的控制台入口检查

**没有完成真实 Windows/Linux 内存镜像的成功插件验收**：当前环境没有用户镜像和匹配的 OS 符号表。Windows/Linux 常用插件是否成功取决于真实镜像和 ISF；请不要把合成镜像上的结果当作真实系统结论。`frameworkinfo` 的成功只验证了服务层、子进程协议和界面链路，不验证具体 OS 插件的语义。也没有在真实 Windows 内核镜像上触发 Microsoft PDB 的下载与转换，也没有在真实 Windows 镜像上运行 LSADump；已验证的是显式开关传递、离线/允许模式切换、允许时恢复 Volatility 原始 PDB 下载入口、LSADump 插件加载，以及用合成 HexBytes 数据验证 hex/ASCII 分列渲染和独立复制。实际 `lsadump` 的凭据语义仍取决于真实镜像、符号表和 `pycryptodome`。**Volatility 2 模式也没有在真实内存镜像上完成成功插件验收**：内置真实 Vol2 运行时已验证 `--info`、插件加载、`lsadump` 参数解析和界面链路；实际 `lsadump` 等插件在真实 Windows 镜像上的结果仍取决于镜像、profile 和 Vol2 版本，尚未验收。

## 已知限制与未实现功能

MVP 范围与原因：

- **真实镜像验收缺失**：需要用户提供镜像和符号表；仓库不附带真实内存镜像。当前自动化测试不依赖真实镜像；Vol2 内置运行时的目录与选项解析已验收，但未做真实 Windows 镜像上的 `lsadump` 结果验收。
- **内置 Vol2 运行时仅支持 Linux x86_64**：发行包附带官方 Volatility 2.6.1 standalone（PyInstaller onefile，自带 Python 2.7 和依赖）；其他平台/架构需外接自己的 Vol2。它会在运行时解包到临时目录，需要可执行的 `/tmp` 或通过 `TMPDIR` 指向可执行目录；`--info` 报版本 2.6，属于较旧的官方 standalone，若需要更新的 Vol2 源码或额外插件请外接。项目不修改 Vol2。
- **Vol2 仅支持 JSON unified output 插件**：内置/外部 Vol2 都用 `--output=json` 写临时文件后解析；没有实现 unified output 的插件会失败并显示提示。旧式 text 渲染插件无法在结果表中显示。
- **Vol2 参数范围仍有限**：插件级选项从 `plugin -h` 解析；额外提供本次会话的全局选项表单（`dtb`/`kdbg`/`kpcr`/`cookie`/`shift`/`physical_shift`/`virtual_shift`/`force`），但不暴露 `cache`/`tz`/`location` 等其余全局选项，且这些高级选项不持久化。Profile 仍可自由输入，选择器只列出内置列表；程序不阻止列表外名称，快捷列表按 Profile 前缀/镜像探测启发式分类。
- **Vol2 的 JSON 丢失包装类型**：`Address`/`Hex` 在 JSON 中成为普通整数，界面不会逐个恢复其十六进制展示；已知插件的 `Bytes` 列已拆分为独立 hex/ASCII 列。`printkey` 的 `ValData` 可能是文本也可能是 Bytes，未做自动转换以避免误判。
- **OS 自动识别是启发式（Vol3）**：Volatility 3 没有全局 OS 探测 API；本工具读取镜像前缀匹配内核字符串。压缩镜像、签名不在前缀内或混合内容可能返回未知。Vol3 插件成功执行后会用插件所属 OS 确认；Vol2 不使用该结果确认 OS，识别结果不应作为鉴定结论。
- **自动下载需显式开启，且只支持 Vol3 的 Windows PDB**：默认离线。可用 `--download-symbols`（仅本次）、界面 `F8`（仅本次，需确认，不写配置）或配置 `[network].download_symbols = true`（持久）开启。Linux/macOS 的 ISF 仍需与 banner 匹配的本地文件，不能由当前自动流程获得。Vol2 不参与该流程。
- **下载行为与目标目录由 Volatility 控制**：不会显示单独的下载进度/取消条；网络错误会出现在插件日志。建议用 `--symbol-dirs` 指定可写目录，否则可能写入 Volatility 找到的第一个可写符号目录。
- **结果分页但未做虚拟滚动/流式结果**：每页最多渲染 500 行，上页/下页按钮与 Alt+←/→ 翻页；过滤、排序、详情和导出仍处理完整结果。结果仍整体在内存中，极大插件可能占用较多内存。
- **参数表单仅覆盖顶层简单 requirement**：复杂/嵌套 requirement、SymbolTableRequirement、TranslationLayerRequirement 等由 automagic 管理，不生成表单。不是所有 Volatility CLI 选项都有 UI。
- **符号状态是候选计数**：不解析 ISF 验证 banner/PDB GUID 是否匹配，也不展开 ZIP 内 ISF。实际匹配由 Volatility 运行时决定，这也是缺少匹配符号时仍看到“候选 ISF”的原因。
- **没有多镜像会话/多标签、运行历史、结果缓存、命令面板、主题切换、Renderer 插件模式**：这些仍是后续增强项，本版本不做。
- **参数预设按引擎 + 插件共享**：不按镜像、插件版本或 Vol2 Profile 隔离；插件参数定义变化后旧预设可能无法应用（界面会提示）。预设只保存参数，不保存结果、符号或执行历史。
- **仅 Linux（内置 Vol2 仅 x86_64）**：进程会话、信号和父进程死亡信号逻辑面向 Linux；内置 Vol2 还只支持 Linux x86_64，其他平台需外接自己的 Vol2。
- **文件产物较大时占用导出目录空间**：dump 类插件由 Volatility 直接写文件；取消时可能遗留隐藏的 `.vol3-tui-*.part` 临时文件，需要手动清理。当前不提供产物索引或大小提示。
- **结果整体放在内存中**：大插件（如 filescan）可能产生大量行，受内存限制。MVP 不做流式表格。
- **后台导出仍受单线程与内存限制**：取消只在写入行之间检查，`fsync` 和原子替换阶段不可中断；退出时最多等待 5 秒。结果、过滤/排序副本和 JSON 流式写出仍受内存与磁盘速度限制。
- **终端需支持中文字体**：界面标签为中文；如果终端字体不包含 CJK 字形会出现方框或错位。

## FAQ

### 如何设置并使用 Volatility 2？

Linux x86_64 发行包已内置官方 Volatility 2 standalone（包含 Python 2.7 和依赖），无需额外安装：

```bash
vol3-tui /path/to/memory.raw --engine vol2 --vol2-profile Win7SP1x64
```

或者在启动后从左侧“引擎”下拉框切换到 Volatility 2，再在 Profile 输入框填 profile。内置运行时自带 `pycryptodome`、`distorm3`，`lsadump`/`hashdump`/`cachedump`/`apihooks` 等可直接使用。

如果要外接自己的 Vol2（例如需要在非 x86_64 平台运行，或使用更新的源码）：

- 可执行文件：`--vol2-command /opt/volatility2/volatility`
- 源码：`--vol2-python /usr/bin/python2.7 --vol2-path /opt/volatility2`（`path` 也可指向 `vol.py`）
- 配置文件：`[engine] name = "vol2"`，并在 `[vol2]` 填写 `command` 或 `python`+`path`

如果提示未找到 Vol2，先确认内置文件 `vol3_tui/vendor/volatility2/volatility_2.6_lin64_standalone` 存在且可执行，以及当前平台是 Linux x86_64；否则配置外接 Vol2 或把可执行的 `volatility` 放入 `PATH`。内置运行时是 PyInstaller onefile，若系统 `/tmp` 禁止执行，可把 `TMPDIR` 指向可执行目录或改用外接 Vol2。外接 Python 2 环境缺少 `pycryptodome` 时，`lsadump` 等插件不会出现在列表，日志会显示 `--info` 的导入警告。

运行插件报“不支持 unified output/JSON”时，表示该 Vol2 插件没有实现 JSON 渲染器，当前表格模式无法显示；请改用 Vol2 原生 CLI 或其他插件。若报缺少 profile，在左侧 Profile 输入框填写后再运行；`imageinfo` 等少数插件可在 profile 为空时运行。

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

### 参数预设保存在哪里？

默认在 `~/.config/vol3-tui/presets.json`；若用 `--config` 指定配置，则保存到该配置文件所在目录。预设按“引擎 + 插件”分组，只包含表单参数字典。可在参数表单顶部选择后连续点击两次“删除”，或在关闭程序后手动编辑/删除该 JSON 文件。文件损坏时程序会警告并在本次运行禁用预设区，不会覆盖原文件。

### 取消导出会破坏已有文件吗？

不会。F2 导出使用同目录临时文件，完整写完后才原子替换目标；取消或失败会清理临时文件。取消请求在写行之间检查，正在执行的 `fsync`/替换阶段可能短暂无法响应；退出时若导出仍在后台，会请求取消并最多等待 5 秒。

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
├── volatility_service.py  Vol3 插件发现、requirement/参数、执行、TableData
├── vol2_service.py        Vol2 CLI 解析、参数帮助、JSON 执行、Bytes 格式化、内置运行时查找
├── plugin_catalog.py      分类、快捷插件、过滤
├── symbol_manager.py      镜像只读探测、ISF 搜索与缺失提示
├── workers.py             子进程任务、协议、取消、错误封装
├── worker.py              子进程协议入口
├── exporters.py           CSV/JSON 原子导出
├── vendor/
│   └── volatility2/       官方 Vol2 Linux standalone、GPLv2 许可与对应源码包
└── widgets/
    ├── results_table.py   结果表格过滤/排序/详情消息
    ├── parameter_form.py  动态参数表单
    ├── export_screen.py   导出对话框与覆盖确认
    ├── export_progress.py 后台导出进度与取消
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
- Vol2 模式在 worker 子进程内调用内置或外接 CLI：优先查找显式配置，然后查找包内 `vendor/volatility2/`（Linux x86_64），最后查 `PATH` 的 `volatility`；`--info` 生成插件/Profile 目录，`plugin -h` 解析 Option 区块生成表单项，执行时用 `--output=json --output-file=<临时文件>` 解析为相同的 `TableData`。程序只允许白名单中的本次会话全局选项（dtb/kdbg/kpcr/cookie/shift*/force）；`--write`、`--output-file`、`--profile` 等仍由程序控制，命令通过参数数组启动。
- 结果统一转换为 `TableData(columns, rows)`；值在服务层转成 JSON 安全标量，UI 负责显示格式。
- 插件运行在独立子进程中。父进程使用 JSON Lines 协议接收 `progress` / `log` / `result` / `error` 事件；取消通过进程组信号完成，不使用协作式“下次回调才退出”的限制。每次任务的显式下载开关随 payload 传给子进程，仅在子进程内按该任务设置离线或允许下载。
- 每个任务携带 `engine`（`vol3`/`vol2`）、Vol2 命令前缀和 profile；worker 按引擎分流。切换到 Vol2 时清空旧结果并重新发现插件，异步参数读取和符号扫描用代次标记丢弃过期结果。
- 导出由后台线程调用 `exporters.export_csv/export_json`，逐行报告进度并检查取消事件；临时文件只有在完整写入并完成原子替换后才可见。
- 参数预设存储在配置目录的 `presets.json`，键为“引擎 → 插件 → 预设名 → 原始参数映射”；保存/删除使用原子替换，损坏文件不会自动重写。
- 未使用 shell 拼接；镜像和输出都通过 Python 文件 API 传递路径。

## 路线图

- 真实样本 CI：Windows/Linux/macOS 镜像 + 匹配 ISF，覆盖成功插件验收；Volatility 2 真实 Windows 镜像上的 `lsadump` 等结果验收
- 更多 Vol2 地址列展示、其余全局选项（cache/tz/location 等）以及更细的 Profile/路径校验
- 虚拟滚动和流式结果（分页、后台导出进度/取消均已完成）
- 基于 Volatility SQLite 符号缓存做 banner/PDB 精确匹配提示
- 下载进度/取消与更明确的错误分类（会话内切换已完成）
- 多镜像会话、运行历史与结果缓存
- 更好的 OS 探测（结合 `banners` 和 layer 信息）
- 可选主题和 Renderer 接入

## 许可

本项目代码采用 MIT 许可。见 [`LICENSE`](LICENSE)。

发行包同时包含官方 **Volatility 2.6.1 Linux standalone 二进制**（自带 Python 2.7 及依赖），该二进制采用 **GNU GPLv2** 许可。Volatility 2 源码、许可证与出处说明一并放在包内 `src/vol3_tui/vendor/volatility2/`（安装后为 `vol3_tui/vendor/volatility2/`）：

- `volatility_2.6_lin64_standalone`：官方未修改的 Linux x86_64 可执行文件
- `volatility-2.6.zip`：同一 2.6.1 发布页提供的对应源码压缩包
- `LICENSE.txt`、`AUTHORS.txt`、`CREDITS.txt`、`LEGAL.txt`、`README.txt`、`NOTICE.txt`、`hashes.txt`

MIT 许可与 GPLv2 分别适用于 vol3-tui 自身代码和内置的 Volatility 2 组件；再分发包含该二进制的包时，请遵守 GPLv2 的相应义务。也可以不随包分发该目录并让用户外接自己的 Vol2。
