#!/usr/bin/env python3
"""Replay Agrawal Example 31.1 and build its fixed-temperature FEMM input.

The printed calculation is deliberately replayed with the author's rounded
intermediates. A separate geometry calculation uses exact inch conversion and
math.pi; it must not be substituted into the replay's later printed formulas.
Neither calculation solves a thermal equilibrium or invokes FEMM.
"""

import argparse
import copy
import json
import math
from pathlib import Path


REFERENCE_PATH = Path(__file__).with_name("agrawal_31_1.json")


def load_reference():
    """Return a fresh copy of the transcribed source data, independent of cwd."""
    source = json.loads(REFERENCE_PATH.read_text(encoding="utf-8"))
    if source.get("schema") != "ipb-agrawal-source-v1":
        raise ValueError("Unexpected Agrawal source schema")
    return source


def _geometry_mm(source):
    inch_mm = source["book_conventions"]["inch_m"] * 1000
    geometry = source["given"]["geometry_in"]
    return {
        "conductor_outer_diameter_mm": geometry["conductor_outer_diameter"] * inch_mm,
        "conductor_wall_mm": geometry["conductor_wall"] * inch_mm,
        "shell_outer_diameter_mm": geometry["shell_outer_diameter"] * inch_mm,
        "shell_wall_mm": geometry["shell_wall"] * inch_mm,
        "phase_pitch_mm": geometry["phase_pitch"] * inch_mm,
    }


def build_femm_job(mesh_mm):
    """Build an ordinary nominal job: all six materials remain at 105/95 C."""
    if (isinstance(mesh_mm, bool) or not isinstance(mesh_mm, (int, float))
            or not math.isfinite(mesh_mm) or not 0 < mesh_mm <= 10):
        raise ValueError("mesh_mm must be a finite number in (0, 10]")
    source = load_reference()
    given = source["given"]
    setup = source["femm_interpretation"]
    temperature = given["specified_temperatures_C"]
    return {
        "schema": "ipb-femm-job-v1",
        "geometry": {
            **_geometry_mm(source),
            "display_length_m": setup["display_length_m"],
        },
        "electrical": {
            "frequency_hz": given["electrical"]["frequency_hz"],
            "phase_current_rms_A": given["electrical"]["phase_current_rms_A"],
            "mode": setup["mode"],
        },
        "materials": {
            "rho20_ohm_m": given["materials"]["rho20_ohm_m"],
            "alpha_per_K": given["materials"]["alpha_per_K"],
            "conductor_C": temperature["conductor"],
            "shell_C": temperature["shell"],
        },
        "solver": {
            "mesh_mm": mesh_mm,
            "outer_radius_mm": setup["outer_radius_mm"],
            "software": "FEMM 4.2",
        },
    }


def _high_precision_geometry(source):
    """SI geometry/resistance, retaining the book's adopted inch dimensions."""
    given = source["given"]
    geometry = given["geometry_in"]
    material = given["materials"]
    inch_m = source["book_conventions"]["inch_m"]
    rho20 = material["rho20_ohm_m"]
    alpha = material["alpha_per_K"]
    t0 = material["reference_temperature_C"]
    result = {
        "basis": "adopted inch dimensions, exact inch-to-metre conversion, math.pi; no intermediate rounding",
        "geometry_mm": _geometry_mm(source),
    }
    for kind in ("conductor", "shell"):
        diameter = geometry[f"{kind}_outer_diameter"] * inch_m
        wall = geometry[f"{kind}_wall"] * inch_m
        area = math.pi * (diameter - wall) * wall
        temperature = given["specified_temperatures_C"][kind]
        factor = 1 + alpha * (temperature - t0)
        current = given["electrical"]["phase_current_rms_A"]
        if kind == "shell":
            current *= given["electrical"]["shell_current_ratio_assumed"]
        resistance = rho20 * factor / area
        result[kind] = {
            "outer_diameter_m": diameter,
            "inner_diameter_m": diameter - 2 * wall,
            "wall_m": wall,
            "cross_section_area_m2": area,
            "temperature_C": temperature,
            "rho_at_temperature_ohm_m": rho20 * factor,
            "Rdc20_ohm_per_m": rho20 / area,
            "Rdc_at_temperature_ohm_per_m": resistance,
            "loss_with_book_current_and_skin_assumptions_W_per_m": (
                current ** 2 * resistance * given["skin_effect_ratio_from_chart"][kind]
            ),
        }
    return result


def calculate_reference():
    """Return a JSON-serializable report; a heat deficit is an expected result."""
    source = load_reference()
    given = source["given"]
    geometry = given["geometry_in"]
    electrical = given["electrical"]
    material = given["materials"]
    temperatures = given["specified_temperatures_C"]
    thermal = given["thermal"]
    convention = source["book_conventions"]
    printed = source["printed_intermediates"]
    targets = source["printed_results"]
    pi_book = convention["pi_inferred_from_printed_areas"]
    inch_m = convention["inch_m"]
    foot_m = convention["foot_m"]
    inches_per_foot = convention["inches_per_foot"]
    d = geometry["conductor_outer_diameter"]
    tc = geometry["conductor_wall"]
    diameter_shell = geometry["shell_outer_diameter"]
    ts = geometry["shell_wall"]
    current = electrical["phase_current_rms_A"]
    shell_current = current * electrical["shell_current_ratio_assumed"]
    rows = []

    def row(identifier, label, unit, value, book_value, tolerance, formula,
            source_page, basis="printed_rounded_intermediates"):
        difference = abs(value - book_value)
        rows.append({
            "id": identifier,
            "label_ru": label,
            "unit": unit,
            "book_value": book_value,
            "calculated_value": value,
            "absolute_difference": difference,
            "tolerance": tolerance,
            "passed": math.isfinite(value) and difference <= tolerance,
            "formula": formula,
            "source_page": source_page,
            "basis": basis,
        })

    page945 = "31/945 (PDF 964)"
    page946 = "31/946 (PDF 965)"
    page947 = "31/947 (PDF 966)"
    page948 = "31/948 (PDF 967)"
    geometry_basis = "adopted_inch_geometry_with_pi_3_14"
    row("conductor_outer_area", "Наружная площадь проводника на фут", "in²/ft",
        pi_book * d * inches_per_foot, printed["conductor_outer_area_in2_per_ft"], .01,
        "π_book × d × 12", page945, geometry_basis)
    row("conductor_inner_area", "Внутренняя площадь проводника на фут", "in²/ft",
        pi_book * (d - 2 * tc) * inches_per_foot,
        printed["conductor_inner_area_in2_per_ft"], .01,
        "π_book × (d − 2t) × 12", page945, geometry_basis)
    row("shell_cross_section", "Сечение оболочки", "in²",
        pi_book * (diameter_shell - ts) * ts,
        printed["shell_cross_section_area_in2"], .01,
        "π_book × (D − t_shell) × t_shell", page946, geometry_basis)
    row("shell_outer_area", "Наружная площадь оболочки на фут", "in²/ft",
        pi_book * diameter_shell * inches_per_foot,
        printed["shell_outer_area_in2_per_ft"], .01,
        "π_book × D × 12", page946, geometry_basis)

    for kind, diameter, wall, hot, r20_key, hot_key, graph_tolerance in (
        ("conductor", d, tc, 105, "conductor_Rdc20_microohm_per_ft",
         "conductor_Rdc105_microohm_per_ft", .01),
        ("shell", diameter_shell, ts, 95, "shell_Rdc20_microohm_per_ft",
         "shell_Rdc95_microohm_per_ft", .1),
    ):
        label = "Проводник" if kind == "conductor" else "Оболочка"
        r20 = material["rho20_ohm_m"] * foot_m / (
            pi_book * (diameter - wall) * wall * inch_m ** 2
        ) * 1e6
        factor = 1 + material["alpha_per_K"] * (
            temperatures[kind] - material["reference_temperature_C"]
        )
        row(f"{kind}_Rdc20", f"{label}: Rdc при 20 °C", "µΩ/ft", r20,
            printed[r20_key], .0005,
            "ρ20 × 0.3048 / [π_book × (d − t) × t × 0.0254²] × 10⁶",
            page946, geometry_basis)
        row(f"{kind}_temperature_factor", f"{label}: температурный множитель R", "1",
            factor, printed[f"{kind}_resistance_temperature_factor"], 1e-12,
            "1 + α × (T − 20)", page946, "given_material_and_temperature")
        row(f"{kind}_Rdc_hot", f"{label}: Rdc при {hot} °C", "µΩ/ft",
            printed[r20_key] * printed[f"{kind}_resistance_temperature_factor"],
            printed[hot_key], .00005 if kind == "conductor" else .0005,
            "Rdc20_printed × temperature_factor_printed", page946)
        row(f"{kind}_skin_graph_abscissa", f"{label}: аргумент графика skin effect", "graph units",
            math.sqrt(electrical["frequency_hz"] * 1000 / printed[hot_key]),
            printed[f"{kind}_skin_graph_abscissa"], graph_tolerance,
            "sqrt(f × 1000 / Rdc_hot_printed[µΩ/ft])", page946)
        row(f"{kind}_wall_to_diameter", f"{label}: отношение толщины к диаметру", "1",
            wall / diameter, printed[f"{kind}_wall_to_diameter_ratio"],
            .001 if kind == "conductor" else .0001,
            "t / d", page946, "adopted_inch_geometry")

    row("solar_irradiance_conversion", "Солнечная интенсивность в единицах книги", "W/ft²",
        thermal["solar_irradiance_W_per_m2"] / convention["feet_per_metre_in_solar_conversion"] ** 2,
        printed["solar_irradiance_W_per_ft2"], .01,
        "G[W/m²] / 3.28²", page947, "given_solar_irradiance_and_book_conversion")

    conductor_loss = current ** 2 * printed["conductor_Rdc105_microohm_per_ft"] * 1e-6 * given["skin_effect_ratio_from_chart"]["conductor"]
    shell_loss = shell_current ** 2 * printed["shell_Rdc95_microohm_per_ft"] * 1e-6 * given["skin_effect_ratio_from_chart"]["shell"]
    solar_heat = thermal["solar_absorption"] * printed["solar_irradiance_W_per_ft2"] * (
        thermal["solar_exposed_surface_fraction"] * printed["shell_outer_area_in2_per_ft"] / inches_per_foot ** 2
    )
    offset = convention["kelvin_offset"]
    tk_conductor = temperatures["conductor"] + offset
    tk_shell = temperatures["shell"] + offset
    tk_ambient = temperatures["ambient"] + offset
    conductor_radiation = convention["radiation_multiplier_W_per_in2_K4"] * thermal["emissivity_conductor"] * printed["conductor_outer_area_in2_per_ft"] * (tk_conductor ** 4 - tk_shell ** 4)
    shell_radiation = convention["radiation_multiplier_W_per_in2_K4"] * thermal["emissivity_shell_outer"] * printed["shell_outer_area_in2_per_ft"] * (tk_shell ** 4 - tk_ambient ** 4)

    def convection(area, diameter, delta_temperature):
        return (convention["natural_convection_multiplier"] * area
                * thermal["pressure_factor"] ** .5 * delta_temperature ** 1.25
                / diameter ** .25)

    conductor_outer_convection = convection(
        printed["conductor_outer_area_in2_per_ft"], d,
        temperatures["conductor"] - temperatures["shell"],
    )
    conductor_inner_convection = convection(
        printed["conductor_inner_area_in2_per_ft"], d - 2 * tc,
        temperatures["conductor"] - temperatures["shell"],
    )
    shell_convection = convection(
        printed["shell_outer_area_in2_per_ft"], diameter_shell,
        temperatures["shell"] - temperatures["ambient"],
    )
    terms = {
        "conductor_loss_W_per_ft": conductor_loss,
        "shell_loss_W_per_ft": shell_loss,
        "solar_heat_W_per_ft": solar_heat,
        "conductor_radiation_W_per_ft": conductor_radiation,
        "conductor_outer_convection_W_per_ft": conductor_outer_convection,
        "conductor_inner_convection_W_per_ft": conductor_inner_convection,
        "shell_radiation_W_per_ft": shell_radiation,
        "shell_convection_W_per_ft": shell_convection,
    }
    for key, label, formula, page in (
        ("conductor_loss_W_per_ft", "Электрические потери проводника", "I² × Rdc105_printed × Kc", page946),
        ("shell_loss_W_per_ft", "Электрические потери оболочки", "(0.98 I)² × Rdc95_printed × Ks", page947),
        ("solar_heat_W_per_ft", "Поглощённый солнечный нагрев оболочки", "a_solar × G_printed × (0.5 × A_shell_printed / 144)", page947),
        ("conductor_radiation_W_per_ft", "Излучение проводника к оболочке", "36.9e−12 × εc × Ac_printed × (378⁴ − 368⁴)", page948),
        ("conductor_outer_convection_W_per_ft", "Конвекция наружной поверхности проводника", "0.0022 × Ac_printed × p^0.5 × 10^1.25 / 37.46^0.25", page948),
        ("conductor_inner_convection_W_per_ft", "Конвекция внутри проводника: только при отверстиях", "0.0022 × Aci_printed × p^0.5 × 10^1.25 / 36.6^0.25", page948),
        ("shell_radiation_W_per_ft", "Излучение оболочки наружу", "36.9e−12 × εs × As_printed × (368⁴ − 321⁴)", page948),
        ("shell_convection_W_per_ft", "Конвекция оболочки наружу", "0.0022 × As_printed × p^0.5 × 47^1.25 / 59^0.25", page948),
    ):
        row(key, label, "W/ft", terms[key], targets[key], .01, formula, page)

    def heat_totals(values):
        generated = values["conductor_loss_W_per_ft"] + values["shell_loss_W_per_ft"] + values["solar_heat_W_per_ft"]
        conductor_closed = values["conductor_radiation_W_per_ft"] + values["conductor_outer_convection_W_per_ft"]
        conductor_dissipation = conductor_closed + values["conductor_inner_convection_W_per_ft"]
        shell_dissipation = values["shell_radiation_W_per_ft"] + values["shell_convection_W_per_ft"]
        return {
            "total_generated_W_per_ft": generated,
            "conductor_dissipation_W_per_ft": conductor_dissipation,
            "shell_dissipation_W_per_ft": shell_dissipation,
            "conductor_deficit_W_per_ft": values["conductor_loss_W_per_ft"] - conductor_dissipation,
            "overall_deficit_W_per_ft": generated - shell_dissipation,
            "closed_tube_conductor_dissipation_W_per_ft": conductor_closed,
            "closed_tube_conductor_deficit_W_per_ft": values["conductor_loss_W_per_ft"] - conductor_closed,
        }

    totals = heat_totals(targets)
    for key, label, formula, page in (
        ("total_generated_W_per_ft", "Всего тепловыделение с солнцем", "149.22 + 136.67 + 512.98", page947),
        ("conductor_dissipation_W_per_ft", "Теплоотдача проводника при отверстиях", "91.92 + 22.32 + 21.93", page948),
        ("shell_dissipation_W_per_ft", "Теплоотдача оболочки наружу", "411.76 + 217.17", page948),
    ):
        row(key, label, "W/ft", totals[key], targets[key], .01, formula, page,
            "sum_of_printed_rounded_terms")
    totals["basis"] = "sums_of_printed_rounded_terms"
    totals["unrounded_term_sums"] = heat_totals(terms)
    totals["cooling_sufficient_at_specified_temperatures"] = (
        totals["conductor_deficit_W_per_ft"] <= 0
        and totals["overall_deficit_W_per_ft"] <= 0
    )
    totals["thermal_equilibrium_was_solved"] = False
    totals["interpretation_ru"] = "Положительные дефициты подтверждают недостаточность теплоотдачи при заданных 105/95 °C; это ожидаемый вывод примера, а не ошибка проверки."
    return {
        "schema": "ipb-agrawal-reference-v1",
        "source": copy.deepcopy(source["source"]),
        "rows": rows,
        "arithmetic_passed": all(item["passed"] for item in rows),
        "inputs": {
            "given": copy.deepcopy(given),
            "book_conventions": copy.deepcopy(convention),
            "printed_intermediates": copy.deepcopy(printed),
            "femm_geometry_mm": _geometry_mm(source),
        },
        "totals": totals,
        "high_precision_geometry": _high_precision_geometry(source),
        "assumptions": list(source["assumptions"]),
        "electromagnetic_targets": {
            "conductor_loss_W_per_m": targets["conductor_loss_W_per_ft"] / foot_m,
            "shell_loss_W_per_m": targets["shell_loss_W_per_ft"] / foot_m,
            "shell_current_rms_A": shell_current,
            "shell_current_ratio": electrical["shell_current_ratio_assumed"],
            "total_loss_three_phase_W_per_m": 3 * (targets["conductor_loss_W_per_ft"] + targets["shell_loss_W_per_ft"]) / foot_m,
            "conductor_skin_effect_ratio": given["skin_effect_ratio_from_chart"]["conductor"],
            "shell_skin_effect_ratio": given["skin_effect_ratio_from_chart"]["shell"],
            "temperature_conductor_C": temperatures["conductor"],
            "temperature_shell_C": temperatures["shell"],
        },
    }


def render_reference_markdown(report):
    """Render the supplied report without recalculating or invoking a solver."""
    def number(value):
        return format(value, ".10g")

    def cell(value):
        return str(value).replace("|", "\\|").replace("\n", " ")

    source = report["source"]
    given = report["inputs"]["given"]
    geometry = given["geometry_in"]
    electrical = given["electrical"]
    material = given["materials"]
    temperature = given["specified_temperatures_C"]
    lines = [
        "# Agrawal: пример 31.1",
        "",
        f"Источник: {source['author']}, *{source['title']}*, §{source['section']}, "
        f"печатные страницы {', '.join(source['printed_pages'])}; PDF: {', '.join(map(str, source['pdf_pages']))}.",
        "",
        f"Воспроизводится проверка теплового баланса при заданных {number(temperature['conductor'])}/"
        f"{number(temperature['shell'])} °C и окружающей среде {number(temperature['ambient'])} °C. "
        "Это не решение установившихся температур. Числа W/ft относятся к одной фазе с её оболочкой.",
        "",
        f"Арифметика напечатанных формул: **{'PASS' if report['arithmetic_passed'] else 'FAIL'}**. "
        "Допуски относятся к округлению книги; они не являются допусками FEMM или физической модели.",
        "",
        "## Исходные данные и округление",
        "",
        f"Размеры в дюймах: проводник {number(geometry['conductor_outer_diameter'])} × {number(geometry['conductor_wall'])}, "
        f"оболочка {number(geometry['shell_outer_diameter'])} × {number(geometry['shell_wall'])}; "
        f"шаг фаз {number(geometry['phase_pitch'])}. "
        f"Ток {number(electrical['phase_current_rms_A'])} A RMS, частота {number(electrical['frequency_hz'])} Hz, "
        f"ρ20={number(material['rho20_ohm_m'])} Ω·m, α={number(material['alpha_per_K'])} K⁻¹. "
        "В FEMM используется точный перевод этих размеров через 1 inch = 0.0254 m.",
        "",
        "В таблице геометрические строки воспроизводят площади с π=3.14, что следует из напечатанных чисел. "
        "Последующие строки используют округлённые промежуточные сопротивления и площади автора; "
        "итоги суммируют напечатанные слагаемые. Отдельный раздел ниже использует math.pi без промежуточного округления.",
        "",
        "## Воспроизведение напечатанной арифметики",
        "",
        "| Величина | Единица | Книга | Расчёт | Абс. разница | Допуск | Проверка | Страница |",
        "|---|---|---:|---:|---:|---:|---|---|",
    ]
    for item in report["rows"]:
        values = [
            item["label_ru"], item["unit"], number(item["book_value"]),
            number(item["calculated_value"]), number(item["absolute_difference"]),
            number(item["tolerance"]), "PASS" if item["passed"] else "FAIL", item["source_page"],
        ]
        lines.append("| " + " | ".join(cell(v) for v in values) + " |")
    lines.extend(["", "### Формулы", ""])
    for item in report["rows"]:
        lines.append(f"- **{item['label_ru']}**: `{item['formula']}`. Основа: `{item['basis']}`.")

    totals = report["totals"]
    lines.extend([
        "", "## Тепловой баланс", "",
        f"Из напечатанных слагаемых: тепловыделение с солнцем {number(totals['total_generated_W_per_ft'])} W/ft, "
        f"наружная теплоотдача {number(totals['shell_dissipation_W_per_ft'])} W/ft; "
        f"дефицит {number(totals['overall_deficit_W_per_ft'])} W/ft.",
        "",
        f"Проводник при наличии отверстий отдаёт {number(totals['conductor_dissipation_W_per_ft'])} W/ft; "
        f"дефицит {number(totals['conductor_deficit_W_per_ft'])} W/ft. "
        f"Для замкнутой трубы без отверстий теплоотдача {number(totals['closed_tube_conductor_dissipation_W_per_ft'])} W/ft, "
        f"дефицит {number(totals['closed_tube_conductor_deficit_W_per_ft'])} W/ft.",
        "", totals["interpretation_ru"],
        "", "## Геометрия и сопротивление без промежуточного округления", "",
        "Здесь применены принятые дюймовые размеры, точный перевод в SI и math.pi. "
        "Эти сопротивления подходят для вычисления эффективного P/(I²Rdc) по результатам FEMM. "
        "Они не подменяют округлённые сопротивления в воспроизведении книги.",
        "",
        "| Область | Сечение, m² | Rdc20, Ω/m | Rdc при заданной T, Ω/m |",
        "|---|---:|---:|---:|",
    ])
    for kind, label in (("conductor", "Проводник"), ("shell", "Оболочка")):
        values = report["high_precision_geometry"][kind]
        lines.append(f"| {label} | {number(values['cross_section_area_m2'])} | "
                     f"{number(values['Rdc20_ohm_per_m'])} | {number(values['Rdc_at_temperature_ohm_per_m'])} |")
    target = report["electromagnetic_targets"]
    lines.extend([
        "", "## Электромагнитные ориентиры книги", "",
        f"Проводник {number(target['conductor_loss_W_per_m'])} W/m; "
        f"оболочка {number(target['shell_loss_W_per_m'])} W/m на фазу. "
        f"Все три фазы {number(target['total_loss_three_phase_W_per_m'])} W/m. "
        f"Предположенный ток каждой оболочки {number(target['shell_current_rms_A'])} A RMS.",
        "",
        "Солнечный нагрев в эти электрические потери не входит. Точное совпадение FEMM с книжными "
        "оценками не задаётся как условие прохождения: FEMM рассчитывает токи оболочек и пространственное распределение поля.",
        "", "## Допущения и ограничения", "",
    ])
    lines.extend(f"- {item}" for item in report["assumptions"])
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--outdir", required=True, type=Path)
    args = parser.parse_args(argv)
    report = calculate_reference()
    args.outdir.mkdir(parents=True, exist_ok=True)
    (args.outdir / "reference.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n", encoding="utf-8",
    )
    (args.outdir / "reference.md").write_text(render_reference_markdown(report), encoding="utf-8")
    print(f"Agrawal arithmetic: {'PASS' if report['arithmetic_passed'] else 'FAIL'}; report: {args.outdir}")
    return 0 if report["arithmetic_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
