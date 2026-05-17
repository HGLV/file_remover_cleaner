from pathlib import Path
from datetime import datetime
import tkinter as tk
from tkinter import filedialog, ttk, messagebox

SYSTEM_KEYWORDS = [
    "windows",
    "program files",
    "program files (x86)",
    "appdata",
    "system32",
    "syswow64"
]

DANGEROUS_EXTENSIONS = [
    ".exe",
    ".dll",
    ".sys",
    ".ini",
    ".bat",
    ".cmd",
    ".msi"
]

TEMP_EXTENSIONS = [
    ".tmp",
    ".log",
    ".bak",
    ".old"
]

IMAGE_EXTENSIONS = [
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".gif",
    ".bmp"
]


def size_to_mb(size_bytes):
    return round(size_bytes / (1024 * 1024), 2)


def is_system_file(file_path):
    path_text = str(file_path).lower()

    for keyword in SYSTEM_KEYWORDS:
        if keyword in path_text:
            return "위험: 시스템 경로"

    if file_path.suffix.lower() in DANGEROUS_EXTENSIONS:
        return "주의: 실행/설정 파일"

    return "일반 파일"


def choose_folder():
    folder = filedialog.askdirectory(title="검사할 폴더 선택")

    if folder:
        folder_label.config(text=folder)
        scan_folder(folder)


def scan_folder(folder_path):

    for item in tree.get_children():
        tree.delete(item)

    folder = Path(folder_path)

    now = datetime.now()

    count = 0

    for file in folder.rglob("*"):

        if file.is_file():

            try:
                stat = file.stat()

                size_mb = size_to_mb(stat.st_size)

                modified_time = datetime.fromtimestamp(stat.st_mtime)

                accessed_time = datetime.fromtimestamp(stat.st_atime)

                days_not_accessed = (now - accessed_time).days

                system_status = is_system_file(file)

                reasons = []

                # 큰 파일
                if size_mb >= 100:
                    reasons.append("용량 큼")

                # 오래된 파일
                if days_not_accessed >= 30:
                    reasons.append(f"{days_not_accessed}일 미접근")

                # 임시 파일
                if file.suffix.lower() in TEMP_EXTENSIONS:
                    reasons.append("임시/백업 파일")

                # 이미지 파일
                if (
                    file.suffix.lower() in IMAGE_EXTENSIONS
                    and size_mb >= 10
                ):
                    reasons.append("큰 이미지 파일")

                if (
                    file.suffix.lower() in IMAGE_EXTENSIONS
                    and days_not_accessed >= 30
                ):
                    reasons.append("오래된 이미지 파일")

                # 시스템 파일
                if system_status != "일반 파일":
                    reasons.append(system_status)

                # 하나라도 조건 만족하면 표시
                if reasons:

                    tree.insert(
                        "",
                        "end",
                        values=(
                            file.name,
                            file.suffix,
                            f"{size_mb} MB",
                            modified_time.strftime("%Y-%m-%d"),
                            accessed_time.strftime("%Y-%m-%d"),
                            f"{days_not_accessed}일",
                            system_status,
                            ", ".join(reasons),
                            str(file.parent)
                        )
                    )

                    count += 1

            except PermissionError:
                continue

            except FileNotFoundError:
                continue

    result_label.config(
        text=f"총 {count}개의 삭제 검토 후보를 찾았습니다."
    )

    messagebox.showinfo(
        "검사 완료",
        "파일 검사가 끝났습니다."
    )


# ==========================
# GUI 생성
# ==========================

root = tk.Tk()

root.title("CleanScope")

root.geometry("1350x750")

root.configure(bg="#F5F1EA")


# ==========================
# 스타일
# ==========================

style = ttk.Style()

style.theme_use("clam")

style.configure(
    "Treeview",
    background="#FFFFFF",
    foreground="#333333",
    rowheight=36,
    fieldbackground="#FFFFFF",
    font=("맑은 고딕", 10)
)

style.configure(
    "Treeview.Heading",
    background="#E7D7C9",
    foreground="#2E2E2E",
    font=("맑은 고딕", 10, "bold")
)


# ==========================
# 헤더
# ==========================

header = tk.Frame(
    root,
    bg="#F5F1EA"
)

header.pack(
    fill="x",
    padx=30,
    pady=20
)

title = tk.Label(
    header,
    text="CleanScope",
    font=("맑은 고딕", 30, "bold"),
    bg="#F5F1EA",
    fg="#2E2E2E"
)

title.pack(anchor="w")

subtitle = tk.Label(
    header,
    text="오래 사용하지 않은 파일과 큰 파일을 감성적으로 정리해주는 파일 분석 도구",
    font=("맑은 고딕", 12),
    bg="#F5F1EA",
    fg="#777777"
)

subtitle.pack(anchor="w", pady=5)


# ==========================
# 카드 영역
# ==========================

card = tk.Frame(
    root,
    bg="#FFFFFF"
)

card.pack(
    fill="x",
    padx=30,
    pady=10
)

select_button = tk.Button(
    card,
    text="폴더 선택하기",
    font=("맑은 고딕", 12, "bold"),
    bg="#CDB4DB",
    fg="white",
    activebackground="#B392C8",
    activeforeground="white",
    relief="flat",
    padx=20,
    pady=10,
    command=choose_folder
)

select_button.pack(
    side="left",
    padx=20,
    pady=18
)

folder_label = tk.Label(
    card,
    text="아직 선택된 폴더가 없습니다.",
    font=("맑은 고딕", 10),
    bg="#FFFFFF",
    fg="#666666"
)

folder_label.pack(
    side="left",
    padx=10
)


# ==========================
# 결과 라벨
# ==========================

result_label = tk.Label(
    root,
    text="검사 결과가 여기에 표시됩니다.",
    font=("맑은 고딕", 11, "bold"),
    bg="#F5F1EA",
    fg="#444444"
)

result_label.pack(
    anchor="w",
    padx=35,
    pady=5
)


# ==========================
# 테이블
# ==========================

table_frame = tk.Frame(
    root,
    bg="#FFFFFF"
)

table_frame.pack(
    fill="both",
    expand=True,
    padx=30,
    pady=15
)

columns = (
    "파일명",
    "확장자",
    "크기",
    "마지막 수정일",
    "마지막 접근일",
    "미접근 일수",
    "시스템 여부",
    "판단 이유",
    "폴더 위치"
)

tree = ttk.Treeview(
    table_frame,
    columns=columns,
    show="headings"
)

for col in columns:
    tree.heading(col, text=col)

tree.column("파일명", width=180)
tree.column("확장자", width=80)
tree.column("크기", width=100)
tree.column("마지막 수정일", width=120)
tree.column("마지막 접근일", width=120)
tree.column("미접근 일수", width=100)
tree.column("시스템 여부", width=160)
tree.column("판단 이유", width=260)
tree.column("폴더 위치", width=350)

scrollbar = ttk.Scrollbar(
    table_frame,
    orient="vertical",
    command=tree.yview
)

tree.configure(
    yscrollcommand=scrollbar.set
)

tree.pack(
    side="left",
    fill="both",
    expand=True
)

scrollbar.pack(
    side="right",
    fill="y"
)


# ==========================
# 빠른 스크롤
# ==========================

def on_mousewheel(event):
    tree.yview_scroll(
        int(-1 * (event.delta / 120) * 5),
        "units"
    )


tree.bind("<MouseWheel>", on_mousewheel)


# ==========================
# 하단 경고문
# ==========================

warning = tk.Label(
    root,
    text="주의: 시스템 파일 여부는 경로와 확장자를 기준으로 추정한 것입니다. 삭제 전 반드시 직접 확인하세요.",
    font=("맑은 고딕", 9),
    bg="#F5F1EA",
    fg="#AA5555"
)

warning.pack(pady=8)

root.mainloop()
