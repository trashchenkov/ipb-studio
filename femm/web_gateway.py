#!/usr/bin/env python3
"""Single-operator, loopback-only IPB web gateway. Serve a built static site.

No CORS, no public binding, no browser GitHub token. One process, SQLite
durable reservation before dispatch; unknown outcomes are never retried.
"""
from __future__ import annotations
import argparse
from collections import deque
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
import os
from pathlib import Path
import re
import secrets
import sqlite3
import threading
import time
from urllib.parse import urlsplit
import cloud_launch as cloud

MAX_BODY=400000
MAX_HOUR=6
ID=re.compile(r"[a-f0-9]{32}")
STATIC=re.compile(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*")

class Rejected(Exception):
    def __init__(self,status,message):
        self.status=status
        super().__init__(message)

class Gateway:
    def __init__(self,db,secret,origin,*,sender=cloud.dispatch,prepare=cloud.prepare):
        if len(secret)<32:raise ValueError("Operator secret must have at least 32 characters")
        self.secret=secret
        self.origin=origin
        self.sender=sender
        self.prepare=prepare
        self.lock=threading.Lock()
        self.attempts=deque()
        self.confirmed_pending={}
        self.db=sqlite3.connect(db,check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute("CREATE TABLE IF NOT EXISTS dispatches (id TEXT PRIMARY KEY, fingerprint TEXT UNIQUE NOT NULL, created REAL NOT NULL, receipt TEXT)")
        self.db.commit()
    def authenticate(self,header):
        if not secrets.compare_digest(header.encode("utf-8"),("Bearer "+self.secret).encode("utf-8")):
            raise Rejected(401,"Operator authentication required")
    def store_confirmed(self,key,encoded):
        # Retry only persistence, NEVER the external dispatch. Keep a
        # confirmed receipt in memory until the transaction commits.
        self.confirmed_pending[key]=encoded
        try:
            cursor=self.db.execute("UPDATE dispatches SET receipt=? WHERE id=? AND (receipt IS NULL OR receipt=?)",(encoded,key,encoded))
            if cursor.rowcount!=1:raise sqlite3.IntegrityError("Receipt reservation mismatch")
            self.db.commit()
        except sqlite3.Error:
            try:self.db.rollback()
            except sqlite3.Error:pass
            return False
        self.confirmed_pending.pop(key,None)
        return True

    def launch(self,body):
        if not isinstance(body,dict) or set(body)!={"id","job_json","publish_result","public_confirmed"}:
            raise Rejected(400,"Invalid request envelope")
        key=body["id"]
        if not isinstance(key,str) or not ID.fullmatch(key) or type(body["publish_result"]) is not bool or body["public_confirmed"] is not True or not isinstance(body["job_json"],str):
            raise Rejected(400,"Invalid request or missing public-data consent")
        raw=body["job_json"].encode("utf-8")
        if not 0<len(raw)<=60000:raise Rejected(400,"Invalid job size")
        # Deduplicate semantic JSON as well as byte-identical requests.
        # Keep the original byte digest in the receipt and reject changed
        # serialization rather than misrepresenting its provenance.
        try:
            parsed=cloud.unified.parse_request(raw)
            canonical=json.dumps(parsed,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()
        except (ValueError,UnicodeError,RecursionError):raise Rejected(400,"Invalid engineering JSON") from None
        fp=hashlib.sha256(canonical+b"\0"+str(body["publish_result"]).encode()).hexdigest()
        if not self.lock.acquire(blocking=False):raise Rejected(429,"Another operation is running")
        try:
            row=self.db.execute("SELECT id,fingerprint,receipt FROM dispatches WHERE id=? OR fingerprint=?",(key,fp)).fetchone()
            if row:
                if row[1]!=fp:raise Rejected(409,"Operation ID belongs to another request")
                encoded=row[2] if row[2] is not None else self.confirmed_pending.get(row[0])
                if encoded is None:raise Rejected(409,"Prior dispatch outcome unknown; inspect GitHub, do not resend")
                receipt=json.loads(encoded)
                if receipt.get('request_sha256')!=hashlib.sha256(raw).hexdigest():raise Rejected(409,"Equivalent job already submitted with different input bytes; inspect GitHub")
                if row[0] in self.confirmed_pending:self.store_confirmed(row[0],encoded)
                return receipt
            now=time.time()
            while self.attempts and self.attempts[0]<now-3600:self.attempts.popleft()
            if len(self.attempts)>=MAX_HOUR or self.db.execute("SELECT COUNT(*) FROM dispatches WHERE created>?",(now-3600,)).fetchone()[0]>=MAX_HOUR:
                raise Rejected(429,"Hourly operator limit reached")
            self.attempts.append(now)
            try:pre,payload=self.prepare(raw,body["publish_result"])
            except Exception:raise Rejected(400,"Engineering input preflight failed") from None
            # Reserve before POST, with durable unique constraints. Even an
            # identical payload using a new operation ID cannot submit twice.
            try:
                self.db.execute("INSERT INTO dispatches VALUES (?,?,?,NULL)",(key,fp,now))
                self.db.commit()
            except sqlite3.Error:
                self.db.rollback()
                raise Rejected(503,"Unable to reserve dispatch; no POST sent") from None
            try:receipt=self.sender(pre,payload)
            except Exception:raise Rejected(502,"Dispatch outcome unknown; inspect GitHub, do not resend") from None
            self.store_confirmed(key,json.dumps(receipt))
            return receipt
        finally:self.lock.release()

def handler(gateway,site):
    site=Path(site).resolve()
    class Handler(BaseHTTPRequestHandler):
        server_version="IPB"
        def setup(self):
            super().setup()
            self.connection.settimeout(15)
        def log_message(self,*args):pass
        def send(self,status,data,content_type="application/json"):
            self.send_response(status)
            self.send_header("Content-Type",content_type)
            self.send_header("Content-Length",str(len(data)))
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("Referrer-Policy","no-referrer")
            self.send_header("X-Frame-Options","DENY")
            self.end_headers()
            self.wfile.write(data)
        def reply(self,status,obj):
            self.send(status,json.dumps(obj,ensure_ascii=False).encode())
        def check_host(self):
            if self.headers.get("Host")!=urlsplit(gateway.origin).netloc:raise Rejected(403,"Unexpected host")
        def do_GET(self):
            try:
                self.check_host()
                path=urlsplit(self.path).path
                if path=="/api/launch":
                    self.reply(200,{"schema":"ipb-loopback-gateway-v1"});return
                name=path.lstrip("/") or "index.html"
                if not STATIC.fullmatch(name) or any(p in (".","..") for p in name.split("/")):raise Rejected(404,"Not found")
                p=(site/name).resolve()
                if not p.is_relative_to(site) or not p.is_file():raise Rejected(404,"Not found")
                self.send(200,p.read_bytes(),mimetypes.guess_type(p.name)[0] or "application/octet-stream")
            except Rejected as e:self.reply(e.status,{"error":str(e)})
        def do_POST(self):
            try:
                self.check_host()
                if self.path!="/api/launch":raise Rejected(404,"Not found")
                if self.headers.get("Origin")!=gateway.origin:raise Rejected(403,"Unexpected origin")
                gateway.authenticate(self.headers.get("Authorization",""))
                if self.headers.get("Transfer-Encoding") or self.headers.get_content_type()!="application/json":raise Rejected(400,"Expected JSON")
                try:n=int(self.headers.get("Content-Length","0"))
                except ValueError:raise Rejected(400,"Invalid length") from None
                if not 0<n<=MAX_BODY:raise Rejected(413,"Invalid body size")
                try:
                    body=json.loads(self.rfile.read(n))
                    result=gateway.launch(body)
                except (ValueError,UnicodeError,RecursionError):raise Rejected(400,"Invalid JSON") from None
                self.reply(200,result)
            except Rejected as e:self.reply(e.status,{"error":str(e)})
    return Handler

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--site",type=Path,required=True)
    p.add_argument("--database",type=Path,required=True)
    p.add_argument("--port",type=int,default=8765)
    a=p.parse_args()
    if not 0<=a.port<=65535:p.error("Port must be between 0 and 65535")
    site=a.site.resolve();db=a.database.resolve()
    if not (site/"site-release.json").is_file() or not (site/"index.html").is_file():p.error("Use a built Pages site, never the repository root")
    if db.is_relative_to(site):p.error("Database must be outside the served directory")
    os.umask(0o077)
    origin=f"http://127.0.0.1:{a.port}"
    gateway=Gateway(db,os.environ.get("IPB_OPERATOR_SECRET",""),origin)
    with ThreadingHTTPServer(("127.0.0.1",a.port),handler(gateway,site)) as http:
        gateway.origin=f"http://127.0.0.1:{http.server_port}"
        print("IPB gateway at "+gateway.origin,flush=True)
        http.serve_forever()

if __name__=="__main__":main()
