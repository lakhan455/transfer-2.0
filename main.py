import os, sys, socket, secrets, time, io, threading, webbrowser, ipaddress
from pathlib import Path
import aiofiles, uvicorn
import sqlite3
from datetime import datetime, timezone
from starlette.background import BackgroundTask
from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import FileResponse, JSONResponse, Response, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

ASSETS=Path(__file__).resolve().parent
BASE=Path(sys.executable).resolve().parent if getattr(sys,'frozen',False) else ASSETS
SHARED=BASE/'shared'; RECEIVED=BASE/'received'
for p in (SHARED,RECEIVED): p.mkdir(exist_ok=True)
HISTORY_DB=BASE/'transfer-history.sqlite3'
PORT=int(os.getenv('DROPZONE_PORT','8000'))
PIN=f'{secrets.randbelow(10000):04d}'
OWNER=secrets.token_urlsafe(32)
SESSIONS={}; ATTEMPTS={}; CLIP={'text':'','version':0}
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
def record(direction,name,size,peer):
    with sqlite3.connect(HISTORY_DB,timeout=10) as db:
        db.execute("CREATE TABLE IF NOT EXISTS history (id INTEGER PRIMARY KEY, direction TEXT, name TEXT, size INTEGER, peer TEXT, stamp TEXT)")
        db.execute("INSERT INTO history(direction,name,size,peer,stamp) VALUES(?,?,?,?,?)",(direction,name,size,peer,datetime.now(timezone.utc).isoformat()))
@app.get('/history')
def history(r:Request):
    auth(r)
    peer=r.cookies.get('session','')
    with sqlite3.connect(HISTORY_DB,timeout=10) as db:
        db.row_factory=sqlite3.Row
        db.execute("CREATE TABLE IF NOT EXISTS history (id INTEGER PRIMARY KEY, direction TEXT, name TEXT, size INTEGER, peer TEXT, stamp TEXT)")
        if owner(r):
            rows=db.execute("SELECT direction,name,size,stamp FROM history ORDER BY id DESC LIMIT 500").fetchall()
        else:
            rows=db.execute("SELECT direction,name,size,stamp FROM history WHERE peer=? ORDER BY id DESC LIMIT 500",(peer,)).fetchall()
        return [dict(row) for row in rows]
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
async def upload(r:Request,filename:str):
    auth(r)
    result=await save_stream(r,RECEIVED,filename)
    await __import__('asyncio').to_thread(record,'Received on laptop',result['name'],result['size'],r.cookies.get('session',''))
    return result
@app.post('/share')
async def share(r:Request,filename:str):
    admin(r)
    result=await save_stream(r,SHARED,filename)
    await __import__('asyncio').to_thread(record,'Shared from laptop',result['name'],result['size'],'')
    return result
@app.get('/download/{filename}')
def download(r:Request,filename:str):
    auth(r); p=existing(filename)
    # Record requests, not proof that the browser saved the complete file.
    record('Download requested',p.name,p.stat().st_size,r.cookies.get('session',''))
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

def launch():
    import tkinter as tk
    from tkinter import ttk, messagebox
    root=tk.Tk()
    root.title('Transfer 2.0 — Offline file transfer')
    icon=ASSETS/'assets/transfer.ico'
    if icon.exists():
        try: root.iconbitmap(str(icon))
        except tk.TclError: pass
    root.geometry('620x480')
    root.minsize(500,400)
    root.configure(bg='#eef2f8')
    frame=ttk.Frame(root,padding=24); frame.pack(fill='both',expand=True)
    ttk.Label(frame,text='Transfer 2.0',font=('Segoe UI',25,'bold')).pack(anchor='w')
    ttk.Label(frame,text='Local Wi-Fi • No internet required').pack(anchor='w',pady=(0,18))
    state=tk.StringVar(value='Server stopped')
    address=tk.StringVar(value=base_url())
    pin=tk.StringVar(value='—')
    ttk.Label(frame,textvariable=state,font=('Segoe UI',13,'bold')).pack(anchor='w')
    ttk.Label(frame,text='Type this address in Chrome on your phone:').pack(anchor='w',pady=(16,3))
    ttk.Entry(frame,textvariable=address,state='readonly',font=('Segoe UI',14)).pack(fill='x')
    ttk.Label(frame,textvariable=pin,font=('Segoe UI',14,'bold')).pack(anchor='w',pady=8)
    server=None; worker=None; opened=False; failure=[]
    def open_browser():
        if server and server.started and worker.is_alive():
            webbrowser.open(f'http://127.0.0.1:{PORT}/bootstrap?key={OWNER}')
    def copy_link():
        root.clipboard_clear(); root.clipboard_append(address.get())
    def start():
        nonlocal server,worker,opened
        global PIN,OWNER
        if worker and worker.is_alive(): return
        PIN=f'{secrets.randbelow(10000):04d}'; OWNER=secrets.token_urlsafe(32)
        SESSIONS.clear(); ATTEMPTS.clear(); opened=False; failure.clear()
        server=uvicorn.Server(uvicorn.Config(app,host='0.0.0.0',port=PORT,access_log=False,proxy_headers=False,log_config=None,log_level='critical'))
        def run():
            try: server.run()
            except BaseException as e: failure.append(str(e))
        worker=threading.Thread(target=run,daemon=True); worker.start()
        state.set('Starting server…')
    def stop():
        if server: server.should_exit=True
        state.set('Stopping server…')
    def tick():
        nonlocal opened
        address.set(base_url())
        alive=bool(worker and worker.is_alive())
        running=bool(alive and server.started and not server.should_exit)
        start_btn.config(state='disabled' if alive else 'normal')
        stop_btn.config(state='normal' if running else 'disabled')
        browser_btn.config(state='normal' if running else 'disabled')
        if running:
            state.set('Server running • Ready to transfer')
            pin.set('Connection PIN: '+PIN)
            if not opened: opened=True; open_browser()
        elif not alive:
            state.set('Server stopped' if not failure else 'Server failed: '+failure[-1])
            pin.set('—')
        root.after(500,tick)
    bar=ttk.Frame(frame); bar.pack(fill='x',pady=8)
    start_btn=ttk.Button(bar,text='Start Server',command=start); start_btn.pack(side='left',padx=(0,8))
    stop_btn=ttk.Button(bar,text='Stop Server',command=stop,state='disabled'); stop_btn.pack(side='left')
    bar2=ttk.Frame(frame); bar2.pack(fill='x',pady=8)
    ttk.Button(bar2,text='Copy phone link',command=copy_link).pack(side='left',padx=(0,8))
    browser_btn=ttk.Button(bar2,text='Open dashboard',command=open_browser,state='disabled'); browser_btn.pack(side='left')
    ttk.Button(frame,text='Open received files',command=lambda:os.startfile(str(RECEIVED)) if os.name=='nt' else None).pack(anchor='w',pady=4)
    ttk.Label(frame,text='Connect phone and laptop to the same Wi-Fi or phone hotspot.\nTurn mobile data off if desired. Keep this window open.',wraplength=490).pack(anchor='w',pady=10)
    def close():
        if worker and worker.is_alive():
            if not messagebox.askyesno('Stop server','Stop the server and close? Active transfers may be interrupted.'): return
            stop()
            def wait():
                if worker.is_alive(): root.after(200,wait)
                else: root.destroy()
            wait()
        else: root.destroy()
    root.protocol('WM_DELETE_WINDOW',close)
    tick(); root.mainloop()
if __name__=='__main__': launch()
