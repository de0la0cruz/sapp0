"""Sapp0 local dashboard. No external code execution from the browser."""
import argparse
import csv
import io
import json
import mimetypes
import os
import re
import sys
import threading
import time
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from catalog import LIB, HERE, FILES, load, media, snapshot, table, edition, podcast_video, file_hash

class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def send_bytes(self,data,mime,code=200):
        self.send_response(code)
        self.send_header("Content-Type",mime)
        self.send_header("Content-Length",str(len(data)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.end_headers()
        if self.command!="HEAD":self.wfile.write(data)
    def json(self,data,status=200):self.send_bytes(json.dumps(data,ensure_ascii=False).encode(),"application/json",status)
    def local_host(self):
        return self.headers.get("Host") in (f"127.0.0.1:{self.server.server_port}",f"localhost:{self.server.server_port}")
    def do_HEAD(self):self.do_GET()
    def do_GET(self):
        if not self.local_host():return self.send_error(403)
        try:self.route()
        except (BrokenPipeError,ConnectionResetError):pass
    def route(self):
        path=urlsplit(self.path).path
        if path=="/api/narration-queue":
            import narration_queue
            return self.json(narration_queue.snapshot())
        if path=="/api/narration-script":
            import narration_queue
            item=parse_qs(urlsplit(self.path).query).get('id',[''])[0]
            row=next((r for r in narration_queue.snapshot()['items'] if r['id']==item),None)
            if not row or not row['script_ref']:return self.send_error(404)
            try:return self.send_bytes(narration_queue.pin(row['script_ref']).read_bytes(),'text/plain; charset=utf-8')
            except (OSError,AssertionError):return self.send_error(409,'Source changed')
        if path=="/sop.md":return self.send_bytes((HERE/'governance/SOP.md').read_bytes(),'text/plain; charset=utf-8')
        if path=="/narration-policy.json":return self.send_bytes((HERE/'governance/narration-policy.v1.json').read_bytes(),'application/json')
        if path in ("/originals","/originals/","/originals/app.js","/originals/style.css"):
            name=path.rsplit("/",1)[-1];name=name if name in ("app.js","style.css") else "index.html"
            f=HERE/'originals'/name
            return self.send_bytes(f.read_bytes(),mimetypes.guess_type(name)[0] or "text/plain")
        if path=="/api/originals" or path.startswith("/originals/media/"):
            from originals import review_store_v2 as review_store
            try:
                if path=="/api/originals":
                    queue=review_store.snapshot()
                    delivered=table("VIDEOS")
                    queue["items"]=[item for item in queue["items"] if item["seq"] not in delivered]
                    return self.json(queue)
                return self.stream(review_store.playback(path.rsplit("/",1)[-1]))
            except (ValueError,OSError,KeyError,StopIteration):return self.send_error(404)
        if path=="/api/status":return self.json(snapshot())
        if path=="/api/production-counts":
            library=snapshot()
            return self.json({"source":"sapp0-studio-v1","target":library["total"],
                              "counts":library["counts"],"feed_pairs":library["feed"].get("feed_pairs",0)})
        if path=="/health":return self.json({"app":"Sapp0","version":1})
        if path=="/rates.csv":
            out=io.StringIO();rows=load(FILES/"limits.json",[])
            w=csv.DictWriter(out,fieldnames=["platform","account","observed","message","status","reset","source"]);w.writeheader();w.writerows(rows)
            return self.send_bytes(out.getvalue().encode("utf-8-sig"),"text/csv; charset=utf-8")
        if path=="/queue.csv":
            out=io.StringIO();w=csv.writer(out);w.writerow(["sequence","subject","edition","platform","status","permalink"])
            for e in snapshot()["episodes"]:
                for r in e["posts"]:w.writerow([e["seq"],e["name"],"video",r["platform"],r["state"],r.get("url","")])
                for voice in ("female","male"):
                    for platform in ("Spotify","Apple Podcasts","YouTube Podcasts"):
                        rec=next((r for r in e["distribution"] if r["edition"]==voice and r["platform"]==platform),{})
                        w.writerow([e["seq"],e["name"],voice,platform,rec.get("state","awaiting distribution" if e["editions"][voice] else "awaiting production"),rec.get("url","")])
            return self.send_bytes(out.getvalue().encode("utf-8-sig"),"text/csv; charset=utf-8")
        if path in ("/","/style.css","/app.js","/narration-queue.js"):
            f=HERE/"web"/(path.lstrip("/") or "index.html")
            return self.send_bytes(f.read_bytes(),mimetypes.guess_type(f.name)[0] or "text/plain")
        if path=="/register.md":
            return self.send_bytes((FILES/"VIDEOS_YET_TO_POST.md").read_bytes(),"text/markdown; charset=utf-8")
        if path=="/api/prepared":
            batch=load(HERE/'social/next-batch.json',{}); social=HERE/'social/captions'
            items={}
            for row in batch.get('prepared_episodes',[]):
                seq=row['seq'];cap=social/f'{seq:03d}.txt';actual=media('VIDEOS',table('VIDEOS').get(seq,{}).get('file'))
                if not cap.is_file() or file_hash(cap)!=row['caption_sha256'] or not actual or file_hash(actual)!=row['video']['sha256']:continue
                items[seq]={'seq':seq,'title':row['name'],'caption':cap.read_text(),'path':str(actual)}
            return self.json({'items':items,'placements':batch.get('placements',[])})
        if path=="/api/backlog":return self.json(load(FILES/'backlog.json',{}))
        if path.startswith("/backlog/"):
            m=re.fullmatch(r"/backlog/(videos|stories)/([a-zA-Z0-9_.-]+[.]mp4)",path)
            if not m:return self.send_error(404)
            selected=next((r for r in load(FILES/'backlog.json',{}).get('items',[]) if (r['edition'],r['file'])==(m[1],m[2])),None)
            if not selected:return self.send_error(404)
            return self.stream(LIB/'Anima Renaissance'/m[1]/m[2])
        if path=="/api/tasks":
            sys.path.insert(0,str(HERE/"governance"))
            from intake import record
            from intake import default_data
            private=default_data()
            return self.json({"catalog":load(HERE/'governance/master_tasks.json',[]),"private":(private/'MASTER_TASK_LIST.md').read_text() if (private/'MASTER_TASK_LIST.md').is_file() else ""})
        m=re.fullmatch(r"/media/(\d{3})/(video|audio|essay|female|male|female-film|male-film)",path)
        if not m:return self.send_error(404)
        n=int(m[1]);kind=m[2]
        if kind in ("video","audio","essay"):
            folder={"video":"VIDEOS","audio":"AUDIO","essay":"ESSAYS"}[kind];f=media(folder,table(folder).get(n,{}).get("file"))
        elif kind.endswith("-film"):f=podcast_video(n,kind.split("-")[0])
        else:f=edition(n,kind)
        if not f or not f.is_file():return self.send_error(404)
        self.stream(f)
    def stream(self,f):
        size=f.stat().st_size; start,end=0,size-1; requested=self.headers.get("Range")
        if requested:
            m=re.fullmatch(r"bytes=(\d*)-(\d*)",requested)
            if not m or not any(m.groups()):return self.send_error(416)
            start=int(m[1]) if m[1] else max(0,size-int(m[2]))
            end=min(int(m[2]),size-1) if m[1] and m[2] else size-1
            if start>end:return self.send_error(416)
        self.send_response(206 if requested else 200);self.send_header("Content-Type",mimetypes.guess_type(str(f))[0] or "application/octet-stream");self.send_header("Accept-Ranges","bytes");self.send_header("Content-Length",str(end-start+1))
        if requested:self.send_header("Content-Range",f"bytes {start}-{end}/{size}")
        self.end_headers()
        if self.command=="HEAD":return
        with f.open('rb') as stream:
            stream.seek(start);remaining=end-start+1
            while remaining:
                chunk=stream.read(min(remaining,256*1024))
                if not chunk:break
                self.wfile.write(chunk);remaining-=len(chunk)
    def do_POST(self):
        if not self.local_host() or self.headers.get("Origin")!="http://"+self.headers.get("Host","") or self.headers.get_content_type()!="application/json":return self.send_error(403)
        if self.path not in ("/api/intake","/api/originals/review","/api/narration-queue/action"):return self.send_error(404)
        try:
            length=int(self.headers.get("Content-Length","0"))
            if not 0<length<=16000:return self.send_error(413)
            data=json.loads(self.rfile.read(length))
            if self.path=="/api/narration-queue/action":
                import narration_queue as nq
                try:
                    action=data['action']
                    if action=='reserve':result=nq.reserve(data['id'],data['basis'])
                    elif action=='release':result=nq.release_reservation(data['id'],data['token'])
                    elif action=='mark-attempt':result=nq.mark_attempt(data['id'],data['token'])
                    elif action=='reconcile':result=nq.reconcile_intakes()
                    else:return self.send_error(400)
                    return self.json(result)
                except (ValueError,AssertionError) as exc:return self.json({'error':str(exc)},409)
            if self.path=="/api/originals/review":
                from originals.review_store_v2 import packet, record_decision
                _, item=packet(data["review_id"])
                if item["seq"] in table("VIDEOS"):
                    return self.json({"error":"This episode is already delivered."},409)
                receipt=record_decision(data)
                return self.json(receipt,201)
            msg=data["text"].strip()
            if not 0<len(msg)<=3000:return self.send_error(400)
            sys.path.insert(0,str(HERE/"governance"));from intake import record
            from steer import classify_request
            try: decisions=classify_request(msg)
            except (OSError,ValueError,KeyError): decisions=None
            receipt=record(msg,kind="instruction",actor="owner",overrides=decisions)
            return self.json(receipt,201)
        except (KeyError,ValueError,TypeError):return self.send_error(400)
        except Exception:return self.send_error(503,"Intake unavailable")

def main():
    p=argparse.ArgumentParser();p.add_argument('--headless',action='store_true');p.add_argument('--port',type=int,default=48133);a=p.parse_args()
    from start_services import start
    start()
    url=f"http://127.0.0.1:{a.port}"
    try:server=ThreadingHTTPServer(("127.0.0.1",a.port),Handler)
    except OSError:
        if json.load(urllib.request.urlopen(url+"/health",timeout=2)).get("app")!="Sapp0":raise
        if not a.headless:webbrowser.open(url)
        return
    if not a.headless:threading.Timer(.4,lambda:webbrowser.open(url)).start()
    server.serve_forever()
if __name__=="__main__":main()
