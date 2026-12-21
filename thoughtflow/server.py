"""Loopback-only local app. Use a fresh launch ticket for each browser session."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.cookies import SimpleCookie
import json
import contextlib
import os
import mimetypes
from pathlib import Path
import secrets
import threading
import urllib.parse
import webbrowser
import logging

from .app import Application, ROOT
from .assistant import start_worker
from .store import Error,check,dumps

WEB=ROOT/'web'
MIME={'.js':'text/javascript; charset=utf-8','.html':'text/html; charset=utf-8',
      '.css':'text/css; charset=utf-8','.wasm':'application/wasm','.svg':'image/svg+xml'}
CSP=("default-src 'self'; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; "
     "script-src 'self' 'unsafe-inline' 'unsafe-eval' blob:; connect-src 'self'; "
     "worker-src 'self' blob:; frame-src 'self' blob:; object-src 'none'; "
     "base-uri 'none'; frame-ancestors 'none'; form-action 'self'")


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def reply(self,code,data,typ='application/json; charset=utf-8',**headers):
        raw=data if isinstance(data,bytes) else dumps(data).encode()
        self.send_response(code)
        for key,val in headers.items():
            self.send_header(key,val)
        self.send_header('Content-Type',typ)
        self.send_header('Content-Length',str(len(raw)))
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Content-Security-Policy',CSP)
        self.send_header('Cache-Control','no-store')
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
        url=urllib.parse.urlsplit(self.path)
        if url.path=='/start':
            ticket=urllib.parse.parse_qs(url.query).get('ticket',[''])[0]
            with self.server.guard:
                check(ticket and secrets.compare_digest(ticket,self.server.ticket),'入口已失效，请使用原浏览器或重启服务',403)
                self.server.ticket=''
            cookie=f'tf_{self.server.server_port}={self.server.cookie}; HttpOnly; SameSite=Strict; Path=/'
            return self.reply(303,b'',**{'Set-Cookie':cookie,'Location':'/'})
        if url.path=='/health':
            return self.reply(200,{'service':'ThoughtFlow'})
        path=(WEB/(urllib.parse.unquote(url.path).lstrip('/') or 'index.html')).resolve()
        check(WEB in path.parents and path.is_file(),'页面不存在',404)
        return self.reply(200,path.read_bytes(),MIME.get(path.suffix,mimetypes.guess_type(path.name)[0] or 'application/octet-stream'))

    def post_route(self):
        c=SimpleCookie(self.headers.get('Cookie',''))
        key='tf_'+str(self.server.server_port)
        check(key in c and secrets.compare_digest(c[key].value,self.server.cookie),'请从启动窗口的一次性链接进入工作台',401)
        check(self.headers.get('Origin')=='http://'+self.server.host and
              self.headers.get('X-ThoughtFlow')=='local' and
              self.headers.get_content_type()=='application/json','拒绝跨站请求',403)
        check(self.path.startswith('/v2/'),'接口不存在',404)
        n=int(self.headers.get('Content-Length',0))
        check(0<n<=25*1024*1024,'请求太大或为空',413)
        payload=json.loads(self.rfile.read(n))
        result=self.server.app.call(self.path[4:],payload)
        self.reply(200,result)

    def do_GET(self):
        self.handle_call(self.get_route)

    def do_POST(self):
        self.handle_call(self.post_route)


def make_server(store,port):
    httpd=ThreadingHTTPServer(('127.0.0.1',port),Handler)
    httpd.host='127.0.0.1:'+str(httpd.server_port)
    httpd.guard=threading.Lock()
    httpd.ticket=secrets.token_urlsafe(28)
    httpd.cookie=secrets.token_urlsafe(36)
    httpd.app=Application(store)
    return httpd


@contextlib.contextmanager
def owner(store):
    # Allow independent CLI/MCP writers, but only one scheduler per data root.
    with (store.runtime/'scheduler.lock').open('a+b') as f:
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
            raise Error('此数据目录已有工作台在运行或无法获取锁') from ex
        yield


def serve(store,port,launch):
    stop=threading.Event()
    with owner(store), make_server(store,port) as srv:
        worker=start_worker(store,stop)
        def archive():
            while not stop.wait(4):
                try:
                    srv.app.expire()
                except Exception:
                    logging.exception('讨论归档异常')
        threading.Thread(target=archive,daemon=True).start()
        url=f'http://{srv.host}/start?ticket={srv.ticket}'
        print('ThoughtFlow · 仅本机访问\n数据目录',store.root,flush=True)
        print('本次启动的单次入口，请勿转发\n'+url,flush=True)
        if launch:
            webbrowser.open(url)
        try:
            srv.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            stop.set()
            worker.join(1.5)

