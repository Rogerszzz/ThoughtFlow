"""Ubuntu preflight. Exercise a disposable local server without touching a real vault."""
import contextlib
import http.client
import json
import os
from pathlib import Path
import resource
import signal
import sqlite3
import subprocess
import sys
import tempfile
import time
import urllib.parse

PROJECT = Path(__file__).resolve().parents[1]


def check(ok, message):
    if not ok:
        raise RuntimeError(message)


@contextlib.contextmanager
def server(root):
    env = {k:v for k,v in os.environ.items() if not k.startswith('THOUGHTFLOW_')}
    env['PYTHONUTF8'] = '1'
    entry = root.parent / 'entry'
    args = [sys.executable, '-m', 'thoughtflow', '--root', str(root),
            'serve', '--no-browser', '--port', '0']
    with entry.open('wb') as stream:
        process = subprocess.Popen(args, cwd=PROJECT, env=env, stdout=stream, umask=0o077)
        try:
            for _ in range(200):
                check(process.poll() is None, '服务提前退出，请检查上方错误')
                lines = entry.read_text(encoding='utf-8').splitlines()
                if lines and lines[-1].startswith('http://127.0.0.1:') and '?ticket=' in lines[-1]:
                    break
                time.sleep(0.05)
            else:
                raise RuntimeError('未在 10 秒内收到启动入口')
            url = urllib.parse.urlsplit(lines[-1])
            check(url.hostname == '127.0.0.1' and url.port, '回环地址异常')
            yield url
        finally:
            if process.poll() is None:
                process.send_signal(signal.SIGINT)
                try:
                    process.wait(8)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
                    raise
    check(process.returncode == 0, '服务退出异常')


def request(url, path, cookie='', body=None, expect=200):
    headers = {'Cookie': cookie, 'Origin': 'http://' + url.netloc,
               'Content-Type': 'application/json', 'X-ThoughtFlow': 'local'}
    data = None if body is None else json.dumps(body).encode()
    with contextlib.closing(http.client.HTTPConnection(url.netloc, timeout=15)) as client:
        client.request('GET' if data is None else 'POST', path, data, headers)
        response = client.getresponse()
        raw = response.read()
        check(response.status == expect, f'HTTP {response.status}，预期 {expect}')
        return raw, response.getheader('Set-Cookie', '').split(';')[0]


def login(url):
    path = url.path + '?' + url.query
    _, cookie = request(url, path, expect=303)
    check(cookie, '入口未签发会话')
    request(url, path, expect=403)
    return cookie


def main():
    with tempfile.TemporaryDirectory(prefix='tf-preflight-') as tmp:
        root = Path(tmp) / '临时数据'
        with server(root) as url:
            check(json.loads(request(url, '/health')[0])['service'] == 'ThoughtFlow', '健康检查失败')
            request(url, '/v2/board', body={}, expect=401)
            cookie = login(url)
            html = request(url, '/')[0]
            check(b'ThoughtFlow' in html, '首页缺失')
            for name in (b'app.js', b'style.css'):
                check(name in html and request(url, '/' + name.decode())[0], '前端资源缺失')
            check(request(url, '/kernel/pyodide.asm.wasm')[0][:4] == b'\0asm', '浏览器内核缺失')
            note = json.loads(request(url, '/v2/save', cookie,
                                     {'title':'测试笔记','body':'验证知识库重启后能检索'} )[0])
        with server(root) as url:
            request(url, '/v2/board', cookie, {}, expect=401)
            rows = json.loads(request(url, '/v2/query', login(url), {'q':'重启后'})[0])
            check(len(rows) == 1 and rows[0]['id'] == note['id'], '重启后未能找到测试笔记')
    peak = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss / 1024
    print(f'通过 · Python {sys.version.split()[0]} · SQLite {sqlite3.sqlite_version}'
          f' · 服务子进程峰值 RSS {peak:.1f} MiB')
    print('已验证回环服务、单次入口、资源、写入和重启检索。临时数据已清理。')


if __name__ == '__main__':
    main()
