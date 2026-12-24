"""Build a Git snapshot without modifying the checkout or the active release."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import uuid

from scripts.service import atomic, require

MARKER = ".thoughtflow-workspace.json"
LEGACY = "thoughtflow/workspace-0.2"
SCHEMA = LEGACY + "-files"
STAMP = ".thoughtflow-release.json"
BRANCH = "develop/0.2"


def read(path):
    return json.loads(path.read_text(encoding="utf8"))


def save(path, obj):
    atomic(path, json.dumps(obj, ensure_ascii=False, indent=2) + "\n")


def revision(sha):
    require(isinstance(sha, str) and re.fullmatch("[0-9a-f]{40}", sha), "需要完整 Git 提交号")
    return sha


def run(*args, cwd, capture=False, env=None):
    proc = subprocess.run([str(x) for x in args], cwd=cwd, check=True, text=True,
                          stdout=subprocess.PIPE if capture else None, env=env)
    return proc.stdout.strip() if capture else None


def source_commit(source, *, local=False, commit=None):
    def git(*args):
        return run("git", *args, cwd=source, capture=True)

    require(Path(git("rev-parse", "--show-toplevel")).resolve() == source, "请从 Git 仓库根目录安装")
    if commit:
        ref = revision(commit)
    elif local:
        require(not git("status", "--porcelain", "--untracked-files=no"), "请先提交或另存跟踪文件的修改")
        ref = "HEAD"
    else:
        # Keep the user's branch, local edits and FETCH_HEAD untouched.
        ref = "refs/thoughtflow-02/upgrade"
        git("fetch", "--no-tags", "--no-write-fetch-head", "origin", f"refs/heads/{BRANCH}:{ref}")
    sha = revision(git("rev-parse", "--verify", ref + "^{commit}"))
    require(git("cat-file", "-t", sha + ":scripts/manage.py") == "blob", "此提交不支持服务管理")
    return sha


def unpack(source, sha, dest):
    with tempfile.TemporaryFile() as archive:
        subprocess.run(["git", "archive", "--format=tar", revision(sha)], cwd=source,
                       stdout=archive, check=True)
        archive.seek(0)
        with tarfile.open(fileobj=archive, mode="r:") as stream:
            require(all((entry.isfile() or entry.isdir()) and not Path(entry.name).is_absolute()
                        and ".." not in Path(entry.name).parts for entry in stream),
                    "发布内容包含链接或不支持的文件")
            stream.extractall(dest, filter="data")


def python(release):
    return release / ".venv-02/bin/python"


def build(source, releases, sha):
    dest = releases / revision(sha)
    require(not dest.is_symlink() and not releases.is_symlink(), "版本目录不能是符号链接")
    if dest.exists():
        return checked(releases, sha)
    dest.mkdir(parents=True)
    try:
        unpack(source, sha, dest)
        # Build at the final path so venv launchers keep their absolute interpreter path.
        run(sys.executable, "scripts/start.py", "--prepare-only", cwd=dest)
        version = run(python(dest), "-m", "thoughtflow", "--version", cwd=dest, capture=True)
        require(version.startswith("0.2."), "此安装器仅支持 0.2 系列")
        save(dest / STAMP, dict(commit=sha, version=version,
                                schema=SCHEMA if (dest / "scripts/migrate_workspace.py").exists() else LEGACY))
        return checked(releases, sha)
    except BaseException:
        # Only remove this attempt's unpublished build.
        shutil.rmtree(dest)
        raise


def checked(releases, sha):
    dest = releases / revision(sha)
    require(dest.resolve() == dest and (dest / STAMP).is_file(), f"版本缺失或尚未构建完成 · {sha}")
    stamp = read(dest / STAMP)
    require(stamp["commit"] == sha and stamp["schema"] in (SCHEMA, LEGACY) and python(dest).is_file()
            and (dest / "workspace-ui/dist/index.html").is_file(), f"版本信息不完整 · {sha}")
    return dest


def linked(app, name):
    link = app / name
    if not link.is_symlink():
        require(not link.exists(), f"拒绝覆盖已有路径 · {link}")
        return None
    path = link.resolve(strict=True)
    require(path.parent == app / "releases", f"链接指向其他目录 · {link}")
    return checked(app / "releases", path.name)


def point(app, name, dest):
    link = app / name
    require(link.is_symlink() or not link.exists(), f"拒绝覆盖已有路径 · {link}")
    if dest is None:
        link.unlink(missing_ok=True)
        return
    require(checked(app / "releases", dest.name) == dest, "目标版本无效")
    tmp = app / f".{name}-{uuid.uuid4().hex}"
    tmp.symlink_to(Path("releases") / dest.name, target_is_directory=True)
    try:
        os.replace(tmp, link)
    finally:
        tmp.unlink(missing_ok=True)


def validate_data(data, expected=None):
    marker = data / MARKER
    require(marker.is_file() and not marker.is_symlink(), "只支持独立的 0.2 个人库")
    record = read(marker)
    require(record["schema"] in (SCHEMA, LEGACY) and record["vault"] == read(data / "vault/vault.json")["vault_id"]
            and not (data / "runtime/demo-vault").exists(), "工作区版本、库号或类型不匹配")
    require(expected is None or record["vault"] == expected, "工作区库号与安装记录不符")
    return record["vault"]


def copy(release, data, dest):
    script = release / "scripts/copy_workspace.py"
    reviews = Path("runtime/reviews.sqlite")
    # A user may have rolled the application back to a pre-review 0.2 release.
    # Use the newer manager's copier in that case, while retaining the active Python environment.
    if (data / reviews).exists() and not (release / "thoughtflow/workspace/review.py").is_file():
        script = Path(__file__).resolve().with_name("copy_workspace.py")
    run(python(release), script, data, dest, cwd=release)
    require(not (data / reviews).exists() or (dest / reviews).is_file(), "备份缺少审核记录")


def probe(release, backup, vault):
    """Exercise the target reader and scanner on a disposable second copy only."""
    run(python(release), "scripts/probe.py", backup, vault, cwd=release)
