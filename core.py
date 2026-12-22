# -*- coding: utf-8 -*-
"""Inbox Tidy core: deterministic plan / apply / undo for workspace inbox folders.

Pure standard library; no host objects are imported here so the logic can be
tested and reproduced without QwenPaw.
"""

from __future__ import annotations

import errno
import hashlib
import json
import os
import re
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path

SCHEMA_VERSION = 1
LAYOUTS = ("category", "month")
MAX_LISTED_ENTRIES = 40

CATEGORY_NAME_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,31}$")
EXTENSION_RE = re.compile(r"^\.[a-z0-9][a-z0-9+_-]{0,15}$")
MAX_CUSTOM_CATEGORIES = 32
MAX_EXTENSIONS_PER_CATEGORY = 64

BASE_EXTENSION_CATEGORIES = {
    # documents
    ".pdf": "documents",
    ".doc": "documents",
    ".docx": "documents",
    ".txt": "documents",
    ".md": "documents",
    ".rtf": "documents",
    ".odt": "documents",
    ".pages": "documents",
    # images
    ".jpg": "images",
    ".jpeg": "images",
    ".png": "images",
    ".gif": "images",
    ".bmp": "images",
    ".webp": "images",
    ".tif": "images",
    ".tiff": "images",
    ".svg": "images",
    ".heic": "images",
    # spreadsheets
    ".xls": "spreadsheets",
    ".xlsx": "spreadsheets",
    ".xlsm": "spreadsheets",
    ".csv": "spreadsheets",
    ".tsv": "spreadsheets",
    ".ods": "spreadsheets",
    # presentations
    ".ppt": "presentations",
    ".pptx": "presentations",
    ".key": "presentations",
    ".odp": "presentations",
    # archives
    ".zip": "archives",
    ".rar": "archives",
    ".7z": "archives",
    ".tar": "archives",
    ".gz": "archives",
    ".tgz": "archives",
    ".bz2": "archives",
    ".xz": "archives",
    # installers
    ".exe": "installers",
    ".msi": "installers",
    ".dmg": "installers",
    ".pkg": "installers",
    ".deb": "installers",
    ".rpm": "installers",
    ".apk": "installers",
    # audio
    ".mp3": "audio",
    ".wav": "audio",
    ".flac": "audio",
    ".aac": "audio",
    ".m4a": "audio",
    ".ogg": "audio",
    # video
    ".mp4": "video",
    ".mov": "video",
    ".avi": "video",
    ".mkv": "video",
    ".webm": "video",
    ".wmv": "video",
    # code / data
    ".py": "code",
    ".js": "code",
    ".ts": "code",
    ".tsx": "code",
    ".jsx": "code",
    ".json": "code",
    ".html": "code",
    ".css": "code",
    ".sql": "code",
    ".sh": "code",
    ".bat": "code",
    ".ps1": "code",
    ".yaml": "code",
    ".yml": "code",
    ".xml": "code",
    ".ipynb": "code",
    # ebooks
    ".epub": "ebooks",
    ".mobi": "ebooks",
    ".azw3": "ebooks",
}

MAGIC_SIGNATURES = (
    (b"%PDF-", "documents"),
    (b"\x89PNG\r\n\x1a\n", "images"),
    (b"\xff\xd8\xff", "images"),
    (b"GIF87a", "images"),
    (b"GIF89a", "images"),
    (b"PK\x03\x04", "archives"),
    (b"PK\x05\x06", "archives"),
    (b"Rar!\x1a\x07", "archives"),
    (b"7z\xbc\xaf\x27\x1c", "archives"),
    (b"\x1f\x8b", "archives"),
    (b"ID3", "audio"),
    (b"OggS", "audio"),
    (b"fLaC", "audio"),
)

IGNORED_NAMES = {"thumbs.db", "desktop.ini", ".ds_store"}
IGNORED_PREFIXES = (".", "~$")
IGNORED_SUFFIXES = (".tmp", ".temp", ".part", ".partial", ".crdownload", ".download")


class TidyError(Exception):
    """User-facing validation or operation error (no traceback needed)."""


def _utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def default_state() -> dict:
    return {
        "schema_version": SCHEMA_VERSION,
        "next_plan": 1,
        "next_batch": 1,
        "plans": [],
        "batches": [],
    }


def load_state(raw) -> dict:
    """Normalize stored JSON into a complete state dict (mutates a dict in place)."""
    if not raw or not isinstance(raw, dict):
        return default_state()
    state = raw
    state["schema_version"] = SCHEMA_VERSION
    try:
        state["next_plan"] = max(1, int(state.get("next_plan", 1)))
        state["next_batch"] = max(1, int(state.get("next_batch", 1)))
    except (TypeError, ValueError):
        return default_state()
    if not isinstance(state.get("plans"), list):
        state["plans"] = []
    if not isinstance(state.get("batches"), list):
        state["batches"] = []
    return state


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def is_ignored_name(name: str) -> bool:
    lower = name.lower()
    if lower in IGNORED_NAMES:
        return True
    if name.startswith(IGNORED_PREFIXES):
        return True
    return lower.endswith(IGNORED_SUFFIXES)


def normalize_rules(rules) -> dict:
    """Validate custom category -> [ext] rules and return normalized mapping."""
    if rules is None:
        return {}
    if not isinstance(rules, dict):
        raise TidyError("rules 必须是对象：{类别名: [扩展名, ...]}")
    if len(rules) > MAX_CUSTOM_CATEGORIES:
        raise TidyError(f"rules 自定义类别不能超过 {MAX_CUSTOM_CATEGORIES} 个")
    normalized: dict[str, list[str]] = {}
    for raw_category, raw_extensions in rules.items():
        if not isinstance(raw_category, str):
            raise TidyError("rules 的类别名必须是字符串")
        category = raw_category.strip().lower()
        if not CATEGORY_NAME_RE.match(category):
            raise TidyError(
                f"rules 类别名不合法：{raw_category!r}（仅允许小写字母、数字、-、_，最长 32 位）",
            )
        if not isinstance(raw_extensions, (list, tuple)):
            raise TidyError(f"rules[{raw_category!r}] 必须是扩展名数组，例如 ['.log']")
        if len(raw_extensions) > MAX_EXTENSIONS_PER_CATEGORY:
            raise TidyError(
                f"rules[{raw_category!r}] 扩展名不能超过 {MAX_EXTENSIONS_PER_CATEGORY} 个",
            )
        extensions: list[str] = []
        for raw_extension in raw_extensions:
            if not isinstance(raw_extension, str):
                raise TidyError(f"rules[{raw_category!r}] 的扩展名必须是字符串")
            extension = raw_extension.strip()
            if extension.isascii() and extension.isupper() and "/" not in extension and "\\" not in extension:
                extension = "." + extension.lower()
            extension = extension.lower()
            if not EXTENSION_RE.match(extension):
                raise TidyError(
                    f"rules[{raw_category!r}] 扩展名不合法：{raw_extension!r}（需形如 '.log'）",
                )
            if extension not in extensions:
                extensions.append(extension)
        normalized[category] = extensions
    return normalized


def _build_extension_map(rules: dict) -> dict:
    mapping = dict(BASE_EXTENSION_CATEGORIES)
    for category, extensions in rules.items():
        for extension in extensions:
            mapping[extension] = category
    return mapping


def _sniff_category(path: Path) -> str:
    try:
        with open(path, "rb") as stream:
            head = stream.read(16)
    except OSError:
        return "others"
    for signature, category in MAGIC_SIGNATURES:
        if head.startswith(signature):
            return category
    return "others"


def classify_file(path: Path, extension_map: dict | None = None) -> str:
    suffix = Path(path).suffix.lower()
    mapping = extension_map if extension_map is not None else BASE_EXTENSION_CATEGORIES
    if suffix and suffix in mapping:
        return mapping[suffix]
    return _sniff_category(Path(path))


def _month_bucket(mtime_ns: int) -> str:
    return datetime.fromtimestamp(mtime_ns / 1_000_000_000).strftime("%Y-%m")


def _conflict_candidate(name: str, index: int) -> str:
    path = Path(name)
    return f"{path.stem} ({index}){path.suffix}"


def plan_files(
    state: dict,
    *,
    source_dir: Path,
    dest_dir: Path,
    layout: str = "category",
    rules=None,
    now: str | None = None,
) -> tuple[dict, dict]:
    """Scan the top level of source_dir and build a plan without moving files."""
    state = load_state(state)
    source_root = Path(source_dir).resolve()
    dest_root = Path(dest_dir).resolve()

    if layout not in LAYOUTS:
        raise TidyError(f"layout 只能是 {' 或 '.join(LAYOUTS)}，收到：{layout!r}")
    if not source_root.exists():
        raise TidyError(f"源目录不存在：{source_root}")
    if not source_root.is_dir():
        raise TidyError(f"源路径不是目录：{source_root}")
    if dest_root == source_root:
        raise TidyError("目标目录不能与源目录相同")
    if dest_root.is_relative_to(source_root):
        raise TidyError("目标目录不能位于源目录内部")
    if source_root.is_relative_to(dest_root):
        raise TidyError("源目录不能位于目标目录内部，否则会把已整理的文件再次扫入")

    normalized_rules = normalize_rules(rules)
    extension_map = _build_extension_map(normalized_rules)

    try:
        top_level = sorted(source_root.iterdir(), key=lambda item: (item.name.casefold(), item.name))
    except OSError as exc:
        raise TidyError(f"无法读取源目录：{exc}") from exc

    scanned = 0
    ignored = 0
    candidates: list[tuple[Path, os.stat_result]] = []
    for item in top_level:
        if item.is_dir() and not item.is_symlink():
            continue  # subfolders are left untouched (non-recursive by design)
        scanned += 1
        if item.is_symlink() or not item.is_file():
            ignored += 1
            continue
        if is_ignored_name(item.name):
            ignored += 1
            continue
        try:
            candidates.append((item, item.stat()))
        except OSError as exc:
            raise TidyError(f"无法读取文件信息：{item.name}（{exc}）") from exc

    entries: list[dict] = []
    seen_hashes: dict[str, str] = {}
    category_counts: dict[str, int] = {}
    duplicates: list[dict] = []
    reserved: set[str] = set()
    conflicts_renamed: list[dict] = []
    planned_entries: list[dict] = []
    move_count = 0
    duplicate_count = 0

    for path, stat_result in candidates:
        category = classify_file(path, extension_map)
        try:
            digest = sha256_file(path)
        except OSError as exc:
            raise TidyError(f"无法读取文件内容：{path.name}（{exc}）") from exc
        base = {
            "name": path.name,
            "category": category,
            "size": stat_result.st_size,
            "sha256": digest,
            "mtime_ns": stat_result.st_mtime_ns,
            "source": str(path),
        }
        if digest in seen_hashes:
            duplicate_count += 1
            entry = {
                **base,
                "dest": None,
                "action": "skip_duplicate",
                "duplicate_of": seen_hashes[digest],
            }
            entries.append(entry)
            duplicates.append({"name": path.name, "duplicate_of": seen_hashes[digest]})
            continue
        seen_hashes[digest] = path.name

        target_dir = dest_root / category
        if layout == "month":
            target_dir = target_dir / _month_bucket(stat_result.st_mtime_ns)
        chosen_name = path.name
        candidate = target_dir / chosen_name
        index = 2
        renamed = False
        while True:
            key = os.path.normcase(str(candidate.resolve()))
            if key not in reserved and not os.path.lexists(candidate):
                break
            chosen_name = _conflict_candidate(path.name, index)
            candidate = target_dir / chosen_name
            index += 1
            renamed = True
        reserved.add(os.path.normcase(str(candidate.resolve())))
        entry = {
            **base,
            "dest": str(candidate),
            "action": "move",
            "duplicate_of": None,
        }
        entries.append(entry)
        planned_entries.append({"name": path.name, "dest": str(candidate)})
        if renamed:
            conflicts_renamed.append({"name": path.name, "dest": str(candidate)})
        move_count += 1
        category_counts[category] = category_counts.get(category, 0) + 1

    if move_count == 0:
        raise TidyError(
            f"源目录中没有可整理的文件（扫描 {scanned} 个，忽略 {ignored} 个系统/临时文件）",
        )

    plan_id = f"p-{state['next_plan']:04d}"
    state["next_plan"] += 1
    plan = {
        "plan_id": plan_id,
        "status": "planned",
        "created_at": now or _utc_now(),
        "source_dir": str(source_root),
        "dest_dir": str(dest_root),
        "layout": layout,
        "rules": normalized_rules,
        "entries": entries,
        "summary": {
            "scanned": scanned,
            "move": move_count,
            "skip_duplicate": duplicate_count,
            "ignored": ignored,
            "by_category": category_counts,
            "duplicates": duplicates,
            "conflicts_renamed": conflicts_renamed,
        },
    }
    state["plans"].append(plan)
    return state, plan


def _find_plan(state: dict, plan_id: str) -> dict:
    for plan in state["plans"]:
        if plan.get("plan_id") == plan_id:
            return plan
    raise TidyError(f"未知的计划编号：{plan_id}。请先用 inbox_tidy_plan 生成计划。")


def _find_batch(state: dict, batch_id: str) -> dict:
    for batch in state["batches"]:
        if batch.get("batch_id") == batch_id:
            return batch
    raise TidyError(f"未知的批次编号：{batch_id}。可用 inbox_tidy_history 查看批次。")


def _check_contained(path: Path, root: Path, label: str) -> None:
    """Boundary check: parent directories are canonicalized, the leaf is judged as-is.

    Only the parent chain is resolved, so a workspace mounted under a symlink or
    junction still matches its canonical root. A symlinked leaf is not followed
    here; the regular-file checks reject it separately at operation time.
    """
    lexical = Path(os.path.abspath(str(path)))
    root_lexical = Path(os.path.abspath(str(root)))
    if not lexical.is_relative_to(root_lexical) or lexical.name in ("", ".", ".."):
        raise TidyError(f"计划数据异常：{label}路径越界（{path}），已拒绝执行")
    try:
        parent_resolved = lexical.parent.resolve()
        root_resolved = root_lexical.resolve()
    except (OSError, RuntimeError) as exc:
        raise TidyError(f"计划数据异常：{label}路径无法解析（{path}），已拒绝执行") from exc
    if not parent_resolved.is_relative_to(root_resolved):
        raise TidyError(f"计划数据异常：{label}路径越界（{path}），已拒绝执行")


def _require_contained_oserror(path: Path, root: Path, label: str) -> None:
    try:
        _check_contained(path, root, label)
    except TidyError as exc:
        raise OSError(str(exc)) from exc


def lexical_root(root: Path) -> Path:
    return Path(os.path.abspath(str(root)))


LOCK_TIMEOUT_SECONDS = 30.0


class WorkspaceLock:
    """Cross-process advisory lock file held around every state read-modify-write.

    The lock is OS-level (msvcrt byte-range lock on Windows, flock elsewhere), so
    it disappears when the holding process exits and never leaves a stale lock.
    """

    def __init__(self, path, *, timeout: float = LOCK_TIMEOUT_SECONDS, poll: float = 0.05):
        self.path = Path(path)
        self.timeout = timeout
        self.poll = poll
        self._fd: int | None = None

    @staticmethod
    def _try_lock(fd: int) -> None:
        if os.name == "nt":
            import msvcrt

            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

    @staticmethod
    def _contention(exc: OSError) -> bool:
        if os.name == "nt":
            return exc.errno in (errno.EACCES, errno.EDEADLK) or getattr(exc, "winerror", None) in (33, 36)
        return exc.errno in (errno.EACCES, errno.EAGAIN, errno.EWOULDBLOCK)

    def acquire(self) -> None:
        if self._fd is not None:
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            flags = os.O_RDWR | os.O_CREAT | getattr(os, "O_BINARY", 0)
            fd = os.open(str(self.path), flags, 0o600)
        except OSError as exc:
            raise TidyError(f"无法获取工作区锁：{exc}") from exc
        deadline = time.monotonic() + self.timeout
        try:
            while True:
                try:
                    self._try_lock(fd)
                    break
                except OSError as exc:
                    if not self._contention(exc):
                        raise TidyError(f"无法获取工作区锁：{exc}") from exc
                    if time.monotonic() >= deadline:
                        raise TidyError("另一个整理操作正在进行（工作区锁被占用），请稍后重试。") from exc
                    time.sleep(self.poll)
        except BaseException:
            os.close(fd)
            raise
        self._fd = fd

    def release(self) -> None:
        fd = self._fd
        self._fd = None
        if fd is None:
            return
        try:
            if os.name == "nt":
                import msvcrt

                try:
                    os.lseek(fd, 0, os.SEEK_SET)
                    msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
                except OSError:
                    pass
            else:
                import fcntl

                try:
                    fcntl.flock(fd, fcntl.LOCK_UN)
                except OSError:
                    pass
        finally:
            os.close(fd)

    def __enter__(self) -> "WorkspaceLock":
        self.acquire()
        return self

    def __exit__(self, *_exc) -> bool:
        self.release()
        return False


def _ensure_dirs(directory: Path) -> list[Path]:
    missing: list[Path] = []
    current = directory
    while not os.path.lexists(current):
        missing.append(current)
        parent = current.parent
        if parent == current:
            break
        current = parent
    created: list[Path] = []
    for path in reversed(missing):
        path.mkdir()
        created.append(path)
    return created


def _copy_move_no_clobber(source: Path, destination: Path) -> None:
    """Cross-device fallback: reserve the destination with O_EXCL, then copy and unlink."""
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
    try:
        fd = os.open(str(destination), flags, 0o600)
    except FileExistsError as exc:
        raise OSError(f"目标文件已存在：{destination}") from exc
    try:
        with os.fdopen(fd, "wb") as out_stream, open(source, "rb") as in_stream:
            shutil.copyfileobj(in_stream, out_stream)
            out_stream.flush()
            os.fsync(out_stream.fileno())
        shutil.copystat(source, destination)
    except BaseException:
        try:
            os.unlink(destination)
        except OSError:
            pass
        raise
    os.unlink(source)


def _move_file(source: Path, destination: Path) -> None:
    """Move without ever replacing an existing destination.

    Same-volume moves are one atomic no-replace rename (Windows) or hard link +
    unlink (POSIX); only the cross-device fallback copies, and it reserves the
    destination with O_EXCL first.
    """
    if os.name == "nt":
        try:
            os.rename(source, destination)
            return
        except FileExistsError as exc:
            raise OSError(f"目标文件已存在：{destination}") from exc
        except OSError as exc:
            if exc.errno != errno.EXDEV:
                raise
        _copy_move_no_clobber(source, destination)
        return
    try:
        try:
            os.link(source, destination, follow_symlinks=False)
        except NotImplementedError:
            os.link(source, destination)
    except FileExistsError as exc:
        raise OSError(f"目标文件已存在：{destination}") from exc
    except OSError as exc:
        if exc.errno not in (errno.EXDEV, errno.EPERM, errno.ENOTSUP, errno.EOPNOTSUPP):
            raise
        _copy_move_no_clobber(source, destination)
        return
    try:
        os.unlink(source)
    except OSError:
        try:
            os.unlink(destination)
        except OSError:
            pass
        raise


def _persist(persist, state: dict) -> None:
    if persist is not None:
        persist(state)


def apply_plan(
    state: dict,
    plan_id: str,
    *,
    now: str | None = None,
    persist=None,
) -> tuple[dict, dict]:
    """Execute a planned batch with full pre-checks and an incremental journal."""
    state = load_state(state)
    plan = _find_plan(state, plan_id)
    status = plan.get("status")
    if status == "applied":
        batch_id = plan.get("batch_id")
        skipped = plan.get("summary", {}).get("skip_duplicate", 0)
        moved = plan.get("summary", {}).get("move", 0)
        return state, {
            "ok": True,
            "already_applied": True,
            "plan_id": plan_id,
            "batch_id": batch_id,
            "moved": 0,
            "skipped_duplicates": skipped,
            "message": (
                f"计划 {plan_id} 已经执行过（批次 {batch_id}），没有重复移动。\n"
                f"该计划共移动 {moved} 个文件，重复跳过 {skipped} 个；"
                f"如需恢复可调用 inbox_tidy_undo(batch_id=\"{batch_id}\")。"
            ),
        }
    if status == "undone":
        raise TidyError(f"计划 {plan_id} 已撤回；如需再次整理请重新生成计划。")
    if status in ("applying", "partial"):
        raise TidyError(
            f"计划 {plan_id} 上次执行未完成（批次 {plan.get('batch_id')}）；"
            f"请先用 inbox_tidy_undo(batch_id=\"{plan.get('batch_id')}\") 撤回已移动的文件，再重新生成计划。",
        )
    if status != "planned":
        raise TidyError(f"计划 {plan_id} 状态异常：{status}")

    source_root = lexical_root(Path(plan["source_dir"]))
    dest_root = lexical_root(Path(plan["dest_dir"]))
    move_entries = [entry for entry in plan.get("entries", []) if entry.get("action") == "move"]
    if not move_entries:
        raise TidyError(f"计划 {plan_id} 中没有可移动的文件")

    conflicts: list[str] = []
    prepared: list[dict] = []
    for entry in move_entries:
        source = Path(entry["source"])
        destination = Path(entry["dest"])
        _check_contained(source, source_root, "源文件")
        _check_contained(destination, dest_root, "目标文件")
        name = entry.get("name", source.name)
        if source.is_symlink() or not source.is_file():
            conflicts.append(f"{name}：源文件已不存在或不是普通文件")
            continue
        try:
            stat_result = source.stat()
        except OSError as exc:
            conflicts.append(f"{name}：无法读取源文件（{exc}）")
            continue
        if stat_result.st_size != entry.get("size") or stat_result.st_mtime_ns != entry.get("mtime_ns"):
            conflicts.append(f"{name}：源文件在生成计划后被改动")
            continue
        try:
            if sha256_file(source) != entry.get("sha256"):
                conflicts.append(f"{name}：源文件在生成计划后被改动")
                continue
        except OSError as exc:
            conflicts.append(f"{name}：无法读取源文件（{exc}）")
            continue
        if os.path.lexists(destination):
            conflicts.append(f"{name}：目标位置已被占用（{destination}）")
            continue
        prepared.append(entry)

    if conflicts:
        shown = conflicts[:5]
        more = f"\n- 其余 {len(conflicts) - len(shown)} 项略" if len(conflicts) > len(shown) else ""
        raise TidyError(
            "计划已过期，未移动任何文件：\n- " + "\n- ".join(shown) + more + "\n请重新生成计划后再执行。",
        )

    batch_id = f"b-{state['next_batch']:04d}"
    state["next_batch"] += 1
    moves = [
        {
            "source": entry["source"],
            "dest": entry["dest"],
            "name": entry.get("name"),
            "category": entry.get("category"),
            "size": entry.get("size"),
            "sha256": entry.get("sha256"),
            "mtime_ns": entry.get("mtime_ns"),
        }
        for entry in prepared
    ]
    batch = {
        "batch_id": batch_id,
        "plan_id": plan_id,
        "status": "applying",
        "created_at": now or _utc_now(),
        "moves": moves,
        "done": [],
        "created_dirs": [],
        "skipped_duplicates": plan.get("summary", {}).get("skip_duplicate", 0),
    }
    state["batches"].append(batch)
    plan["status"] = "applying"
    plan["batch_id"] = batch_id
    _persist(persist, state)

    try:
        for move in moves:
            source = Path(move["source"])
            destination = Path(move["dest"])
            created = _ensure_dirs(destination.parent)
            if created:
                batch["created_dirs"].extend(str(path) for path in created)
            if not destination.parent.is_dir():
                raise OSError(f"目标目录不可用：{destination.parent}")
            if not source.is_file() or source.is_symlink():
                raise OSError(f"源文件在移动前消失：{source}")
            _require_contained_oserror(source, source_root, "源文件")
            _require_contained_oserror(destination, dest_root, "目标文件")
            _move_file(source, destination)
            batch["done"].append(move)
            _persist(persist, state)
    except OSError as exc:
        if batch["done"]:
            batch["status"] = "partial"
            plan["status"] = "partial"
            _persist(persist, state)
            raise TidyError(
                f"整理中断：已移动 {len(batch['done'])}/{len(moves)} 个文件，停止原因：{exc}。"
                f"可用 inbox_tidy_undo(batch_id=\"{batch_id}\") 撤回已移动的文件。",
            ) from exc
        batch["status"] = "failed"
        plan["status"] = "planned"
        plan.pop("batch_id", None)
        for path in sorted((Path(p) for p in batch.get("created_dirs", [])), key=lambda p: len(p.parts), reverse=True):
            try:
                path.rmdir()
            except OSError:
                pass
        _persist(persist, state)
        raise TidyError(f"整理失败，未移动任何文件：{exc}") from exc

    batch["status"] = "applied"
    batch["done_at"] = now or _utc_now()
    plan["status"] = "applied"
    _persist(persist, state)
    skipped = batch["skipped_duplicates"]
    lines = [
        f"已按计划 {plan_id} 完成整理（批次 {batch_id}）：移动 {len(moves)} 个文件，重复跳过 {skipped} 个。",
        "新位置：",
    ]
    for move in moves:
        destination = Path(move["dest"])
        try:
            display = destination.relative_to(Path(plan["dest_dir"])).as_posix()
        except ValueError:
            display = str(destination)
        lines.append(f"- {move['name']} → {display}")
    lines.append(f"如需恢复：inbox_tidy_undo(batch_id=\"{batch_id}\")")
    return state, {
        "ok": True,
        "already_applied": False,
        "plan_id": plan_id,
        "batch_id": batch_id,
        "moved": len(moves),
        "skipped_duplicates": skipped,
        "message": "\n".join(lines),
    }


def undo_batch(
    state: dict,
    batch_id: str | None = None,
    *,
    now: str | None = None,
    persist=None,
) -> tuple[dict, dict]:
    """Restore every file recorded in a batch; refuses on any conflict."""
    state = load_state(state)
    if batch_id:
        batch = _find_batch(state, batch_id)
        if batch.get("status") == "undone":
            raise TidyError(f"批次 {batch_id} 已经撤回过了。")
        if batch.get("status") not in ("applied", "partial", "applying"):
            raise TidyError(f"批次 {batch_id} 状态为 {batch.get('status')}，无法撤回。")
    else:
        candidates = [
            item for item in state["batches"]
            if item.get("status") in ("applied", "partial", "applying") and item.get("done")
        ]
        if not candidates:
            raise TidyError("没有可撤回的整理批次。")
        batch = candidates[-1]

    done = list(batch.get("done") or [])
    if not done:
        raise TidyError(f"批次 {batch['batch_id']} 没有已移动的文件，无需撤回。")

    plan = next((item for item in state["plans"] if item.get("plan_id") == batch.get("plan_id")), None)
    if plan is None:
        raise TidyError(f"批次 {batch['batch_id']} 对应的计划不存在，无法校验路径。")
    source_root = lexical_root(Path(plan["source_dir"]))
    dest_root = lexical_root(Path(plan["dest_dir"]))

    conflicts: list[str] = []
    for move in reversed(done):
        source = Path(move["source"])
        destination = Path(move["dest"])
        try:
            _check_contained(source, source_root, "源文件")
            _check_contained(destination, dest_root, "目标文件")
        except TidyError as exc:
            raise TidyError(f"无法撤回，未改动任何文件：{exc}") from exc
        name = move.get("name", source.name)
        if destination.is_symlink() or not destination.is_file():
            conflicts.append(f"{name}：目标文件已丢失或不是普通文件")
            continue
        try:
            stat_result = destination.stat()
            size_ok = stat_result.st_size == move.get("size")
            digest_ok = size_ok and sha256_file(destination) == move.get("sha256")
        except OSError as exc:
            conflicts.append(f"{name}：无法读取目标文件（{exc}）")
            continue
        if not digest_ok:
            conflicts.append(f"{name}：目标文件已被修改或在整理后被替换")
            continue
        if os.path.lexists(source):
            conflicts.append(f"{name}：原位置已被占用（{source}）")
    if conflicts:
        shown = conflicts[:5]
        more = f"\n- 其余 {len(conflicts) - len(shown)} 项略" if len(conflicts) > len(shown) else ""
        raise TidyError("无法撤回，未改动任何文件：\n- " + "\n- ".join(shown) + more)

    try:
        for move in reversed(done):
            source = Path(move["source"])
            destination = Path(move["dest"])
            _ensure_dirs(source.parent)
            _require_contained_oserror(source, source_root, "源文件")
            _require_contained_oserror(destination, dest_root, "目标文件")
            _move_file(destination, source)
    except OSError as exc:
        raise TidyError(f"撤回过程中出错，请用 inbox_tidy_history 核对批次状态：{exc}") from exc

    for path in sorted(
        (Path(p) for p in batch.get("created_dirs", [])),
        key=lambda p: len(p.parts),
        reverse=True,
    ):
        try:
            path.rmdir()
        except OSError:
            pass

    batch["status"] = "undone"
    batch["undone_at"] = now or _utc_now()
    plan["status"] = "undone"
    _persist(persist, state)
    return state, {
        "ok": True,
        "batch_id": batch["batch_id"],
        "plan_id": batch["plan_id"],
        "restored": len(done),
        "message": (
            f"已撤回批次 {batch['batch_id']}：恢复 {len(done)} 个文件到原位置，"
            f"执行时新建的空目录已清理。"
        ),
    }


def list_history(state: dict, limit: int = 10) -> dict:
    state = load_state(state)
    if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
        raise TidyError("limit 必须是 1 到 50 之间的整数")
    limit = min(limit, 50)
    plans = []
    for plan in reversed(state["plans"][-limit:]):
        summary = plan.get("summary", {})
        plans.append({
            "plan_id": plan.get("plan_id"),
            "status": plan.get("status"),
            "created_at": plan.get("created_at"),
            "source_dir": plan.get("source_dir"),
            "dest_dir": plan.get("dest_dir"),
            "layout": plan.get("layout"),
            "move": summary.get("move", 0),
            "skip_duplicate": summary.get("skip_duplicate", 0),
            "ignored": summary.get("ignored", 0),
            "batch_id": plan.get("batch_id"),
        })
    batches = []
    for batch in reversed(state["batches"][-limit:]):
        batches.append({
            "batch_id": batch.get("batch_id"),
            "plan_id": batch.get("plan_id"),
            "status": batch.get("status"),
            "moved": len(batch.get("done") or []),
            "planned": len(batch.get("moves") or []),
            "skipped_duplicates": batch.get("skipped_duplicates", 0),
            "created_at": batch.get("created_at"),
            "undone_at": batch.get("undone_at"),
        })
    return {"plans": plans, "batches": batches}


def format_history(history: dict) -> str:
    plans = history.get("plans", [])
    batches = history.get("batches", [])
    lines: list[str] = []
    if not plans and not batches:
        return "还没有整理记录。"
    lines.append(f"计划（最近 {len(plans)} 条）：")
    if plans:
        for item in plans:
            lines.append(
                f"- {item['plan_id']} [{item['status']}] 移动 {item['move']}，重复 {item['skip_duplicate']}，"
                f"忽略 {item['ignored']}；{item['source_dir']} → {item['dest_dir']}（{item['layout']}）"
            )
    else:
        lines.append("- 无")
    lines.append(f"批次（最近 {len(batches)} 条）：")
    if batches:
        for item in batches:
            lines.append(
                f"- {item['batch_id']} [{item['status']}] 计划 {item['plan_id']}：已移动 {item['moved']}/{item['planned']}，"
                f"重复跳过 {item['skipped_duplicates']}"
            )
    else:
        lines.append("- 无")
    return "\n".join(lines)


def _relative_display(path: str, root: str) -> str:
    try:
        return Path(path).relative_to(Path(root)).as_posix()
    except ValueError:
        return path


def _format_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            if unit == "B":
                return f"{int(value)} B"
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{size} B"


def format_plan(plan: dict) -> str:
    summary = plan["summary"]
    layout_text = "按类别 + 修改月份" if plan.get("layout") == "month" else "按类别"
    lines = [
        f"已生成整理计划 {plan['plan_id']}（尚未移动任何文件）",
        f"源目录：{plan['source_dir']}",
        f"目标目录：{plan['dest_dir']}",
        f"布局：{layout_text}",
        f"共扫描 {summary['scanned']} 个文件：计划移动 {summary['move']}，"
        f"重复跳过 {summary['skip_duplicate']}，忽略 {summary['ignored']}",
    ]
    if summary.get("by_category"):
        parts = [f"{name} {count}" for name, count in summary["by_category"].items()]
        lines.append("按类别：" + "、".join(parts))
    move_entries = [entry for entry in plan["entries"] if entry["action"] == "move"]
    lines.append(f"计划移动（{len(move_entries)}）：")
    for entry in move_entries[:MAX_LISTED_ENTRIES]:
        display = _relative_display(entry["dest"], plan["dest_dir"])
        renamed = "（重名，已改名）" if any(
            item["name"] == entry["name"] for item in summary.get("conflicts_renamed", [])
        ) else ""
        lines.append(
            f"- {entry['name']} → {display}（{entry['category']}，{_format_size(entry['size'])}）{renamed}",
        )
    remaining = len(move_entries) - MAX_LISTED_ENTRIES
    if remaining > 0:
        lines.append(f"- ……其余 {remaining} 个文件未列出")
    duplicates = summary.get("duplicates", [])
    if duplicates:
        lines.append(f"重复跳过（{len(duplicates)}）：")
        for item in duplicates[:MAX_LISTED_ENTRIES]:
            lines.append(f"- {item['name']} 与 {item['duplicate_of']} 内容相同，保留原位不动")
        remaining_dups = len(duplicates) - MAX_LISTED_ENTRIES
        if remaining_dups > 0:
            lines.append(f"- ……其余 {remaining_dups} 个重复文件未列出")
    lines.append(
        f"确认后调用 inbox_tidy_apply(plan_id=\"{plan['plan_id']}\") 执行；执行前不会改动任何文件。",
    )
    return "\n".join(lines)
