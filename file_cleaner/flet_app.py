"""
파일 청소기 — Flet UI (Material 3, 선택 행 강조).
"""

from __future__ import annotations

import asyncio
import os
import queue
import subprocess
import threading
from pathlib import Path

import flet as ft

from file_cleaner.analysis import FileRecord, analyze_file, format_size

try:
    from send2trash import send2trash as _send_to_trash
except ImportError:
    _send_to_trash = None

# 선택이 확실히 보이도록 (연한 회색 대신 채도 있는 블루)
ROW_HOVER = "#90CAF9"
ROW_SELECTED = "#1E88E5"


def _main_analysis_columns() -> list[ft.DataColumn]:
    return [
        ft.DataColumn(label=ft.Text("파일명")),
        ft.DataColumn(label=ft.Text("종류")),
        ft.DataColumn(label=ft.Text("크기")),
        ft.DataColumn(label=ft.Text("수정")),
        ft.DataColumn(label=ft.Text("접근")),
        ft.DataColumn(label=ft.Text("경과")),
        ft.DataColumn(label=ft.Text("삭제 시 위험도")),
    ]


def _risk_colors(level: str) -> tuple[str, str]:
    """(글자색, 배경색) — 위험도 한눈에 보이게."""
    if level.startswith("높음"):
        return ("#FFFFFF", "#B71C1C")
    if level.startswith("중간"):
        return ("#BF360C", "#FFE0B2")
    return ("#1B5E20", "#C8E6C9")


def _risk_cell(level: str, max_w: int) -> ft.DataCell:
    fg, bg = _risk_colors(level)
    return ft.DataCell(
        ft.Container(
            width=max_w,
            padding=ft.Padding.symmetric(horizontal=8, vertical=6),
            bgcolor=bg,
            border_radius=8,
            content=ft.Text(
                level,
                size=12,
                weight=ft.FontWeight.W_700,
                color=fg,
                max_lines=4,
                overflow=ft.TextOverflow.VISIBLE,
            ),
        )
    )


def _cell(text: str, size: int = 12, max_w: int | None = 140) -> ft.DataCell:
    t = ft.Text(
        str(text),
        size=size,
        max_lines=2,
        overflow=ft.TextOverflow.ELLIPSIS,
        color="#1D1D1F",
    )
    if max_w:
        t = ft.Container(width=max_w, content=t)
    return ft.DataCell(t)


def _table_shell(
    title: str,
    center: ft.Control,
    actions: ft.Row,
    *,
    flex: int = 1,
    before_table: ft.Control | None = None,
) -> ft.Container:
    col_controls: list[ft.Control] = [
        ft.Text(title, size=20, weight=ft.FontWeight.W_600, color="#1D1D1F"),
    ]
    if before_table is not None:
        col_controls.append(before_table)
    col_controls.extend(
        [
            ft.Container(
                expand=True,
                clip_behavior=ft.ClipBehavior.HARD_EDGE,
                border_radius=8,
                content=ft.Column(
                    scroll=ft.ScrollMode.AUTO,
                    expand=True,
                    tight=True,
                    controls=[center],
                ),
            ),
            actions,
        ]
    )
    return ft.Container(
        expand=flex,
        padding=ft.Padding.all(16),
        bgcolor=ft.Colors.WHITE,
        border_radius=16,
        border=ft.Border.all(1, "#E0E0E0"),
        shadow=ft.BoxShadow(
            blur_radius=20,
            spread_radius=0,
            color="#14000000",
            offset=ft.Offset(0, 4),
        ),
        content=ft.Column(
            spacing=12,
            expand=True,
            controls=col_controls,
        ),
    )


class FileCleanerFlet:
    def __init__(self, page: ft.Page) -> None:
        self.page = page
        self._scan_root: Path | None = None
        self._scan_cancel = threading.Event()
        self._scan_thread: threading.Thread | None = None
        self._scan_q: queue.Queue[FileRecord | str | None] | None = None

        self.main_list: list[FileRecord] = []
        self.cart_list: list[FileRecord] = []
        self.selected_main: set[str] = set()
        self.selected_cart: set[str] = set()

        self._row_colors = {
            ft.ControlState.DEFAULT: ft.Colors.TRANSPARENT,
            ft.ControlState.HOVERED: ROW_HOVER,
            ft.ControlState.SELECTED: ROW_SELECTED,
        }

        self.folder_text = ft.Text(
            "선택된 폴더가 없습니다.",
            size=13,
            color="#6E6E73",
        )
        self.status_text = ft.Text(
            "폴더를 고른 뒤 스캔을 시작하세요.",
            size=14,
            weight=ft.FontWeight.W_500,
            color="#1D1D1F",
        )
        self.cart_summary_text = ft.Text(
            "담긴 파일 0개 · 합계 0 B",
            size=14,
            weight=ft.FontWeight.W_700,
            color="#0D47A1",
        )

        self.main_table = ft.DataTable(
            show_checkbox_column=True,
            checkbox_horizontal_margin=12,
            data_row_min_height=48,
            data_row_max_height=72,
            heading_row_height=48,
            heading_row_color="#F5F5F7",
            heading_text_style=ft.TextStyle(
                size=12,
                weight=ft.FontWeight.W_600,
                color="#6E6E73",
            ),
            data_text_style=ft.TextStyle(size=12, color="#1D1D1F"),
            data_row_color=self._row_colors,
            divider_thickness=1,
            horizontal_lines=ft.BorderSide(1, "#EEEEEE"),
            column_spacing=10,
            columns=_main_analysis_columns(),
            rows=[],
            on_select_all=self._on_main_select_all,
        )

        self.cart_table = ft.DataTable(
            show_checkbox_column=True,
            checkbox_horizontal_margin=12,
            data_row_min_height=46,
            data_row_max_height=64,
            heading_row_height=48,
            heading_row_color="#F5F5F7",
            heading_text_style=ft.TextStyle(
                size=12,
                weight=ft.FontWeight.W_600,
                color="#6E6E73",
            ),
            data_text_style=ft.TextStyle(size=12, color="#1D1D1F"),
            data_row_color=self._row_colors,
            divider_thickness=1,
            horizontal_lines=ft.BorderSide(1, "#EEEEEE"),
            column_spacing=8,
            columns=[
                ft.DataColumn(label=ft.Text("파일명")),
                ft.DataColumn(label=ft.Text("크기")),
                ft.DataColumn(label=ft.Text("위험도")),
                ft.DataColumn(label=ft.Text("경로")),
            ],
            rows=[],
            on_select_all=self._on_cart_select_all,
        )

        self.file_picker: ft.FilePicker | None = None

    def _key(self, p: Path) -> str:
        return str(p.resolve())

    def _main_row(self, rec: FileRecord) -> ft.DataRow:
        k = self._key(rec.path)
        return ft.DataRow(
            selected=k in self.selected_main,
            data=k,
            on_select_change=self._on_main_row_select,
            cells=[
                _cell(rec.name, max_w=280),
                _cell(rec.kind_label, max_w=80),
                _cell(rec.size_display, max_w=80),
                _cell(rec.modified.strftime("%m-%d %H:%M"), max_w=92),
                _cell(rec.accessed.strftime("%m-%d %H:%M"), max_w=92),
                _cell(f"{rec.days_since_access}일", max_w=56),
                _risk_cell(rec.safety_level, max_w=200),
            ],
        )

    def _cart_row(self, rec: FileRecord) -> ft.DataRow:
        k = self._key(rec.path)
        return ft.DataRow(
            selected=k in self.selected_cart,
            data=k,
            on_select_change=self._on_cart_row_select,
            cells=[
                _cell(rec.name, max_w=120),
                _cell(rec.size_display, max_w=68),
                _risk_cell(rec.safety_level, max_w=140),
                _cell(str(rec.path), max_w=160),
            ],
        )

    def _cart_summary_caption(self) -> str:
        n = len(self.cart_list)
        total = sum(r.size_bytes for r in self.cart_list)
        return f"담긴 파일 {n}개 · 합계 {format_size(total)}"

    def _refresh_cart_summary(self) -> None:
        self.cart_summary_text.value = self._cart_summary_caption()
        self.cart_summary_text.update()

    def _rebuild_main_rows(self) -> None:
        self.main_table.rows = [self._main_row(r) for r in self.main_list]
        self.main_table.update()

    def _on_main_select_all(self, e: ft.ControlEvent) -> None:
        if e.data:
            self.selected_main = {self._key(r.path) for r in self.main_list}
        else:
            self.selected_main.clear()
        self._rebuild_main_rows()

    def _rebuild_cart_rows(self) -> None:
        self.cart_table.rows = [self._cart_row(r) for r in self.cart_list]
        self._refresh_cart_summary()

    def _on_main_row_select(self, e: ft.ControlEvent) -> None:
        row = e.control
        k = row.data
        sel = bool(e.data)
        if sel:
            self.selected_main.add(k)
        else:
            self.selected_main.discard(k)
        row.selected = sel
        row.update()

    def _on_cart_row_select(self, e: ft.ControlEvent) -> None:
        row = e.control
        k = row.data
        sel = bool(e.data)
        if sel:
            self.selected_cart.add(k)
        else:
            self.selected_cart.discard(k)
        row.selected = sel
        row.update()

    def _on_cart_select_all(self, e: ft.ControlEvent) -> None:
        if e.data:
            self.selected_cart = {self._key(r.path) for r in self.cart_list}
        else:
            self.selected_cart.clear()
        self._rebuild_cart_rows()
        self.cart_table.update()

    async def _pick_folder(self, _: ft.ControlEvent) -> None:
        fp = self.file_picker
        assert fp is not None
        path = await fp.get_directory_path(dialog_title="분석할 폴더 선택")
        if path:
            self._scan_root = Path(path)
            self.folder_text.value = path
            self.folder_text.update()
            self.status_text.value = "‘이 폴더 스캔’을 눌러 주세요."
            self.status_text.update()

    async def _pick_files(self, _: ft.ControlEvent) -> None:
        fp = self.file_picker
        assert fp is not None
        picked = await fp.pick_files(
            dialog_title="분석할 파일 선택",
            allow_multiple=True,
        )
        if not picked:
            return
        added = 0
        for f in picked:
            if not f.path:
                continue
            rec = analyze_file(Path(f.path))
            if rec:
                self.main_list.append(rec)
                added += 1
        self._rebuild_main_rows()
        self.status_text.value = f"파일 {added}개를 목록에 추가했습니다. (총 {len(self.main_list)}개)"
        self.page.update()

    def _start_scan(self, _: ft.ControlEvent) -> None:
        if self._scan_root is None or not self._scan_root.exists():
            self.page.show_dialog(
                ft.AlertDialog(
                    title=ft.Text("알림"),
                    content=ft.Text("먼저 ‘폴더 선택’으로 폴더를 고르세요."),
                )
            )
            return
        if self._scan_thread and self._scan_thread.is_alive():
            self.page.show_dialog(
                ft.AlertDialog(
                    title=ft.Text("알림"),
                    content=ft.Text("이미 스캔 중입니다."),
                )
            )
            return
        self._scan_cancel.clear()
        self._scan_q = queue.Queue()
        self.main_list.clear()
        self.selected_main.clear()
        self._rebuild_main_rows()
        self.status_text.value = "스캔 중…"
        self.page.update()

        self._scan_thread = threading.Thread(target=self._scan_worker, daemon=True)
        self._scan_thread.start()
        self.page.run_task(self._drain_scan_queue)

    def _scan_worker(self) -> None:
        root = self._scan_root
        q = self._scan_q
        assert root is not None and q is not None
        n = 0
        try:
            for p in root.rglob("*"):
                if self._scan_cancel.is_set():
                    break
                if not p.is_file():
                    continue
                rec = analyze_file(p)
                if rec:
                    q.put(rec)
                    n += 1
                    if n % 400 == 0:
                        q.put("__tick__")
        finally:
            q.put(None)

    async def _drain_scan_queue(self) -> None:
        q = self._scan_q
        if q is None:
            return
        batch = 0
        while True:
            drained = False
            while True:
                try:
                    item = q.get_nowait()
                except queue.Empty:
                    break
                drained = True
                if item is None:
                    self._rebuild_main_rows()
                    self.status_text.value = f"스캔 완료. 총 {len(self.main_list)}개 파일."
                    self.page.update()
                    return
                if item == "__tick__":
                    self.status_text.value = f"스캔 중… {len(self.main_list)}개"
                    self.page.update()
                    continue
                self.main_list.append(item)
                batch += 1
                if batch >= 80:
                    self._rebuild_main_rows()
                    self.status_text.value = f"스캔 중… {len(self.main_list)}개"
                    self.page.update()
                    batch = 0
            if not drained:
                await asyncio.sleep(0.03)

    def _stop_scan(self, _: ft.ControlEvent) -> None:
        self._scan_cancel.set()
        self.status_text.value = "스캔 중지 요청됨."
        self.status_text.update()

    def _add_to_cart(self, _: ft.ControlEvent) -> None:
        if not self.selected_main:
            self.page.show_dialog(
                ft.AlertDialog(
                    title=ft.Text("알림"),
                    content=ft.Text("분석 결과에서 체크할 파일을 고르세요."),
                )
            )
            return
        cart_keys = {self._key(r.path) for r in self.cart_list}
        added = 0
        for rec in self.main_list:
            k = self._key(rec.path)
            if k in self.selected_main and k not in cart_keys:
                self.cart_list.append(rec)
                cart_keys.add(k)
                added += 1
        self._rebuild_cart_rows()
        self.status_text.value = f"장바구니에 {added}개 추가했습니다."
        self.page.update()

    def _open_explorer(self, _: ft.ControlEvent) -> None:
        if len(self.selected_main) != 1:
            self.page.show_dialog(
                ft.AlertDialog(
                    title=ft.Text("알림"),
                    content=ft.Text("파일을 한 개만 선택하세요."),
                )
            )
            return
        k = next(iter(self.selected_main))
        path = None
        for rec in self.main_list:
            if self._key(rec.path) == k:
                path = rec.path
                break
        if path is None or not path.is_file():
            self.page.show_dialog(
                ft.AlertDialog(
                    title=ft.Text("알림"),
                    content=ft.Text("파일을 찾을 수 없습니다."),
                )
            )
            return
        try:
            subprocess.run(
                ["explorer", "/select,", os.path.normpath(str(path.resolve()))],
                check=False,
            )
        except OSError as ex:
            self.page.show_dialog(
                ft.AlertDialog(title=ft.Text("오류"), content=ft.Text(str(ex)))
            )

    def _clear_main(self, _: ft.ControlEvent) -> None:
        if not self.main_list:
            return

        def confirm_yes(_: ft.ControlEvent) -> None:
            self.main_list.clear()
            self.selected_main.clear()
            self._rebuild_main_rows()
            self.status_text.value = "분석 목록을 비웠습니다."
            self.page.pop_dialog()
            self.page.update()

        self.page.show_dialog(
            ft.AlertDialog(
                title=ft.Text("확인"),
                content=ft.Text("분석 목록을 모두 지울까요?"),
                actions=[
                    ft.TextButton("취소", on_click=lambda _: self.page.pop_dialog()),
                    ft.FilledButton("비우기", on_click=confirm_yes),
                ],
            )
        )

    def _remove_cart_sel(self, _: ft.ControlEvent) -> None:
        if not self.selected_cart:
            return
        self.cart_list = [r for r in self.cart_list if self._key(r.path) not in self.selected_cart]
        self.selected_cart.clear()
        self._rebuild_cart_rows()
        self.status_text.value = "장바구니에서 선택 항목을 뺐습니다."
        self.page.update()

    def _clear_cart(self, _: ft.ControlEvent) -> None:
        if not self.cart_list:
            return

        def yes(_: ft.ControlEvent) -> None:
            self.cart_list.clear()
            self.selected_cart.clear()
            self._rebuild_cart_rows()
            self.status_text.value = "장바구니를 비웠습니다."
            self.page.pop_dialog()
            self.page.update()

        self.page.show_dialog(
            ft.AlertDialog(
                title=ft.Text("확인"),
                content=ft.Text("장바구니를 비울까요?"),
                actions=[
                    ft.TextButton("취소", on_click=lambda _: self.page.pop_dialog()),
                    ft.FilledButton("비우기", on_click=yes),
                ],
            )
        )

    def _cart_has_high_risk(self) -> bool:
        return any(r.safety_level.startswith("높음") for r in self.cart_list)

    def _delete_trash(self, _: ft.ControlEvent) -> None:
        if not self.cart_list:
            self.page.show_dialog(
                ft.AlertDialog(title=ft.Text("알림"), content=ft.Text("장바구니가 비어 있습니다."))
            )
            return
        if _send_to_trash is None:
            self.page.show_dialog(
                ft.AlertDialog(
                    title=ft.Text("휴지통"),
                    content=ft.Text("pip install send2trash 후 다시 실행하세요."),
                )
            )
            return

        extra = ""
        if self._cart_has_high_risk():
            extra = "\n\n※ 위험도 ‘높음’ 항목이 포함되어 있습니다. 시스템·프로그램 파일일 수 있습니다."

        def do_trash(_: ft.ControlEvent) -> None:
            self.page.pop_dialog()
            self.page.run_task(self._do_delete_async, use_trash=True)

        self.page.show_dialog(
            ft.AlertDialog(
                title=ft.Text("휴지통으로"),
                content=ft.Text(
                    f"{len(self.cart_list)}개 파일을 휴지통으로 보낼까요?{extra}"
                ),
                actions=[
                    ft.TextButton("취소", on_click=lambda _: self.page.pop_dialog()),
                    ft.FilledButton("휴지통으로", on_click=do_trash),
                ],
            )
        )

    def _delete_perm(self, _: ft.ControlEvent) -> None:
        if not self.cart_list:
            self.page.show_dialog(
                ft.AlertDialog(title=ft.Text("알림"), content=ft.Text("장바구니가 비어 있습니다."))
            )
            return

        def run_perm(_: ft.ControlEvent) -> None:
            self.page.pop_dialog()
            self.page.run_task(self._do_delete_async, use_trash=False)

        def step2(_: ft.ControlEvent) -> None:
            self.page.pop_dialog()
            self.page.show_dialog(
                ft.AlertDialog(
                    title=ft.Text("최종 확인"),
                    content=ft.Text("정말 영구 삭제할까요?"),
                    actions=[
                        ft.TextButton("취소", on_click=lambda _: self.page.pop_dialog()),
                        ft.FilledButton(
                            "삭제",
                            style=ft.ButtonStyle(color=ft.Colors.WHITE, bgcolor="#C62828"),
                            on_click=run_perm,
                        ),
                    ],
                )
            )

        def step1(_: ft.ControlEvent) -> None:
            self.page.pop_dialog()
            self.page.show_dialog(
                ft.AlertDialog(
                    title=ft.Text("영구 삭제"),
                    content=ft.Text(
                        f"{len(self.cart_list)}개 파일을 영구 삭제합니다.\n"
                        "휴지통을 거치지 않으며 복구가 어려울 수 있습니다."
                    ),
                    actions=[
                        ft.TextButton("취소", on_click=lambda _: self.page.pop_dialog()),
                        ft.FilledButton("다음", on_click=step2),
                    ],
                )
            )

        self.page.show_dialog(
            ft.AlertDialog(
                title=ft.Text("영구 삭제"),
                content=ft.Text("휴지통을 거치지 않습니다. 진행할까요?"),
                actions=[
                    ft.TextButton("취소", on_click=lambda _: self.page.pop_dialog()),
                    ft.FilledButton("다음", on_click=step1),
                ],
            )
        )

    async def _do_delete_async(self, *, use_trash: bool) -> None:
        paths = [r.path for r in self.cart_list]
        size_by_key = {self._key(r.path): r.size_bytes for r in self.cart_list}
        errors: list[str] = []
        deleted_keys: list[str] = []
        deleted_bytes = 0

        def try_delete(p: Path) -> tuple[bool, str | None]:
            if not p.is_file():
                return False, f"없음: {p}"
            try:
                if use_trash and _send_to_trash:
                    _send_to_trash(os.fspath(p))
                else:
                    os.remove(os.fspath(p))
                return True, None
            except OSError as ex:
                return False, str(ex)

        for p in paths:
            ok, err = await asyncio.to_thread(try_delete, p)
            if ok:
                k = self._key(p)
                deleted_keys.append(k)
                deleted_bytes += size_by_key.get(k, 0)
            elif err:
                errors.append(f"{p}: {err}")

        dk = set(deleted_keys)
        self.cart_list = [r for r in self.cart_list if self._key(r.path) not in dk]
        self.main_list = [r for r in self.main_list if self._key(r.path) not in dk]
        self.selected_main -= dk
        self.selected_cart.clear()

        self._rebuild_main_rows()
        self._rebuild_cart_rows()
        done = len(deleted_keys)
        size_line = f"\n삭제한 파일 합계 용량: {format_size(deleted_bytes)}"
        msg = f"처리 완료: {done}개{size_line}"
        if errors:
            msg += "\n\n오류:\n" + "\n".join(errors[:8])
        self.status_text.value = msg
        self.page.update()
        self.page.show_dialog(ft.AlertDialog(title=ft.Text("결과"), content=ft.Text(msg)))

    def build(self) -> None:
        p = self.page
        p.title = "파일 청소기"
        p.theme_mode = ft.ThemeMode.LIGHT
        p.theme = ft.Theme(use_material3=True, color_scheme_seed="#0071E3")
        p.bgcolor = "#F5F5F7"
        p.horizontal_alignment = ft.CrossAxisAlignment.STRETCH
        p.padding = ft.Padding.symmetric(horizontal=28, vertical=20)
        p.window.width = 1400
        p.window.height = 880
        p.window.min_width = 1024
        p.window.min_height = 700

        self.file_picker = ft.FilePicker()
        # FilePicker는 overlay가 아니라 root view의 services에만 두어야 함(overlay에 두면 Unknown control로 그려짐).
        p.services.append(self.file_picker)

        def run_async(async_handler):
            """on_click은 동기 콜백이므로, async 작업은 run_task(코루틴함수, 인자...)로 넘김."""
            return lambda e: p.run_task(async_handler, e)

        tool_row = ft.Container(
            padding=ft.Padding.all(20),
            bgcolor=ft.Colors.WHITE,
            border_radius=16,
            border=ft.Border.all(1, "#E5E5EA"),
            content=ft.Column(
                spacing=16,
                controls=[
                    ft.Row(
                        wrap=True,
                        spacing=10,
                        run_spacing=10,
                        controls=[
                            ft.FilledButton(
                                "폴더 선택",
                                icon=ft.Icons.FOLDER_OUTLINED,
                                on_click=run_async(self._pick_folder),
                            ),
                            ft.FilledButton(
                                "파일 선택",
                                icon=ft.Icons.INSERT_DRIVE_FILE_OUTLINED,
                                on_click=run_async(self._pick_files),
                            ),
                            ft.FilledButton(
                                "이 폴더 스캔",
                                icon=ft.Icons.SEARCH,
                                on_click=self._start_scan,
                            ),
                            ft.OutlinedButton(
                                "스캔 중지",
                                icon=ft.Icons.STOP_CIRCLE_OUTLINED,
                                on_click=self._stop_scan,
                            ),
                        ],
                    ),
                    self.folder_text,
                ],
            ),
        )

        main_actions = ft.Row(
            wrap=True,
            spacing=8,
            controls=[
                ft.FilledButton(
                    "선택 → 장바구니",
                    icon=ft.Icons.ADD_SHOPPING_CART,
                    on_click=self._add_to_cart,
                ),
                ft.OutlinedButton(
                    "폴더에서 열기",
                    icon=ft.Icons.OPEN_IN_NEW,
                    on_click=self._open_explorer,
                ),
                ft.OutlinedButton(
                    "목록 비우기",
                    icon=ft.Icons.DELETE_SWEEP_OUTLINED,
                    on_click=self._clear_main,
                ),
            ],
        )
        cart_actions = ft.Row(
            wrap=True,
            spacing=8,
            controls=[
                ft.OutlinedButton("선택 제거", on_click=self._remove_cart_sel),
                ft.OutlinedButton("비우기", on_click=self._clear_cart),
                ft.FilledButton("휴지통으로", icon=ft.Icons.DELETE_OUTLINE, on_click=self._delete_trash),
                ft.FilledButton(
                    "영구 삭제",
                    icon=ft.Icons.WARNING_AMBER_ROUNDED,
                    style=ft.ButtonStyle(bgcolor="#C62828", color=ft.Colors.WHITE),
                    on_click=self._delete_perm,
                ),
            ],
        )

        cart_summary_bar = ft.Container(
            padding=ft.Padding.symmetric(horizontal=12, vertical=10),
            bgcolor="#E3F2FD",
            border_radius=10,
            border=ft.Border.all(1, "#90CAF9"),
            content=self.cart_summary_text,
        )

        body = ft.Row(
            expand=True,
            spacing=16,
            vertical_alignment=ft.CrossAxisAlignment.START,
            controls=[
                _table_shell("분석 결과", self.main_table, main_actions, flex=5),
                _table_shell(
                    "삭제 장바구니",
                    self.cart_table,
                    cart_actions,
                    flex=2,
                    before_table=cart_summary_bar,
                ),
            ],
        )

        p.add(
            ft.Column(
                expand=True,
                spacing=16,
                controls=[
                    ft.Column(
                        spacing=4,
                        controls=[
                            ft.Text(
                                "파일 청소기",
                                size=34,
                                weight=ft.FontWeight.W_700,
                                color="#1D1D1F",
                            ),
                            ft.Text(
                                "정리할 파일을 확인하고, 장바구니에 담아 한 번에 처리하세요.",
                                size=15,
                                color="#6E6E73",
                            ),
                        ],
                    ),
                    tool_row,
                    self.status_text,
                    ft.Container(expand=True, content=body),
                    ft.Text(
                        "위험도는 경로·확장자로 추정한 참고 값입니다. 삭제 전 반드시 확인하세요.",
                        size=12,
                        color="#86868B",
                    ),
                ],
            )
        )


async def flet_main(page: ft.Page) -> None:
    app = FileCleanerFlet(page)
    app.build()


def run_flet() -> None:
    ft.run(flet_main)
