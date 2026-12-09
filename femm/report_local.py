#!/usr/bin/env python3
"""Technical PDF from a verified local calculation, without fabricating a publication.

Uses the same renderers as GitHub Pages. No network or FEMM launch is required
to generate a report. A failed/stale/tampered calculation is rejected.
"""
import contextlib
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

import ipb_cli as cli
from source_provenance import exact_provenance, source_created_at

def tree_state(info):
    dirty=info.get("working_tree_dirty")
    return "чистое рабочее дерево" if dirty is False else "имелись локальные изменения" if dirty is True else "не установлено"

def check_pdf(path,request_sha,result_sha,ident,kind,previews=None,*,publication=None):
    import fitz
    run_url=None
    if publication is not None:
        from report_shell_network_thermal import report_identity
        assert kind in ("femm_shell_network_thermal","femm_return_network_thermal")
        expected,run_url=report_identity(publication)
        assert publication.get("local") is False and run_url is not None and ident==expected
        assert publication["request_sha256"]==request_sha and publication["result_sha256"]==result_sha
    with fitz.open(path) as doc:
        assert 3<=len(doc)<=(36 if kind=="femm_return_network_thermal" else 30 if kind=="femm_shell_network_thermal" else 18) and not doc.is_encrypted
        pages=[];cloud_links=[]
        for i,page in enumerate(doc,1):
            assert abs(page.rect.width-595.28)<1 and abs(page.rect.height-841.89)<1
            text=page.get_text();assert len(text.strip())>70,("blank page",i)
            pages.append(text)
            for block in page.get_text("dict")["blocks"]:
                if block["type"]!=0:continue
                for line in block["lines"]:
                    for span in line["spans"]:
                        x0,y0,x1,y1=span["bbox"]
                        assert x0>=12 and y0>=8 and x1<=page.rect.width-12 and y1<=page.rect.height-8,("clipped text",i,span["text"])
            cloud_links.extend(link["uri"] for link in page.get_links() if "/actions/runs/" in link.get("uri",""))
            if previews is not None:
                previews.mkdir(parents=True,exist_ok=True)
                page.get_pixmap(matrix=fitz.Matrix(1.35,1.35),alpha=False).save(previews/f"page-{i:02d}.png")
        text="\n".join(pages);compact=re.sub(r"\s+","",text)
        for required in ("Расчётный отчёт","Геометрия","Электрические потери","Заключение"):
            assert required in text,required
        assert ident in compact and request_sha in compact and result_sha in compact
        if publication is None:
            assert "Локальн" in text,"Missing local report identity"
            assert not cloud_links,"Fake cloud provenance"
        else:
            assert "ПроверенныйрезультатGitHubActions" in compact,"Missing workflow report identity"
            assert "Локальныйпроверенныйрезультат" not in compact and "Локальнаяпапка:" not in compact
            assert "ИсходныйзапускGitHubActions" in compact and "Попытказапуска" in compact
            assert publication["source_commit_sha"] in compact,"Missing publication source commit"
            assert run_url in compact,"Missing visible source URL"
            assert cloud_links and all(url==run_url for url in cloud_links),"Publication run link mismatch"
            if exact_provenance(publication):
                assert "Времяисходногозапуска:"+source_created_at(publication) in compact,"Missing source creation timestamp"
        assert "\ufffd" not in text and "норматив" in text.lower()
        if kind=="femm_distributed_thermal":assert "Температурное поле" in text and "Баланс и согласование" in text
        if kind in ("femm_shell_network","femm_return_network"):assert "Продольная сеть" in text and "Прямое решение участка" in text
        if kind in ("femm_shell_network_thermal","femm_return_network_thermal"):assert "Температурное поле" in text and "Баланс и согласование" in text and "Прямое решение участка" in text
        if kind=="femm_return_network_thermal":assert "Продольная шина заземления (G)" in text and "Средний перегрев относительно воздуха" in text
        heads=[int(x) for x in re.findall(r"(?m)^(\d+)\. (?:Геометрия|Электрическая постановка|Электрические потери|Магнитное поле|Электромагнитные силы|Тепловая постановка|Температурное поле|Баланс и согласование|Результаты нагрева|Заключение)",text)]
        assert len(heads)>=4 and heads==list(range(1,len(heads)+1)),heads
        return len(doc)

def build(root):
    root=root.resolve();out=root/"report.pdf"
    if out.exists():raise FileExistsError("report.pdf already exists; move it before generating a new report")
    # Keep stdout of ipb_cli report as one machine-readable object, even
    # when the thermal replay and plotting libraries print diagnostics.
    with contextlib.redirect_stdout(sys.stderr):
        verified=cli.verify(root)
        manifest=cli.gs.read(root/"manifest.json");request=cli.gs.read(root/"request.json")
        kind=verified["kind"]
        source=root/verified["result_path"];raw=cli.gs.read(source)
        request_sha=verified["request_sha256"];result_sha=verified["result_sha256"]
        ident="local-"+request_sha[:16]
        ver=manifest.get("source_version") or {};generator=cli.source_version()
        meta=dict(local=True,local_id=ident,request_sha256=request_sha,result_sha256=result_sha,
                  source_commit_sha=ver.get("repository_commit_sha") or "не установлен",
                  source_tree_state=tree_state(ver),generator_tree_state=tree_state(generator),
                  created_at=manifest.get("started_utc"))
        sha=generator.get("repository_commit_sha")
        import report_pdf as pdf
        with tempfile.TemporaryDirectory(prefix=".ipb-report-",dir=root) as d:
            temp=Path(d);target=temp/"report.pdf"
            if kind=="femm_distributed_thermal":
                # Reconstruct from the verified field in a child whose *OS*
                # stdout is redirected, including nested process.py output.
                # redirect_stdout alone does not redirect child processes.
                cli.execute([sys.executable,cli.HERE/"report_local.py","thermal-images",
                             "--root",root,"--images",temp],cwd=cli.HERE)
                meta["final_field_replay_max_K"]=cli.gs.read(temp/"replay.json")["max_K"]
                data=pdf.prepare_distributed_data(raw,meta)
                pdf.render_report(data,source,verified["result_path"],target,ident,None,sha,image_dir=temp)
            elif kind in ("femm_shell_network_thermal","femm_return_network_thermal"):
                from report_shell_network_thermal import render
                render(meta,raw,source,verified["result_path"],target,sha,root/"payload",temp)
            elif kind in ("femm_shell_network","femm_return_network"):
                from report_network_pdf import render
                raws=[]
                for k,section in enumerate(raw["sections"],1):
                    relative=f"sections/{k:03d}/ipb_result.json"
                    assert section["source"]==relative
                    path=root/"payload"/relative
                    assert cli.digest(path)==section["source_sha256"],"Section hash mismatch"
                    raws.append(cli.gs.read(path))
                render(meta,raw,raws,source,verified["result_path"],target,sha)
            else:
                data=pdf.prepare_femm_data(raw,meta)
                pdf.render_report(data,source,verified["result_path"],target,ident,None,sha)
            pages=check_pdf(target,request_sha,result_sha,ident,kind)
            # Guard against accidental edits between checking and rendering.
            assert cli.digest(root/"request.json")==request_sha and cli.digest(source)==result_sha
            # Exclusive create: never overwrite the existing report or
            # any calculation input. Leave no half-written PDF on failure.
            created=False
            try:
                with out.open("xb") as stream:
                    created=True
                    with target.open("rb") as source_stream:shutil.copyfileobj(source_stream,stream)
                assert cli.digest(out)==cli.digest(target)
            except Exception:
                if created:out.unlink(missing_ok=True)
                raise
        return dict(schema="ipb-local-report-v1",status="verified",kind=kind,
                    report_path="report.pdf",pages=pages,report_sha256=cli.digest(out),
                    request_sha256=request_sha,result_sha256=result_sha,
                    source_version=ver,generator_version=generator)

def thermal_images(root,images):
    from publish_distributed_thermal import verify_fields
    import thermal_field_study as tf
    request=cli.gs.read(root/"request.json")
    result,fields,error=verify_fields(request,root/"payload"/"final",root/"payload")
    xy,tri,grp,T,q=fields
    tf.render(xy,tri,grp,T,result["history"][-1]["regions"],images)
    cli.gs.dump(images/"replay.json",{"max_K":error})

if __name__=="__main__":
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("task",choices=["thermal-images"])
    parser.add_argument("--root",type=Path,required=True)
    parser.add_argument("--images",type=Path,required=True)
    args=parser.parse_args()
    thermal_images(args.root.resolve(),args.images.resolve())
