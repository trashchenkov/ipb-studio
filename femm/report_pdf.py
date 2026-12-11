#!/usr/bin/env python3
"""Deterministic Russian technical reports from published IPB archives.

No solver invocation, model fitting, LLM or assumed material properties.
A report identifies the exact saved result (SHA256) and its source run.
"""
import argparse
import hashlib
import io
import json
import math
from pathlib import Path
import re
from xml.sax.saxutils import escape

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Circle, Polygon, Wedge
from matplotlib.colors import LogNorm
import numpy as np
from PIL import Image as PILImage

from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image, PageBreak,
    KeepTogether, CondPageBreak,
)
from reportlab.graphics.shapes import Drawing, Line, String, Rect

from geometry import phase_centers, four_angles
from material_properties import mass_per_m, validate_materials
from report_determinism import DeterministicCanvas
import archive_attempts as aa
from source_provenance import exact_provenance, source_created_at, source_url

SITE="https://trashchenkov.github.io/ipb-studio/"
REPO="https://github.com/trashchenkov/ipb-studio"
PHASES="ABC"
REGIONS={(p,k) for p in PHASES for k in ("main","shell")}
NAVY=colors.HexColor("#153248")
BLUE=colors.HexColor("#235F80")
GRAY=colors.HexColor("#425466")
LIGHT=colors.HexColor("#EDF3F7")
PALETTE=["#B47835","#488A78","#A96365"]
WIDTH=178*mm
FORMAT_VERSION="ipb-technical-report-v1"

def require(condition,message):
    if not condition:raise ValueError(message)

def finite(x):
    return isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x)

def num(x,digits=4):
    if x is None:return "не сохранено"
    require(finite(x),"Non-finite or nonnumeric report value")
    if x==0:return "0"
    if abs(x)<.001 or abs(x)>=1e8:return f"{x:.4g}".replace(".",",")
    return f"{x:.{digits}f}".rstrip("0").rstrip(".").replace(".",",") if digits else f"{x:.0f}"

def value(x):
    if isinstance(x,bool):return "да" if x else "нет"
    if finite(x):return num(x)
    return str(x) if x is not None else "не сохранено"

def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()

def read(path):
    return json.loads(path.read_text(encoding="utf-8"))

def publication_url(provenance, run=None):
    """Check saved origin and use the exact attempt for every newly rendered link."""
    record=dict(provenance)
    if run is not None:
        require(record.get("run_id",run)==run,"Report source run mismatch")
        record["run_id"]=run
    urls=[record[key] for key in ("source_run_url","run_url") if key in record]
    kwargs={}
    if not any(key in record for key in ("repository","repo","head_repository")):
        kwargs["repo"]=REPO.removeprefix("https://github.com/")
    precise=source_url(record,**kwargs)
    strict=exact_provenance(record)
    if strict:
        require(aa.source_attempt(record) is not None,"Missing precise source attempt")
        require(bool(urls),"Missing precise source URL")
        source_created_at(record)
    allowed={precise} if strict else {precise,precise.split("/attempts/",1)[0]}
    require(all(url in allowed for url in urls),"Report source URL mismatch")
    return precise

def close(a,b,rtol=1e-8,atol=1e-7):
    return finite(a) and finite(b) and math.isclose(a,b,rel_tol=rtol,abs_tol=atol)

def geometry_data(g):
    r=g["shell_outer_diameter_mm"]/2
    t=g["shell_wall_mm"]
    require(finite(r) and finite(t) and 0<t<r,"Invalid shell")
    centers=phase_centers(g,r)
    shape=g.get("conductor_shape","circular")
    require(shape in ("circular","four_angles"),"Unsupported report shape")
    if shape=="four_angles":
        profiles,area=four_angles(g,r-t)
        reach=math.hypot(g["conductor_width_mm"],g["conductor_height_mm"])/2
    else:
        a=g["conductor_outer_diameter_mm"]/2
        w=g["conductor_wall_mm"]
        require(finite(a) and finite(w) and 0<w<a<r-t,"Invalid conductor")
        profiles=None;area=math.pi*w*(2*a-w);reach=a
    shell_area=math.pi*t*(2*r-t)
    gaps=[math.dist(a,b)-2*r for i,a in enumerate(centers) for b in centers[i+1:]]
    return dict(shape=shape,centers=centers,r=r,t=t,profiles=profiles,
                main_area=area,shell_area=shell_area,gap=r-t-reach,min_sep=min(gaps))

def check_regions(rows,loss_key,thermal=False):
    require(isinstance(rows,list) and len(rows)==6 and
            {(r["phase"],r["region"]) for r in rows}==REGIONS,"Invalid region identity")
    for r in rows:
        require(finite(r[loss_key]) and r[loss_key]>=0 and finite(r["area_mm2"]) and r["area_mm2"]>0,
                "Invalid losses/areas")
        if thermal:
            require(all(finite(r[k]) for k in ("min_C","mean_C","max_C","span_K")) and
                    r["min_C"]<=r["mean_C"]<=r["max_C"] and close(r["span_K"],r["max_C"]-r["min_C"]),
                    "Invalid regional temperature")
        else:
            require(all(finite(r[k]) for k in ("I_re_peak_A","I_im_peak_A")),"Invalid current")
    return sorted(rows,key=lambda r:(r["phase"],r["region"]!="main"))

def check_field(f):
    require(f["schema"]=="ipb-field-grid-v1" and f["unit"]=="T" and
            f["metadata"]["quantity"]=="RMS vector magnitude of magnetic induction","Unexpected field quantity")
    nx,ny=f["nx"],f["ny"]
    require(type(nx) is int and type(ny) is int and 2<=nx<=500 and 2<=ny<=500,
            "Invalid field resolution")
    b=f["bounds_m"]
    require(len(b)==4 and all(finite(x) for x in b) and b[0]<b[2] and b[1]<b[3],"Invalid field bounds")
    require(len(f["values"])==nx*ny and all(finite(x) and x>=0 for x in f["values"]),"Invalid field values")
    i=max(range(len(f["values"])),key=f["values"].__getitem__)
    x=b[0]+(b[2]-b[0])*(i%nx)/(nx-1)
    y=b[1]+(b[3]-b[1])*(i//nx)/(ny-1)
    return dict(B_T=f["values"][i],x_m=x,y_m=y)

def prepare_femm(obj,entry):
    from source_provenance import check_femm_index_commit
    p=obj["provenance"];j=obj["job"];r=obj["result"]
    check_femm_index_commit(entry,p)
    require(obj["schema"]=="ipb-femm-result-v2" and j["schema"]=="ipb-femm-job-v1" and
            p["status"]=="validated" and p["workflow_run_id"]==entry["run_id"],"Unverified FEMM result")
    if "run_attempt" in entry:
        require(type(entry["run_attempt"]) is int and entry["run_attempt"]>0 and
                type(p.get("workflow_run_attempt")) is int and p["workflow_run_attempt"]==entry["run_attempt"],
                "FEMM publication attempt mismatch")
    require(j["electrical"]["mode"]==entry["mode"]==r["mode"] and
            close(j["solver"]["mesh_mm"],entry["mesh_mm"]),"FEMM index mismatch")
    publication_url(p,entry["run_id"])
    return prepare_femm_data(obj,p)

def prepare_femm_data(obj,p):
    """Common presentation data; caller must verify provenance and raw outputs."""
    j=obj["job"];r=obj["result"]
    require(obj["schema"]=="ipb-femm-result-v2","Unexpected FEMM result schema")
    validate_materials(j["materials"])
    rows=check_regions(r["regions"],"P_W_per_m")
    peak=check_field(obj["field"]) if obj.get("field") else None
    t=r.get("thermal")
    if t:
        require(t["converged"] is True and len(t["history"])==t["iterations"],"Non-converged thermal archive")
        h=t["history"][-1]
        require(close(sum(x["P_W_per_m"] for x in rows),h["total_loss_W_per_m"]) and
                close(h["max_temperature_residual_C"],t["max_temperature_residual_C"]) and
                close(h["max_loss_relative_change"],t["max_loss_relative_change"]) and
                h["max_temperature_residual_C"]<=t["settings"]["temperature_tolerance_C"] and
                h["max_loss_relative_change"]<=t["settings"]["loss_relative_tolerance"] and
                t["final_temperatures_C"]==h["output_temperatures_C"],"Thermal summary mismatch")
        if obj.get("requested_job"):
            require(obj["requested_job"]["geometry"]==j["geometry"] and
                    obj["requested_job"]["electrical"]==j["electrical"],"Requested/final job mismatch")
    for key in ("forces","circuits"):
        if r.get(key):require(isinstance(r[key],list),"Invalid "+key)
    if r.get("forces"):
        require(len(r["forces"])==6 and {(x["phase"],x["region"]) for x in r["forces"]}==REGIONS,"Invalid force regions")
        require(all(finite(x[k]) for x in r["forces"] for k in
            ("Fx_dc_N_per_m","Fy_dc_N_per_m","Fx_2f_re_N_per_m","Fx_2f_im_N_per_m",
             "Fy_2f_re_N_per_m","Fy_2f_im_N_per_m")),"Invalid force coefficients")
    return dict(kind="femm",job=j,requested=obj.get("requested_job") or j,rows=rows,
                loss_key="P_W_per_m",thermal=t,peak=peak,field=obj.get("field"),
                forces=r.get("forces"),circuits=r.get("circuits"),provenance=p)

def prepare_distributed(obj,entry):
    import distributed_thermal as dt
    p=obj["provenance"];r=obj["result"]
    require(obj["schema"]=="ipb-distributed-thermal-publication-v1","Unknown thermal publication")
    if "run_attempt" in entry:
        require(type(entry["run_attempt"]) is int and entry["run_attempt"]>0 and
                type(p.get("run_attempt")) is int and p["run_attempt"]==entry["run_attempt"],
                "Thermal publication attempt mismatch")
    # These manifests bind the archive payload and immutable source bytes;
    # they live outside that payload to avoid recursive hashes.
    require(all(p.get(k)==v for k,v in entry.items()
                if k not in ("files_sha256","source_sha256")),"Thermal index mismatch")
    publication_url(p,entry["run_id"])
    require(finite(p["final_field_replay_max_K"]) and 0<=p["final_field_replay_max_K"]<=1e-5,
            "Missing field replay verification")
    return prepare_distributed_data(r,p)

def read_distributed(base,entry):
    """Validate recorded archive hashes before the renderer opens its images."""
    aa.validate_entry_identity(entry)
    obj=read(base/entry["path"])
    if (exact_provenance(entry) or exact_provenance(obj.get("provenance",{}))
            or "files_sha256" in entry or "source_sha256" in entry):
        from publish_distributed_thermal import read_publication
        obj=read_publication(base,entry)
    return prepare_distributed(obj,entry)

def prepare_distributed_data(r,p):
    """Common presentation data; caller verifies the final field before use."""
    import distributed_thermal as dt
    dt.verify(r)
    h=r["history"][-1];j=r["final_job"]
    rows=check_regions(h["regions"],"mapped_loss_W_per_m",thermal=True)
    require(close(sum(x["mapped_loss_W_per_m"] for x in rows),h["total_loss_W_per_m"]),
            "Thermal losses mismatch")
    return dict(kind="distributed",job=j,requested=r["requested_job"]["electromagnetic_job"],
                rows=rows,loss_key="mapped_loss_W_per_m",thermal=r,provenance=p,
                peak=None,field=None,forces=None,circuits=None)

def fonts():
    base=Path(matplotlib.get_data_path())/"fonts/ttf"
    for name,file in (("IPB","DejaVuSans.ttf"),("IPB-Bold","DejaVuSans-Bold.ttf")):
        pdfmetrics.registerFont(TTFont(name,str(base/file)))
    pdfmetrics.registerFontFamily("IPB",normal="IPB",bold="IPB-Bold",italic="IPB",boldItalic="IPB-Bold")

def styles():
    return {
        "title":ParagraphStyle("Title",fontName="IPB-Bold",fontSize=24,leading=29,textColor=NAVY,spaceAfter=12),
        "h":ParagraphStyle("Heading",fontName="IPB-Bold",fontSize=15,leading=19,textColor=NAVY,spaceBefore=10,spaceAfter=8,keepWithNext=True),
        "sub":ParagraphStyle("Sub",fontName="IPB-Bold",fontSize=11,leading=15,textColor=BLUE,spaceBefore=8,spaceAfter=6,keepWithNext=True),
        "p":ParagraphStyle("Body",fontName="IPB",fontSize=9.6,leading=13.8,textColor=GRAY,spaceAfter=7),
        "small":ParagraphStyle("Small",fontName="IPB",fontSize=8,leading=11,textColor=GRAY,spaceAfter=5),
        "cell":ParagraphStyle("Cell",fontName="IPB",fontSize=8.2,leading=11,textColor=NAVY),
        "th":ParagraphStyle("TH",fontName="IPB-Bold",fontSize=8.2,leading=11,textColor=colors.white),
    }

def para(s,style):
    return Paragraph(escape(str(s)),style)

def table(head,rows,S,widths=None):
    if widths is None:widths=[WIDTH/len(head)]*len(head)
    data=[[para(x,S["th"]) for x in head]]+[[para(x,S["cell"]) for x in row] for row in rows]
    require(all(len(row)==len(head) for row in rows),"Table shape mismatch")
    t=Table(data,colWidths=widths,repeatRows=1,hAlign="LEFT")
    t.setStyle(TableStyle([
        ("BACKGROUND",(0,0),(-1,0),NAVY),("ROWBACKGROUNDS",(0,1),(-1,-1),[colors.white,LIGHT]),
        ("VALIGN",(0,0),(-1,-1),"TOP"),("TOPPADDING",(0,0),(-1,-1),6),
        ("BOTTOMPADDING",(0,0),(-1,-1),6),("LEFTPADDING",(0,0),(-1,-1),6),
        ("RIGHTPADDING",(0,0),(-1,-1),6),("LINEBELOW",(0,0),(-1,0),.5,BLUE)
    ]))
    return t

def pairs(rows,S):
    return table(["Параметр","Значение"],rows,S,[WIDTH*.58,WIDTH*.42])

def phase_center_table(centers,S):
    rows=[[ph,num(x),num(y)] for ph,(x,y) in zip(PHASES,centers)]
    return KeepTogether([table(["Фаза","x центра, мм","y центра, мм"],rows,S),Spacer(1,5)])

def figure(fig,max_height_mm=105):
    b=io.BytesIO()
    fig.savefig(b,format="png",dpi=190,bbox_inches="tight",pad_inches=.14,facecolor="white")
    plt.close(fig);b.seek(0)
    return raster(b,max_height_mm)

def raster(source,max_height_mm):
    if isinstance(source,Path):source=str(source)
    with PILImage.open(source) as im:
        w,h=im.size
        im.verify()
    if hasattr(source,"seek"):source.seek(0)
    scale=min(WIDTH/w,max_height_mm*mm/h)
    return Image(source,width=w*scale,height=h*scale,hAlign="CENTER")

def add_geometry(ax,g,d,centers,detail=False,field=False):
    r=d["r"];t=d["t"]
    scale=.001 if field else 1.
    for i,(cx,cy) in enumerate(centers):
        cx*=scale;cy*=scale
        ax.add_patch(Wedge((cx,cy),r*scale,0,360,width=t*scale,
             facecolor="#657D8C" if not field else "none",edgecolor="#A5B6BF" if field else "#263C4C",lw=.8))
        if d["shape"]=="circular":
            a=g["conductor_outer_diameter_mm"]/2;w=g["conductor_wall_mm"]
            ax.add_patch(Wedge((cx,cy),a*scale,0,360,width=w*scale,
                         facecolor=PALETTE[i] if not field else "none",edgecolor="white" if field else "#785A30",lw=.7))
        else:
            for poly,_ in d["profiles"]:
                ax.add_patch(Polygon([(cx+x*scale,cy+y*scale) for x,y in poly],closed=True,
                             facecolor=PALETTE[i] if not field else "none",edgecolor="white" if field else "#785A30",lw=.7))
        if not detail and not field:ax.text(cx,cy+r*.48,PHASES[i],ha="center",va="center",fontsize=9,fontweight="bold")
    ax.set_aspect("equal",adjustable="box")

def geometry_figure(g,d,ret=None):
    fig,ax=plt.subplots(1,2,figsize=(8,3.8),gridspec_kw={"width_ratios":[1.45,1]})
    centers=d["centers"];r=d["r"]
    add_geometry(ax[0],g,d,centers)
    xs=[x for x,y in centers];ys=[y for x,y in centers]
    if ret:
        x,y=ret["center_mm"];a=ret["radius_mm"]
        ax[0].add_patch(Circle((x,y),a,facecolor="#8F79AC",edgecolor="#263C4C",lw=.8))
        ax[0].annotate("G",(x,y),xytext=(8,8),textcoords="offset points",fontsize=9)
        xs.extend([x-a,x+a]);ys.extend([y-a,y+a])
    ax[0].set_xlim(min(xs)-1.12*r,max(xs)+1.12*r)
    ax[0].set_ylim(min(ys)-1.12*r,max(ys)+1.12*r)
    ax[0].set(title="Расположение фаз",xlabel="x, мм",ylabel="y, мм")
    add_geometry(ax[1],g,d,[(0.,0.)],detail=True)
    ax[1].set(xlim=(-1.18*r,1.18*r),ylim=(-1.15*r,1.48*r),title="Сечение одной фазы",xlabel="мм",ylabel="мм")
    y=1.23*r
    ax[1].annotate("",xy=(r,y),xytext=(-r,y),arrowprops=dict(arrowstyle="<->",color="#263C4C",lw=.9))
    ax[1].plot([-r,-r],[0,y],lw=.6,color="#8A9DA9");ax[1].plot([r,r],[0,y],lw=.6,color="#8A9DA9")
    ax[1].text(0,y+.045*r,"Ø "+num(2*r,2)+" мм",ha="center",va="bottom",fontsize=8)
    for a in ax:a.grid(alpha=.12);a.tick_params(labelsize=7)
    fig.tight_layout(pad=1.2)
    return figure(fig,93)

def field_figure(f,g,d,ret=None,max_height_mm=115):
    v=np.asarray(f["values"]).reshape(f["ny"],f["nx"])*1000
    x=np.linspace(f["bounds_m"][0],f["bounds_m"][2],f["nx"])
    y=np.linspace(f["bounds_m"][1],f["bounds_m"][3],f["ny"])
    fig,ax=plt.subplots(figsize=(8,4.2))
    positive=v[v>0]
    use_log=bool(positive.size and positive.max()>positive.min()*100)
    z=np.ma.masked_where(v<=0,v) if use_log else v
    norm=LogNorm(vmin=float(positive.min()),vmax=float(positive.max())) if use_log else None
    im=ax.pcolormesh(x,y,z,shading="nearest",cmap="viridis",norm=norm)
    add_geometry(ax,g,d,d["centers"],field=True)
    if ret:
        xg,yg=ret["center_mm"]
        ax.add_patch(Circle((xg/1000,yg/1000),ret["radius_mm"]/1000,facecolor="none",edgecolor="white",lw=1))
        ax.annotate("G",(xg/1000,yg/1000),xytext=(6,6),textcoords="offset points",color="white",fontsize=8)
    ax.set(xlim=(x[0],x[-1]),ylim=(y[0],y[-1]),xlabel="x, м",ylabel="y, м")
    c=fig.colorbar(im,ax=ax,shrink=.82);c.set_label("B RMS, мТл"+(" (лог. шкала)" if use_log else ""))
    fig.tight_layout()
    return figure(fig,max_height_mm)

def loss_figure(rows,key):
    fig,ax=plt.subplots(figsize=(7.1,2.4))
    x=np.arange(3);w=.30
    for i,(k,label,color) in enumerate((("main","Проводник","#B47835"),("shell","Оболочка","#54798F"))):
        vals=[next(r[key] for r in rows if r["phase"]==p and r["region"]==k) for p in PHASES]
        ax.bar(x+(i-.5)*w,vals,width=w,color=color,label=label)
    ax.set(xticks=x,xticklabels=list(PHASES),ylabel="Вт/м");ax.grid(axis="y",alpha=.2);ax.legend(loc="best",fontsize=8)
    fig.tight_layout();return figure(fig,56)

def shell_scheme(mode):
    require(mode in ("bonded","isolated"),"Unknown shell scheme")
    w=float(WIDTH);d=Drawing(w,90)
    left,right=65,w-45
    for i,y in enumerate((70,46,22)):
        d.add(String(12,y-3,"ABC"[i],fontName="IPB-Bold",fontSize=10,fillColor=NAVY))
        d.add(Line(left,y,right,y,strokeColor=colors.HexColor(PALETTE[i]),strokeWidth=2))
        for x in (left,right):d.add(Rect(x-2,y-2,4,4,strokeColor=NAVY,fillColor=NAVY))
    if mode=="bonded":
        for x in (left,right):d.add(Line(x,22,x,70,strokeColor=NAVY,strokeWidth=1.2))
    d.add(String(left,4,"Начало",fontName="IPB",fontSize=8,fillColor=GRAY))
    d.add(String(right-32,4,"Конец",fontName="IPB",fontSize=8,fillColor=GRAY))
    return d

LABELS={
"rho20_ohm_m":"Проводник: удельное сопротивление при 20 °C, Ом·м",
"alpha_per_K":"Проводник: температурный коэффициент сопротивления, 1/К",
"shell_rho20_ohm_m":"Оболочка: удельное сопротивление при 20 °C, Ом·м",
"shell_alpha_per_K":"Оболочка: температурный коэффициент сопротивления, 1/К",
"conductor_density_kg_m3":"Плотность проводника, кг/м³",
"shell_density_kg_m3":"Плотность оболочки, кг/м³",
"conductor_C":"Температура проводника, °C",
"shell_C":"Температура оболочки, °C",
"phase_temperatures_C":"Температуры областей по фазам",
"mesh_mm":"Номинальный шаг сетки металла, мм",
"outer_radius_mm":"Радиус внешней границы, мм",
"software":"Решатель",
"air_mesh_mm":"Шаг сетки воздуха, мм",
"heat_air_mesh_mm":"Шаг сетки воздуха тепловой задачи, мм",
"ambient_C":"Температура наружного воздуха, °C",
"h_gap_W_m2K":"Коэффициент теплоотдачи зазора, Вт/(м²·К)",
"h_out_W_m2K":"Наружная теплоотдача, Вт/(м²·К)",
"eps_conductor":"Степень черноты проводника",
"eps_shell_inner":"Степень черноты внутренней поверхности оболочки",
"eps_shell":"Степень черноты наружной поверхности оболочки",
"eps_shell_outer":"Степень черноты наружной поверхности оболочки",
"temperature_tolerance_C":"Допуск согласования температур, °C",
"temperature_tolerance_K":"Допуск согласования температур, К",
"loss_relative_tolerance":"Относительный допуск потерь",
"loss_reference_floor_W_per_m":"Нижняя нормировка потерь, Вт/м",
"gap_relative_tolerance":"Относительный допуск теплопроводности зазора",
"relaxation":"Коэффициент релаксации",
"max_iterations":"Предельное число итераций",
"convection_model":"Модель конвекции",
"gap_model":"Модель теплообмена зазора",
"gap_k_W_mK":"Эффективная теплопроводность зазора, Вт/(м·К)",
"cavity_k_W_mK":"Теплопроводность воздуха внутри проводника, Вт/(м·К)",
"conductor_k_W_mK":"Теплопроводность проводника, Вт/(м·К)",
"shell_k_W_mK":"Теплопроводность оболочки, Вт/(м·К)",
"solar_irradiance_W_m2":"Солнечное облучение, Вт/м²",
"solar_absorptivity":"Коэффициент поглощения солнечного излучения",
"solar_area_model":"Модель облучаемой поверхности",
"pressure_factor":"Относительное давление",
"pressure_atm":"Давление воздуха, атм",
"heat_field_export":"Экспорт распределённых потерь",
}
ENUM={"effective_k":"заданная эффективная теплопроводность",
      "agrawal_circular":"корреляция Агравала для круглого зазора",
      "agrawal_natural":"естественная конвекция по Агравалу",
      "fixed_h":"заданные коэффициенты теплоотдачи",
      "agrawal_half_circumference":"половина окружности по Агравалу",
      "steady_coupled":"связанный стационарный нагрев"}

def parameter_rows(obj):
    out=[]
    for k,v in obj.items():
        if isinstance(v,dict):
            for sub,child in v.items():
                if isinstance(child,dict):
                    out.extend((LABELS.get(k,k)+" / "+sub+" / "+LABELS.get(n,n),value(x)) for n,x in child.items())
                else:out.append((LABELS.get(k,k)+" / "+sub,value(child)))
        elif isinstance(v,list):out.append((LABELS.get(k,k),json.dumps(v,ensure_ascii=False)))
        else:out.append((LABELS.get(k,k),ENUM.get(v,value(v)) if isinstance(v,str) else value(v)))
    return out

def render_report(data,source,source_path,out,run,case,generator_sha,*,image_dir=None):
    fonts();S=styles()
    j=data["job"];g=j["geometry"];d=geometry_data(g);e=j["electrical"]
    r=data["rows"];key=data["loss_key"];t=data["thermal"];dist=data["kind"]=="distributed"
    total=sum(x[key] for x in r)
    masses=mass_per_m(j["materials"],d["main_area"],d["shell_area"])
    ident=str(run)+(" / "+case if case else "")
    local=data["provenance"].get("local",False)
    attempt=None if local else aa.source_attempt(data["provenance"])
    run_url=None if local else publication_url(data["provenance"],run)
    image_dir=source.parent if image_dir is None else image_dir
    story=[]
    def p(s,kind="p"):story.append(para(s,S[kind]))
    section_no=0;figure_no=0
    def heading(s):
        nonlocal section_no
        section_no+=1
        p(str(section_no)+". "+re.sub(r"^\d+\.\s*","",s),"h")
    def sub(s):p(s,"sub")
    def tab(head,rows,widths=None):story.append(table(head,rows,S,widths));story.append(Spacer(1,5))
    def pair(rows):story.append(pairs(rows,S));story.append(Spacer(1,5))
    def page():story.append(PageBreak())
    def pic(im,caption):
        nonlocal figure_no
        figure_no+=1
        caption="Рис. "+str(figure_no)+". "+re.sub(r"^Рис\.\s*\d+\.\s*","",caption)
        story.append(KeepTogether([im,para(caption,S["small"])]))
    def space_for(h):story.append(CondPageBreak(h*mm))
    def link(label,url):
        story.append(Paragraph('<link href="'+escape(url,{"\"":"&quot;"})+'" color="#235F80">'+escape(label)+'</link>',S["p"]))
    form="четыре Г-образных профиля" if d["shape"]=="four_angles" else "круглый полый проводник"
    mode="идеальное соединение оболочек на двух концах" if e["mode"]=="bonded" else "электрически изолированные оболочки"
    fault=bool(j.get("fault_case") or e.get("fault_phasors_rms_A"))
    scope=("Распределённый связанный нагрев" if dist else "Связанный сосредоточенный нагрев" if t else
           "Гармонический расчёт аварийного сечения" if fault else "Номинальный гармонический расчёт")
    p("IPB Studio","sub");p("Расчётный отчёт","title");p(scope,"h")
    p("Расчёт "+ident+" • исследовательская модель трёхфазного токопровода")
    if data["provenance"].get("created_at"):p("Время исходного запуска: "+data["provenance"]["created_at"],"small")
    p("Сформирован из сохранённого проверенного результата. Изменения текущей конструкции в редакторе не влияют на этот документ.")
    summary=[("Тип проводника",form),("Электрическая схема",mode),
             ("Ток, А RMS"+(" (максимальный фазный)" if fault else ""),num(e["phase_current_rms_A"],2)),
             ("Частота, Гц",num(e["frequency_hz"],2)),
             ("Суммарные электрические потери, Вт/м",num(total)),
             ("Из них в проводниках, Вт/м",num(sum(x[key] for x in r if x["region"]=="main"))),
             ("Из них в оболочках, Вт/м",num(sum(x[key] for x in r if x["region"]=="shell")))]
    if masses["total"] is not None:summary.append(("Погонная масса металла трёх фаз, кг/м",num(masses["total"])))
    if dist:
        summary.extend([("Максимум температуры проводника по полю, °C",num(max(x["max_C"] for x in r if x["region"]=="main"))),
                        ("Максимум температуры оболочки по полю, °C",num(max(x["max_C"] for x in r if x["region"]=="shell"))),
                        ("Число итераций согласования",str(len(t["history"])))])
    elif t:
        summary.extend([("Наибольшая из узловых температур проводников, °C",num(max(v["conductor_C"] for v in t["final_temperatures_C"].values()))),
                        ("Наибольшая из узловых температур оболочек, °C",num(max(v["shell_C"] for v in t["final_temperatures_C"].values()))),
                        ("Число итераций согласования",str(t["iterations"]))])
    else:summary.append(("Нагрев","не рассчитывался; температуры заданы"))
    if data["peak"]:summary.append(("Максимум B среди сохранённых точек, мТл",num(1000*data["peak"]["B_T"])))
    pair(summary)
    sub("Статус и область применения")
    p(("Локальный результат повторно проверен по исходным численным данным." if local else "Численные результаты опубликованы после проверок расчётного тракта.")+" Это не заключение о соответствии нормативам, не подтверждение допустимого тока и не проверка механической стойкости. Предельные требования в данном расчёте не заданы.")
    if not local:link("Первичный запуск GitHub Actions № "+str(run),run_url)
    page()
    heading("1. Геометрия и материалы")
    pic(geometry_figure(g,d),"Рис. 1. Масштабная схема поперечного сечения, построенная из исходных размеров. Не рабочий чертёж по ЕСКД.")
    dim=[("Наружный диаметр оболочки, мм",num(2*d["r"])),("Толщина стенки оболочки, мм",num(d["t"]))]
    if d["shape"]=="circular":
        dim.extend([("Наружный диаметр проводника, мм",num(g["conductor_outer_diameter_mm"])),
                    ("Толщина проводника, мм",num(g["conductor_wall_mm"]))])
    else:
        dim.extend((label,num(g[k])) for k,label in (
            ("conductor_width_mm","Ширина сборки, мм"),("conductor_height_mm","Высота сборки, мм"),
            ("conductor_profile_thickness_mm","Толщина уголка, мм"),("conductor_gap_x_mm","Зазор по x, мм"),
            ("conductor_gap_y_mm","Зазор по y, мм")))
    dim.extend([("Минимальный радиальный зазор, мм",num(d["gap"])),("Минимальный зазор между оболочками, мм",num(d["min_sep"])),
                ("Геометрическая площадь металла проводника одной фазы, мм²",num(d["main_area"])),
                ("Геометрическая площадь металла оболочки одной фазы, мм²",num(d["shell_area"])),
                ("Объём металла трёх фаз на 1 м длины, м³/м",num(3*(d["main_area"]+d["shell_area"])*1e-6,7))])
    pair(dim)
    story.append(phase_center_table(d["centers"],S))
    sub("Ведомость металла на метр длины (три фазы)")
    tab(["Элемент","Объём, м³/м","Масса, кг/м"],[
        ["Проводники",num(3*d["main_area"]*1e-6,7),num(masses["main"])],
        ["Оболочки",num(3*d["shell_area"]*1e-6,7),num(masses["shell"])],
        ["Итого",num(3*(d["main_area"]+d["shell_area"])*1e-6,7),num(masses["total"])]])
    p("Масса рассчитана по геометрическим площадям и указанным пользователем плотностям; без плотности масса соответствующего элемента неизвестна. Длина отображения не используется для пересчёта потерь и сил на весь участок.","small")
    page()
    heading("2. Электрическая постановка и исходные условия")
    pic(shell_scheme(e["mode"]),"Рис. 2. Идеализированная продольная схема трёх оболочек (без реальных торцевых сопротивлений и грунта).")
    p("Соединение: "+mode+". "+("Общий суммарный ток трёх оболочек равен нулю." if e["mode"]=="bonded" else "Суммарный продольный ток каждой оболочки равен нулю; локальные вихревые токи сохраняются."))
    ph=e.get("fault_phasors_rms_A") or [dict(re=e["phase_current_rms_A"]*math.cos(a),im=e["phase_current_rms_A"]*math.sin(a)) for a in (0,-2*math.pi/3,2*math.pi/3)]
    tab(["Заданный фазный ток","Re, А RMS","Im, А RMS"],[[a,num(v["re"]),num(v["im"])] for a,v in zip(PHASES,ph)])
    if fault:
        p("Аварийные фазоры заданы в архиве. Этот расчёт описывает гармонический режим сечения, не переходный процесс КЗ.")
        if j.get("fault_case"):pair(parameter_rows(j["fault_case"]))
    p("Плоская гармоническая магнитная задача FEMM, глубина 1 м; токи в полевом решателе задаются амплитудными комплексами. В таблицах результирующий ток представлен в действующих значениях. Внешняя граница магнитного векторного потенциала A = 0. Электропроводность обновляется по температуре металлических областей.","small")
    sub("Исходные электрические свойства и температуры")
    pair(parameter_rows(data["requested"]["materials"]))
    p("Электрический закон оболочки "+("задан независимо." if "shell_rho20_ohm_m" in j["materials"] else "совпадает с законом проводника по контракту исходных данных."),"small")
    if j["materials"]!=data["requested"]["materials"]:
        sub("Параметры материала последнего вызова FEMM");pair(parameter_rows(j["materials"]))
    sub("Параметры численного решателя")
    pair(parameter_rows(j["solver"]))
    space_for(76)
    heading("3. Электрические потери")
    if dist:
        tab(["Фаза / область","Площадь по сетке, мм²","Потери FEMM, Вт/м","Переданные потери, Вт/м"],
            [[x["phase"]+" / "+("проводник" if x["region"]=="main" else "оболочка"),num(x["area_mm2"]),
              num(x["FEMM_loss_W_per_m"]),num(x[key])] for x in r])
    else:
        tab(["Фаза / область","Площадь по сетке, мм²","Ток, А RMS","Потери, Вт/м"],
            [[x["phase"]+" / "+("проводник" if x["region"]=="main" else "оболочка"),num(x["area_mm2"]),
              num(math.hypot(x["I_re_peak_A"],x["I_im_peak_A"])/math.sqrt(2)),num(x[key])] for x in r])
    p("Суммарные потери: "+num(total)+" Вт/м.")
    pic(loss_figure(r,key),"Рис. 3. Погонные потери по фазам и областям из сохранённого результата.")
    if data["circuits"]:
        sub("Комплексные параметры цепей FEMM")
        rows=[]
        for c in data["circuits"]:
            rows.append([c["circuit"],num(math.hypot(c["I_re_peak_A"],c["I_im_peak_A"])/math.sqrt(2)),
                         num(c["V_re_V"]),num(c["V_im_V"])])
        tab(["Цепь","Ток, А RMS","Re V, В","Im V, В"],rows)
        p("V — комплексные значения из архива FEMM для расчётного сечения. Не падение напряжения всей линии.","small")
    elif not dist:p("Комплексные параметры цепей не сохранены в данном архиве.","small")
    if data["field"]:
        page();heading("4. Магнитное поле")
        pic(field_figure(data["field"],g,d),"Рис. 4. Карта действующего модуля магнитной индукции по фактической сетке выборки FEMM; контуры соответствуют исходной геометрии.")
        f=data["field"];q=data["peak"]
        pair([("Размер массива поля",str(f["nx"])+" × "+str(f["ny"])),
              ("Область выборки x, м",num(f["bounds_m"][0])+" … "+num(f["bounds_m"][2])),
              ("Область выборки y, м",num(f["bounds_m"][1])+" … "+num(f["bounds_m"][3])),
              ("Максимум среди узлов, мТл",num(1000*q["B_T"])),
              ("Координаты точки максимума, м",num(q["x_m"])+"; "+num(q["y_m"]))])
        p("Это максимум среди сохранённых точек, не непрерывный максимум поля. Выборка не подтверждает выполнение нормативных ограничений внешнего поля. Координаты отсчитываются от начала расчётной системы.","small")
    else:p("Магнитное поле и плотность тока не сохранены в данной тепловой публикации. Подмена полями других запусков не выполняется.")
    if data["forces"]:
        force_start=len(story)
        heading("5. Электромагнитные силы")
        rows=[]
        for x in sorted(data["forces"],key=lambda x:(x["phase"],x["region"]!="main")):
            rows.append([x["phase"]+" / "+("проводник" if x["region"]=="main" else "оболочка"),
                 num(x["Fx_dc_N_per_m"]),num(x["Fy_dc_N_per_m"]),
                 num(x["Fx_2f_re_N_per_m"]),num(x["Fx_2f_im_N_per_m"]),
                 num(x["Fy_2f_re_N_per_m"]),num(x["Fy_2f_im_N_per_m"])])
        tab(["Область","Fx ср.","Fy ср.","Re Fx 2f","Im Fx 2f","Re Fy 2f","Im Fy 2f"],rows,
            [WIDTH*.22]+[WIDTH*.13]*6)
        p("Все значения в Н/м. Средние и комплексные составляющие удвоенной частоты получены интегрированием силы Лоренца в FEMM. Это не механические напряжения, не расчёт прочности и не пиковое усилие переходного КЗ.","small")
        p("Распределённые эпюры не включаются в отчёт, если они не принадлежат именно этому расчёту.","small")
        story[force_start:]=[KeepTogether(story[force_start:])]
    elif not dist:p("Интегралы сил не сохранены в данном архиве.")
    if t:
        space_for(66);heading("6. Тепловая постановка")
        pair(parameter_rows(t["settings"]))
        if dist:
            p("Распределённые потери Джоуля перенесены в сетку теплопроводности P1. Лучистый обмен внутри оболочки рассчитан по фактическим контурам, конвективный обмен заменён эффективной теплопроводностью зазора (или корреляцией для круга). Внешний теплообмен каждой оболочки независим.")
            p("Электропроводность каждой металлической области уточняется по её средней температуре; поэлементная температурная зависимость электропроводности не решается.")
            space_for(145);heading("7. Температурное поле")
            pic(raster(image_dir/"temperature.png",105),"Рис. 5. Архивная карта конечной итерации. Надпись fixed FEMM losses относится к источникам отдельного решения теплопроводности, а не ко всей связанной серии.")
            tab(["Фаза / область","Мин., °C","Средн., °C","Макс., °C","Перепад, К"],
                [[x["phase"]+" / "+("проводник" if x["region"]=="main" else "оболочка"),
                   num(x["min_C"]),num(x["mean_C"]),num(x["max_C"]),num(x["span_K"])] for x in r])
            pic(raster(image_dir/"metal-detail.png",73),"Рис. 6. Архивные локальные перепады в металле (отдельные шкалы).")
            space_for(75);heading("8. Баланс и согласование моделей")
            h=t["history"][-1]
            tab(["Фаза","Вход, Вт/м","Конвекция, Вт/м","Излучение, Вт/м","Отн. невязка"],
                [[v["phase"],num(v["source_W_per_m"]),num(v["outer_convection_W_per_m"]),
                  num(v["outer_radiation_W_per_m"]),num(v["relative_residual"])] for v in h["phase_heat_balance"]])
            pair([("Узлы тепловой сетки",str(h["mesh"]["nodes"])),("Треугольники",str(h["mesh"]["triangles"])),
                  ("Последняя невязка температур, К",num(h["temperature_residual_K"])),
                  ("Последнее относительное изменение потерь",num(h["loss_relative_change"])),
                  ("Макс. невязка повторного решения поля, К",num(data["provenance"]["final_field_replay_max_K"])),
                  ("Макс. относительное расхождение передачи потерь",num(max(x["loss_mapping_relative_error"] for x in r)))])
            tab(["Шаг","Потери, Вт/м","Невязка T, К","Отн. изменение P"],
                [[str(x["iteration"]),num(x["total_loss_W_per_m"]),num(x["temperature_residual_K"]),num(x["loss_relative_change"])] for x in t["history"]])
        else:
            p("Сосредоточенная модель: по два температурных узла на фазу. Тепловые балансы и электромагнитные потери согласуются итерационно. Локальные максимумы температур и карты течения не рассчитываются.")
            space_for(75);heading("7. Результаты нагрева и тепловой баланс")
            tab(["Фаза","Проводник, °C","Оболочка, °C"],
                [[ph,num(v["conductor_C"]),num(v["shell_C"])] for ph,v in t["final_temperatures_C"].items()])
            h=t["history"][-1];b=h.get("heat_balance_by_phase")
            if b:
                tab(["Фаза","Солнце, Вт/м","Зазор конв.","Зазор изл.","Наруж. конв.","Наруж. изл."],
                    [[ph,num(v["solar_gain_W_per_m"]),num(v["gap_convection_W_per_m"]),
                      num(v["gap_radiation_W_per_m"]),num(v["outer_convection_W_per_m"]),
                      num(v["outer_radiation_W_per_m"])] for ph,v in b.items()])
            pair([("Последняя невязка температур, °C",num(t["max_temperature_residual_C"])),
                  ("Последнее относительное изменение потерь",num(t["max_loss_relative_change"])),
                  ("Макс. невязка теплового баланса, Вт/м",num(t["max_energy_residual_W_per_m"]))])
            tab(["Шаг","Потери, Вт/м","Невязка T, °C","Отн. изменение P"],
                [[str(x["iteration"]),num(x["total_loss_W_per_m"]),num(x["max_temperature_residual_C"]),
                  num(x["max_loss_relative_change"])] for x in t["history"]])
    space_for(90);heading("Заключение и воспроизводимость")
    p("Получены характеристики заданного сечения при сохранённых исходных условиях. Суммарные потери "+num(total)+" Вт/м. "+("Связанный температурный расчёт сошёлся по сохранённым критериям." if t else "Температуры являются входными данными, а не результатами решения тепловой задачи."))
    sub("Границы применимости")
    p("Двумерная модель прямого участка; отсутствуют локальные трёхмерные эффекты торцов, опор и соединений. Нет проверки изоляции, механической прочности и соответствия нормативным требованиям. Приведённые десятичные знаки не являются оценкой численной погрешности.")
    if dist:p("Нет сопряжённого CFD, солнечного нагрева, взаимного наружного излучения и продольной теплопередачи. Сходимость итераций не доказывает сеточную сходимость или экспериментальную точность.")
    elif t:p("Коэффициенты теплоотдачи и излучательные способности — входные параметры/корреляции, не измерения данного изделия. Сосредоточенные температуры не являются локальными максимумами.")
    if fault:p("Нет апериодической составляющей, изменения токов во времени, защиты или расчёта термомеханической стойкости при КЗ.")
    sub("Идентификация исходного результата")
    pair([("Идентификатор запуска",ident),("Схема отчёта",FORMAT_VERSION),
          *([("Попытка исходного запуска",str(attempt))] if attempt is not None else []),
          ("Коммит расчётного кода",data["provenance"].get("source_commit_sha","не записан в архиве")),
          ("Коммит генератора отчёта",generator_sha or "локальная сборка"),
          ("SHA256 исходного JSON",digest(source))])
    if local:
        pair([("SHA256 исходного задания",data["provenance"]["request_sha256"]),("Состояние исходного кода при расчёте",data["provenance"]["source_tree_state"]),("Состояние кода генератора",data["provenance"]["generator_tree_state"])])
        p("Локальная рабочая папка: request.json, manifest.json, "+source_path+". Публичный запуск GitHub Actions не назначен. Сырые файлы находятся в payload.","small")
    else:
        link("Исходный JSON: "+source_path,SITE+source_path)
        link("Журнал и расчётные артефакты GitHub Actions",run_url)
    sources_start=len(story)
    sub("Источники методик")
    docref=generator_sha or "main"
    link("Описание расчётного комплекса",REPO+"/blob/"+docref+"/docs/current-capabilities.md")
    link("Документация FEMM 4.2", "https://www.femm.info/wiki/Documentation")
    if dist:link("Контракт распределённого связанного нагрева",REPO+"/blob/"+docref+"/docs/distributed-thermal.md")
    elif t:link("Методика сосредоточенного связанного нагрева",REPO+"/blob/"+docref+"/docs/electrothermal.md")
    link("Сравнительная постановка по Агравалу, пример 31.1",SITE+"studies/agrawal/reference.html")
    p("Ссылки приведены как описание методик и исследований, а не как нормативное заключение. Автоматическая проверка ГОСТ/IEC в этой версии отчёта не реализована. Точный машинный контракт, поля и численные данные находятся в исходном JSON и артефактах запуска.","small")
    story[sources_start:]=[KeepTogether(story[sources_start:])]
    out.parent.mkdir(parents=True,exist_ok=True)
    doc=SimpleDocTemplate(str(out),pagesize=A4,leftMargin=16*mm,rightMargin=16*mm,
        topMargin=19*mm,bottomMargin=18*mm,title="IPB Studio — Расчёт "+ident,
        author="IPB Studio",subject=scope)
    def footer(canvas,doc):
        canvas.saveState()
        canvas.setStrokeColor(colors.HexColor("#B4C7D3"));canvas.line(16*mm,282*mm,194*mm,282*mm)
        canvas.setFillColor(NAVY);canvas.setFont("IPB",8);canvas.drawString(16*mm,285*mm,"IPB STUDIO  |  РАСЧЁТНЫЙ ОТЧЁТ")
        canvas.setStrokeColor(colors.HexColor("#B4C7D3"));canvas.line(16*mm,14*mm,194*mm,14*mm)
        canvas.setFont("IPB",8);canvas.setFillColor(GRAY);canvas.drawString(16*mm,10*mm,"Расчёт "+ident)
        canvas.drawRightString(194*mm,10*mm,str(doc.page));canvas.restoreState()
    doc.build(story,onFirstPage=footer,onLaterPages=footer,canvasmaker=DeterministicCanvas)

def build(root,out,generator_sha=None,only=None):
    root=root.resolve();out=out.resolve()
    require(not generator_sha or re.fullmatch(r"[a-f0-9]{40}",generator_sha),"Invalid generator SHA")
    records=[];seen=set()
    ix=read(root/"results/index.json")
    require(ix["schema"]=="ipb-results-index-v1","Invalid FEMM index")
    for entry in ix["runs"]:
        run=entry["run_id"]
        require(type(run) is int and run>0 and entry["path"]==f"results/run-{run}.json","Unsafe FEMM index path")
        relative=entry["path"];source=root/relative;target=f"femm/run-{run}.pdf"
        require(target not in seen,"Duplicate FEMM report");seen.add(target)
        if only and target not in only:continue
        d=prepare_femm(read(source),entry)
        render_report(d,source,relative,out/target,run,None,generator_sha)
        record=dict(kind="femm",run_id=run,path=target,source=relative,source_sha256=digest(source),
                    pdf_sha256=digest(out/target),total_loss_W_per_m=sum(x[d["loss_key"]] for x in d["rows"]))
        if exact_provenance(entry):
            record.update(source_provenance_version=2,source_commit_sha=entry["source_commit_sha"],
                          run_attempt=entry["run_attempt"])
        records.append(record)
        print("PDF",target,flush=True)
    base=root/"studies/distributed-thermal"
    if (base/"index.json").exists():
        ix=read(base/"index.json")
        require(ix["schema"]=="ipb-distributed-thermal-index-v1","Invalid thermal index")
        for entry in ix["entries"]:
            run,case=entry["run_id"],entry["case"]
            require(type(run) is int and run>0 and isinstance(case,str) and re.fullmatch(r"[a-z0-9-]{1,80}",case),"Unsafe thermal index")
            ident=aa.validate_entry_identity(entry)
            target="thermal/"+ident+".pdf"
            require(target not in seen,"Duplicate thermal report");seen.add(target)
            if only and target not in only:continue
            relative="studies/distributed-thermal/"+entry["path"];source=root/relative
            d=read_distributed(base,entry)
            render_report(d,source,relative,out/target,run,case,generator_sha)
            records.append(dict(kind="distributed",run_id=run,case=case,path=target,source=relative,source_sha256=digest(source),
                                pdf_sha256=digest(out/target),total_loss_W_per_m=sum(x[d["loss_key"]] for x in d["rows"])))
            print("PDF",target,flush=True)
    base=root/"studies/networks"
    if (base/"index.json").exists():
        from publish_network import check_index,read_publication
        from report_network_pdf import render as render_network
        for e in check_index(read(base/"index.json")):
            target="network/"+e["id"]+".pdf"
            require(target not in seen,"Duplicate network report");seen.add(target)
            if only and target not in only:continue
            relative="studies/networks/"+e["path"];source=root/relative
            result,raws=read_publication(base,e)
            render_network(e,result,raws,source,relative,out/target,generator_sha)
            records.append(dict(kind="network",run_id=e["run_id"],case=e["case"],path=target,source=relative,source_sha256=digest(source),
                                pdf_sha256=digest(out/target),total_losses_W=result["checks"]["total_losses_W"]))
            print("PDF",target,flush=True)
    require(records and (not only or {x["path"] for x in records}==set(only)),"No matching report records")
    manifest=dict(schema="ipb-report-index-v1",generator_sha=generator_sha,entries=records)
    out.mkdir(parents=True,exist_ok=True)
    (out/"index.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print("Reports generated:",len(records),flush=True)
    return manifest

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--root",type=Path,default=Path(__file__).resolve().parents[1])
    p.add_argument("--out",type=Path,required=True);p.add_argument("--generator-sha");p.add_argument("--only",action="append")
    a=p.parse_args();build(a.root,a.out,a.generator_sha,a.only)
