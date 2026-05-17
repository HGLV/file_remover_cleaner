from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path


SYSTEM_PATH_KEYWORDS = (
    "windows",
    "program files",
    "program files (x86)",
    "system32",
    "syswow64",
    "winsxs",
    "boot",
)

# 시스템·실행과 직결될 수 있는 확장자
CRITICAL_EXTENSIONS = frozenset({".sys"})

CAUTION_EXTENSIONS = frozenset({
    ".exe",
    ".dll",
    ".msi",
    ".bat",
    ".cmd",
    ".ps1",
    ".vbs",
    ".scr",
    ".com",
    ".drv",
    ".ini",
    ".reg",
    ".cfg",
    ".config",
})

DOCUMENT_EXTENSIONS = frozenset({
    ".txt", ".doc", ".docx", ".pdf", ".hwp", ".odt", ".rtf", ".md",
    ".xls", ".xlsx", ".csv", ".ppt", ".pptx",
})

IMAGE_EXTENSIONS = frozenset({
    ".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".ico", ".tif", ".tiff",
})

VIDEO_EXTENSIONS = frozenset({
    ".mp4", ".mkv", ".avi", ".mov", ".wmv", ".webm", ".m4v",
})

AUDIO_EXTENSIONS = frozenset({
    ".mp3", ".wav", ".flac", ".aac", ".ogg", ".m4a", ".wma",
})

ARCHIVE_EXTENSIONS = frozenset({
    ".zip", ".7z", ".rar", ".tar", ".gz", ".bz2", ".xz",
})


@dataclass(frozen=True)
class FileRecord:
    """분석 결과 한 줄."""

    path: Path
    name: str
    kind_label: str
    size_bytes: int
    size_display: str
    modified: datetime
    accessed: datetime
    days_since_access: int
    safety_level: str
    safety_hint: str


def format_size(size_bytes: int) -> str:
    if size_bytes < 1024:
        return f"{size_bytes} B"
    kb = size_bytes / 1024
    if kb < 1024:
        return f"{kb:.1f} KB"
    mb = kb / 1024
    if mb < 1024:
        return f"{mb:.1f} MB"
    gb = mb / 1024
    return f"{gb:.2f} GB"


def file_kind_label(suffix: str) -> str:
    s = suffix.lower()
    if not s:
        return "확장자 없음"
    if s in DOCUMENT_EXTENSIONS:
        return "문서"
    if s in IMAGE_EXTENSIONS:
        return "이미지"
    if s in VIDEO_EXTENSIONS:
        return "동영상"
    if s in AUDIO_EXTENSIONS:
        return "음악"
    if s in ARCHIVE_EXTENSIONS:
        return "압축 파일"
    if s in CRITICAL_EXTENSIONS or s in CAUTION_EXTENSIONS:
        if s in {".exe", ".msi", ".bat", ".cmd", ".ps1", ".vbs", ".scr", ".com"}:
            return "실행 파일"
        if s in {".dll", ".drv"}:
            return "시스템 라이브러리"
        return "설정/기타"
    return "일반 파일"


def _path_hits_system_keyword(path: Path) -> bool:
    lowered = str(path).lower()
    return any(k in lowered for k in SYSTEM_PATH_KEYWORDS)


def assess_safety(path: Path) -> tuple[str, str]:
    """
    (위험도 등급 한 줄, 사용자에게 보여줄 짧은 안내)
    등급: 낮음 / 중간 / 높음 (높음 = 시스템 손상 가능성이 커 삭제 비권장)
    """
    suffix = path.suffix.lower()
    if _path_hits_system_keyword(path) or suffix in CRITICAL_EXTENSIONS:
        return (
            "높음 (삭제 비권장)",
            "시스템 경로이거나 드라이버류입니다. 잘못 지우면 PC가 멈출 수 있습니다.",
        )
    if suffix in {".exe", ".dll", ".sys", ".msi"}:
        return (
            "높음 (삭제 비권장)",
            "프로그램이나 시스템에 필요한 파일일 수 있습니다. 제거 전 반드시 확인하세요.",
        )
    if suffix in CAUTION_EXTENSIONS - {".exe", ".dll", ".sys", ".msi"}:
        return (
            "중간 (신중히 확인)",
            "실행·설정과 관련될 수 있습니다. 용도를 모르면 두는 편이 안전합니다.",
        )
    return (
        "낮음 (일반 문서·미디어)",
        "개인 문서나 미디어일 가능성이 큽니다. 그래도 중요한 파일인지 한 번 더 확인하세요.",
    )


def analyze_file(path: Path, now: datetime | None = None) -> FileRecord | None:
    """파일이 없거나 접근 불가하면 None."""
    if not path.is_file():
        return None
    now = now or datetime.now()
    try:
        st = path.stat()
    except (OSError, PermissionError):
        return None
    suffix = path.suffix
    accessed = datetime.fromtimestamp(st.st_atime)
    modified = datetime.fromtimestamp(st.st_mtime)
    days = max(0, (now - accessed).days)
    level, hint = assess_safety(path)
    return FileRecord(
        path=path.resolve(),
        name=path.name,
        kind_label=file_kind_label(suffix),
        size_bytes=st.st_size,
        size_display=format_size(st.st_size),
        modified=modified,
        accessed=accessed,
        days_since_access=days,
        safety_level=level,
        safety_hint=hint,
    )
