"""Portable single-note downloads. No graph traversal or network lookups."""
from pathlib import PurePosixPath
from urllib.parse import quote
from zipfile import ZipFile, ZIP_DEFLATED

from ..store import check
from . import images, links


def references(body, path):
    """Use Markdown tokens, so examples and literal text never include private files."""
    prefix = "../" * path.count("/") + "attachments/"
    names = set()
    for block in links.PARSER.parse(body):
        for token in block.children or ():
            if token.type != "image":
                continue
            src = token.attrGet("src") or ""
            if src.startswith(prefix):
                name = src[len(prefix):]
                if images.NAME_RE.fullmatch(name):
                    names.add(name)
    return sorted(names)


def snapshot(app, oid):
    with app.lock:
        ws = app.ws
        entry = ws.entry(oid)
        path = entry["path"]
        # Paths imported from the filesystem can contain Windows separators
        # even on POSIX. Never turn these into a ZIP traversal on another OS.
        check("\\" not in path and ":" not in path and "\x00" not in path
              and not PurePosixPath(path).is_absolute()
              and not set(path.split("/")).intersection({"", ".", ".."}),
              "笔记路径无法在其他系统安全解压，请先重命名", 409)
        _, item = ws.disk(path, oid if entry["pending"] else None)
        check(item.id == oid and item.sha == entry["node"]["sha"] and not item.needs_id,
              "笔记发生变化或缺少 ID，请先同步目录", 409)
        return path, item


def write_zip(app, oid, output):
    """Snapshot Markdown under the writer lock, stream immutable images one at a time."""
    path, item = snapshot(app, oid)
    with ZipFile(output, "w") as archive:
        archive.writestr(path, item.bytes(), compress_type=ZIP_DEFLATED)
        for name in references(item.body, path):
            archive.writestr("attachments/" + name, images.read(app.ws.folder, name))
    title = PurePosixPath(path).stem + ".zip"
    return "attachment; filename=\"note.zip\"; filename*=UTF-8''" + quote(title)
