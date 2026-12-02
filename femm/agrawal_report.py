"""Deterministic Russian Markdown and self-contained HTML for the Agrawal study."""
from html import escape
import json


def number(value):
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "да" if value else "нет"
    if isinstance(value, (float, int)):
        if value and (abs(value) < 0.001 or abs(value) >= 1e7):
            return format(value, ".6g")
        return format(value, ".6f").rstrip("0").rstrip(".") or "0"
    return str(value)


def text(value):
    if isinstance(value, dict):
        return str(value.get("label_ru") or value.get("description") or json.dumps(value, ensure_ascii=False))
    return str(value)


def cell(value):
    return number(value).replace("|", "\\|").replace("\n", " ")


def region_label(row):
    return ("Проводник " if row["region"] == "main" else "Оболочка ") + row["phase"]


def reference_rows(study):
    for row in study["reference"]["rows"]:
        yield [row["label_ru"], row["book_value"], row["calculated_value"], row["absolute_difference"],
               row["tolerance"], row["unit"], row["source_page"], "в допуске" if row["passed"] else "вне допуска"]


def case_rows(case):
    for row in case["regions"]:
        yield [region_label(row), row["P_W_per_m"], row["book_loss_W_per_m"], row["loss_difference_percent"],
               row["current_rms_A"], row["book_current_rms_A"], row["effective_skin_ratio"], row["book_skin_ratio"]]


REF_HEAD = ["Величина", "В книге", "Пересчёт", "|Δ|", "Допуск", "Единица", "Страница", "Сверка"]
CASE_HEAD = ["Область", "FEMM, Вт/м", "Книга, Вт/м", "ΔP, %", "FEMM, А RMS", "Книга, А RMS", "Kэфф FEMM", "K книги"]
CONVERGENCE_HEAD = ["Область", "2 мм, Вт/м", "1 мм, Вт/м", "Изменение, %", "≤ 1%"]
BALANCE_HEAD = ["Баланс", "Тепловыделение, Вт/фут", "Теплоотдача, Вт/фут", "Дефицит, Вт/фут"]
LIMITATIONS = [
    "Температуры проводников 105 °C и оболочек 95 °C заданы для расчёта сопротивлений. Это не найденные стационарные температуры; теплообмен и температурная обратная связь в этой серии не решаются.",
    "Соединённые оболочки представлены общей параллельной цепью с нулевым суммарным продольным током: идеальные перемычки на обоих концах, без их сопротивлений и путей возврата через землю.",
    "Сгущается только сетка металла: проводник 4/2/1 мм, оболочка min(mesh, 2) мм. Сетка воздуха 35/45/250 мм, шаг дуг 3° и радиус внешней границы 12 м остаются неизменными. Эта серия не проверяет всестороннюю сходимость дискретизации.",
    "Книжные коэффициенты поверхностного эффекта и ток оболочек — оценки автора. Расхождения FEMM с ними показаны для анализа и сами по себе не служат критерием успешности серии.",
    "Проверяется гармонический номинальный режим 50 Гц. Переходное короткое замыкание, механическая стойкость и соответствие реальному изделию здесь не подтверждаются.",
]


def source_description(reference):
    source = reference["source"]
    return (source["author"] + ". " + source["title"] + ". Глава " + str(source["chapter"]) +
            ", § " + source["section"] + ", пример " + source["example"] + ". Печатные страницы: " +
            ", ".join(source["printed_pages"]) + "; страницы PDF: " + ", ".join(str(v) for v in source["pdf_pages"]) + ". " + source["note_ru"])


def input_rows(reference):
    given = reference["inputs"]["given"]
    inches = given["geometry_in"]
    mm = reference["inputs"]["femm_geometry_mm"]
    for label, inch_key, mm_key in (
        ("Наружный диаметр проводника", "conductor_outer_diameter", "conductor_outer_diameter_mm"),
        ("Стенка проводника", "conductor_wall", "conductor_wall_mm"),
        ("Наружный диаметр оболочки", "shell_outer_diameter", "shell_outer_diameter_mm"),
        ("Стенка оболочки", "shell_wall", "shell_wall_mm"),
        ("Межфазное расстояние", "phase_pitch", "phase_pitch_mm"),
    ):
        yield [label, number(inches[inch_key]) + " дюйма = " + number(mm[mm_key]) + " мм"]
    yield ["Удельное сопротивление при 20 °C", number(given["materials"]["rho20_ohm_m"]) + " Ом·м"]
    yield ["Температурный коэффициент сопротивления", number(given["materials"]["alpha_per_K"]) + " 1/К"]
    temperatures = given["specified_temperatures_C"]
    yield ["Заданные температуры: проводник / оболочка / воздух", " / ".join(number(temperatures[k]) for k in ("conductor", "shell", "ambient")) + " °C"]
    thermal = given["thermal"]
    yield ["Излучательная способность: проводник / наружная оболочка", number(thermal["emissivity_conductor"]) + " / " + number(thermal["emissivity_shell_outer"])]
    yield ["Солнечное облучение / коэффициент поглощения", number(thermal["solar_irradiance_W_per_m2"]) + " Вт/м² / " + number(thermal["solar_absorption"])]


def balance_rows(reference):
    totals = reference["totals"]
    conductor_loss = next(row["book_value"] for row in reference["rows"] if row["id"] == "conductor_loss_W_per_ft")
    yield ["Проводник, условия книжного примера", conductor_loss, totals["conductor_dissipation_W_per_ft"], totals["conductor_deficit_W_per_ft"]]
    yield ["Проводник без внутренней конвекции (закрытая труба)", conductor_loss, totals["closed_tube_conductor_dissipation_W_per_ft"], totals["closed_tube_conductor_deficit_W_per_ft"]]
    yield ["Пофазное сечение: проводник, оболочка и солнечный нагрев", totals["total_generated_W_per_ft"], totals["shell_dissipation_W_per_ft"], totals["overall_deficit_W_per_ft"]]


def markdown_table(headers, rows):
    lines = ["| " + " | ".join(cell(x) for x in headers) + " |", "|" + "---|" * len(headers)]
    lines.extend("| " + " | ".join(cell(x) for x in row) + " |" for row in rows)
    return "\n".join(lines)


def convergence_rows(study):
    for row in study["convergence"]["rows"]:
        yield [row["label_ru"], row["coarse_W_per_m"], row["fine_W_per_m"], 100 * row["relative_change"],
               "да" if row["passed"] else "нет"]


def render_markdown(study):
    complete = study["status"] == "completed"
    lines = ["# Пример 31.1 Агравала: аналитический эталон и FEMM", "",
             "**Статус FEMM: " + ("серия из трёх расчётов завершена." if complete else "не запускался (`not_run`).") + "**", "",
             "Номинальный трёхфазный ток 20 кА RMS, 50 Гц; идеальное соединение оболочек на обоих концах. Температуры **105/95 °C заданы**, а не рассчитаны тепловой моделью.", ""]
    if complete:
        lines += ["Исходный коммит: `" + study["source_sha"] + "`. GitHub Actions: [запуск " + study["run_id"] + "](https://github.com/trashchenkov/ipb-studio/actions/runs/" + study["run_id"] + ").",
                  "Завершён: " + study["finished_at"] + ".", ""]
    else:
        lines += ["Ниже пересчитаны формулы книжного примера. Результатов FEMM, проверки сеточной сходимости и численного сравнения с книгой в этом отчёте пока нет.", ""]
    lines += ["## Источник и исходные данные", "", source_description(study["reference"]), "",
              markdown_table(["Параметр", "Значение"], input_rows(study["reference"])), "",
              "## Тепловой баланс книжного примера", "", markdown_table(BALANCE_HEAD, balance_rows(study["reference"])), "",
              study["reference"]["totals"]["interpretation_ru"], "",
              "В таблице суммируются округлённые печатные слагаемые. Солнце учтено в книжном тепловом балансе; FEMM-серия ниже рассчитывает только электромагнитные потери при заданных температурах. Стационарное тепловое равновесие здесь не ищется.", ""]
    lines += ["## Воспроизведение книжных вычислений", "", markdown_table(REF_HEAD, reference_rows(study)), "",
              "Допуски в этой таблице относятся к воспроизведению печатных чисел и их округлению; это не допуски на конструкцию.", "", "### Формулы и происхождение величин", ""]
    for row in study["reference"]["rows"]:
        lines += ["- **" + cell(row["label_ru"]) + "**: `" + cell(row["formula"]).replace("`", "'") + "`; страница " + cell(row["source_page"]) + "."]
    assumptions = study["reference"].get("assumptions", [])
    if assumptions:
        lines += ["", "### Принятые пояснения к эталону", ""] + ["- " + text(v).replace("\n", " ") for v in assumptions]
    if complete:
        lines += ["", "## Численное сравнение с книжными оценками", "",
                  "Для каждой области Kэфф = P / (I_RMS² · R_DC). R_DC вычислено по точным переведённым размерам и заданной температуре материала. Kэфф включает влияние распределения тока в этой FEMM-постановке и не является отдельно измеренным коэффициентом поверхностного эффекта. При нулевом суммарном токе отношение не определено.", ""]
        for case in study["cases"]:
            prefix = case["path"] + "/"
            lines += ["### Сетка проводника " + str(case["mesh_mm"]) + " мм; оболочки " + str(case["shell_mesh_mm"]) + " мм", "",
                      markdown_table(CASE_HEAD, case_rows(case)), "",
                      "Суммарные потери: **" + number(case["total_loss_W_per_m"]) + " Вт/м**; книжная оценка трёх фаз: **" + number(case["book_total_loss_W_per_m"]) + " Вт/м**; разность " + number(case["total_loss_difference_percent"]) + " %.", "",
                      "Исходные файлы: [JSON результата](" + prefix + "ipb_result.json), [задание](" + prefix + "job.json), [потери и токи CSV](" + prefix + "results_bonded.csv), [цепи CSV](" + prefix + "circuits_bonded.csv), [поле CSV](" + prefix + "field_bonded.csv), [силы CSV](" + prefix + "forces_bonded.csv).", ""]
        gate = study["convergence"]
        lines += ["## Сходимость потерь при переходе 2 → 1 мм", "",
                  "**Внутренний критерий " + ("выполнен" if gate["passed"] else "не выполнен — требуется дальнейшее уточнение сетки") + ".** Завершение всех трёх расчётов не означает автоматического прохождения критерия.", "",
                  "Для суммы и каждой из шести областей проверяется `abs(P1−P2)/max(abs(P1),abs(P2),1 Вт/м) ≤ 0,01`. Это исследовательский критерий проекта, не нормативное требование.", "",
                  markdown_table(CONVERGENCE_HEAD, convergence_rows(study)), ""]
    lines += ["## Границы проверки", ""] + ["- " + v for v in LIMITATIONS]
    lines += ["", "[Машиночитаемый аналитический эталон](reference.json)" + (" · [Полный численный отчёт](study.json) · [Манифест и контрольные суммы](manifest.json)" if complete else ""), ""]
    return "\n".join(lines)


def html_table(headers, rows):
    head = "".join("<th scope=\"col\">" + escape(number(v)) + "</th>" for v in headers)
    body = "".join("<tr>" + "".join("<td>" + escape(number(v)) + "</td>" for v in row) + "</tr>" for row in rows)
    return '<div class="table-wrap"><table><thead><tr>' + head + "</tr></thead><tbody>" + body + "</tbody></table></div>"


def render_html(study):
    complete = study["status"] == "completed"
    reference = study["reference"]
    passed = sum(row["passed"] for row in reference["rows"])
    gate = study.get("convergence")
    status = "Три расчёта FEMM завершены" if complete else "FEMM ещё не запускался"
    gate_label = ("Выполнен" if gate["passed"] else "Нужна более мелкая сетка") if complete else "Не проверен"
    sections = ['<header><div class="eyebrow">IPB STUDIO · ПРОВЕРКА РАСЧЁТНОГО ПРИМЕРА</div><h1>Пример 31.1 Агравала</h1><p class="lead">Книжные вычисления и электромагнитный расчёт при заданных температурах.</p></header>',
                '<div class="status ' + ("done" if complete else "pending") + '"><strong>' + status + '</strong><span>' +
                ("Полнота серии и сходимость потерь проверяются отдельно." if complete else "Аналитический эталон пересчитан. Численных результатов и проверки сетки в этой версии нет.") + '</span></div>',
                '<div class="cards"><div><small>Книжные числа в допуске округления</small><b>' + str(passed) + ' / ' + str(len(reference["rows"])) + '</b></div><div><small>Выполнено FEMM-расчётов</small><b>' + ("3 из 3" if complete else "0 — не запускались") + '</b></div><div><small>Критерий сходимости потерь</small><b>' + gate_label + '</b></div></div>',
                '<section><h2>Постановка</h2><p>Трёхфазный ток <strong>20 кА RMS</strong>, частота <strong>50 Гц</strong>; идеальное соединение оболочек на обоих концах. Температуры проводников <strong>105 °C</strong> и оболочек <strong>95 °C</strong> заданы для расчёта сопротивлений. <strong>Это не результат расчёта стационарного нагрева.</strong></p>']
    if complete:
        sha = escape(study["source_sha"])
        run_id = escape(study["run_id"])
        sections += ['<p class="provenance">Коммит <a href="https://github.com/trashchenkov/ipb-studio/commit/' + sha + '"><code>' + sha + '</code></a><br>GitHub Actions: <a href="https://github.com/trashchenkov/ipb-studio/actions/runs/' + run_id + '">запуск ' + run_id + '</a> · Завершён ' + escape(study["finished_at"]) + '</p>']
    sections += ['</section><section><h2>Источник и исходные данные</h2><p class="provenance">' + escape(source_description(reference)) + ' <a href="reference.json">Данные и формулы эталона</a>.</p>',
                 html_table(["Параметр", "Значение"], input_rows(reference)),
                 '</section><section><h2>Тепловой баланс книжного примера</h2>', html_table(BALANCE_HEAD, balance_rows(reference)),
                 '<p class="gate attention"><strong>' + escape(reference["totals"]["interpretation_ru"]) + '</strong></p><p>Показаны суммы округлённых печатных слагаемых. Солнце учтено в книжном тепловом балансе; FEMM-серия рассчитывает только электромагнитные потери при заданных температурах. Стационарное тепловое равновесие здесь не ищется.</p>',
                 '</section><section><h2>Воспроизведение книжных вычислений</h2><p>Сопоставлены напечатанные величины и их пересчёт по формулам. Допуски относятся к округлению книжных чисел, а не к пригодности конструкции.</p>',
                 html_table(REF_HEAD, reference_rows(study)), '<details><summary>Формулы и страницы источника</summary><dl>']
    for row in reference["rows"]:
        sections += ['<dt>' + escape(row["label_ru"]) + '</dt><dd><code>' + escape(str(row["formula"])) + '</code><br><small>Страница ' + escape(str(row["source_page"])) + '</small></dd>']
    sections += ['</dl></details>']
    if reference.get("assumptions"):
        sections += ['<h3>Пояснения к эталону</h3><ul>'] + ['<li>' + escape(text(v)) + '</li>' for v in reference["assumptions"]] + ['</ul>']
    sections += ['</section>']
    if complete:
        sections += ['<section><h2>Сравнение FEMM с книжными оценками</h2><p><code>Kэфф = P / (I_RMS² · R_DC)</code>. Сопротивление постоянному току получено из точных переведённых размеров при заданной температуре. Отношение учитывает распределение тока в этой FEMM-постановке; при нулевом суммарном токе оно не определено. Книжные K и ток оболочки служат сравнительными оценками.</p>']
        for case in study["cases"]:
            prefix = escape(case["path"] + "/", quote=True)
            sections += ['<h3>Проводник: ' + str(case["mesh_mm"]) + ' мм · Оболочка: ' + str(case["shell_mesh_mm"]) + ' мм</h3>',
                         html_table(CASE_HEAD, case_rows(case)), '<p class="total">Суммарные потери <strong>' + number(case["total_loss_W_per_m"]) + ' Вт/м</strong> · Книжная оценка ' + number(case["book_total_loss_W_per_m"]) + ' Вт/м · Разность ' + number(case["total_loss_difference_percent"]) + '%</p>',
                         '<p class="files">Исходные файлы: <a href="' + prefix + 'ipb_result.json">JSON результата</a> · <a href="' + prefix + 'job.json">задание</a> · <a href="' + prefix + 'results_bonded.csv">потери и токи</a> · <a href="' + prefix + 'circuits_bonded.csv">цепи</a> · <a href="' + prefix + 'field_bonded.csv">поле</a> · <a href="' + prefix + 'forces_bonded.csv">силы</a></p>']
        sections += ['</section><section><h2>Сходимость потерь: 2 → 1 мм</h2><p class="gate ' + ("good" if gate["passed"] else "attention") + '"><strong>' + ("Внутренний критерий выполнен." if gate["passed"] else "Внутренний критерий не выполнен: требуется дальнейшее уточнение сетки.") + '</strong></p>',
                     '<p>Для суммы и каждой из шести областей: <code>|P1−P2| / max(|P1|, |P2|, 1 Вт/м) ≤ 1%</code>. Это исследовательский критерий проекта, не нормативное требование.</p>',
                     html_table(CONVERGENCE_HEAD, convergence_rows(study)), '</section>']
    sections += ['<section><h2>Границы проверки</h2><ul>'] + ['<li>' + escape(v) + '</li>' for v in LIMITATIONS] + ['</ul></section>',
                 '<footer><a href="reference.json">Аналитический эталон JSON</a>' + (' · <a href="study.json">Полный отчёт JSON</a> · <a href="manifest.json">Манифест и контрольные суммы</a>' if complete else '') + '</footer>']
    style = """
:root{color-scheme:light;--ink:#172a3a;--muted:#526674;--line:#dce4e8;--blue:#175a78;--pale:#eef5f7}
*{box-sizing:border-box}body{margin:0;background:#f4f6f8;color:var(--ink);font:16px/1.65 system-ui,-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif}
main{max-width:1200px;margin:0 auto;padding:46px 28px 32px}header{margin-bottom:26px}.eyebrow{font-size:12px;letter-spacing:.12em;font-weight:700;color:var(--blue)}
h1{font-size:clamp(30px,5vw,46px);line-height:1.15;margin:12px 0 15px}h2{font-size:24px;line-height:1.3;margin:0 0 14px}h3{font-size:18px;margin:25px 0 12px}.lead{font-size:20px;color:var(--muted);max-width:820px}
section{background:white;border:1px solid var(--line);border-radius:12px;padding:26px;margin:22px 0}.status{display:flex;flex-direction:column;gap:4px;border-left:4px solid #347994;border-radius:6px;padding:17px 20px;background:#e9f3f7}.status.done{border-color:#36836b;background:#eef8f3}.status span{color:var(--muted)}
.cards{display:grid;grid-template-columns:repeat(3,1fr);gap:14px;margin:18px 0}.cards>div{border:1px solid var(--line);background:#fff;padding:18px;border-radius:10px}.cards small{display:block;color:var(--muted)}.cards b{display:block;font-size:21px;line-height:1.3;margin-top:7px}
.table-wrap{overflow:auto;border:1px solid var(--line);border-radius:7px;margin:17px 0}table{width:100%;border-collapse:collapse;font-size:13px;font-variant-numeric:tabular-nums}th,td{padding:11px 12px;vertical-align:top;text-align:right;border-bottom:1px solid var(--line);white-space:nowrap}th{background:var(--pale);color:#254958;font-weight:650}th:first-child,td:first-child{text-align:left;white-space:normal;min-width:150px}tbody tr:last-child td{border:0}tbody tr:nth-child(even){background:#fbfcfd}
a{color:#096d94;text-underline-offset:3px}code{font-family:ui-monospace,SFMono-Regular,Consolas,monospace;font-size:.88em;overflow-wrap:anywhere;white-space:normal}.provenance,.files,footer{color:var(--muted);font-size:13px}.total{font-size:14px;background:var(--pale);padding:12px 15px;border-radius:6px}
details{margin:18px 0}summary{cursor:pointer;color:var(--blue);font-weight:650}dt{font-weight:650;margin-top:14px}dd{margin:4px 0 15px;color:var(--muted)}li{margin:8px 0}.gate{border-left:4px solid #27815d;padding:12px 15px;background:#eff8f3}.gate.attention{border-color:#bb7a18;background:#fff7e8}footer{padding:8px 0 24px}
@media(max-width:650px){main{padding:28px 14px}.cards{grid-template-columns:1fr}.cards>div{padding:13px 16px}section{padding:20px 15px}.lead{font-size:17px}th,td{padding:9px}h2{font-size:21px}}
@media print{body{background:#fff;font-size:11px}main{padding:0;max-width:none}section{break-inside:avoid;border-radius:0;padding:16px}details{display:block}.table-wrap{overflow:visible}th,td{white-space:normal;padding:5px}a{color:inherit}header{margin-bottom:12px}}
"""
    return '<!doctype html>\n<html lang="ru"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>IPB Studio — пример 31.1 Агравала</title><style>' + style + '</style></head><body><main>' + "\n".join(sections) + '</main></body></html>\n'
