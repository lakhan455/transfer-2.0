import os, sys, socket, secrets, time, io, threading, webbrowser, ipaddress
from pathlib import Path
import aiofiles, qrcode, uvicorn
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import FileResponse, JSONResponse, Response, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

ASSETS=Path(__file__).resolve().parent
BASE=Path(sys.executable).resolve().parent if getattr(sys,'frozen',False) else ASSETS
SHARED=BASE/'shared'; RECEIVED=BASE/'received'
for p in (SHARED,RECEIVED): p.mkdir(exist_ok=True)
PORT=int(os.getenv('DROPZONE_PORT','8000'))
PIN=f'{secrets.randbelow(10000):04d}'
OWNER=secrets.token_urlsafe(32)
SESSIONS={}; ATTEMPTS={}; LINKS={}; CLIP={'text':'','version':0}
app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)

def local_ip():
    override=os.getenv('DROPZONE_IP')
    if override: return str(ipaddress.IPv4Address(override))
    with socket.socket(socket.AF_INET,socket.SOCK_DGRAM) as s:
        try:
            s.connect(('192.0.2.1',80))
            ip=s.getsockname()[0]
            if not ip.startswith('127.'): return ip
        except OSError: pass
    try:
        return next(i[4][0] for i in socket.getaddrinfo(socket.gethostname(),None,socket.AF_INET) if not i[4][0].startswith(('127.','169.254.')))
    except (OSError,StopIteration): return '127.0.0.1'
def base_url(): return f'http://{local_ip()}:{PORT}'
def loopback(r): return bool(r.client and r.client.host in ('127.0.0.1','::1'))
def owner(r): return loopback(r) and secrets.compare_digest(r.cookies.get('owner',''),OWNER)
def auth(r):
    if not owner(r) and SESSIONS.get(r.cookies.get('session',''),0)<time.monotonic(): raise HTTPException(401,'Connect with PIN first')
def admin(r):
    if not owner(r): raise HTTPException(403,'Laptop dashboard only')
@app.middleware('http')
async def protect(r,call_next):
    if r.method in ('POST','PUT','DELETE'):
        origin=r.headers.get('origin')
        if origin and origin not in (base_url(),f'http://127.0.0.1:{PORT}',f'http://localhost:{PORT}'):
            return JSONResponse({'detail':'Invalid origin'},status_code=403)
    response=await call_next(r)
    response.headers['Cache-Control']='no-store'
    response.headers['Referrer-Policy']='no-referrer'
    response.headers['X-Content-Type-Options']='nosniff'
    response.headers['X-Frame-Options']='DENY'
    return response
def safe_name(name):
    if not name or name in ('.','..') or any(c in name for c in '/\\\x00:<>"|?*') or any(ord(c)<32 for c in name) or name.endswith(('.', ' ')) or name.split('.')[0].upper() in {'CON','PRN','AUX','NUL',*[f'COM{i}' for i in range(1,10)],*[f'LPT{i}' for i in range(1,10)]}:
        raise HTTPException(400,'Invalid filename')
    return name
def existing(name):
    p=SHARED/safe_name(name)
    if p.is_symlink() or not p.is_file(): raise HTTPException(404,'File not found')
    return p
def qr(url):
    b=io.BytesIO(); qrcode.make(url).save(b,format='PNG')
    return Response(b.getvalue(),media_type='image/png')
@app.get('/')
def home(): return FileResponse(ASSETS/'static/index.html')
@app.get('/bootstrap')
def bootstrap(r:Request,key:str):
    if not loopback(r) or not secrets.compare_digest(key,OWNER): raise HTTPException(403)
    res=RedirectResponse('/'); res.set_cookie('owner',OWNER,httponly=True,samesite='strict'); return res
@app.get('/status')
def status(r:Request):
    return {'authorized':owner(r) or SESSIONS.get(r.cookies.get('session',''),0)>time.monotonic(),'owner':owner(r),'url':base_url() if owner(r) else None,'pin':PIN if owner(r) else None}
class Login(BaseModel): pin:str
@app.post('/login')
def login(r:Request,data:Login):
    now=time.monotonic(); ip=r.client.host if r.client else 'unknown'
    a=[t for t in ATTEMPTS.get(ip,[]) if now-t<300]
    if len(a)>=5: raise HTTPException(429,'Too many attempts; retry in 5 minutes')
    if not secrets.compare_digest(data.pin,PIN): ATTEMPTS[ip]=a+[now]; raise HTTPException(401,'Incorrect PIN')
    token=secrets.token_urlsafe(32); SESSIONS[token]=now+43200; ATTEMPTS.pop(ip,None)
    res=JSONResponse({'ok':True}); res.set_cookie('session',token,httponly=True,samesite='strict',max_age=43200); return res
@app.get('/qr')
def main_qr(r:Request): admin(r); return qr(base_url())
def listing(folder):
    return [{'name':p.name,'size':p.stat().st_size} for p in sorted(folder.iterdir()) if p.is_file() and not p.is_symlink() and not p.name.startswith('.')]
@app.get('/files')
def files(r:Request): auth(r); return listing(SHARED)
async def save_stream(r,folder,name):
    name=safe_name(name); temp=folder/('.drop-'+secrets.token_hex(16)); size=0
    try:
        async with aiofiles.open(temp,'xb') as f:
            async for chunk in r.stream():
                if chunk: await f.write(chunk); size+=len(chunk)
        stem,suffix=Path(name).stem,Path(name).suffix
        for i in range(10000):
            target=folder/(name if i==0 else f'{stem} ({i}){suffix}')
            try: fd=os.open(target,os.O_CREAT|os.O_EXCL|os.O_WRONLY); os.close(fd); break
            except FileExistsError: continue
        else: raise HTTPException(409,'Too many duplicate names')
        try: os.replace(temp,target)
        except BaseException: target.unlink(missing_ok=True); raise
        return {'name':target.name,'size':size}
    finally: temp.unlink(missing_ok=True)
@app.post('/upload')
async def upload(r:Request,filename:str): auth(r); return await save_stream(r,RECEIVED,filename)
@app.post('/share')
async def share(r:Request,filename:str): admin(r); return await save_stream(r,SHARED,filename)
@app.get('/download/{filename}')
def download(r:Request,filename:str):
    auth(r); p=existing(filename); return FileResponse(p,filename=p.name,media_type='application/octet-stream')
@app.get('/direct-qr/{filename}')
def direct_qr(r:Request,filename:str):
    admin(r); p=existing(filename); token=secrets.token_urlsafe(32); LINKS[token]=(p.name,time.monotonic()+600,p.stat().st_mtime_ns,p.stat().st_size)
    return qr(f'{base_url()}/instant/{token}')
@app.get('/instant/{token}')
def instant(token:str):
    info=LINKS.get(token)
    if not info or info[1]<time.monotonic(): raise HTTPException(404,'Link expired or invalid')
    p=existing(info[0]); st=p.stat()
    if (st.st_mtime_ns,st.st_size)!=info[2:]: raise HTTPException(410,'File changed')
    return FileResponse(p,filename=p.name,media_type='application/octet-stream')
class Clipboard(BaseModel): text:str
@app.get('/clipboard')
def get_clip(r:Request): auth(r); return CLIP
@app.post('/clipboard')
def set_clip(r:Request,data:Clipboard):
    auth(r)
    if len(data.text)>65536: raise HTTPException(413,'Text too long')
    CLIP.update(text=data.text,version=CLIP['version']+1); return CLIP
@app.get('/received')
def received(r:Request): admin(r); return listing(RECEIVED)
@app.post('/open-folder')
def open_folder(r:Request):
    admin(r)
    if os.name!='nt': raise HTTPException(501,'Windows only')
    os.startfile(str(RECEIVED)); return {'ok':True}
app.mount('/static',StaticFiles(directory=ASSETS/'static'),name='static')
if __name__=='__main__':
    print(f'Phone: {base_url()} | PIN: {PIN}\nStop server with Ctrl+C')
    threading.Timer(1.5,lambda:webbrowser.open(f'http://127.0.0.1:{PORT}/bootstrap?key={OWNER}')).start()
    uvicorn.run(app,host='0.0.0.0',port=PORT,access_log=False,proxy_headers=False)
