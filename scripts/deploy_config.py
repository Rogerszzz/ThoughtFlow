"""Data-only configuration for one user's ThoughtFlow deployment."""
from dataclasses import dataclass, replace
from pathlib import Path
import re


def port_number(value):
    if not re.fullmatch('[0-9]+', str(value)) or not 1 <= int(value) <= 65535:
        raise ValueError('PORT 必须是 1 到 65535 之间的整数')
    return int(value)


def directory(value, home):
    raw = str(value)
    if not raw or not raw.isprintable():
        raise ValueError('部署目录不能为空或含控制字符')
    path = home / raw[2:] if raw.startswith('~/') else Path(raw)
    if not path.is_absolute() or '..' in path.parts or path.resolve() != path:
        raise ValueError(f'请使用不经过符号链接的绝对路径 · {path}')
    if path.exists() and not path.is_dir():
        raise ValueError(f'预期为目录 · {path}')
    return path


def default_data(home, app, first):
    old, new = home / 'ThoughtFlowData', home / 'data/thoughtflow'
    link = app / 'data'
    if link.is_symlink():
        path = link.resolve(strict=True)
        if path not in (old, new):
            raise ValueError('部署配置缺失，无法确认自定义数据链接')
        return path
    if first:
        used = [p for p in (old, new) if p.is_symlink() or (p.exists() and any(p.iterdir()))]
        if len(used) > 1:
            raise ValueError('发现两处非空数据目录，请先确认保留哪一库')
        if used:
            return used[0]
    return new


def parse(path):
    # Never source a file containing paths, quotes or shell metacharacters.
    values = {}
    allowed = {'INSTALL_DIR', 'DATA_DIR', 'BACKUP_DIR', 'PORT', 'KEEP_RELEASES'}
    for number, line in enumerate(path.read_text(encoding='utf-8').splitlines(), 1):
        if not line.strip() or line.lstrip().startswith('#'):
            continue
        key, sep, value = line.partition('=')
        if not sep or key not in allowed or key in values or not value:
            raise ValueError(f'deploy.conf 第 {number} 行无效或重复')
        values[key] = value
    if values.keys() != allowed:
        raise ValueError('deploy.conf 缺少配置项 · ' + ', '.join(sorted(allowed - values.keys())))
    return values


@dataclass(frozen=True)
class Settings:
    app: Path
    root: Path
    backups: Path
    port: int
    keep: int

    @classmethod
    def load(cls, home, config, project, args, default_port):
        first = args.command == 'install'
        if config.is_symlink():
            raise ValueError('deploy.conf 不能是符号链接')
        if config.exists():
            if first:
                raise ValueError('已存在 deploy.conf，请使用 deploy.sh 升级，安装参数不会迁移数据')
            values = parse(config)
            app = directory(values['INSTALL_DIR'], home)
            root = directory(values['DATA_DIR'], home)
            backups = directory(values['BACKUP_DIR'], home)
            port, keep = values['PORT'], values['KEEP_RELEASES']
        else:
            app = directory(getattr(args, 'install_dir', home / 'apps/thoughtflow'), home)
            data = getattr(args, 'data_dir', None)
            root = directory(data if data is not None else default_data(home, app, first), home)
            backups = directory(getattr(args, 'backup_dir', home / 'backups/thoughtflow'), home)
            port = args.port if first else default_port
            keep = getattr(args, 'keep_releases', 3)
        if not re.fullmatch('[0-9]+', str(keep)) or int(keep) < 2:
            raise ValueError('KEEP_RELEASES 至少为 2，以保留回滚版本')
        # Only the installation path is embedded in systemd command lines.
        if any(c in str(app) for c in ('"', '\\', '$', '%')):
            raise ValueError('安装路径不能含双引号、反斜线、美元符号或百分号')
        locations = [project, config.parent, home / '.config/systemd/user']
        for path in (app, root, backups):
            for other in locations:
                if path.is_relative_to(other) or other.is_relative_to(path):
                    raise ValueError(f'部署路径不能重叠 · {path} 与 {other}')
            locations.append(path)
        return cls(app, root, backups, port_number(port), int(keep))

    def with_port(self, port):
        return replace(self, port=port_number(port))

    def encode(self):
        return (f'INSTALL_DIR={self.app}\nDATA_DIR={self.root}\nBACKUP_DIR={self.backups}\n'
                f'PORT={self.port}\nKEEP_RELEASES={self.keep}\n').encode('utf-8')

    def service(self, home, template):
        # Preserve the original unit byte-for-byte for existing default installations.
        prefix = '%h/apps/thoughtflow'
        unit = template.decode('utf-8').replace('--port 17838', f'--port {self.port}')
        if self.app != home / 'apps/thoughtflow':
            def substitute(match):
                full = str(self.app) + match[1]
                return full if match[1] == '/current' else f'"{full}"'
            unit = re.sub(re.escape(prefix) + r'(/\S+)', substitute, unit)
        return unit.encode('utf-8')
