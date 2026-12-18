"""Keyboard shortcut and symbol-table help screen."""

from __future__ import annotations

from rich.text import Text
from textual import on
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen
from textual.widgets import Button, Static


class HelpScreen(ModalScreen[None]):
    BINDINGS = [
        Binding("escape", "close_help", "关闭", show=False),
        Binding("f1", "close_help", "关闭", show=False),
    ]

    def compose(self):
        with Vertical(id="help-dialog"):
            yield Static("Vol3 TUI 帮助", classes="dialog-title")
            with VerticalScroll(id="help-scroll"):
                yield Static(self._help_text())
            with Horizontal(classes="dialog-actions"):
                yield Button("关闭", id="help-close", variant="primary")

    def _help_text(self) -> Text:
        text = Text()
        text.append("快捷键\n", style="bold underline")
        for key, description in [
            ("F5", "打开当前插件的参数表单并运行（会清空旧结果）"),
            ("F6", "取消正在运行的插件任务；取消会终止子进程"),
            ("F4", "复制当前选中的单元格（完整值）"),
            ("F2", "导出当前结果；支持 CSV / JSON 与过滤后导出"),
            ("Ctrl+F", "聚焦结果过滤框；输入文本即过滤并高亮"),
            ("F1", "打开本帮助"),
            ("F3", "管理额外的本地符号目录"),
            ("Ctrl+L", "显示或隐藏日志面板（会记住）"),
            ("Ctrl+Q", "退出；正在运行的任务会被终止"),
            ("Ctrl+C", "任务运行时取消；空闲时复制当前选中单元格"),
            ("↑ / ↓ / ← / →", "在结果表格中选择行和单元格；详情随行更新"),
            ("Esc", "关闭当前对话框或取消表单"),
        ]:
            text.append(f"  {key:<8}", style="bold cyan")
            text.append(f"{description}\n")

        text.append("\n使用流程\n", style="bold underline")
        for line in [
            "1. 在左侧“快捷”或“全部”标签中选择插件，填写参数并运行。",
            "2. 结果表格支持按列排序、按行内任意字段过滤和高亮；下方显示整行字段。",
            "3. 用方向键或鼠标选择单元格，F4 复制完整字段；Ctrl+C 空闲时同样复制。",
            "4. HexBytes 字段按每行 16 字节显示十六进制和右侧 ASCII（不可打印字符为 .）；"
            "LSADump 的 Secret 等字段会以这种格式显示。",
            "5. F2 导出；默认导出全部结果，可勾选仅导出当前过滤结果。",
            "6. 覆盖已有文件需要再次点击“导出”确认；默认路径带时间戳。",
        ]:
            text.append(f"  {line}\n")

        text.append("\n插件与符号表\n", style="bold underline")
        for line in [
            "Windows 使用与内核 PDB 签名（GUID + age）匹配的 ISF；本地 PDB 可用 "
            "Volatility 自带的 pdbconv.py 转换。",
            "Linux/macOS 需要与镜像内核 banner 精确匹配的 ISF，"
            "可用 dwarf2json 从调试内核生成并放入 <符号目录>/linux/ 或 mac/。",
            "缺失时会显示期望 OS/版本、已搜索目录、放置方法和命令行示例。",
            "默认离线并禁用自动 PDB 下载。启动时加 --download-symbols 可显式允许本次运行联网；"
            "持久开启需在配置 [network] download_symbols = true。",
            "Volatility 3 的自动下载目前主要支持 Windows PDB；Linux/macOS 仍需匹配的本地 ISF。",
            "可用：vol3-tui IMAGE --symbol-dirs /path/to/symbols 指定目录"
            "（可重复或分号分隔），或在界面按 F3 管理并记住。",
        ]:
            text.append(f"  {line}\n")

        text.append("\n已知限制（MVP）\n", style="bold underline")
        for line in [
            "表格一次最多显示前 5000 行；过滤、排序和导出仍处理全部结果。",
            "表格内长单元格会截断并显示省略号；详情和 F4 复制使用完整字段。",
            "复制通过终端的 OSC 52 写入剪贴板；部分终端或未启用剪贴板转发的 tmux 会话可能无效。",
            "OS 自动识别是镜像签名启发式；插件成功执行后会用插件所属 OS 确认。",
            "参数表单只生成插件的顶层简单参数；复杂/嵌套需求不在此表单中。",
            "文件型插件产物（例如 dump 参数）使用导出目录并自动去重，"
            "不会写入镜像所在目录；文件较大时会占用磁盘空间。",
            "没有多镜像会话、运行历史、结果缓存、参数预设或分页；详见 README。",
        ]:
            text.append(f"  {line}\n")
        return text

    @on(Button.Pressed, "#help-close")
    def _close_button(self, event: Button.Pressed) -> None:
        self.dismiss(None)

    def action_close_help(self) -> None:
        self.dismiss(None)
