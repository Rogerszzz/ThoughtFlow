"""Immutable raster attachments under knowledge/attachments, shared by note and export."""
import base64
from collections import OrderedDict
from io import BytesIO
import os
from pathlib import Path
import re
import struct
import tempfile
from threading import RLock
import zlib

from ..store import Error, check, digest
from . import files

MAX_BYTES = 10 * 1024 * 1024
MAX_PIXELS = 32_000_000
MAX_FRAMES = 256
FORMATS = {"PNG": "png", "JPEG": "jpg", "GIF": "gif", "WEBP": "webp"}
MIME = {ext: "image/" + fmt.lower() for fmt, ext in FORMATS.items()}
NAME_RE = re.compile(r"[0-9a-f]{64}\.(?:png|jpg|gif|webp)")

# Decode at most one image at a time on small machines. Cache only the verified
# type by content digest, never pixels, paths or a previous disk read.
_lock = RLock()
_verified = OrderedDict()


def _decode(raw: bytes) -> str:
    try:
        from PIL import Image, ImageSequence
    except ImportError as exc:
        raise Error("图片功能需要安装 requirements-workspace.txt 中的 Pillow", 503) from exc
    try:
        with Image.open(BytesIO(raw), formats=tuple(FORMATS)) as image:
            ext = FORMATS[image.format]
            image.verify()
        # verify() checks the container but need not decode the pixel data.
        with Image.open(BytesIO(raw), formats=tuple(FORMATS)) as image:
            pixels = 0
            for n, frame in enumerate(ImageSequence.Iterator(image), 1):
                pixels += frame.width * frame.height
                check(n <= MAX_FRAMES and pixels <= MAX_PIXELS,
                      "图片最多 256 帧，累计不能超过 3200 万像素", 413)
                frame.load()
        return ext
    except Image.DecompressionBombError as exc:
        raise Error("图片像素过多，请减小尺寸", 413) from exc
    except (OSError, SyntaxError, ValueError, EOFError, OverflowError, IndexError,
            TypeError, struct.error, zlib.error) as exc:
        raise Error("无法读取图片，请使用完整的 PNG、JPEG、GIF 或 WebP 文件", 422) from exc


def _validate(raw: bytes) -> str:
    check(isinstance(raw, bytes) and raw, "请选择图片文件")
    check(len(raw) <= MAX_BYTES, "单张图片不能超过 10 MiB", 413)
    sha = digest(raw)
    if sha not in _verified:
        _verified[sha] = _decode(raw)
        if len(_verified) > 1024:
            _verified.popitem(last=False)
    return sha + "." + _verified[sha]


def _directory(folder: Path, create=False) -> Path:
    directory = folder / "attachments"
    for path in (folder, directory):
        if create and path == directory:
            path.mkdir(mode=0o700, exist_ok=True)
        check(not path.is_symlink() and not path.is_junction() and path.is_dir()
              and path.resolve(strict=True) == path, "附件目录无效或已重定向", 409)
    return directory


def read(folder: Path, name: str) -> bytes:
    """Serve only verified files, even after a restore or external change."""
    missing = "图片附件不存在或已损坏"
    check(isinstance(name, str) and NAME_RE.fullmatch(name), missing, 404)
    with _lock:
        try:
            directory = _directory(folder)
            info = files.attributes(directory / name)
            check(0 < info.st_size <= MAX_BYTES, missing, 404)
            raw = files.read(directory, name, files.stamp_of(info))
            check(_validate(raw) == name, missing, 404)
        except (Error, OSError, RuntimeError) as exc:
            if isinstance(exc, Error) and exc.status == 503:
                raise
            raise Error(missing, 404) from exc
        return raw


def save(folder: Path, raw: bytes) -> str:
    """Publish only a completely written image and never replace an existing file."""
    with _lock:
        name = _validate(raw)
        try:
            directory = _directory(folder, create=True)
            target = directory / name
            if not target.exists() and not target.is_symlink():
                fd, path = tempfile.mkstemp(dir=directory, prefix=".upload-")
                try:
                    with os.fdopen(fd, "wb") as stream:
                        stream.write(raw)
                        stream.flush()
                        os.fsync(stream.fileno())
                    _directory(folder)
                    # Windows rename and POSIX link both refuse to clobber a
                    # destination created by another process during the write.
                    if os.name == "nt":
                        os.rename(path, target)
                    else:
                        os.link(path, target)
                except FileExistsError:
                    pass
                finally:
                    Path(path).unlink(missing_ok=True)
            check(read(folder, name) == raw, "附件写入后发生变化", 409)
        except (Error, OSError, RuntimeError) as exc:
            raise Error("图片未保存，请检查附件目录、文件冲突和磁盘空间", 409) from exc
        return name


def upload(folder: Path, payload: dict) -> dict:
    data = payload.get("data")
    check(set(payload) == {"data"} and isinstance(data, str), "请提供图片数据", 422)
    check(len(data) <= 4 * ((MAX_BYTES + 2) // 3), "单张图片不能超过 10 MiB", 413)
    try:
        raw = base64.b64decode(data, validate=True)
    except ValueError as exc:
        raise Error("图片数据编码无效", 422) from exc
    return {"name": save(folder, raw)}
