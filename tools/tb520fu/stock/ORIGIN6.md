# OriginOS 6 → TB520FU: лабораторная сборка

Цель — проверить перенос содержимого разделов и разметку **на компьютере**.
Это не пакет установки. Дамп из Git не воспроизводит оригинальную файловую
систему, доверенную загрузку и все метаданные Android.

## Входы

- Аппаратная часть: [Lenovo ROW 17.5.10.096](README.md), вывод `stage.py`.
  Не смешивать загрузочные образы ROW и PRC. В архиве `vendor` сообщает SDK 34,
  платформу `pineapple` и `vendor.display.lcd_density=340`. Не следует считать
  vendor Android 16 только по версии ZUI.
- [Распакованный DPD2345](https://gitlab.com/Van-Firmware-Dumps/vivo/DPD2345_82394/-/tree/956b9e03ccad790c67ed1b330bea5aa83eca49ba):
  `DPD2345_A_16.2.10.2.W10`, OriginOS 6, SDK 36, `compiler260806220908`.
  Используются свойства разделов, а не общий fingerprint из README дампа.
  Из vivo не переносятся boot, vendor, odm, ядро или модули.
- Python 3.12, `mkfs.erofs` с импортом tar и `fsck.erofs` из
  [erofs-tools](https://github.com/sekaiacg/erofs-tools/releases/tag/v1.9.4-261112),
  [lpmake](https://github.com/Rprop/aosp15_partition_tools) в PATH.
  Рабочая папка и инструменты должны быть вне репозитория. Нужны десятки
  гигабайт для tar, промежуточных файлов и выходного контейнера.

## Воспроизведение

Из `tools/tb520fu/stock`, указав свои пути:

```sh
python origin6.py /data/origin6
python compose.py /data/hardware /data/origin6 /data/analysis-only.img
```

`--phase prepare` загружает архивы GitLab, проверяет список обычных файлов
относительно закреплённого `all_files.sha1` и делает tar с относительными
путями. SHA-1 используется только для сравнения с инвентарём автора, не как
гарантия происхождения. Ссылки гостевой системы не создаются на компьютере.
`system` загружается тремя частями. Повторный запуск использует локальный
кеш. `--phase pack` повторяет упаковку без сети. Для `--part product` или
`--part system_ext` нужны также `system.contexts` от того же `prepare`.

Изменение свойств — `ro.sf.lcd_density` с 400 на 340 в `/system/build.prop`.
Сохраняются идентификаторы сборки донора. Восстанавливаются пустые точки
монтирования, символьные ссылки и базовые режимы файлов. Правила из
`*_file_contexts` преобразуются в атрибуты PAX `security.selinux`: в проверенной
версии `mkfs.erofs` одного `--file-contexts` при импорте tar недостаточно.
Это предварительное сопоставление регулярных выражений, не реализация
libselinux. В `compose.py` проверяются размеры, копии LP и побайтовое
совпадение содержимого каждого активного раздела с входным файлом.

## Адаптация для Lenovo и Lapis Display

При упаковке применяется часть [правил AOSP 16](https://android.googlesource.com/platform/system/core/+/refs/tags/android-16.0.0_r1/libcutils/fs_config.cpp)
для UID/GID и режимов. В образе проверены `/system/bin` (0:2000, 0751),
`logd` (1036:1036, 0550) и `/system/build.prop` (0:0, 0600). Capabilities
не восстанавливаются по догадке. Из `/init.vivo.rc` исключены три объявления
автозапуска без исполняемых файлов в этой паре образов: `EncodeService`,
`remosaic_daemon` и `superreolution`. Последнее имя не означает, что в
системе есть работающий апскейлер. Изменение привязано к тексту блоков.

Для варианта с плиткой сначала [соберите Lapis Display](../display/README.md).
Добавьте Android SDK Build Tools и `dump.erofs` в PATH. После подготовки
всех tar вместо обычной упаковки выполните:

```sh
python origin6.py /data/origin6 --phase pack --display-apk /data/LapisDisplay.apk
python compose.py /data/hardware /data/origin6 /data/display-analysis.img
```

Используйте только собственную сборку: `apksigner` проверяет корректность
подписи, но не доверие к автору. Проверяется имя пакета, затем байты из
`/product/app/LapisDisplay/LapisDisplay.apk` сравниваются с входом.
Приложение не помещается в `priv-app`. Без `--display-apk` повторная
упаковка `product` вернёт вариант без плитки.

## Результат контрольной сборки

Для указанных версий сверены 15 947 обычных файлов донора до адаптации.
Проверку `fsck.erofs` прошли `system` (9 386 516 480 байт), `product`
(586 211 328 байт без плитки, 586 235 904 с ней) и `system_ext` (469 987 328 байт). Из готового `system`
прочитаны свойства OriginOS 6 и плотность 340, найдены `/system/bin/init`
и `/system/etc/vintf/compatibility_matrix.8.xml`.

В raw-контейнере `super` на 22 ГиБ проверены все семь разделов слота A
по содержимому; логические разделы B имеют нулевой размер. Это проверка
упаковки, не совместимости при загрузке. Образы в репозиторий не входят.

## Что ещё не проверено

- В Lenovo `vendor/etc/fstab.qcom` есть варианты ext4 и EROFS для `system`,
  `product`, `system_ext`. Требуется сверить с фактическим first-stage ramdisk.
- [Статическая проверка](COMPAT.md) нашла 22 ссылки без явного назначения
  `typeattributeset`. Манифест `manifest_pineapple.xml` задаёт FCM 8 и sepolicy 34.0. Наличие
  матрицы и mappings этих версий у донора не заменяет `checkvintf` и
  совместную компиляцию политик. В `system_ext` указан
  `vendor.factory.hardware.vivoatcmd`; нужно проверить реальные зависимости
  потребителей и набор сервисов. Запись в матрице сама по себе не доказывает
  сбой загрузки.
- В Git нет полных UID/GID, прав, capabilities, пустых каталогов и исходных
  xattr. Базовые режимы и контексты не подтверждены для загрузки. Нужны
  оригинальные метаданные или проверенная конфигурация Android-сборки.
  Сценарий не изменяет защиту устройства, не создаёт подписанную цепочку AVB
  и не проверяет запуск на планшете.
