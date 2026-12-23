"""Project note links separately from the existing reviewed concept graph."""
from collections import defaultdict
import posixpath
import re
from urllib.parse import quote, unquote, urlsplit
from unicodedata import normalize

from markdown_it import MarkdownIt

WIKI = re.compile(r"\[\[([^\[\]\n|#]+)(?:#[^\[\]\n|]*)?(?:\|[^\[\]\n]*)?\]\]")
MATH = re.compile(r"\$\$(?:\\.|(?!\$\$)[^\\])+\$\$|\$(?:\\.|[^$\n\\])+\$", re.S)


def _custom_inline(state, silent):
    pos = state.pos
    ch = state.src[pos]
    if ch == "$":
        pattern, kind = MATH, "math"
    elif ch == "[" and not state.linkLevel:
        pattern, kind = WIKI, "wikilink"
    else:
        return False
    match = pattern.match(state.src, pos, state.posMax)
    if not match:
        return False
    if not silent:
        token = state.push(kind, "", 0)
        if kind == "wikilink" and not (pos and state.src[pos - 1] == "!"):
            token.content = match[1].strip()
    state.pos = match.end()
    return True


PARSER = MarkdownIt("commonmark")
PARSER.inline.ruler.before("link", "workspace_inline", _custom_inline)


def references(body: str) -> list[tuple[str, str]]:
    """Collect destinations, ignoring images, fenced/inline code and external URLs."""
    found = set()
    for block in PARSER.parse(body):
        if block.type != "inline":
            continue
        for token in block.children:
            if (token.type == "wikilink" and token.content
                    and not re.match(r"^(?:[a-zA-Z][\w+.-]*:|//)", token.content)):
                found.add(("wiki", token.content))
            elif token.type == "link_open":
                try:
                    dest = urlsplit(token.attrGet("href") or "")
                except ValueError:
                    continue
                path = unquote(dest.path)
                if not dest.scheme and not dest.netloc and path.lower().endswith(".md"):
                    found.add(("markdown", path))
    return sorted(found)


def key(path):
    if path.lower().endswith(".md"):
        path = path[:-3]
    return normalize("NFC", path).casefold()


def _index(notes, historical):
    paths, names = defaultdict(set), defaultdict(set)
    for note_id, note in notes.items():
        variants = [note["path"]]
        if historical:
            variants.extend(note["previous"])
        for path in variants:
            paths[key(path)].add(note_id)
            names[key(posixpath.basename(path))].add(note_id)
    return paths, names


def _find(index, origin, kind, dest):
    paths, names = index
    if kind == "wiki" and "/" not in dest:
        return names.get(key(dest), set())
    if dest.startswith("/"):
        path = dest[1:]
    elif kind == "markdown" or dest.startswith(("./", "../")):
        path = posixpath.join(posixpath.dirname(origin), dest)
    else:
        path = dest
    return paths.get(key(posixpath.normpath(path)), set())


def _suggest(kind, origin, path, index):
    if kind == "markdown":
        return quote(posixpath.relpath(path, posixpath.dirname(origin) or "."))
    stem = posixpath.splitext(path)[0]
    name = posixpath.basename(stem)
    return name if len(index[1][key(name)]) == 1 else "/" + stem


def graph(notes: dict) -> dict:
    """A historical path can retain identity but never silently defeat ambiguity."""
    current = _index(notes, False)
    history = _index(notes, True)
    nodes, issues, edges = [], [], set()
    for source, note in sorted(notes.items(), key=lambda item: item[1]["path"]):
        origin = note["path"]
        # Share exact destinations with the reader. Re-resolving from filenames
        # in JavaScript would lose aliases after moves and could mislink namesakes.
        resolved = []
        nodes.append({"id": source, "path": origin, "rev": note["rev"], "links": resolved})
        for kind, dest in note["refs"]:
            active = _find(current, origin, kind, dest)
            possible = set(_find(history, origin, kind, dest))
            if kind == "markdown" or dest.startswith(("./", "../")):
                for older in note["previous"]:
                    possible.update(_find(history, older, kind, dest))
            info = {"source": source, "path": origin, "syntax": kind, "destination": dest}
            if len(possible) != 1:
                issues.append(dict(info, reason="ambiguous" if possible else "missing",
                                   candidates=sorted(notes[n]["path"] for n in possible)))
                continue
            target = next(iter(possible))
            resolved.append({"syntax": kind, "destination": dest, "target": target})
            if source != target:
                edges.add((source, target))
            if target not in active:
                proposal = _suggest(kind, origin, notes[target]["path"], history)
                issues.append(dict(info, reason="moved", target=target, suggested=proposal))
    return {"nodes": nodes, "edges": [{"source": s, "target": t} for s, t in sorted(edges)],
            "issues": issues}
