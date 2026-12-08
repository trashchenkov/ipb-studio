#!/usr/bin/env python3
"""Check all produced reports and render representative pages for inspection."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import fitz

def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def check(root,reports,previews):
    idx=json.loads((reports/"index.json").read_text(encoding="utf-8"))
    assert idx["schema"]=="ipb-report-index-v1" and idx["entries"]
    expected={"femm/run-"+str(x["run_id"])+".pdf" for x in json.loads((root/"results/index.json").read_text())["runs"]}
    dist=root/"studies/distributed-thermal/index.json"
    if dist.exists():expected|={"thermal/"+x["id"]+".pdf" for x in json.loads(dist.read_text())["entries"]}
    nets=root/"studies/networks/index.json"
    if nets.exists():expected|={"network/"+x["id"]+".pdf" for x in json.loads(nets.read_text())["entries"]}
    assert {x["path"] for x in idx["entries"]}==expected
    samples=set()
    for e in idx["entries"]:
        path=reports/e["path"];source=root/e["source"]
        assert digest(path)==e["pdf_sha256"] and digest(source)==e["source_sha256"]
        with fitz.open(path) as doc:
            assert 3<=len(doc)<=18 and not doc.is_encrypted
            texts=[]
            for n,p in enumerate(doc):
                assert abs(p.rect.width-595.28)<1 and abs(p.rect.height-841.89)<1
                txt=p.get_text()
                assert len(txt.strip())>70,("blank page",e["path"],n+1)
                texts.append(txt)
                for block in p.get_text("dict")["blocks"]:
                    if block["type"]!=0:continue
                    for line in block["lines"]:
                        for span in line["spans"]:
                            x0,y0,x1,y1=span["bbox"]
                            assert x0>=12 and y0>=8 and x1<=p.rect.width-12 and y1<=p.rect.height-8,("clipped text",e["path"],n+1,span["text"])
            text="\n".join(texts)
            assert "Расчётный отчёт" in text and "Электрические потери" in text and "Геометрия" in text and "Заключение" in text
            assert str(e["run_id"]) in text and e["source_sha256"] in re.sub(r"\s+","",text)
            assert "\ufffd" not in text,("replacement character",e["path"])
            heads=[int(x) for x in re.findall(r"(?m)^(\d+)\. (?:Геометрия|Электрическая постановка|Электрические потери|Магнитное поле|Электромагнитные силы|Тепловая постановка|Температурное поле|Баланс и согласование|Результаты нагрева|Заключение)",text)]
            assert len(heads)>=4 and heads==list(range(1,len(heads)+1)),("section numbering",e["path"],heads)
            assert "норматив" in text.lower()
            if e["kind"]=="distributed":assert "Температурное поле" in text and "Баланс и согласование" in text
            obj=json.loads(source.read_text())
            kind=("network-return" if obj["schema"]=="ipb-return-network-result-v1" else "network-shell") if e["kind"]=="network" else ("thermal-"+("angles" if "four-angles" in e.get("case","") else "circular")) if e["kind"]=="distributed" else (
                "femm-coupled" if obj["result"].get("thermal") else "femm-fault" if obj["job"].get("fault_case") else
                "femm-angles" if obj["job"]["geometry"].get("conductor_shape")=="four_angles" else "femm-circular")
            if kind not in samples:
                samples.add(kind);folder=previews/kind;folder.mkdir(parents=True,exist_ok=True)
                for n,p in enumerate(doc,1):p.get_pixmap(matrix=fitz.Matrix(1.35,1.35),alpha=False).save(folder/f"page-{n:02d}.png")
            print("Verified",e["path"],"pages",len(doc),flush=True)
    print("Verified reports:",len(expected),"; rendered sample classes:",", ".join(sorted(samples)),flush=True)

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--root",type=Path,required=True);p.add_argument("--reports",type=Path,required=True)
    p.add_argument("--previews",type=Path,required=True);a=p.parse_args();check(a.root,a.reports,a.previews)
