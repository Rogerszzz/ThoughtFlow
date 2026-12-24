"""Shared loopback HTTP request checks and the cross-process writer lock."""
from http.server import BaseHTTPRequestHandler
import contextlib
import json
import logging
import os

from .store import Error, check, dumps

MIME = {'.js':'text/javascript; charset=utf-8', '.css':'text/css; charset=utf-8',
        '.html':'text/html; charset=utf-8', '.woff2':'font/woff2'}
WEB_HEADERS = {'X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer',
               'Cache-Control':'no-store'}
MAX_BODY = 25 * 1024 * 1024


def check_post(path,headers,origins):
    check(headers.get('Origin') in origins and headers.get('X-ThoughtFlow')=='local' and
          headers.get('Content-Type','').split(';')[0].strip().lower()=='application/json','拒绝跨站请求',403)
    check(path.startswith('/v2/'),'接口不存在',404)
    n=int(headers.get('Content-Length',0))
    check(0<n<=MAX_BODY,'请求太大或为空',413)
    return n


class Handler(BaseHTTPRequestHandler):
    web_headers = WEB_HEADERS

    def log_message(self,*args):
        pass

    def reply(self,code,data,typ='application/json; charset=utf-8',extra=None):
        raw=data if isinstance(data,bytes) else dumps(data).encode()
        self.send_response(code)
        self.send_header('Content-Type',typ)
        self.send_header('Content-Length',str(len(raw)))
        for name,value in self.web_headers.items():
            self.send_header(name,value)
        for name,value in (extra or {}).items():
            self.send_header(name,value)
        self.end_headers()
        self.wfile.write(raw)

    def check_host(self):
        check(self.headers.get('Host')==self.server.host,'请从启动窗口显示的地址访问',403)

    def handle_call(self,method):
        try:
            self.check_host()
            method()
        except Error as e:
            self.reply(e.status,{'error':str(e)})
        except (ValueError,TypeError,KeyError,AttributeError,IndexError,OverflowError):
            self.reply(422,{'error':'请求格式不正确，请检查输入项'})
        except (BrokenPipeError,ConnectionResetError):
            pass
        except Exception:
            logging.exception('本机服务错误')
            self.reply(500,{'error':'本机操作失败，请检查磁盘空间与服务窗口'})

    def get_route(self):
        raise Error('页面不存在', 404)

    def read_web_request(self):
        check(not self.headers.get_all('Authorization'), '外部授权不能用于网页操作', 403)
        n=check_post(self.path,self.headers,('http://'+self.server.host,))
        return json.loads(self.rfile.read(n))

    def post_route(self):
        payload=self.read_web_request()
        result=self.server.app.call(self.path[4:],payload)
        self.reply(200,result)

    def do_GET(self):
        self.handle_call(self.get_route)

    def do_POST(self):
        self.handle_call(self.post_route)


def owner(store):
    # The index, web listener and advisor share a single writer.
    return file_lock(store.runtime/'scheduler.lock', '此数据目录已有工作台在运行或无法获取锁')


@contextlib.contextmanager
def file_lock(path, busy):
    with path.open('a+b') as f:
        if not f.tell():
            f.write(b'0')
            f.flush()
        f.seek(0)
        try:
            if os.name=='nt':
                import msvcrt
                msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError as ex:
            raise Error(busy) from ex
        yield
