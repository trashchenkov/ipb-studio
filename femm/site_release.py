#!/usr/bin/env python3
"""Describe the exact static site bytes needed for coherent live acceptance."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath
import re

PAGES=("index.html","distributed-thermal.html","network-results.html",
       "shell-network-thermal.html","calculations.html")
INDEXES=("reports/index.json","results/index.json","studies/distributed-thermal/index.json",
         "studies/networks/index.json","studies/shell-network-thermal/index.json")
SHA256=re.compile(r"[a-f0-9]{64}")
COMMIT=re.compile(r"[a-f0-9]{40}")
SCRIPT=re.compile(r'<script\b[^>]*\bsrc="(\./[A-Za-z0-9_-]+\.js\?v=([a-f0-9]{16}))"')
LOCAL_SCRIPT=re.compile(r'<script\b[^>]*\bsrc="(\./[^"]+)"')


def require(condition,message):
    if not condition:raise ValueError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def safe_file(root,name):
    require(isinstance(name,str) and re.fullmatch(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*",name)
            and all(p not in (".","..") for p in name.split("/")),"Unsafe release path")
    p=root/PurePosixPath(name)
    require(p.is_file() and p.resolve().is_relative_to(root.resolve()),"Missing release file: "+name)
    return p


def build(root,commit):
    root=Path(root)
    require(isinstance(commit,str) and COMMIT.fullmatch(commit),"Invalid release commit")
    files={}
    def add(name,expected=None):
        actual=digest(safe_file(root,name))
        if expected is not None:require(actual==expected,"Release byte mismatch: "+name)
        files[name]=actual
    for name in INDEXES:add(name)
    reports=json.loads(safe_file(root,"reports/index.json").read_text())
    require(reports["schema"]=="ipb-report-index-v1" and reports["generator_sha"]==commit,
            "Report generator and deployment commit differ")
    # Pin the result JSONs actually opened by the live acceptance pages.
    for e in reports["entries"]:
        require(SHA256.fullmatch(e["source_sha256"]),"Invalid result hash")
        add(e["source"],e["source_sha256"])
        require(SHA256.fullmatch(e["pdf_sha256"]),"Invalid report hash")
        require(e["path"].endswith(".pdf"),"Invalid report path")
        add("reports/"+e["path"],e["pdf_sha256"])
    distributed=json.loads(safe_file(root,"studies/distributed-thermal/index.json").read_text())
    require(distributed["schema"]=="ipb-distributed-thermal-index-v1","Wrong distributed thermal index")
    for e in distributed["entries"]:
        required={"temperature.png","metal-detail.png"}
        manifest=e.get("files_sha256")
        if "files_sha256" not in e:
            require("source_provenance_version" not in e and "source_sha256" not in e,
                    "Missing distributed file manifest")
            # Legacy maps have no archive digest. Pin actual deployed bytes
            # for release coherence, without inventing historical provenance.
            for name in sorted(required):
                add("studies/distributed-thermal/"+e["id"]+"/"+name)
        else:
            require(isinstance(manifest,dict) and required<=manifest.keys(),
                    "Incomplete distributed file manifest")
            for name,expected in sorted(manifest.items()):
                if not name.endswith(".png"):continue
                require(isinstance(expected,str) and SHA256.fullmatch(expected),"Invalid distributed image hash")
                add("studies/distributed-thermal/"+e["id"]+"/"+name,expected)
    thermal=json.loads(safe_file(root,"studies/shell-network-thermal/index.json").read_text())
    require(thermal["schema"]=="ipb-shell-network-thermal-index-v1","Wrong thermal index")
    for e in thermal["entries"]:
        for name in ("result.json","request.json","report.pdf",
                     *sorted(n for n in e["files_sha256"] if n.endswith(".png"))):
            expected=e["files_sha256"][name]
            require(SHA256.fullmatch(expected),"Invalid stored result hash")
            add("studies/shell-network-thermal/"+e["id"]+"/"+name,expected)
    for path in sorted(root.glob("*.js")):add(path.name)
    pages={}
    for path in sorted(root.glob("*.html")):
        name=path.name;add(name)
        html=path.read_text(encoding="utf-8")
        refs=LOCAL_SCRIPT.findall(html)
        matches=SCRIPT.findall(html)
        require(refs==[ref for ref,_ in matches],"Unversioned or unsafe local script: "+name)
        for ref,short in matches:
            asset=ref[2:].split("?",1)[0]
            require(asset in files and files[asset][:16]==short,"Script version mismatch: "+ref)
        pages[name]=[ref[2:] for ref,_ in matches]
    require(all(p in pages and pages[p] for p in PAGES),"Missing live page/script inventory")
    release=dict(schema="ipb-site-release-v1",generator_sha=commit,
                 files_sha256=dict(sorted(files.items())),page_scripts=pages)
    (root/"site-release.json").write_text(json.dumps(release,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    return release


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--site",type=Path,required=True);p.add_argument("--generator-sha",required=True)
    a=p.parse_args();r=build(a.site,a.generator_sha)
    print("Release inventory:",r["generator_sha"],len(r["files_sha256"]),"files,",len(r["page_scripts"]),"pages")
