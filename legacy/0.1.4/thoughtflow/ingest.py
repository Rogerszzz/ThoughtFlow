"""Read-only extraction. For original-path tracking use the local 'register' command."""
import io
import json
from pathlib import Path
import re
import shutil
import subprocess
import xml.etree.ElementTree as ET
import zipfile

from .store import Error, check, digest, source
from .knowledge import enqueue, tags

TEXT={'.md','.txt','.log','.py','.c','.h','.cs','.java','.cpp','.hpp','.rs','.m','.js','.ts',
      '.r','.go','.sh','.ps1','.ini','.tex','.yaml','.yml','.sql','.csv','.json','.toml','.xml','.html'}
PICTURES={'.png','.jpg','.jpeg','.bmp','.tif','.tiff'}
MAX=16*1024**2


def xml(z,name):
    raw=z.read(name)
    check(b'<!DOCTYPE' not in raw.upper() and b'<!ENTITY' not in raw.upper(),'不接受外部实体')
    return ET.fromstring(raw)


def office(raw,ext):
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        check(len(z.infolist())<8000 and sum(i.file_size for i in z.infolist())<96*1024**2,'解压后内容过大')
        def text(x):
            return ''.join(t.text or '' for t in x.findall('.//{*}t'))
        if ext=='.docx':
            for i,p in enumerate(xml(z,'word/document.xml').findall('.//{*}p')):
                yield f'段落 {i+1}',text(p)
        if ext=='.pptx':
            for name in sorted(z.namelist()):
                m=re.fullmatch(r'ppt/slides/slide(\d+).xml',name)
                if m:
                    yield '幻灯片文件 '+m[1],'\n'.join(text(p) for p in xml(z,name).findall('.//{*}p'))
        if ext=='.xlsx':
            shared=[]
            if 'xl/sharedStrings.xml' in z.namelist():
                shared=[text(t) for t in xml(z,'xl/sharedStrings.xml').findall('{*}si')]
            for name in sorted(z.namelist()):
                m=re.fullmatch(r'xl/worksheets/sheet(\d+).xml',name)
                if not m:
                    continue
                for c in xml(z,name).findall('.//{*}c'):
                    value=c.findtext('{*}v') or c.findtext('{*}f') or text(c)
                    if c.get('t')=='s':
                        value=shared[int(value)]
                    yield 'sheet'+m[1]+'!'+c.get('r',''),value


def extract(raw,ext):
    if ext in TEXT:
        try:
            text=raw.decode('utf-8-sig')
        except UnicodeError:
            text=raw.decode('gb18030')
        check('\0' not in text,'无法按文本读取此文件')
        for i,line in enumerate(text.splitlines()):
            yield f'第 {i+1} 行',line
    elif ext=='.ipynb':
        for i,c in enumerate(json.loads(raw)['cells']):
            yield f'单元 {i+1}',source(c)
    elif ext in ('.docx','.pptx','.xlsx'):
        yield from office(raw,ext)
    elif ext=='.pdf':
        try:
            from pypdf import PdfReader
        except ImportError:
            raise Error('请安装文档扩展 pypdf 后重试') from None
        reader=PdfReader(io.BytesIO(raw))
        check(not reader.is_encrypted,'请先在本机处理加密 PDF')
        for i,p in enumerate(reader.pages):
            yield f'第 {i+1} 页',p.extract_text() or ''
    elif ext in PICTURES:
        app=shutil.which('tesseract')
        check(app,'未找到本机 Tesseract，需另安装并配置语言包')
        for lang in ('chi_sim+eng','eng'):
            r=subprocess.run([app,'stdin','stdout','-l',lang],input=raw,capture_output=True,timeout=40)
            if not r.returncode and r.stdout.strip():
                yield '图像 · OCR '+lang,r.stdout.decode()
                return
    else:
        raise Error('格式暂不支持，请转换为文本或现代 Office 格式')


def prepare(name,raw):
    check(isinstance(name,str) and 0<len(name)<=240 and '/' not in name and '\\' not in name,'文件名不合法')
    check(len(raw)<=MAX,'单文件最多 16 MiB')
    rows=[]
    empty=[]
    size=0
    try:
        for loc,txt in extract(raw,Path(name).suffix.lower()):
            if not txt or not txt.strip():
                if name.lower().endswith('.pdf'):
                    empty.append(loc)
                continue
            size+=len(txt)
            check(size<=2000000 and len(rows)<100000,'文本过长，请拆分导入')
            rows.append(dict(at=loc,text=txt))
    except Error:
        raise
    except Exception:
        raise Error('提取失败，请检查格式、编码与文件完整性') from None
    check(rows,'未提取可检索文字。扫描 PDF 请先在本地 OCR。')
    return dict(parts=rows,digest=digest(raw),body='\n'.join(p['text'] for p in rows),missing=empty)


def register(s,name,parsed,labels,path=None):
    prior=s.one('SELECT id FROM paths WHERE file=?',(str(path),)) if path else None
    oid=prior['id'] if prior else 'so_'+digest((name+':'+parsed['digest']).encode())[:32]
    old=s.get(oid) if s.current(oid) else None
    if old and old['digest']==parsed['digest']:
        a=old
    else:
        a=s.put('source',name,owner='unknown',base=old['rev'] if old else 0,oid=oid,
                tags=tags(labels),format=Path(name).suffix.lower().lstrip('.'),**parsed)
        enqueue(s,a,'资料解析完成')
    if path:
        s.db.execute('INSERT OR REPLACE INTO paths VALUES(?,?)',(a['id'],str(path)))
    return a

