"""Owner-only settings for the running Linux installation. No backup runs in HTTP."""
import os
import re
import subprocess
import sys

from scripts import manage, retention
from ..store import Error, check


def _view(info=None, message=""):
    return dict(managed=info is not None, message=message,
                daily=info["daily"] if info else None, **retention.windows(info or {}))


def _settings(payload):
    check(set(payload) == {"daily", *retention.LIMITS}, "请提交完整的每日备份时间和保留期限")
    at = payload["daily"]
    check(at is None or (isinstance(at, str) and re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", at)),
          "请用 HH:MM 指定北京时间，关闭时请传 null")
    try:
        policy = retention.windows({"retention": {k: payload[k] for k in retention.LIMITS}})
    except RuntimeError as exc:
        raise Error(str(exc)) from exc
    return at, policy


def _active_installation(store, config, path):
    # An example, a restored copy or a foreground process must never manage the user's timer.
    retention.identity(config, True)
    retention.identity(path)
    info = manage.rel.read(path)
    inst = manage.Installation(config, info)
    check(inst.data == store.root and info["vault"] == store.id
          and inst.current() == manage.PROJECT, "当前工作区并非正在运行的托管实例", 409)
    inst.verify_data()
    check(not inst.journal.exists() and not inst.journal.is_symlink(), "版本切换尚未完成，请稍后重试", 409)
    state = inst.service.inspect()
    check(state["ActiveState"] == "active" and int(state["MainPID"]) == os.getpid(),
          "当前工作台未由此用户服务启动", 409)
    return inst


def handle(store, action, payload):
    check(action in ("status", "settings"), "备份接口不存在", 404)
    edit = action == "settings"
    if edit:
        at, policy = _settings(payload)
    try:
        check(sys.platform == "linux", "自动备份需要 Linux 用户服务，前台模式可停服后手动备份", 409)
        config = manage.config_home()
        path = config / manage.INSTANCE
        check(path.is_file(), "当前为前台模式，自动备份需要通过 install.sh 安装 Linux 用户服务", 409)
        # Use the same non-blocking maintenance lock as CLI and timer invocations.
        with manage.operation(config):
            inst = _active_installation(store, config, path)
            previous = retention.windows(inst.info)
            if edit:
                inst.info["retention"] = policy
                if at != inst.info["daily"]:
                    # timer() persists the complete instance record and compensates on write failure.
                    inst.timer(at)
                elif previous != policy:
                    inst.save()
            return _view(inst.info)
    except Error as exc:
        if edit:
            raise
        return _view(message=str(exc))
    except (OSError, RuntimeError, ValueError, KeyError, TypeError, AttributeError, subprocess.SubprocessError) as exc:
        message = "无法管理备份，请确认服务配置正常且没有其他维护任务，再重试"
        if edit:
            raise Error(message, 409) from exc
        return _view(message=message)
