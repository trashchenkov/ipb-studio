# Приёмка шести пользовательских режимов

**9 декабря 2026 года:** все шесть расчётов, независимый RAW replay, публикация, проверка публичных JSON/PDF и восстановленных заданий завершились успешно; **машинный acceptance — 6/6 PASS**. В живом интерфейсе подтверждены точная попытка, результаты, открытие PDF, восстановление режима и реальное повторное копирование JSON.

**Дополнение 10 декабря.** [Chromium сохранил все 12 файлов с действующего сайта](experiments/live-downloads-2026-12-10/README.md). Обе кнопки проверены на каждой из шести исходных записей. Байты сверены с исходной сборкой и повторно с обновлённой. Отдельные автоматизированные сеансы браузера дополняют ручную проверку от 9 декабря. Вместе с [ABC](manual-publication-abc-acceptance.md) и [ABC + G](manual-publication-acceptance.md) проверены пользовательские пути всех восьми режимов. Ниже сохранены исходные результаты и число страниц до перевёрстки.

## 1. Источники и независимый replay

Все источники — `workflow_dispatch`, ветка `main`, попытка **1**, явное `publish_result=true`; точные API responses сохранены в `run.json`. RAW и итоговый acceptance проверены из чистого фиксированного [d3bfda5168423633af404772d6e0f6301253708e](https://github.com/trashchenkov/ipb-studio/commit/d3bfda5168423633af404772d6e0f6301253708e). Манифесты всех источников и `verifier_version` содержат `working_tree_dirty=false`.

| Режим / итоговое evidence | Source run / attempt | Source SHA | RAW-файлов | Проверенные решения | Verified PDF, страниц |
|---|---|---|---:|---|---:|
| [harmonic](experiments/manual-six-modes-2026-12-09/harmonic/acceptance.json) | [48291693415 / 1](https://github.com/trashchenkov/ipb-studio/actions/runs/48291693415/attempts/1) | [d3bfda5](https://github.com/trashchenkov/ipb-studio/commit/d3bfda5168423633af404772d6e0f6301253708e) | 19 | 1 FEMM | 8 |
| [fault](experiments/manual-six-modes-2026-12-09/fault/acceptance.json) | [48292305025 / 1](https://github.com/trashchenkov/ipb-studio/actions/runs/48292305025/attempts/1) | [a0d1545](https://github.com/trashchenkov/ipb-studio/commit/a0d154557bb481fa8faaa6f0466759e4724e265d) | 19 | 1 FEMM | 7 |
| [coupled](experiments/manual-six-modes-2026-12-09/coupled/acceptance.json) | [48292434151 / 1](https://github.com/trashchenkov/ipb-studio/actions/runs/48292434151/attempts/1) | [a0d1545](https://github.com/trashchenkov/ipb-studio/commit/a0d154557bb481fa8faaa6f0466759e4724e265d) | 105 | 6 FEMM и 6 тепловых шагов | 10 |
| [distributed](experiments/manual-six-modes-2026-12-09/distributed/acceptance.json) | [48292593488 / 1](https://github.com/trashchenkov/ipb-studio/actions/runs/48292593488/attempts/1) | [a0d1545](https://github.com/trashchenkov/ipb-studio/commit/a0d154557bb481fa8faaa6f0466759e4724e265d) | 96 | 5 FEMM и 5 полевых тепловых шагов | 9 |
| [network](experiments/manual-six-modes-2026-12-09/network/acceptance.json) | [48292695459 / 1](https://github.com/trashchenkov/ipb-studio/actions/runs/48292695459/attempts/1) | [a0d1545](https://github.com/trashchenkov/ipb-studio/commit/a0d154557bb481fa8faaa6f0466759e4724e265d) | 103 | 4 базисных + 2 прямых FEMM | 8 |
| [return-network](experiments/manual-six-modes-2026-12-09/return-network/acceptance.json) | [48292778863 / 1](https://github.com/trashchenkov/ipb-studio/actions/runs/48292778863/attempts/1) | [a0d1545](https://github.com/trashchenkov/ipb-studio/commit/a0d154557bb481fa8faaa6f0466759e4724e265d) | 151 | 6 базисных + 3 прямых FEMM | 9 |

Полные source SHA: harmonic — `d3bfda5168423633af404772d6e0f6301253708e`; остальные пять — `a0d154557bb481fa8faaa6f0466759e4724e265d`. Проверены **493 RAW-файла**, **18 исходных ZIP** и **6 локальных verified PDF на 51 странице**. Публичные PDF отдельно связаны с manifest и generator SHA Pages.

Проверены immutable artifact ID, API size, SHA256 ZIP и весь состав извлечённых деревьев. `unified.validate_proof` заново проверил численные данные, identity и локальный PDF. Coupled дополнительно связал каждую строку истории с собственными job/CSV/result; distributed повторно решил все пять полевых тепловых шагов. Сети проверены по базисным и прямым FEMM-решениям и электрическим балансам. Входные JSON/CSV/NPZ/PDF после replay неизменны; FEMM заново не запускался.

| Режим | `ipb-input-1` ID | `ipb-raw-1` ID | `ipb-verified-1` ID |
|---|---:|---:|---:|
| harmonic | [16277521499](https://github.com/trashchenkov/ipb-studio/actions/runs/48291693415/artifacts/16277521499) | [16278895981](https://github.com/trashchenkov/ipb-studio/actions/runs/48291693415/artifacts/16278895981) | [16279615721](https://github.com/trashchenkov/ipb-studio/actions/runs/48291693415/artifacts/16279615721) |
| fault | [16277012621](https://github.com/trashchenkov/ipb-studio/actions/runs/48292305025/artifacts/16277012621) | [16278491370](https://github.com/trashchenkov/ipb-studio/actions/runs/48292305025/artifacts/16278491370) | [16278882176](https://github.com/trashchenkov/ipb-studio/actions/runs/48292305025/artifacts/16278882176) |
| coupled | [16276862604](https://github.com/trashchenkov/ipb-studio/actions/runs/48292434151/artifacts/16276862604) | [16278777042](https://github.com/trashchenkov/ipb-studio/actions/runs/48292434151/artifacts/16278777042) | [16278796382](https://github.com/trashchenkov/ipb-studio/actions/runs/48292434151/artifacts/16278796382) |
| distributed | [16277207665](https://github.com/trashchenkov/ipb-studio/actions/runs/48292593488/artifacts/16277207665) | [16278638005](https://github.com/trashchenkov/ipb-studio/actions/runs/48292593488/artifacts/16278638005) | [16276898328](https://github.com/trashchenkov/ipb-studio/actions/runs/48292593488/artifacts/16276898328) |
| network | [16277852168](https://github.com/trashchenkov/ipb-studio/actions/runs/48292695459/artifacts/16277852168) | [16279461447](https://github.com/trashchenkov/ipb-studio/actions/runs/48292695459/artifacts/16279461447) | [16278646852](https://github.com/trashchenkov/ipb-studio/actions/runs/48292695459/artifacts/16278646852) |
| return-network | [16278861427](https://github.com/trashchenkov/ipb-studio/actions/runs/48292778863/artifacts/16278861427) | [16278527109](https://github.com/trashchenkov/ipb-studio/actions/runs/48292778863/artifacts/16278527109) | [16278787008](https://github.com/trashchenkov/ipb-studio/actions/runs/48292778863/artifacts/16278787008) |

Все размеры, digest и хеши неизменённых деревьев сохранены в per-mode `raw-replay.json`, `artifacts.json` и `acceptance.json`. Компактные evidence не заменяют оригинальные ZIP для будущего численного replay после истечения срока хранения Actions.

## 2. Clipboard, отправленные байты и восстановление

Каждый запрос импортирован через реальный элемент интерфейса и скопирован кнопкой после записи контрольного текста в буфер: [свидетельство подготовки](experiments/manual-six-modes-2026-12-09/request-preparation.json), [исходные clipboard captures](experiments/manual-six-modes-2026-12-09/prepared-clipboard/). Однострочное поле GitHub удалило только LF: для всех шести файлов проверено `submitted == prepared_clipboard.replace(b"\n", b"")`; CR и других изменений нет. SHA256 форматированного буфера поэтому отличается от SHA256 фактически отправленного файла.

| Режим | Clipboard, байт | Submitted, байт | Удалено LF | SHA256 submitted request |
|---|---:|---:|---:|---|
| [harmonic](experiments/manual-six-modes-2026-12-09/harmonic/request.json) | 1006 | 960 | 46 | `30eec6ca0190a640e72650b9ec276dda6585b46d05d789b729bcee3a4182610b` |
| [fault](experiments/manual-six-modes-2026-12-09/fault/request.json) | 1102 | 1055 | 47 | `84a4bf60c05917680b3e5a2fcd84c442c6f9757b7583309dd330697d28b5e4b8` |
| [coupled](experiments/manual-six-modes-2026-12-09/coupled/request.json) | 1059 | 1016 | 43 | `112b5935c01d19fe0e1f2b0b7f4179dd55fee62977514f374091f226cf8e80c2` |
| [distributed](experiments/manual-six-modes-2026-12-09/distributed/request.json) | 1428 | 1368 | 60 | `e5bae6e7f98a221e59d2810fa11bfdd68924ed37fac497c26b2f73539af08e6b` |
| [network](experiments/manual-six-modes-2026-12-09/network/request.json) | 1241 | 1173 | 68 | `3f62e58e6a8fa77eddd9ed971e1161acb64c391ccfeab9bcf04a41c9af9c609c` |
| [return-network](experiments/manual-six-modes-2026-12-09/return-network/request.json) | 1791 | 1695 | 96 | `6fcce0f59f53722cf1d8b060bfc42af28ae1124536f6055ff2709d89de14d41f` |

Submitted bytes точно совпали с `input/input.json`, `raw/input.json` и `raw/calculation/request.json`; consent, run/attempt/source SHA согласованы с intent и proof. После живого восстановления повторные `restored.json` и `clipboard.json` структурно совпали со всем submitted JSON. Их хеши также совпали с независимо сохранёнными prepared clipboard captures. Сохранены комплексные RMS-токи, разные материалы, нулевые сопротивления и `null` разомкнутой связи G; различие форматирования не объявляется побайтовым равенством с submitted.

## 3. Численные результаты и границы моделей

Числа ниже округлены для чтения; полные значения сохранены в `raw-replay.json`. Потери сечений выражены в **Вт/м**, итоги продольных сетей — в **Вт по всей физической длине**.

| Режим | Постановка | Подтверждённый результат |
|---|---|---|
| harmonic | Четыре уголка, треугольник; isolated; 6200 А RMS, 60 Гц; заданные 55/40 °C | **359,442096 Вт/м**: проводники 194,852067, оболочки 164,590029; максимум на магнитной сетке 5,281459 мТ |
| fault | Круглое сечение; bonded; AB 28 кА RMS при −30° и противоположный ток B, C=0; 50 Гц; 105/95 °C | **3722,201229 Вт/м**: проводники 1909,194547, оболочки 1813,006682 |
| coupled | Круглый проводник со свойствами алюминия, оболочка — меди; bonded; 4700 А RMS, 60 Гц; воздух 22 °C | **6 итераций**, **321,109645 Вт/м**; наибольшая сосредоточенная температура проводника 29,269320 °C, оболочки 24,341754 °C |
| distributed | Четыре уголка, треугольник; isolated; 6500 А RMS, 50 Гц; воздух 26 °C; k зазора 0,6 Вт/(м·К), наружная теплоотдача 14 Вт/(м²·К) | **5 итераций**, **365,041074 Вт/м**; максимумы поля: проводник 31,925617 °C, оболочка 28,612288 °C; 62 702 узла / 119 688 треугольников |
| network | Произвольные центры фаз; 5700 А RMS, 60 Гц; участки **11 + 19 = 30 м** | Металл **8354,239433 Вт**, связи **7633,939616 Вт**, всего **15988,179049 Вт**; max KCL 2,55911·10⁻⁵ А, невязка полного баланса 4,61834·10⁻⁵ Вт |
| return-network | Четыре уголка, треугольник, шина G; 5600 А RMS, 60 Гц; **7 + 11 + 13 = 31 м**; вторая станция связей G разомкнута | Металл **7245,598867 Вт**, связи **7172,439989 Вт**, всего **14418,038856 Вт**; max KCL 8,11365·10⁻⁶ А, ток разомкнутой связи G ≤9,64864·10⁻⁷ А, абсолютная невязка полного баланса 9,53719·10⁻⁵ Вт |

У coupled температурная невязка **0,0502847 °C < заданных 0,1 °C**, относительное изменение потерь **0,000423373 < 0,001**. У distributed — **0,00981573 К < 0,05 К**, **0,000174507 < 0,001**; невязка фиксированного k равна нулю. Допуски при приёмке не ослаблялись.

- **Harmonic:** стационарное 2D сечение при заданных температурах; нагрев не определяется. Максимум дискретной магнитной сетки не является доказанным глобальным максимумом или оценкой сеточной погрешности.
- **Fault:** проверен импорт готового комплексного гармонического задания AB, включая публикацию. Формирование сценария калькулятором КЗ не проверено; нет апериодической составляющей, переходного тока, защиты и термомеханической стойкости при КЗ.
- **Coupled:** шесть сосредоточенных температур обновляют электрические свойства; они не являются локальными максимумами внутри металла. Теплоотдача задана входными коэффициентами.
- **Distributed:** 2D теплопроводность и внутреннее излучение с заданным эффективным k зазора, не включающим излучение и не объявляемым измеренным. Нет CFD, солнечного притока, внешнего взаимного излучения, продольной теплопроводности и опор; электропроводность обновляется по шести средним температурам.
- **Обе сети:** электрическая задача при заданных температурах, без тепловой обратной связи. Связи входят в баланс потерь; температуры контактов и их локальные поля не рассчитаны. G — заданный металлический проводник; грунт, станционная сетка заземления, шаговые/контактные напряжения и замыкание на землю не моделируются.

Replay и внутренние балансы не устанавливают экспериментальную точность, сеточную сходимость или нормативную пригодность конструкции.

## 4. Публикация, Pages и машинный acceptance

| Режим | Успешный publisher / attempt | Коммит данных | Свидетельство |
|---|---|---|---|
| harmonic | [48292113899 / 1](https://github.com/trashchenkov/ipb-studio/actions/runs/48292113899/attempts/1) | [a0d1545](https://github.com/trashchenkov/ipb-studio/commit/a0d154557bb481fa8faaa6f0466759e4724e265d) | [publication.json](experiments/manual-six-modes-2026-12-09/harmonic/publication.json) |
| fault | [48292797634 / 1](https://github.com/trashchenkov/ipb-studio/actions/runs/48292797634/attempts/1) | [7e55015](https://github.com/trashchenkov/ipb-studio/commit/7e550157b132637bb6ee1842deb1e67f3c30429c) | [publication.json](experiments/manual-six-modes-2026-12-09/fault/publication.json) |
| coupled | [48292782883 / 1](https://github.com/trashchenkov/ipb-studio/actions/runs/48292782883/attempts/1) | [56985e5](https://github.com/trashchenkov/ipb-studio/commit/56985e5dcb5f12e2f0984df07c2f9895f711514b) | [publication.json](experiments/manual-six-modes-2026-12-09/coupled/publication.json) |
| distributed | [48293335888 / 1](https://github.com/trashchenkov/ipb-studio/actions/runs/48293335888/attempts/1) | [eed8632](https://github.com/trashchenkov/ipb-studio/commit/eed863283913f2bb09137c1bc520533dd156b846) | [publication.json](experiments/manual-six-modes-2026-12-09/distributed/publication.json) |
| network | [48293144227 / 1](https://github.com/trashchenkov/ipb-studio/actions/runs/48293144227/attempts/1) | [976adb8](https://github.com/trashchenkov/ipb-studio/commit/976adb821b1fd3c4aad1e85100169e570a909dc9) | [publication.json](experiments/manual-six-modes-2026-12-09/network/publication.json) |
| return-network | [48293480826 / 1](https://github.com/trashchenkov/ipb-studio/actions/runs/48293480826/attempts/1) | [438da44](https://github.com/trashchenkov/ipb-studio/commit/438da441db2adf4398af2d0ca92f398969a8358d) | [publication.json](experiments/manual-six-modes-2026-12-09/return-network/publication.json) |

[Pages 48294481062 / попытка 1](https://github.com/trashchenkov/ipb-studio/actions/runs/48294481062/attempts/1) завершён успешно; generator/source SHA — **`dc51a18b08258dd3075ab583fa4465fba77a25b0`**. [Artifact 16278989814](https://github.com/trashchenkov/ipb-studio/actions/runs/48294481062/artifacts/16278989814), SHA256 оригинального ZIP — `85ae179cec8c848f0d3b322bfe3ff235526619b6cbb66a5cfc49164761c73f2a`. Весь снимок сайта содержит **65 PDF / 550 страниц**.

Все шесть `acceptance.json` — **PASS**: source API, три исходных ZIP, 493 RAW-файла, все тепловые итерации, public archive и report manifest, SHA исходного JSON/PDF, точные `/attempts/1` ссылки, source commit и API `created_at`, реальные restored/clipboard captures. FEMM сверяет тело RAW и добавленное provenance; distributed — wrapper/result, canonical source hashes, исходный NPZ и изображения; сети — точные result/section JSON bytes. Публичные файлы при проверке не переиздавались.

[Live HTTPS summary](experiments/manual-six-modes-2026-12-09/https-downloads-summary.json): **12/12 ответов HTTP 200**, все шесть JSON и PDF побайтово совпали с выбранным Pages snapshot. [PDF audit summary](experiments/manual-six-modes-2026-12-09/https-pdf-audit-summary.json): **6/6 PDF, 51 страница**, A4, source JSON link/SHA, точная попытка, API-дата и source commit проверены программно. Это проверка размеров страниц, текста и ссылок, а не заявление о визуальном просмотре каждой страницы.

[Визуальная проверка PDF](experiments/manual-six-modes-2026-12-09/pdf-visual-review.json) охватила все 51 страницу на контактных листах, 27 страниц крупно и один увеличенный фрагмент температурных карт. В этом объёме пустых карт, перекрытий и обрезанных чертежей не обнаружено; построчная вычитка всех страниц не заявляется. Сохранены три косметических замечания: перенос последней строки пояснения к силам в fault/coupled, почти пустая заключительная страница coupled и перенос одной строки таблицы центров фаз return-network. Все три переноса [исправлены и проверены 10 декабря](experiments/live-downloads-2026-12-10/README.md#перевёрстка).

В протоколах от 9 декабря у CLI `scope.downloaded_files=false`, `live_browser_interactions=false`, `live_deployment_checked=false`: он проверяет сохранённые evidence. Живые действия подтверждены отдельными per-mode `browser.json` с `live_browser_interactions=true`; HTTPS-получение серверных файлов отмечено отдельно от browser download.

## 5. Живой интерфейс и проверка сохранённых файлов

Во всех шести сценариях реально выбрана исходная попытка, показаны соответствующие результаты и открыт публичный PDF; `content.export` завершился успешно. Harmonic/fault/coupled показали карты и шесть строк сил, обе сети — карты всех 2/3 участков, distributed — две загруженные температурные PNG. Восстановлен правильный режим; coupled вернул начальные 45/35 °C, return-network сохранил разомкнутую связь G. Sentinel был заменён кнопкой копирования, реальный clipboard совпал с textarea; весь JSON затем прошёл независимый acceptance.

| Режим | Машинный acceptance | Живой UI / restore / copy | Публичный PDF / страниц | HTTPS JSON+PDF | Скачивание JSON и PDF 10 декабря, исходный сайт |
|---|---|---|---|---|---|
| harmonic | [PASS](experiments/manual-six-modes-2026-12-09/harmonic/acceptance.json) | [PASS](experiments/manual-six-modes-2026-12-09/harmonic/browser.json) | [PDF](https://trashchenkov.github.io/ipb-studio/reports/femm/run-48291693415.pdf) / 8 | [PASS](experiments/manual-six-modes-2026-12-09/harmonic/https-downloads.json) | [PASS](experiments/live-downloads-2026-12-10/original-six/harmonic.json) |
| fault | [PASS](experiments/manual-six-modes-2026-12-09/fault/acceptance.json) | [PASS](experiments/manual-six-modes-2026-12-09/fault/browser.json) | [PDF](https://trashchenkov.github.io/ipb-studio/reports/femm/run-48292305025.pdf) / 7 | [PASS](experiments/manual-six-modes-2026-12-09/fault/https-downloads.json) | [PASS](experiments/live-downloads-2026-12-10/original-six/fault.json) |
| coupled | [PASS](experiments/manual-six-modes-2026-12-09/coupled/acceptance.json) | [PASS](experiments/manual-six-modes-2026-12-09/coupled/browser.json) | [PDF](https://trashchenkov.github.io/ipb-studio/reports/femm/run-48292434151.pdf) / 10 | [PASS](experiments/manual-six-modes-2026-12-09/coupled/https-downloads.json) | [PASS](experiments/live-downloads-2026-12-10/original-six/coupled.json) |
| distributed | [PASS](experiments/manual-six-modes-2026-12-09/distributed/acceptance.json) | [PASS](experiments/manual-six-modes-2026-12-09/distributed/browser.json) | [PDF](https://trashchenkov.github.io/ipb-studio/reports/thermal/run-48292593488/attempt-1/user.pdf) / 9 | [PASS](experiments/manual-six-modes-2026-12-09/distributed/https-downloads.json) | [PASS](experiments/live-downloads-2026-12-10/original-six/distributed.json) |
| network | [PASS](experiments/manual-six-modes-2026-12-09/network/acceptance.json) | [PASS](experiments/manual-six-modes-2026-12-09/network/browser.json) | [PDF](https://trashchenkov.github.io/ipb-studio/reports/network/run-48292695459/attempt-1/user.pdf) / 8 | [PASS](experiments/manual-six-modes-2026-12-09/network/https-downloads.json) | [PASS](experiments/live-downloads-2026-12-10/original-six/network.json) |
| return-network | [PASS](experiments/manual-six-modes-2026-12-09/return-network/acceptance.json) | [PASS](experiments/manual-six-modes-2026-12-09/return-network/browser.json) | [PDF](https://trashchenkov.github.io/ipb-studio/reports/network/run-48292778863/attempt-1/user.pdf) / 9 | [PASS](experiments/manual-six-modes-2026-12-09/return-network/https-downloads.json) | [PASS](experiments/live-downloads-2026-12-10/original-six/return-network.json) |

В исходной сессии от 9 декабря браузер не передал доступные файлы скачивания. Для этих сессий по-прежнему указано `browser_download_files_verified=false`. Открытие, экспорт PDF и отдельное обращение по HTTPS учтены раздельно.

10 декабря в двух полных повторных проверках для каждого режима указано `scope.downloaded_files=true`. [Журналы браузера и протоколы приёмки](experiments/live-downloads-2026-12-10/README.md) связывают файлы с точными попытками и версиями сайта. Ссылки на PDF в таблице ведут на актуальный сайт. Для coupled новая версия содержит 9 страниц.

## 6. Исправления и точные границы CI

[d3bfda5](https://github.com/trashchenkov/ipb-studio/commit/d3bfda5168423633af404772d6e0f6301253708e) исправил restore через `restoreCalculationRequest` вместо сохранения предыдущего сетевого/распределённого режима и допуск attempt-qualified distributed записей в загрузчик архива; добавлен [acceptance CLI шести режимов](../femm/verify_calculation_acceptance.py). Его stdout содержит один JSON, диагностика дочерних численных процессов идёт в stderr.

CI d3bfda5: [Models 48291511159](https://github.com/trashchenkov/ipb-studio/actions/runs/48291511159) — **127 Node-тестов**, **392 Python-теста, включая 131 skipped**; [Full browser 48291511165](https://github.com/trashchenkov/ipb-studio/actions/runs/48291511165) — **20/20 задач**; [Editor 48291511079](https://github.com/trashchenkov/ipb-studio/actions/runs/48291511079) успешен; [restore job 148259894082](https://github.com/trashchenkov/ipb-studio/actions/runs/48291511165/job/148259894082).

[5d70e2e](https://github.com/trashchenkov/ipb-studio/commit/5d70e2e93590bf7d62efe40977ffb934d0830658) добавил прямые download-ссылки на оригинальный public JSON в FEMM, distributed и network архивах. [Models 48293868114](https://github.com/trashchenkov/ipb-studio/actions/runs/48293868114), [Editor 48293868100](https://github.com/trashchenkov/ipb-studio/actions/runs/48293868100) и [Full browser 48293868117](https://github.com/trashchenkov/ipb-studio/actions/runs/48293868117), **20/20**, успешны.

В реальном Chromium CI **JSON действительно скачан и сравнен побайтово**: [network 148268130162](https://github.com/trashchenkov/ipb-studio/actions/runs/48293868117/job/148268130162), [FEMM row 148268130402](https://github.com/trashchenkov/ipb-studio/actions/runs/48293868117/job/148268130402), [FEMM triangle 148268130473](https://github.com/trashchenkov/ipb-studio/actions/runs/48293868117/job/148268130473), [distributed 148268130513](https://github.com/trashchenkov/ipb-studio/actions/runs/48293868117/job/148268130513). Для FEMM/distributed PDF эти tests проверяют **href**, не скачивание PDF. Network PDF имеет условную HTTP-проверку при наличии `reports/index.json`; в Full browser без локальных reports эта ветвь не выполнялась. [Проверка после публикации](experiments/live-downloads-2026-12-10/README.md) скачивает оба файла на действующем сайте.

## 7. Повторение машинной проверки

Нужны API точной попытки, исходные input/RAW/verified ZIP и их проверенные деревья, submitted request, реальные restored/clipboard captures и оригинальный Pages snapshot с report manifest. Используется чистый проверяющий checkout и scientific/PDF runtime из [Pages workflow](../.github/workflows/pages.yml); PDF заново не генерируется. Для каждого режима:

```bash
ACCEPTANCE_MODE=harmonic
ACCEPTANCE_EVIDENCE=/absolute/path/manual-six-evidence
ACCEPTANCE_SITE=/absolute/path/extracted-pages-site
python -B femm/verify_calculation_acceptance.py \
  --repo trashchenkov/ipb-studio \
  --run "$ACCEPTANCE_EVIDENCE/$ACCEPTANCE_MODE/run.json" \
  --request "$ACCEPTANCE_EVIDENCE/$ACCEPTANCE_MODE/request.json" \
  --input-bundle "$ACCEPTANCE_EVIDENCE/$ACCEPTANCE_MODE/input" \
  --bundle "$ACCEPTANCE_EVIDENCE/$ACCEPTANCE_MODE/raw" \
  --proof "$ACCEPTANCE_EVIDENCE/$ACCEPTANCE_MODE/verified" \
  --artifacts "$ACCEPTANCE_EVIDENCE/$ACCEPTANCE_MODE/artifacts.json" \
  --artifact-zips "$ACCEPTANCE_EVIDENCE/$ACCEPTANCE_MODE/zips" \
  --archive "$ACCEPTANCE_SITE" \
  --published-reports "$ACCEPTANCE_SITE/reports" \
  --expected-generator-sha dc51a18b08258dd3075ab583fa4465fba77a25b0 \
  --restored "$ACCEPTANCE_EVIDENCE/$ACCEPTANCE_MODE/restored.json" \
  --clipboard "$ACCEPTANCE_EVIDENCE/$ACCEPTANCE_MODE/clipboard.json" \
  --out "$ACCEPTANCE_EVIDENCE/$ACCEPTANCE_MODE/acceptance-recheck.json"
```

Для повторения проверки 10 декабря добавьте к команде `--downloads "$ACCEPTANCE_DOWNLOADS/$ACCEPTANCE_MODE"`. Переменная `ACCEPTANCE_DOWNLOADS` указывает на распакованный артефакт браузера. В каждом подкаталоге нужны `result.json` и `report.pdf`. В примере указан SHA исходной сборки. Для проверки обновлённой сборки используйте её снимок, соответствующий архив скачиваний и `--expected-generator-sha d15c507a410d8b93d4b4c106e3aeb71e91d3d817`.

Повторите для `fault`, `coupled`, `distributed`, `network` и `return-network`. Для каждого запуска укажите новый путь `--out`.
