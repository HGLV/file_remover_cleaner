from __future__ import annotations

import os
import queue
import subprocess
import threading
import tkinter as tk
import tkinter.font as tkfont
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from file_cleaner.analysis import FileRecord, analyze_file

try:
    from send2trash import send2trash as _send_to_trash
except ImportError:
    _send_to_trash = None

# Apple.com 스타일 톤 (밝은 배경, 중립 텍스트, 블루 액센트)
BG_PAGE = "#F5F5F7"
SURFACE = "#FFFFFF"
TEXT_PRIMARY = "#1D1D1F"
TEXT_SECONDARY = "#86868B"
BORDER_SUBTLE = "#D2D2D7"
ACCENT_BLUE = "#0071E3"
ACCENT_BLUE_ACTIVE = "#0077ED"
SHELF_GRAY = "#E8E8ED"
SHELF_GRAY_ACTIVE = "#D2D2D7"
WARN_ORANGE = "#BF4803"
DANGER_RED = "#E30000"


def _is_windows() -> bool:
    return os.name == "nt"


def _font(size: int, bold: bool = False) -> tuple[str, int, str] | tuple[str, int]:
    """Apple.kr 느낌에 가깝게 Windows에선 Segoe UI 우선."""
    face = "Segoe UI"
    try:
        tkfont.Font(family=face, size=size)
    except tk.TclError:
        face = "맑은 고딕"
    if bold:
        return (face, size, "bold")
    return (face, size)


def safety_tag(level: str) -> str:
    if level.startswith("높음"):
        return "high"
    if level.startswith("중간"):
        return "mid"
    return "low"


class FileCleanerApp:
    def __init__(self) -> None:
        self.root = tk.Tk()
        self.root.title("파일 청소기")
        self.root.geometry("1320x840")
        self.root.minsize(1000, 680)
        self.root.configure(bg=BG_PAGE)

        self._scan_queue: queue.Queue[FileRecord | None] = queue.Queue()
        self._stop_event = threading.Event()
        self._scan_thread: threading.Thread | None = None
        self._row_id = 0
        self._main_paths: dict[str, Path] = {}
        self._cart_paths: dict[str, Path] = {}
        self._cart_order: list[str] = []
        self._cart_iid = 0

        self._build_styles()
        self._build_ui()

    def _build_styles(self) -> None:
        style = ttk.Style()
        style.theme_use("clam")
        style.configure(".", background=BG_PAGE, foreground=TEXT_PRIMARY)
        style.configure("TFrame", background=BG_PAGE)
        style.configure("Card.TFrame", background=SURFACE, relief="flat")
        style.configure("TPanedwindow", background=BG_PAGE, sashrelief="flat")
        style.configure(
            "Main.Treeview",
            background=SURFACE,
            foreground=TEXT_PRIMARY,
            rowheight=32,
            fieldbackground=SURFACE,
            font=_font(10),
            borderwidth=0,
        )
        style.configure(
            "Main.Treeview.Heading",
            background=BG_PAGE,
            foreground=TEXT_SECONDARY,
            font=_font(10, True),
            borderwidth=0,
            relief="flat",
        )
        style.map("Main.Treeview", background=[("selected", "#E8E8ED")])
        style.configure(
            "Cart.Treeview",
            background=SURFACE,
            foreground=TEXT_PRIMARY,
            rowheight=32,
            fieldbackground=SURFACE,
            font=_font(10),
            borderwidth=0,
        )
        style.configure(
            "Cart.Treeview.Heading",
            background=BG_PAGE,
            foreground=TEXT_SECONDARY,
            font=_font(10, True),
            borderwidth=0,
            relief="flat",
        )
        style.map("Cart.Treeview", background=[("selected", "#E8E8ED")])
        style.configure(
            "Apple.Vertical.TScrollbar",
            background=SHELF_GRAY,
            troughcolor=BG_PAGE,
            borderwidth=0,
            arrowsize=14,
        )
        style.map(
            "Apple.Vertical.TScrollbar",
            background=[("active", SHELF_GRAY_ACTIVE), ("pressed", SHELF_GRAY_ACTIVE)],
        )
        style.configure(
            "Apple.Horizontal.TScrollbar",
            background=SHELF_GRAY,
            troughcolor=BG_PAGE,
            borderwidth=0,
            arrowsize=14,
        )
        style.map(
            "Apple.Horizontal.TScrollbar",
            background=[("active", SHELF_GRAY_ACTIVE), ("pressed", SHELF_GRAY_ACTIVE)],
        )

    def _pill_button(
        self,
        parent: tk.Misc,
        text: str,
        command,
        *,
        variant: str = "primary",
    ) -> tk.Button:
        if variant == "primary":
            bg, fg, abg, afg = ACCENT_BLUE, SURFACE, ACCENT_BLUE_ACTIVE, SURFACE
        elif variant == "secondary":
            bg, fg, abg, afg = SHELF_GRAY, TEXT_PRIMARY, SHELF_GRAY_ACTIVE, TEXT_PRIMARY
        elif variant == "ghost":
            bg, fg, abg, afg = SURFACE, ACCENT_BLUE, BG_PAGE, ACCENT_BLUE_ACTIVE
        elif variant == "danger":
            bg, fg, abg, afg = DANGER_RED, SURFACE, "#C40000", SURFACE
        else:
            bg, fg, abg, afg = SHELF_GRAY, TEXT_PRIMARY, SHELF_GRAY_ACTIVE, TEXT_PRIMARY
        return tk.Button(
            parent,
            text=text,
            command=command,
            font=_font(11, True),
            relief="flat",
            bd=0,
            highlightthickness=0,
            padx=20,
            pady=11,
            cursor="hand2",
            bg=bg,
            fg=fg,
            activebackground=abg,
            activeforeground=afg,
        )

    def _build_ui(self) -> None:
        outer = tk.Frame(self.root, bg=BG_PAGE)
        outer.pack(fill="both", expand=True)

        hero = tk.Frame(outer, bg=BG_PAGE)
        hero.pack(fill="x", padx=48, pady=(40, 8))
        tk.Label(
            hero,
            text="파일 청소기",
            font=_font(34, True),
            bg=BG_PAGE,
            fg=TEXT_PRIMARY,
        ).pack(anchor="w")
        tk.Label(
            hero,
            text="정리할 파일을 살펴보고, 장바구니에 담아 한 번에 휴지통으로 보내세요.",
            font=_font(13),
            bg=BG_PAGE,
            fg=TEXT_SECONDARY,
        ).pack(anchor="w", pady=(10, 0))

        card = tk.Frame(outer, bg=SURFACE, highlightthickness=1, highlightbackground=BORDER_SUBTLE)
        card.pack(fill="x", padx=48, pady=(28, 12))

        inner = tk.Frame(card, bg=SURFACE)
        inner.pack(fill="x", padx=28, pady=22)

        row1 = tk.Frame(inner, bg=SURFACE)
        row1.pack(fill="x")
        self._pill_button(row1, "폴더 선택", self._pick_folder, variant="secondary").pack(
            side="left", padx=(0, 10)
        )
        self._pill_button(row1, "파일 선택", self._pick_folder_files, variant="secondary").pack(
            side="left", padx=(0, 10)
        )
        self._pill_button(row1, "이 폴더 스캔", self._start_folder_scan, variant="primary").pack(
            side="left", padx=(0, 10)
        )
        self._pill_button(row1, "스캔 중지", self._stop_scan, variant="secondary").pack(
            side="left", padx=(0, 24)
        )

        self.folder_var = tk.StringVar(value="선택된 위치가 없습니다.")
        tk.Label(
            row1,
            textvariable=self.folder_var,
            font=_font(11),
            bg=SURFACE,
            fg=TEXT_SECONDARY,
            wraplength=480,
            justify="left",
        ).pack(side="left", fill="x", expand=True)

        self.status_var = tk.StringVar(value="폴더 또는 파일을 선택한 뒤 스캔하세요.")
        tk.Label(
            outer,
            textvariable=self.status_var,
            font=_font(12, True),
            bg=BG_PAGE,
            fg=TEXT_PRIMARY,
        ).pack(anchor="w", padx=48, pady=(4, 12))

        paned = ttk.Panedwindow(outer, orient=tk.HORIZONTAL)
        paned.pack(fill="both", expand=True, padx=48, pady=(0, 16))

        left = tk.Frame(paned, bg=BG_PAGE)
        right = tk.Frame(paned, bg=BG_PAGE)
        paned.add(left, weight=3)
        paned.add(right, weight=2)

        tk.Label(left, text="분석 결과", font=_font(17, True), bg=BG_PAGE, fg=TEXT_PRIMARY).pack(
            anchor="w", pady=(0, 10)
        )
        self._build_main_table(left)

        tk.Label(right, text="삭제 장바구니", font=_font(17, True), bg=BG_PAGE, fg=TEXT_PRIMARY).pack(
            anchor="w", pady=(0, 10)
        )
        self._build_cart_table(right)

        foot = tk.Frame(outer, bg=BG_PAGE)
        foot.pack(fill="x", padx=48, pady=(0, 36))
        tk.Label(
            foot,
            text=(
                "위험도는 경로·확장자로 추정한 참고 정보입니다. "
                "중요한 데이터는 백업한 뒤 삭제하세요."
            ),
            font=_font(10),
            bg=BG_PAGE,
            fg=TEXT_SECONDARY,
            wraplength=1180,
            justify="left",
        ).pack(anchor="w")
        if _send_to_trash is None:
            tk.Label(
                foot,
                text="pip install send2trash 로 휴지통 보내기를 켤 수 있습니다.",
                font=_font(10),
                bg=BG_PAGE,
                fg=WARN_ORANGE,
                wraplength=1180,
                justify="left",
            ).pack(anchor="w", pady=(6, 0))

    def _build_main_table(self, parent: tk.Frame) -> None:
        wrap = tk.Frame(parent, bg=SURFACE, highlightthickness=1, highlightbackground=BORDER_SUBTLE)
        wrap.pack(fill="both", expand=True)

        cols = (
            "파일명",
            "종류",
            "크기",
            "마지막 수정",
            "마지막 접근",
            "접근 후 경과",
            "삭제 시 위험도",
            "안내",
            "폴더",
        )
        self.tree = ttk.Treeview(wrap, columns=cols, show="headings", style="Main.Treeview")
        widths = (170, 88, 88, 112, 112, 96, 128, 200, 200)
        for c, w in zip(cols, widths, strict=True):
            self.tree.heading(c, text=c)
            self.tree.column(c, width=w, stretch=True)

        vsb = ttk.Scrollbar(
            wrap, orient="vertical", command=self.tree.yview, style="Apple.Vertical.TScrollbar"
        )
        hsb = ttk.Scrollbar(
            wrap, orient="horizontal", command=self.tree.xview, style="Apple.Horizontal.TScrollbar"
        )
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew", padx=(1, 0), pady=1)
        vsb.grid(row=0, column=1, sticky="ns", pady=1)
        hsb.grid(row=1, column=0, sticky="ew", padx=(1, 0))
        wrap.grid_rowconfigure(0, weight=1)
        wrap.grid_columnconfigure(0, weight=1)

        self.tree.tag_configure("high", foreground=DANGER_RED)
        self.tree.tag_configure("mid", foreground=WARN_ORANGE)
        self.tree.tag_configure("low", foreground=TEXT_SECONDARY)

        btns = tk.Frame(parent, bg=BG_PAGE)
        btns.pack(fill="x", pady=(14, 0))
        self._pill_button(btns, "선택 항목 → 장바구니", self._add_selection_to_cart, variant="primary").pack(
            side="left", padx=(0, 10)
        )
        self._pill_button(btns, "폴더에서 열기", self._open_selected_in_explorer, variant="secondary").pack(
            side="left", padx=(0, 10)
        )
        self._pill_button(btns, "목록 비우기", self._clear_main_list, variant="secondary").pack(
            side="left", padx=(0, 10)
        )

        self.tree.bind("<Double-1>", lambda e: self._open_selected_in_explorer())
        self._bind_mousewheel(self.tree)

    def _build_cart_table(self, parent: tk.Frame) -> None:
        wrap = tk.Frame(parent, bg=SURFACE, highlightthickness=1, highlightbackground=BORDER_SUBTLE)
        wrap.pack(fill="both", expand=True)

        cols = ("파일명", "크기", "위험도", "전체 경로")
        self.cart_tree = ttk.Treeview(wrap, columns=cols, show="headings", style="Cart.Treeview")
        for c, w in zip(cols, (200, 88, 132, 360), strict=True):
            self.cart_tree.heading(c, text=c)
            self.cart_tree.column(c, width=w, stretch=True)

        vsb = ttk.Scrollbar(
            wrap, orient="vertical", command=self.cart_tree.yview, style="Apple.Vertical.TScrollbar"
        )
        hsb = ttk.Scrollbar(
            wrap, orient="horizontal", command=self.cart_tree.xview, style="Apple.Horizontal.TScrollbar"
        )
        self.cart_tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        self.cart_tree.grid(row=0, column=0, sticky="nsew", padx=(1, 0), pady=1)
        vsb.grid(row=0, column=1, sticky="ns", pady=1)
        hsb.grid(row=1, column=0, sticky="ew", padx=(1, 0))
        wrap.grid_rowconfigure(0, weight=1)
        wrap.grid_columnconfigure(0, weight=1)

        self.cart_tree.tag_configure("high", foreground=DANGER_RED)
        self.cart_tree.tag_configure("mid", foreground=WARN_ORANGE)
        self.cart_tree.tag_configure("low", foreground=TEXT_SECONDARY)

        btns = tk.Frame(parent, bg=BG_PAGE)
        btns.pack(fill="x", pady=(14, 0))
        trash_label = "휴지통으로 보내기" if _send_to_trash else "영구 삭제 (휴지통 미설치)"
        self._pill_button(btns, "선택 제거", self._remove_cart_selection, variant="secondary").pack(
            side="left", padx=(0, 10)
        )
        self._pill_button(btns, "비우기", self._clear_cart, variant="secondary").pack(
            side="left", padx=(0, 10)
        )
        self._pill_button(btns, trash_label, self._delete_cart_trash, variant="primary").pack(
            side="left", padx=(0, 10)
        )
        self._pill_button(btns, "영구 삭제…", self._delete_cart_permanent, variant="danger").pack(
            side="left", padx=(0, 10)
        )

        self._bind_mousewheel(self.cart_tree)

    def _bind_mousewheel(self, widget: ttk.Treeview) -> None:
        def on_wheel(event: tk.Event) -> str:
            if _is_windows():
                widget.yview_scroll(int(-1 * (event.delta / 120)), "units")
            return "break"

        def on_wheel_linux(event: tk.Event) -> str:
            if event.num == 4:
                widget.yview_scroll(-3, "units")
            elif event.num == 5:
                widget.yview_scroll(3, "units")
            return "break"

        widget.bind("<MouseWheel>", on_wheel)
        widget.bind("<Button-4>", on_wheel_linux)
        widget.bind("<Button-5>", on_wheel_linux)

    def _pick_folder(self) -> None:
        path = filedialog.askdirectory(title="분석할 폴더를 선택하세요")
        if path:
            self._scan_root = Path(path)
            self.folder_var.set(str(self._scan_root))
            self.status_var.set("폴더가 선택되었습니다. ‘이 폴더 스캔’을 눌러 주세요.")

    def _pick_folder_files(self) -> None:
        self._pick_files()

    def _pick_files(self) -> None:
        paths = filedialog.askopenfilenames(title="분석할 파일을 선택하세요 (여러 개 가능)")
        if not paths:
            return
        for p in paths:
            rec = analyze_file(Path(p))
            if rec:
                self._insert_main_row(rec)
        self.status_var.set(f"파일 {len(paths)}개 정보를 목록에 추가했습니다.")

    def _start_folder_scan(self) -> None:
        if getattr(self, "_scan_root", None) is None or not self._scan_root.exists():
            messagebox.showwarning("알림", "먼저 ‘폴더 선택’으로 분석할 폴더를 고르세요.")
            return
        if self._scan_thread and self._scan_thread.is_alive():
            messagebox.showinfo("알림", "이미 스캔이 진행 중입니다.")
            return
        self._stop_event.clear()
        self._clear_main_data_only()
        self.status_var.set("스캔 중… 잠시만 기다려 주세요.")
        self._scan_thread = threading.Thread(target=self._scan_worker, daemon=True)
        self._scan_thread.start()
        self.root.after(120, self._drain_scan_queue)

    def _scan_worker(self) -> None:
        root = self._scan_root
        count = 0
        try:
            for p in root.rglob("*"):
                if self._stop_event.is_set():
                    break
                if not p.is_file():
                    continue
                rec = analyze_file(p)
                if rec:
                    self._scan_queue.put(rec)
                    count += 1
                    if count % 400 == 0:
                        self._scan_queue.put("__tick__")
        finally:
            self._scan_queue.put(None)

    def _drain_scan_queue(self) -> None:
        processed = 0
        while processed < 80:
            try:
                item = self._scan_queue.get_nowait()
            except queue.Empty:
                self.root.after(80, self._drain_scan_queue)
                return
            if item is None:
                self.status_var.set(f"스캔이 끝났습니다. 총 {len(self._main_paths)}개 파일을 표시합니다.")
                return
            if item == "__tick__":
                self.status_var.set(f"스캔 중… 지금까지 {len(self._main_paths)}개 파일")
                continue
            self._insert_main_row(item)
            processed += 1
        self.status_var.set(f"스캔 중… 지금까지 {len(self._main_paths)}개 파일")
        self.root.after(10, self._drain_scan_queue)

    def _stop_scan(self) -> None:
        self._stop_event.set()
        self.status_var.set("스캔 중지 요청됨. 잠시 후 멈춥니다.")

    def _insert_main_row(self, rec: FileRecord) -> None:
        iid = str(self._row_id)
        self._row_id += 1
        self._main_paths[iid] = rec.path
        tag = safety_tag(rec.safety_level)
        self.tree.insert(
            "",
            "end",
            iid=iid,
            values=(
                rec.name,
                rec.kind_label,
                rec.size_display,
                rec.modified.strftime("%Y-%m-%d %H:%M"),
                rec.accessed.strftime("%Y-%m-%d %H:%M"),
                f"{rec.days_since_access}일 전",
                rec.safety_level,
                rec.safety_hint[:80] + ("…" if len(rec.safety_hint) > 80 else ""),
                str(rec.path.parent),
            ),
            tags=(tag,),
        )

    def _clear_main_data_only(self) -> None:
        for item in self.tree.get_children():
            self.tree.delete(item)
        self._main_paths.clear()
        self._row_id = 0

    def _clear_main_list(self) -> None:
        if not self.tree.get_children():
            return
        if messagebox.askyesno("확인", "분석 결과 목록을 모두 지울까요?"):
            self._clear_main_data_only()
            self.status_var.set("분석 목록을 비웠습니다.")

    def _selected_main_iids(self) -> list[str]:
        return list(self.tree.selection())

    def _add_selection_to_cart(self) -> None:
        iids = self._selected_main_iids()
        if not iids:
            messagebox.showinfo("알림", "먼저 분석 결과에서 파일을 한 개 이상 선택하세요.")
            return
        added = 0
        for iid in iids:
            path = self._main_paths.get(iid)
            if path is None:
                continue
            key = str(path.resolve())
            if key in self._cart_order:
                continue
            rec = analyze_file(path)
            if not rec:
                continue
            cid = f"c{self._cart_iid}"
            self._cart_iid += 1
            self._cart_paths[cid] = rec.path
            self._cart_order.append(key)
            tag = safety_tag(rec.safety_level)
            self.cart_tree.insert(
                "",
                "end",
                iid=cid,
                values=(rec.name, rec.size_display, rec.safety_level, str(rec.path)),
                tags=(tag,),
            )
            added += 1
        self.status_var.set(f"장바구니에 {added}개를 담았습니다. (이미 담긴 항목은 건너뜀)")

    def _cart_key_by_iid(self, iid: str) -> str | None:
        p = self._cart_paths.get(iid)
        return str(p.resolve()) if p else None

    def _remove_cart_selection(self) -> None:
        for iid in self.cart_tree.selection():
            key = self._cart_key_by_iid(iid)
            if key and key in self._cart_order:
                self._cart_order.remove(key)
            self._cart_paths.pop(iid, None)
            self.cart_tree.delete(iid)
        self.status_var.set("선택한 항목을 장바구니에서 뺐습니다.")

    def _clear_cart(self) -> None:
        if not self.cart_tree.get_children():
            return
        if messagebox.askyesno("확인", "장바구니를 비울까요?"):
            for item in self.cart_tree.get_children():
                self.cart_tree.delete(item)
            self._cart_paths.clear()
            self._cart_order.clear()
            self.status_var.set("장바구니를 비웠습니다.")

    def _collect_cart_paths(self) -> list[Path]:
        out: list[Path] = []
        for iid in self.cart_tree.get_children():
            p = self._cart_paths.get(iid)
            if p:
                out.append(p)
        return out

    def _cart_has_high_risk(self) -> bool:
        for iid in self.cart_tree.get_children():
            vals = self.cart_tree.item(iid, "values")
            if len(vals) > 2 and str(vals[2]).startswith("높음"):
                return True
        return False

    def _delete_cart_trash(self) -> None:
        paths = self._collect_cart_paths()
        if not paths:
            messagebox.showinfo("알림", "장바구니가 비어 있습니다.")
            return
        if _send_to_trash is None:
            messagebox.showwarning(
                "휴지통 기능 없음",
                "send2trash 패키지가 없어 휴지통으로 보낼 수 없습니다.\n"
                "터미널에서: pip install send2trash\n"
                "또는 ‘영구 삭제’를 신중히 사용하세요.",
            )
            return
        if not messagebox.askyesno(
            "휴지통으로",
            f"{len(paths)}개 파일을 휴지통으로 보낼까요?\n"
            "휴지통에서 복구할 수 있습니다.",
        ):
            return
        if self._cart_has_high_risk():
            if not messagebox.askyesno(
                "한 번 더 확인",
                "위험도가 ‘높음’인 항목이 포함되어 있습니다.\n"
                "시스템이나 프로그램 파일일 수 있습니다. 계속할까요?",
            ):
                return
        ok, err = self._do_delete(paths, use_trash=True)
        messagebox.showinfo("결과", ok + (f"\n\n오류:\n{err}" if err else ""))

    def _delete_cart_permanent(self) -> None:
        paths = self._collect_cart_paths()
        if not paths:
            messagebox.showinfo("알림", "장바구니가 비어 있습니다.")
            return
        if not messagebox.askyesno(
            "영구 삭제",
            f"{len(paths)}개 파일을 영구 삭제합니다.\n"
            "휴지통을 거치지 않으며 복구가 어려울 수 있습니다.\n"
            "정말 진행할까요?",
        ):
            return
        if not messagebox.askyesno("최종 확인", "마지막으로 한 번 더 확인합니다. 영구 삭제할까요?"):
            return
        ok, err = self._do_delete(paths, use_trash=False)
        messagebox.showinfo("결과", ok + (f"\n\n오류:\n{err}" if err else ""))

    def _remove_main_rows_for_deleted(self, deleted_paths: list[Path]) -> None:
        """삭제에 성공한 경로는 분석 목록에서 즉시 제거(디스크와 목록 동기화)."""
        keys = {str(p.resolve()) for p in deleted_paths}
        for iid in list(self.tree.get_children()):
            p = self._main_paths.get(iid)
            if p is None:
                self.tree.delete(iid)
                continue
            if str(p.resolve()) in keys:
                self.tree.delete(iid)
                self._main_paths.pop(iid, None)

    def _do_delete(self, paths: list[Path], *, use_trash: bool) -> tuple[str, str]:
        errors: list[str] = []
        done = 0
        deleted_ok: list[Path] = []
        for p in paths:
            try:
                if not p.is_file():
                    errors.append(f"없음 또는 파일 아님: {p}")
                    continue
                if use_trash and _send_to_trash:
                    _send_to_trash(os.fspath(p))
                else:
                    os.remove(os.fspath(p))
                done += 1
                deleted_ok.append(p)
            except OSError as e:
                errors.append(f"{p}: {e}")
        self._refresh_cart_after_delete()
        self._remove_main_rows_for_deleted(deleted_ok)
        remaining = len(self._main_paths)
        self.status_var.set(f"삭제 처리 완료. 분석 목록에 {remaining}개 파일이 남아 있습니다.")
        summary = f"처리 완료: {done}개"
        err_text = "\n".join(errors[:12])
        if len(errors) > 12:
            err_text += f"\n… 외 {len(errors) - 12}건"
        return summary, err_text

    def _refresh_cart_after_delete(self) -> None:
        """삭제된 경로는 장바구니에서 제거."""
        to_remove: list[str] = []
        for iid in self.cart_tree.get_children():
            p = self._cart_paths.get(iid)
            if p is None or not p.is_file():
                to_remove.append(iid)
        for iid in to_remove:
            key = self._cart_key_by_iid(iid)
            if key and key in self._cart_order:
                self._cart_order.remove(key)
            self._cart_paths.pop(iid, None)
            self.cart_tree.delete(iid)

    def _open_selected_in_explorer(self) -> None:
        iids = self._selected_main_iids()
        if len(iids) != 1:
            messagebox.showinfo("알림", "탐색기로 열려면 분석 결과에서 파일을 한 개만 선택하세요.")
            return
        path = self._main_paths.get(iids[0])
        if path is None or not path.is_file():
            messagebox.showwarning("알림", "파일을 찾을 수 없습니다.")
            return
        try:
            subprocess.run(
                ["explorer", "/select,", os.path.normpath(str(path.resolve()))],
                check=False,
            )
        except OSError as e:
            messagebox.showerror("오류", str(e))

    def run(self) -> None:
        self.root.mainloop()


def main() -> None:
    FileCleanerApp().run()


if __name__ == "__main__":
    main()
