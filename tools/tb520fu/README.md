# TB520FU: порт OriginOS и оценка места под разделы

Отдельный эксперимент с Android, не часть сборки XNU. Скрипт `super_plan.py`
читает только первичные метаданные LP. Он не запускает код из прошивки,
не пишет на устройство и не собирает образ.

- [Текущая основа: сборка из файлов OriginOS 6 DPD2345 для анализа](stock/ORIGIN6.md)
- [Проверенная разметка архива Lenovo ROW 17.5.10.096 и способ её воспроизвести](stock/README.md)
- [Автономный Android-тест апскейлинга и времени кадра](visual/README.md)

## Исходные данные

- [Конфигурация TB520FU](https://github.com/lenovo-sm8650/android_device_lenovo_TB520FU/blob/seventeen/BoardConfig.mk)
  использует [общую конфигурацию SM8650](https://github.com/lenovo-sm8650/android_device_lenovo_sm8650-common/blob/seventeen/BoardConfigCommon.mk).
  Там `super` — 23 622 320 128 байт, группа `qti_dynamic_partitions` на 4 МиБ меньше.
  Это ориентир из дерева PixelOS, не замер конкретного планшета.
- [Автор порта для TB710FU](https://www.coolapk1s.com/feed/75231319)
  называет донором iQOO Pad Ultra DPD2605, 17.0.14.9.W10.V000L1.
  В [списке Quark](https://pan.quark.cn/s/349e220bc398?pwd=DtJu)
  есть `9008_flash/image/super.img` v1.0 (16 ГиБ). Это сторонняя модификация,
  не заводской образ. Сам файл пока не проверен. Размер контейнера не равен
  размеру переносимых разделов. Не использовать прошивальщик, GPT, загрузочные
  образы, модули или готовый `super` от TB710FU на TB520FU.

## Проверка без подключения планшета

Нужен несжатый `super.img` (не ZIP, не том 7z и не Android sparse).
Для sparse сначала нужен `simg2img` на **полном** файле. Для обычного raw
можно передать только первый МиБ: например, в Termux в каталоге с файлом
`head -c 1048576 super.img > donor-prefix.bin`. Не требуется root.
Если данных не хватает, утилита укажет минимальную длину для следующего чтения.

Из корня репозитория:

```sh
python tools/tb520fu/super_plan.py --donor donor-prefix.bin
python tools/tb520fu/super_plan.py --donor donor-prefix.bin --lenovo tb520fu-prefix.bin
python -B -m unittest discover -s tools/tb520fu -v
```

Второй файл — аналогичный префикс от **TB520FU**. По умолчанию берутся
метаданные слота 0 и разделы `_a`. Номер копии метаданных (`--donor-slot 1`)
и суффикс (`--donor-suffix _b` или `none`) выбираются независимо; у Lenovo
те же параметры с префиксом `--lenovo-`. Пустые разделы не подменяются соседними.

Проверяем гипотезу для одного набора разделов: `system`, `system_ext`, `product`
от донора, `vendor`, `odm`, `vendor_dlkm`, `system_dlkm` от Lenovo.
Без второго файла выводится только бюджет под разделы Lenovo. С ним
`remaining_bytes` — остаток после вычитания логических размеров обеих частей.
Код возврата 1 — превышение бюджета, 2 — ошибка чтения или формата.
Проверяются SHA-256 геометрии, заголовка и таблиц по
[формату liblp](https://android.googlesource.com/platform/system/core/+/refs/heads/main/fs_mgr/liblp/include/liblp/metadata_format.h),
но не подлинность или содержимое разделов.

Даже положительный остаток не подтверждает совместимость: отдельно нужны
фактическая разметка, выравнивание, место под обновления, проверка VINTF,
зависимостей сервисов, политик SELinux и соответствия модулей ядру Lenovo.
