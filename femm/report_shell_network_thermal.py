"""Local technical report for an independently replayed coupled shell network."""
import math
from pathlib import Path
import tempfile
import numpy as np
import matplotlib.pyplot as plt
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate,Spacer,PageBreak,KeepTogether
import report_pdf as p
from report_network_pdf import scheme
import thermal_field_study as tf
import geometry_study as gs

def convergence(history):
    fig,ax=plt.subplots(figsize=(7.4,2.4))
    x=[r["iteration"] for r in history]
    ax.semilogy(x,[max(1e-14,max(s["thermal"]["temperature_residual_K"] for s in r["sections"])) for r in history],
                marker="o",label="Макс. невязка температуры, К")
    for key,label in (("loss_relative_change","Изменение потерь металла"),("gap_k_relative_residual","Невязка k зазора")):
        y=[max((s["thermal"][key] for s in r["sections"] if s["thermal"][key] is not None),default=float("nan")) for r in history]
        ax.semilogy(x,[max(1e-14,v) if math.isfinite(v) else v for v in y],marker=".",label=label)
    y=[r["checks"]["contact_loss_relative_change"] for r in history]
    ax.semilogy(x,[float("nan") if v is None else max(1e-14,v) for v in y],marker=".",label="Изменение потерь контактов")
    ax.set_xlabel("Итерация")
    if len(x)<=12:ax.set_xticks(x)
    ax.grid(alpha=.22);ax.legend(fontsize=7);fig.tight_layout()
    return p.figure(fig,59)

def render(meta,result,source,relative,out,sha,payload,images):
    p.fonts();S=p.styles();n=p.num;story=[];ident=meta["local_id"]
    request=result["requested_job"];net=request["network"];j=net["electromagnetic_job"];g=j["geometry"];d=p.geometry_data(g)
    L,R=net["lengths_m"],net["links_microohm"];history=result["history"];h=history[-1];sections=h["sections"];c=h["checks"]
    def text(s,k="p"):story.append(p.para(s,S[k]))
    def heading(s):text(s,"h")
    def table(headers,rows,widths=None):story.append(p.table(headers,rows,S,widths));story.append(Spacer(1,5))
    def pairs(rows):story.append(p.pairs(rows,S));story.append(Spacer(1,5))
    def page():story.append(PageBreak())
    def pic(fig,caption):story.append(KeepTogether([fig,p.para(caption,S["small"])]))
    def phase_region(r):return r["phase"]+" / "+("проводник" if r["region"]=="main" else "оболочка")
    def mag(z):return math.hypot(z["re"],z["im"])
    text("IPB Studio","sub");text("Расчётный отчёт","title");heading("Продольная сеть оболочек с распределённым нагревом")
    text("Локальный проверенный результат "+ident)
    pairs([("Участки / длина, м",str(len(L))+" / "+n(sum(L))),
           ("Фазный ток, А RMS / частота, Гц",n(j["electrical"]["phase_current_rms_A"])+" / "+n(j["electrical"]["frequency_hz"])),
           ("Число итераций",str(len(history))),
           ("Максимум температуры проводника, °C",n(max(r["max_C"] for s in sections for r in s["thermal"]["regions"] if r["region"]=="main"))),
           ("Максимум температуры оболочки, °C",n(max(r["max_C"] for s in sections for r in s["thermal"]["regions"] if r["region"]=="shell"))),
           ("Потери металла / контактов, кВт",n(c["metal_losses_W"]/1000)+" / "+n(c["link_losses_W"]/1000)),
           ("Полные электрические потери, кВт",n(c["total_losses_W"]/1000))])
    pic(p.geometry_figure(g,d),"Рис. 1. Общее сечение участков. Размеры в мм; длины задаются в электрической сети.")
    text("Сходимость подтверждена повторным чтением FEMM и тепловым решением. Это расчётная, а не нормативная оценка.","small")
    page();heading("1. Геометрия и материалы")
    pairs(p.parameter_rows(g));text("Электрические материалы и исходные температуры","sub");pairs(p.parameter_rows(j["materials"]))
    text("Одинаковая геометрия всех участков; удельное сопротивление определяется по собственным средним температурам шести металлических областей каждого участка.")
    page();heading("2. Электрическая постановка")
    pic(scheme(L,R,None),"Рис. 2. Продольная схема плавающих узлов. Длины физические, расстояния на рисунке условны.")
    table(["Узел","R A, мкОм","R B, мкОм","R C, мкОм"],[[str(k),*[n(v) for v in r]] for k,r in enumerate(R)])
    text("В каждом участке на каждой итерации рассчитываются четыре базовых и одно прямое FEMM-решение. Контактные потери учитываются в электрическом балансе, но не распределяются в тепловые источники сечения.")
    pairs(p.parameter_rows(j["solver"]))
    for k,s in enumerate(sections,1):
        page()
        if k==1:heading("3. Электрические потери, поле и силы")
        text("Участок "+str(k)+" · "+n(s["length_m"])+" м","sub")
        a=s["direct"];rel=Path("iterations")/f"{h['iteration']:03d}"/f"{k:03d}"/"direct"/"ipb_result.json"
        assert a["source"]==rel.relative_to(Path("iterations")/f"{h['iteration']:03d}").as_posix()
        path=payload/rel;assert p.digest(path)==a["source_sha256"]
        raw=gs.read(path)
        pic(p.field_figure(raw["field"],g,d,max_height_mm=58),"Магнитное поле B RMS. Максимум в сохранённой выборке "+n(a["field_grid_peak_T"]*1000)+" мТл, не непрерывный максимум.")
        table(["Фаза","I проводника, А RMS","I оболочки, А RMS","Потери проводника, Вт/м","Потери оболочки, Вт/м"],
              [[ph,n(mag(a["main_current_rms_A"][i])),n(mag(a["shell_current_rms_A"][i])),
                *[n(next(r["P_W_per_m"] for r in raw["result"]["regions"] if r["phase"]==ph and r["region"]==part)) for part in ("main","shell")]] for i,ph in enumerate("ABC")])
        table(["Область","Fx ср.","Fy ср.","|Fx 2f|","|Fy 2f|"],
              [[phase_region(r),n(r["Fx_dc_N_per_m"]),n(r["Fy_dc_N_per_m"]),
                n(math.hypot(r["Fx_2f_re_N_per_m"],r["Fx_2f_im_N_per_m"])),
                n(math.hypot(r["Fy_2f_re_N_per_m"],r["Fy_2f_im_N_per_m"]))] for r in a["forces"]])
        text("Силы Лоренца в Н/м: средние и амплитуды составляющих 2f. Комплексные компоненты и WST (при наличии) сохранены в исходном JSON. Поле не является расчётом механической прочности.","small")
    for k,(s,t) in enumerate(zip(sections,result["settings"]),1):
        page()
        if k==1:heading("4. Температурное поле и условия охлаждения")
        text("Участок "+str(k)+" · "+n(s["length_m"])+" м","sub")
        heat=s["thermal"];folder=images/f"{k:03d}";folder.mkdir()
        with np.load(payload/"final"/f"{k:03d}"/"thermal-field.npz",allow_pickle=False) as f:
            tf.render(f["xy_m"],f["triangles"],f["groups"],f["T_C"],heat["regions"],folder)
        pic(p.raster(folder/"temperature.png",69),"Температура, °C; единая шкала внутри участка. Между участками диапазоны шкал могут различаться.")
        ini=history[0]["sections"][k-1]["thermal"]["input_temperatures_C"]
        table(["Область","Начальная, °C","Мин., °C","Сред., °C","Макс., °C","Потери, Вт/м"],
              [[phase_region(r),n(ini[r["phase"]]["conductor_C" if r["region"]=="main" else "shell_C"]),
                n(r["min_C"]),n(r["mean_C"]),n(r["max_C"]),n(r["mapped_loss_W_per_m"])] for r in heat["regions"]])
        text("Воздух "+n(t["ambient_C"])+" °C; h наружный "+n(t["h_out_W_m2K"])+" Вт/(м²·К); модель зазора "+str(t["gap_model"])+
             "; k зазора A/B/C "+"/".join(n(heat["gap_k_W_mK_by_phase"][ph]) for ph in "ABC")+" Вт/(м·К); давление "+n(t["pressure_atm"])+" атм.","small")
        text("Теплопроводность проводника / оболочки / полости "+"/".join(n(t[key]) for key in ("conductor_k_W_mK","shell_k_W_mK","cavity_k_W_mK"))+
             " Вт/(м·К); излучательные способности проводника / внутренней / наружной оболочки "+"/".join(n(t[key]) for key in ("eps_conductor","eps_shell_inner","eps_shell_outer"))+
             "; сетка воздуха "+n(t["heat_air_mesh_mm"])+" мм.","small")
        text("Допуски T / потерь / k: "+"/".join(n(t[key]) for key in ("temperature_tolerance_K","loss_relative_tolerance","gap_relative_tolerance"))+
             "; релаксация "+n(t["relaxation"])+"; предел итераций "+str(t["max_iterations"])+
             "; фактическая невязка T "+n(heat["temperature_residual_K"])+" К.","small")
    page();heading("5. Баланс и согласование")
    pic(convergence(history),"Сходимость по всем итерациям. Значения ниже 10⁻¹⁴ показаны на уровне 10⁻¹⁴; пропуск означает отсутствие оценки на первом шаге.")
    table(["Участок","Источник, Вт","Конвекция, Вт","Излучение, Вт"],[[str(k),*[n(s["length_m"]*sum(r[key] for r in s["thermal"]["phase_heat_balance"])) for key in ("source_W_per_m","outer_convection_W_per_m","outer_radiation_W_per_m")]] for k,s in enumerate(sections,1)])
    table(["Узел","P A, Вт","P B, Вт","P C, Вт","Всего, Вт"],[[str(k),*[n(v) for v in row],n(sum(row))] for k,row in enumerate(c["station_link_losses_W"])])
    text("Мощность источников "+n(c["main_source_power_W"])+" Вт; невязка полного электрического баланса "+n(c["complete_power_residual_W"])+" Вт; максимальная невязка тока узла "+n(c["max_kcl_residual_A"])+" А; максимальная относительная невязка петлевого напряжения "+n(max(c["section_loop_residual_relative"]))+".","small")
    page();heading("6. Заключение и воспроизводимость")
    text("Получено стационарное решение независимых поперечных тепловых задач с общей продольной сетью оболочек. Теплоперенос вдоль линии, нагрев контактов, металлический возврат, земля, движение воздуха, солнце и наружное взаимное излучение не моделируются. Удельные электрические свойства обновляются по средним температурам. Промышленная и нормативная пригодность не установлена.")
    pairs([("Расчётный коммит",meta["source_commit_sha"]),("Коммит генератора",sha or "не установлен"),
           ("SHA256 задания",meta["request_sha256"]),("SHA256 результата",meta["result_sha256"])])
    text("Локальная папка: request.json, manifest.json, "+relative+". Полный JSON содержит исходные настройки и историю итераций.","small")
    for k,s in enumerate(sections,1):text("Прямое решение участка "+str(k)+": payload/iterations/"+f"{h['iteration']:03d}/"+s["direct"]["source"]+"; SHA256 "+s["direct"]["source_sha256"],"small")
    doc=SimpleDocTemplate(str(out),pagesize=A4,leftMargin=16*mm,rightMargin=16*mm,topMargin=19*mm,bottomMargin=18*mm,title="IPB Studio — "+ident,author="IPB Studio")
    def footer(canvas,doc):
        canvas.saveState();canvas.setStrokeColor(colors.HexColor("#B4C7D3"));canvas.line(16*mm,282*mm,194*mm,282*mm);canvas.setFont("IPB",8);canvas.setFillColor(p.NAVY)
        canvas.drawString(16*mm,285*mm,"IPB STUDIO | ЭЛЕКТРОТЕПЛОВАЯ СЕТЬ");canvas.line(16*mm,14*mm,194*mm,14*mm);canvas.drawString(16*mm,10*mm,"Расчёт "+ident);canvas.drawRightString(194*mm,10*mm,str(doc.page));canvas.restoreState()
    doc.build(story,onFirstPage=footer,onLaterPages=footer)
