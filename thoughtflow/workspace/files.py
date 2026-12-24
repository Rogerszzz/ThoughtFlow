"""Read working Markdown files without normalising the editor's bytes."""
from dataclasses import dataclass
import os
from pathlib import Path
import re
import stat
import tempfile

import yaml

from ..store import Error, check, digest, uid, VALID_ID

MAX_BYTES = 16 * 1024 * 1024
SKIP_DIRS = {"node_modules", "__pycache__", "vault", "runtime"}
ARCHIVE = re.compile(r"\d{6,}-[0-9a-f]{12}\.md", re.I)
OPEN = re.compile(r"---[ \t]*(?:\r?\n|\Z)")
CLOSE = re.compile(r"^(?:---|\.\.\.)[ \t]*(?:\r?\n|\Z)", re.M)


@dataclass(frozen=True)
class Note:
    id: str
    prefix: str
    body: str
    sha: str
    needs_id: bool

    def bytes(self) -> bytes:
        return (self.prefix + self.body).encode("utf-8")

    def edited(self, body: str) -> "Note":
        """Apply an editor's LF text to the body; keep the disk hash as the precondition."""
        check(not self.needs_id and isinstance(body, str) and "\0" not in body,
              "正文无效或笔记尚未纳入索引")
        text = body.replace("\r\n", "\n")
        check("\r" not in text, "不支持单独使用回车符的正文")
        endings = re.findall(r"\r?\n", self.body)
        default = endings[0] if endings else re.search(r"\r?\n", self.prefix).group()
        if len(set(endings)) > 1:
            check(text.count("\n") == len(endings),
                  "原文混用了不同换行符，增删行请先在外部编辑器中完成", 409)
            saved = iter(endings)
            text = re.sub("\n", lambda _: next(saved), text)
        elif default == "\r\n":
            text = text.replace("\n", default)
        prefix = self.prefix
        if text and not prefix.endswith("\n"):
            prefix += default
        return Note(self.id, prefix, text, self.sha, False)


def _header_id(source: str) -> str | None:
    # Inspect nodes, never deserialize application-specific tags or re-dump YAML.
    try:
        mapping = yaml.compose(source, Loader=yaml.SafeLoader)
    except (yaml.YAMLError, RecursionError) as error:
        raise Error("无法解析 YAML 文件头，已保留原文") from error
    if mapping is None:
        return None
    check(isinstance(mapping, yaml.MappingNode), "文件头需要使用 YAML 键值对")
    keys = set()
    note_id = None
    for key, value in mapping.value:
        check(isinstance(key, yaml.ScalarNode) and key.value != "<<", "不支持复杂键或 YAML 合并键")
        check(key.value not in keys, "文件头存在重复字段")
        keys.add(key.value)
        if key.value == "id":
            check(isinstance(value, yaml.ScalarNode) and value.tag == "tag:yaml.org,2002:str"
                  and value.value.startswith("nt_") and VALID_ID.fullmatch(value.value),
                  "笔记 id 应为 nt_ 加 32 位小写十六进制字符")
            note_id = value.value
    check(note_id or not mapping.flow_style, "行内映射缺少 id，请改用分行的 YAML 文件头")
    return note_id


def parse(raw: bytes, pending_id=None) -> Note:
    """Plan a minimal ID insertion. The original digest is the write precondition."""
    check(len(raw) <= MAX_BYTES, "笔记超过 16 MiB")
    try:
        source = raw.decode("utf-8")
    except UnicodeDecodeError as error:
        raise Error("笔记不是 UTF-8 文本") from error
    check("\0" not in source, "笔记包含空字符")
    bom = "\ufeff" if source.startswith("\ufeff") else ""
    text = source[len(bom):]
    first = re.search(r"\r?\n", text)
    eol = first.group() if first else "\n"
    opening = OPEN.match(text)
    if opening:
        closing = CLOSE.search(text, opening.end())
        check(closing is not None and closing.start() > 0, "YAML 文件头未闭合")
        note_id = _header_id(text[opening.end():closing.start()])
        body = text[closing.end():]
        prefix = bom + text[:closing.end()]
        if note_id:
            return Note(note_id, prefix, body, digest(raw), False)
        note_id = pending_id or uid("nt")
        header = "id: " + note_id + eol + text[opening.end():closing.start()]
        check(_header_id(header) == note_id, "无法在保留原文件头的同时补充 id")
        prefix = bom + text[:opening.end()] + header + closing.group()
    else:
        note_id = pending_id or uid("nt")
        body = text
        prefix = bom + "---" + eol + "id: " + note_id + eol + "---" + eol
    check(len((prefix + body).encode("utf-8")) <= MAX_BYTES, "补充 id 后笔记将超过 16 MiB")
    return Note(note_id, prefix, body, digest(raw), True)


def _redirected(info: os.stat_result) -> bool:
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def stamp_of(info: os.stat_result) -> tuple:
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns,
            info.st_ctime_ns, info.st_mode, info.st_nlink)


def attributes(path):
    # Windows DirEntry.stat() may omit the file index, volume and link count.
    return os.stat(path, follow_symlinks=False)


def inventory(folder: Path, directories=None, errors=None) -> dict[str, tuple]:
    """A failed traversal must not be interpreted as a mass deletion."""
    result = {}
    check(not _redirected(folder.lstat()) and folder.is_dir(), "工作目录无效或为链接")
    pending = [folder]
    while pending:
        current = pending.pop()
        check(not _redirected(current.lstat()) and current.resolve().is_relative_to(folder),
              "工作目录发生变化，请重新扫描")
        with os.scandir(current) as entries:
            for entry in entries:
                if entry.name.startswith("."):
                    continue
                try:
                    info = attributes(entry.path)
                except PermissionError as exc:
                    if errors is None or not entry.name.lower().endswith(".md") or entry.is_dir(follow_symlinks=False):
                        raise
                    errors[Path(entry.path).relative_to(folder).as_posix()] = str(exc)
                    continue
                if _redirected(info):
                    continue
                if stat.S_ISDIR(info.st_mode):
                    if entry.name.lower() not in SKIP_DIRS:
                        pending.append(Path(entry.path))
                        if directories is not None:
                            directories.add(Path(entry.path).relative_to(folder).as_posix())
                elif (stat.S_ISREG(info.st_mode) and entry.name.lower().endswith(".md")
                      and not ARCHIVE.fullmatch(entry.name)):
                    path = Path(entry.path).relative_to(folder).as_posix()
                    if errors is not None and (info.st_nlink != 1 or not info.st_mode & 0o444):
                        errors[path] = "存在硬链接" if info.st_nlink != 1 else "没有读取权限"
                        continue
                    check(info.st_nlink == 1, f"{path} 存在硬链接")
                    result[path] = stamp_of(info)
    return result


def new_path(relative: str) -> list[str]:
    """Check portable paths before creating any directories."""
    check(isinstance(relative, str) and relative.lower().endswith(".md")
          and len(relative) <= 1024, "请输入以 .md 结尾的笔记路径")
    parts = relative.split("/")
    for part in parts:
        check(part and len(part.encode()) <= 255 and not part.startswith(".")
              and part == part.strip() and not part.endswith(".")
              and not re.search(r'[\x00-\x1f\\:*?"<>|#\[\]]', part)
              and not re.fullmatch(r"(?:con|prn|aux|nul|com[1-9]|lpt[1-9])",
                                   part.split(".")[0].strip(), re.I)
              and part.casefold() not in SKIP_DIRS, "目录或笔记名无效，请检查路径")
    check(not ARCHIVE.fullmatch(parts[-1]) and 0 < len(parts[-1][:-3].strip()) <= 250,
          "笔记名为空、过长或与历史文件格式冲突")
    return parts


def create(folder: Path, relative: str, data: bytes) -> None:
    parts = new_path(relative)
    check(len(data) <= MAX_BYTES, "笔记超过 16 MiB")
    parent = folder
    for component in [None, *parts[:-1]]:
        if component:
            parent = parent / component
            try:
                parent.mkdir()
            except FileExistsError:
                pass
        check(not _redirected(parent.lstat()) and parent.resolve() == parent and parent.is_dir(),
              "保存路径包含链接或非目录项", 409)
    try:
        with (parent / parts[-1]).open("xb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
    except FileExistsError as error:
        raise Error("已经存在同名文件，请更换笔记名", 409) from error


def checked_path(folder: Path, relative: str) -> Path:
    path = folder / relative
    check(path.is_relative_to(folder) and path.resolve(strict=True) == path
          and ".." not in path.parts, "笔记路径越界或包含链接")
    info = attributes(path)
    check(stat.S_ISREG(info.st_mode) and not _redirected(info) and info.st_nlink == 1,
          "只支持工作目录内的普通文件")
    return path


def read(folder: Path, relative: str, stamp: tuple) -> bytes:
    path = checked_path(folder, relative)
    with path.open("rb") as stream:
        check(stamp_of(os.fstat(stream.fileno())) == stamp, "笔记已变化，请重试", 409)
        data = stream.read(MAX_BYTES + 1)
        check(len(data) <= MAX_BYTES, "笔记超过 16 MiB")
        check(stamp_of(os.fstat(stream.fileno())) == stamp, "读取期间笔记已变化", 409)
    return data


def replace(folder: Path, relative: str, stamp: tuple, expected: str, data: bytes) -> None:
    """Replace a complete, unchanged file. Keep temporary files outside scans."""
    path = checked_path(folder, relative)
    permissions = stat.S_IMODE(path.stat().st_mode)
    check(permissions & 0o222 and os.access(path, os.W_OK), "笔记只读，无法写入", 403)
    check(len(data) <= MAX_BYTES, "笔记超过 16 MiB")
    fd, name = tempfile.mkstemp(prefix=".thoughtflow-", dir=path.parent)
    tmp = Path(name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(tmp, permissions & 0o777)
        check(digest(read(folder, relative, stamp)) == expected, "磁盘内容已变化，拒绝覆盖", 409)
        check(stamp_of(attributes(path)) == stamp, "写入前笔记已变化，拒绝覆盖", 409)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)
