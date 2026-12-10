# Проверка скачивания с действующего сайта 10 декабря 2026 года

**Восемь опубликованных расчётов, 18 файлов, все контрольные суммы совпали до и после обновления PDF.** Проверены восемь JSON с результатами, восемь PDF и два JSON с заданиями электротепловых сетей. [Опубликованный архив](https://trashchenkov.github.io/ipb-studio/) открыт в Chromium 141.0.7390.37 с Playwright 1.56.1. [Проверка](../../../tests/live-publication-downloads.cjs) использует общедоступные HTTPS-страницы и штатные кнопки. [Workflow](../../../.github/workflows/live-publication-downloads.yml) повторяет её после успешного развёртывания Pages.

Расчёты запущены вручную через GitHub Actions. В исходных сессиях сверены результаты, восстановление задания и буфер обмена. Для [шести режимов от 9 декабря](../../manual-six-mode-acceptance.md) файлы, скачанные в первой сессии, остались недоступны. Нативные события скачивания и байты подтверждены отдельными автоматизированными сеансами Chromium на тех же записях. Это составная проверка пользовательского пути. Первоначальные журналы сохранены без изменений.

## Три свидетельства

| Сайт и проверка | Файлы | Доказательства |
|---|---:|---|
| Исходный сайт, [48509952661/1](https://github.com/trashchenkov/ipb-studio/actions/runs/48509952661/attempts/1) | 12/12 | [Кнопки и SHA-256](original-six/downloads.json) · [ZIP 16386210453](original-six/origin.json) |
| Исходный сайт, [48510725349/1](https://github.com/trashchenkov/ipb-studio/actions/runs/48510725349/attempts/1) | 18/18 | [Кнопки и SHA-256](original-eight/downloads.json) · [ZIP 16387575555](original-eight/origin.json) |
| После перевёрстки, [48511215749/1](https://github.com/trashchenkov/ipb-studio/actions/runs/48511215749/attempts/1) | 18/18 | [Кнопки и SHA-256](updated-eight/downloads.json) · [ZIP 16385916162](updated-eight/origin.json) |

Для исходной версии использован [снимок Pages 48294481062/1](https://github.com/trashchenkov/ipb-studio/actions/runs/48294481062/attempts/1), артефакт 16278989814, генератор `dc51a18b`. Для новой версии использован [снимок Pages 48510796747/1](https://github.com/trashchenkov/ipb-studio/actions/runs/48510796747/attempts/1), [артефакт 16386920354](updated-eight/pages.json), генератор `d15c507a`. ZIP сверены по идентификатору, размеру и SHA-256. На обеих версиях сохранённые браузером файлы побайтово совпали с содержимым соответствующего снимка.

Для шести прямых ссылок на пары файлов сверены URL страницы и выбранная запись, адрес каждой ссылки, событие `download`, адрес загрузки, предложенное имя, успешное сохранение через `saveAs` и SHA-256 файла на диске. В электротепловом архиве кнопка запрашивает исходный файл, сверяет SHA-256 через Web Crypto и создаёт объект Blob. Проверены также адрес ответа, его байты, сообщение об успешной сверке и сохранённый файл. В этом архиве сохранены два формата идентификатора, включая исторический путь ABC + G без номера попытки в имени каталога.

## Повторная приёмка

Для первых шести строк дважды выполнен [проверяющий код](../../../femm/verify_calculation_acceptance.py) с полным исходным набором из 18 ZIP и 493 RAW-файлов. Каждый прогон использовал соответствующие сайт, версию генератора и каталог браузерных загрузок. Все 12 результатов имеют `scope.downloaded_files=true` и чистое дерево проверяющего кода. Флаги `live_browser_interactions` и `live_deployment_checked` у CLI остаются ложными. Его входом служат сохранённые файлы, а действия в браузере фиксирует отдельный тест.

| Режим | Исходная попытка | Проверка до перевёрстки | Проверка после перевёрстки | Страниц после |
|---|---|---|---|---:|
| Гармонический | [48291693415/1](https://github.com/trashchenkov/ipb-studio/actions/runs/48291693415/attempts/1) | [JSON](original-six/harmonic.json) | [JSON](updated-eight/harmonic.json) | 8 |
| Гармонический КЗ | [48292305025/1](https://github.com/trashchenkov/ipb-studio/actions/runs/48292305025/attempts/1) | [JSON](original-six/fault.json) | [JSON](updated-eight/fault.json) | 7 |
| Сосредоточенный нагрев | [48292434151/1](https://github.com/trashchenkov/ipb-studio/actions/runs/48292434151/attempts/1) | [JSON](original-six/coupled.json) | [JSON](updated-eight/coupled.json) | 9 |
| Распределённый нагрев | [48292593488/1](https://github.com/trashchenkov/ipb-studio/actions/runs/48292593488/attempts/1) | [JSON](original-six/distributed.json) | [JSON](updated-eight/distributed.json) | 9 |
| Продольная сеть | [48292695459/1](https://github.com/trashchenkov/ipb-studio/actions/runs/48292695459/attempts/1) | [JSON](original-six/network.json) | [JSON](updated-eight/network.json) | 8 |
| Сеть с возвратом | [48292778863/1](https://github.com/trashchenkov/ipb-studio/actions/runs/48292778863/attempts/1) | [JSON](original-six/return-network.json) | [JSON](updated-eight/return-network.json) | 9 |
| Электротепловая ABC | [48257782604/1](https://github.com/trashchenkov/ipb-studio/actions/runs/48257782604/attempts/1) | [Приёмка ABC](../../manual-publication-abc-acceptance.md) | [Три файла](updated-eight/downloads.json) | 9 |
| Электротепловая ABC + G | [48217775495/1](https://github.com/trashchenkov/ipb-studio/actions/runs/48217775495/attempts/1) | [Приёмка ABC + G](../../manual-publication-acceptance.md) | [Три файла](updated-eight/downloads.json) | 8 |

Для двух последних строк 10 декабря повторены загрузки из архива. Сами электротепловые расчёты и их полная приёмка относятся к предыдущей проверке.

## Перевёрстка

[Обновление генератора](https://github.com/trashchenkov/ipb-studio/commit/d15c507a410d8b93d4b4c106e3aeb71e91d3d817) сохраняет таблицу центров фаз, блок сил и пояснения, а также перечень методик целиком. Просмотрены заново отрендеренные страницы 6 [КЗ](https://trashchenkov.github.io/ipb-studio/reports/femm/run-48292305025.pdf), 7 и 9 [связанного нагрева](https://trashchenkov.github.io/ipb-studio/reports/femm/run-48292434151.pdf), 3 [сети с G](https://trashchenkov.github.io/ipb-studio/reports/network/run-48292778863/attempt-1/user.pdf).

Проверка всех 63 пар отчётов дала те же SHA-256 исходных JSON. Извлечённый текст совпал после исключения колонтитулов, пробельных переносов, заголовков таблиц координат и итераций и замены SHA генератора. Все 415 ссылок совпали с учётом новой версии методик. Два документа, 48292434151 и 46893678134, сократились с десяти страниц до девяти. Итог для сайта составляет 63 сгенерированных PDF на 531 странице и два архивных на 17 страницах. [Локальная сборка](https://github.com/trashchenkov/ipb-studio/actions/runs/48510796732/attempts/1) отдельно проверила восемь режимов на 67 страницах.

## Повторение

На машине с Node 22, Playwright 1.56.1 и установленным Chromium из корня проекта выполните команду с новым каталогом вывода.

```sh
node tests/live-publication-downloads.cjs browser/live-downloads
```

Для привязки к конкретному развёртыванию задайте `EXPECTED_GENERATOR_SHA` полным SHA генератора. До первого скачивания тест [ждёт указанную версию до одной минуты](https://github.com/trashchenkov/ipb-studio/commit/4832314ca928cfdabe04896516df38b1c4c8ca72). [Повторный прогон](https://github.com/trashchenkov/ipb-studio/actions/runs/48511868844/attempts/1) с этим изменением прошёл успешно. Любая смена проверяемых индексов в ходе скачивания приводит к отказу. По умолчанию проверяется доступная версия сайта. Для повторения приёмки с сохранёнными файлами используйте [инструкцию](../../manual-six-mode-acceptance.md#7-повторение-машинной-проверки) с `--downloads` и соответствующим снимком. После истечения срока GitHub-артефактов в репозитории остаются журналы и хеши. Для полного повтора проверки исторических байтов нужны сами исходные ZIP.
