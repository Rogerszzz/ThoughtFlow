// Only the files explicitly transferred into the isolated worker are available.
;(()=>{
 let py, evaluate
 const files=Object.create(null)
 globalThis.fetch=async u=>{
  const name=String(u?.url||u).split('/').pop()
  if(!Object.hasOwn(files,name))throw Error('运行环境不提供此资源')
  return new Response(files[name],{headers:{'Content-Type':name.endsWith('.wasm')?'application/wasm':'application/octet-stream'}})
 }
 const runner=String.raw`
import sys, ast, traceback, contextlib, io, json, base64, linecache
_scope = {'__name__':'__main__'}
class _Sink(io.StringIO):
    def write(self,t):
        if self.tell()<100000:
            super().write(t[:100000-self.tell()])
            if self.tell()==100000: super().write('\n… 输出已截断')
        return len(t)
def _eval_cell(code, number):
    out = []
    std,err = _Sink(),_Sink()
    name=f'In [{number}]'
    linecache.cache[name]=(len(code),None,code.splitlines(True),name)
    linecache.cache.pop(f'In [{number-50}]',None)
    def flush():
        for kind,pipe in [('stdout',std),('stderr',err)]:
            if pipe.tell():
                out.append(dict(output_type='stream',name=kind,text=pipe.getvalue()))
                pipe.seek(0)
                pipe.truncate()
    def show(*args,**kwargs):
        plt=sys.modules.get('matplotlib.pyplot')
        if not plt: return
        flush()
        for f in plt.get_fignums()[:8]:
            buf=io.BytesIO()
            plt.figure(f).savefig(buf,format='png',bbox_inches='tight',dpi=105)
            if buf.tell()>5000000: raise ValueError("请减小图形尺寸。")
            out.append(dict(output_type='display_data',metadata={},data={'image/png':base64.b64encode(buf.getvalue()).decode()}))
        plt.close('all')
    with contextlib.redirect_stdout(std),contextlib.redirect_stderr(err):
        try:
            if 'matplotlib' in sys.modules:
                import matplotlib.pyplot as plt
                plt.show=show
            tree=ast.parse(code,name)
            final=tree.body.pop() if tree.body and isinstance(tree.body[-1],ast.Expr) else None
            exec(compile(tree,name,'exec'),_scope)
            if final is not None:
                result=eval(compile(ast.Expression(final.value),name,'eval'),_scope)
                _scope['_']=result
                if result is not None and not code.rstrip().endswith(';'):
                    flush()
                    out.append(dict(output_type='execute_result',metadata={},execution_count=number,data={'text/plain':repr(result)[:100000]}))
            show()
            flush()
        except BaseException as exc:
            flush()
            tb=exc.__traceback__.tb_next if exc.__traceback__ else None
            msg=''.join(traceback.format_exception(type(exc),exc,tb,limit=12))[:16000].rstrip()
            out.append(dict(output_type='error',ename=type(exc).__name__,evalue=str(exc)[:4000],traceback=msg.splitlines()))
            plt=sys.modules.get('matplotlib.pyplot')
            if plt: plt.close('all')
    return json.dumps(out,ensure_ascii=False)
_eval_cell
`
 self.onmessage=async ({data:m})=>{
  const {id,type}=m
  try{
   Object.assign(files,m.files)
   if(type==='boot'){
    py=await self.loadPyodide({indexURL:'https://kernel.invalid/',stdin:()=>null,env:{MPLBACKEND:'Agg'}})
    evaluate=py.runPython(runner)
   }else if(type==='library'){
    await py.loadPackage(m.name,{messageCallback:()=>{},errorCallback:msg=>{throw Error(String(msg))}})
    if(m.name==='matplotlib')py.runPython("import matplotlib\nmatplotlib.use('Agg')")
   }
   const value=type==='run'?evaluate(m.source,m.count):'[]'
   if(value.length>16000000)throw Error('单元输出过大，请减少输出或缩小图像。')
   self.postMessage({id,value})
  }catch(error){self.postMessage({id,error:String(error).slice(0,420)})}
 }
})()
