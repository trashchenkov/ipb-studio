"""PDF of an exact verified longitudinal network and all direct field sections."""
import math
from pathlib import Path
import numpy as np
import matplotlib.pyplot as plt
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate,Spacer,PageBreak,CondPageBreak,KeepTogether,Paragraph
from reportlab.graphics.shapes import Drawing,Line,Circle,String
from xml.sax.saxutils import escape
import report_pdf as p
import archive_attempts as aa
from report_determinism import DeterministicCanvas

def scheme(L,R,G):
    ret=G is not None;n=len(L);N=4 if ret else 3
    d=Drawing(p.WIDTH,137 if ret else 112)
    left,right=43,p.WIDTH-38
    pos=lambda k:left+(right-left)*k/n
    y=lambda i:92+22*(N-3)-22*i
    palette=[colors.HexColor(c) for c in p.PALETTE+["#8F79AC"]]
    for i in range(N):
        d.add(String(12,y(i)-4,"ABCG"[i],fontName="IPB-Bold",fontSize=9,fillColor=palette[i]))
        d.add(Line(left,y(i),right,y(i),strokeColor=palette[i],strokeWidth=2))
    for k in range(n+1):
        x=pos(k);d.add(String(x-5,y(0)+12,"У"+str(k),fontName="IPB",fontSize=8,fillColor=p.NAVY))
        d.add(Circle(x,19,3,fillColor=p.NAVY,strokeColor=p.NAVY))
        for i in range(N):
            ln=Line(x+(i-1)*3,y(i),x,19,strokeWidth=.75,strokeColor=palette[i])
            if i==3 and G[k] is None:ln.strokeDashArray=[3,3]
            d.add(ln)
        if k<n:d.add(String((x+pos(k+1))/2-14,4,p.num(L[k],2)+" м",fontName="IPB",fontSize=8,fillColor=p.GRAY))
    return d

def loss_plot(result):
    sections=result["sections"]
    fig,ax=plt.subplots(figsize=(7.5,2.7));x=np.arange(len(sections));bottom=np.zeros(len(sections))
    for key,label,color in (("main","Проводники","#B47835"),("shell","Оболочки","#54798F"),("return","Шина G","#8F79AC")):
        v=np.array([s["losses_W_per_m"].get(key,0) for s in sections])
        if key=="return" and not any("return" in s["losses_W_per_m"] for s in sections):continue
        ax.bar(x,v,bottom=bottom,color=color,label=label);bottom+=v
    ax.set(xticks=x,xticklabels=[str(s["index"]) for s in sections],xlabel="Участок",ylabel="Вт/м");ax.legend(fontsize=8);ax.grid(axis="y",alpha=.2);fig.tight_layout()
    return p.figure(fig,65)

def render(e,r,raws,source,relative,out,sha):
    p.fonts();S=p.styles();story=[];req=r["requested_job"];j=req["electromagnetic_job"];g=j["geometry"];d=p.geometry_data(g)
    L,R=req["lengths_m"],req["links_microohm"];ret=req.get("return_path");G=req.get("return_links_microohm");c=r["checks"];isret=ret is not None
    local=e.get("local",False)
    attempt=None if local else aa.source_attempt(e)
    ident=e["local_id"] if local else f"{e['run_id']}"+(f" / попытка {attempt}" if attempt is not None else "")+f" / {e['case']}"
    run_url=None if local else p.REPO+"/actions/runs/"+str(e["run_id"])+(f"/attempts/{attempt}" if attempt is not None else "")
    def text(s,k="p"):story.append(p.para(s,S[k]))
    def heading(s):text(s,"h")
    def table(h,rows,widths=None):story.append(p.table(h,rows,S,widths));story.append(Spacer(1,5))
    def pair(rows):story.append(p.pairs(rows,S));story.append(Spacer(1,5))
    def page():story.append(PageBreak())
    def space(h):story.append(CondPageBreak(h*mm))
    def pic(fig,caption):story.append(KeepTogether([fig,p.para(caption,S["small"])]))
    def link(label,url):story.append(Paragraph('<link href="'+escape(url,{"\"":"&quot;"})+'" color="#235F80">'+escape(label)+'</link>',S["p"]))
    def mag(z):return math.hypot(z["re"],z["im"])
    n=p.num
    text("IPB Studio","sub");text("Расчётный отчёт","title");heading("Продольная сеть оболочек"+(" с металлической шиной G" if isret else ""))
    text("Расчёт "+ident)
    if e.get("created_at"):text("Время исходного запуска: "+e["created_at"],"small")
    pair([("Число участков",str(len(L))),("Полная физическая длина, м",n(sum(L))),
          ("Фазный ток, А RMS",n(j["electrical"]["phase_current_rms_A"])),("Частота, Гц",n(j["electrical"]["frequency_hz"])),
          ("Потери металла, кВт",n(c["metal_losses_W"]/1000)),("Потери связей, кВт",n(c["link_losses_W"]/1000)),
          ("Полные потери, кВт",n(c["total_losses_W"]/1000)),("Мощность источников, кВт",n(c["main_source_power_W"]/1000)),
          ("Невязка полного баланса, Вт",n(c["complete_power_residual_W"],9))])
    text("Полевой отклик определён заново для указанной геометрии и заданных температур. Каждый участок решён непосредственно в FEMM, цепные балансы повторно проверены. Отчёт не является нормативным заключением о допустимости конструкции.")
    if not local:link("Исходный запуск GitHub Actions № "+str(e["run_id"])+(f" · попытка {attempt}" if attempt is not None else ""),run_url)
    else:text("Локальный результат: исходные данные и прямые FEMM-решения повторно проверены перед оформлением.","small")
    page();heading("1. Геометрия и материалы")
    pic(p.geometry_figure(g,d,ret),"Рис. 1. Масштабная схема сечения; размеры в мм. Шина G (если имеется) показана по фактическим координатам.")
    dims=[("Диаметр оболочки, мм",n(2*d["r"])),("Толщина оболочки, мм",n(d["t"])),
          ("Площадь проводника одной фазы, мм²",n(d["main_area"])),("Площадь оболочки одной фазы, мм²",n(d["shell_area"])),
          ("Минимальный радиальный зазор, мм",n(d["gap"])),("Зазор между оболочками, мм",n(d["min_sep"]))]
    if d["shape"]=="circular":dims.extend([("Диаметр проводника, мм",n(g["conductor_outer_diameter_mm"])),("Толщина проводника, мм",n(g["conductor_wall_mm"]))])
    else:dims.extend((label,n(g[k])) for k,label in (("conductor_width_mm","Ширина сборки, мм"),("conductor_height_mm","Высота сборки, мм"),("conductor_profile_thickness_mm","Толщина уголка, мм"),("conductor_gap_x_mm","Зазор x, мм"),("conductor_gap_y_mm","Зазор y, мм")))
    if ret:dims.extend([("Центр G, мм",n(ret["center_mm"][0])+"; "+n(ret["center_mm"][1])),("Диаметр G, мм",n(2*ret["radius_mm"]))])
    pair(dims)
    table(["Фаза","x центра, мм","y центра, мм"],[[ph,n(x),n(y)] for ph,(x,y) in zip("ABC",d["centers"])])
    space(70);text("Электрические свойства при заданной температуре","sub");pair(p.parameter_rows(j["materials"]))
    if ret:
        text("Возвратный проводник G","sub");pair([("Удельное сопротивление 20 °C, Ом·м",n(ret["rho20_ohm_m"])),("Температурный коэффициент, 1/К",n(ret["alpha_per_K"])),("Температура, °C",n(ret["temperature_C"])),("Площадь G, мм²",n(math.pi*ret["radius_mm"]**2))])
    page();heading("2. Электрическая постановка")
    pic(scheme(L,R,G),"Рис. 2. Условная продольная схема: У0…Уn — плавающие узлы связей. Длины подписаны, расстояния условны. Пунктир G — отсутствующая связь, шина непрерывна.")
    head=["Узел","R A, мкОм","R B","R C"]+(["R G"] if isret else [])
    table(head,[[str(i),*[n(v) for v in row],*([("разомкнут" if G[i] is None else n(G[i]))] if isret else [])] for i,row in enumerate(R)])
    text("Все участки имеют одинаковое сечение и заданные температуры. Для вычисления использовано "+str(len(r["basis"]))+" базовых FEMM-решений и "+str(len(L))+" прямых решений участков. Комплексные фазоры преобразованы из амплитуд FEMM в действующие значения.")
    pair(p.parameter_rows(j["solver"]))
    space(75);heading("3. Электрические потери и токи")
    table(["Участок","Длина, м","I A, А RMS","I B","I C"]+(["I G"] if isret else [])+["Потери, Вт/м"],
          [[s["index"],n(s["length_m"]),*[n(mag(v)) for v in s["currents_rms_A" if isret else "shell_current_rms_A"]],n(s["losses_W_per_m"]["total"])] for s in r["sections"]])
    pic(loss_plot(r),"Рис. 3. Погонные потери металла по участкам из прямых полевых решений.")
    losses=c["station_losses_W" if isret else "station_link_losses_W"]
    table(["Узел","P A, Вт","P B","P C"]+(["P G"] if isret else [])+["Сумма, Вт"],
          [[str(k),*[n(v) for v in row],n(sum(row))] for k,row in enumerate(losses)])
    text("Потери связей — I²R при найденных токах. Локальная температура контакта и его трёхмерное магнитное поле не определяются.")
    page();heading("4. Магнитное поле и электромагнитные силы")
    for k,(s,raw) in enumerate(zip(r["sections"],raws),1):
        if k>1:page()
        text("Участок "+str(k)+" · "+n(s["length_m"])+" м","sub")
        pic(p.field_figure(raw["field"],g,d,ret,max_height_mm=91),"Рис. "+str(3+k)+". B RMS по сохранённой выборке FEMM. Максимум среди точек: "+n(s["field_grid_peak_T"]*1000)+" мТл; не непрерывный максимум.")
        names={"main":"проводник","shell":"оболочка","return":"шина G"}
        table(["Область","Fx ср.","Fy ср.","Re Fx 2f","Im Fx 2f","Re Fy 2f","Im Fy 2f"],
              [[v["phase"]+" / "+names[v["region"]],*[n(v[key]) for key in ("Fx_dc_N_per_m","Fy_dc_N_per_m","Fx_2f_re_N_per_m","Fx_2f_im_N_per_m","Fy_2f_re_N_per_m","Fy_2f_im_N_per_m")]] for v in s["forces"]],
              [p.WIDTH*.22]+[p.WIDTH*.13]*6)
        text("Силы в Н/м: средняя и комплексная составляющие 2f. Поле и силы получены для этого участка, без подстановки данных других запусков.","small")
    page();heading("5. Заключение и воспроизводимость")
    model=r["model"];kvl=c["projected_kvl_relative"] if isret else max(c["section_loop_residual_relative"])
    checks=[("Взаимность импеданса, отн.",n(model["reciprocity_residual" if isret else "reciprocity_relative"],10)),
            ("Идеальная связь: расхождение токов, отн.",n(model["ideal_current_relative_error" if isret else "ideal_bonded_current_relative_error"],10)),
            ("Максимальная невязка KCL, А",n(c["max_kcl_residual_A"],10)),
            ("Невязка KVL, отн.",n(kvl,10)),
            ("Макс. ошибка петлевого напряжения, отн.",n(max(s["loop_voltage_relative_error"] for s in r["sections"]),10)),
            ("Невязка общего баланса, Вт",n(c["complete_power_residual_W"],10))]
    if isret:checks.extend([("Плавающая G: расхождение токов, отн.",n(model["floating_current_relative_error"],10)),("Невязка разомкнутых связей G, А",n(c["max_open_return_link_current_A"],10))])
    pair(checks)
    text("Сохранённые решения удовлетворили критериям численных проверок. Не моделируются грунт, станционная сетка заземления, замыкание на землю, шаговое/контактное напряжение, локальные поля торцов и контактный нагрев. Сетка и экспериментальная точность данной пользовательской постановки отдельно не установлены. Нормативные пределы не проверены.")
    pair([*([("Попытка исходного запуска",str(attempt))] if attempt is not None else []),
          ("Расчётный коммит",e["source_commit_sha"]),("Коммит генератора",sha or "локальная сборка"),("SHA256 исходного JSON",p.digest(source))])
    if local:
        pair([("SHA256 исходного задания",e["request_sha256"]),("Состояние исходного кода при расчёте",e["source_tree_state"]),("Состояние кода генератора",e["generator_tree_state"])])
        text("Локальная рабочая папка: request.json, manifest.json, "+relative+". Публичный запуск GitHub Actions не назначен.","small")
        for k,s in enumerate(r["sections"],1):text("Прямое решение участка "+str(k)+": payload/"+s["source"]+"; SHA256 "+s["source_sha256"],"small")
    else:
        link("Исходный результат",p.SITE+relative)
        for k,s in enumerate(r["sections"],1):link("Прямое полевое решение участка "+str(k)+" (JSON)",p.SITE+str(Path(relative).parent/f"section-{k:03d}.json").replace("\\","/"))
    link("Расчётная методика",p.REPO+"/blob/"+(sha or "main")+"/docs/"+("return-network.md" if isret else "shell-network.md"))
    if not local:link("Расчётные артефакты",run_url)
    out.parent.mkdir(parents=True,exist_ok=True)
    doc=SimpleDocTemplate(str(out),pagesize=A4,leftMargin=16*mm,rightMargin=16*mm,topMargin=19*mm,bottomMargin=18*mm,title="IPB Studio — сеть "+ident,author="IPB Studio")
    def footer(canvas,doc):
        canvas.saveState();canvas.setStrokeColor(colors.HexColor("#B4C7D3"));canvas.line(16*mm,282*mm,194*mm,282*mm);canvas.setFont("IPB",8);canvas.setFillColor(p.NAVY)
        canvas.drawString(16*mm,285*mm,"IPB STUDIO | ПРОДОЛЬНАЯ СЕТЬ");canvas.line(16*mm,14*mm,194*mm,14*mm);canvas.drawString(16*mm,10*mm,"Расчёт "+ident);canvas.drawRightString(194*mm,10*mm,str(doc.page));canvas.restoreState()
    doc.build(story,onFirstPage=footer,onLaterPages=footer,canvasmaker=DeterministicCanvas)
