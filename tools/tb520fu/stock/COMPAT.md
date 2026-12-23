# OriginOS 6 и Lenovo ROW: проверка FCM и SELinux

Из `tools/tb520fu/stock` (Python 3.12, доверенный `dump.erofs`):

```powershell
python -B -m unittest test_compat
python -B compat.py C:\scratch\lapis --dump C:\scratch\lapis\dump.erofs.exe
```

Читаются только `system.img`, `system_ext.img`, `product.img` из
[сборки OriginOS 6](ORIGIN6.md) и `verified-row/vendor.img` Lenovo.
Скрипт вызывает `--ls` и `--cat` без монтирования, записи и изменения
политик. JSON с непустым `issues` даёт код 1; ошибка чтения или разбора
прерывает анализ без итогового JSON. Код 0 не подтверждает загрузку.

## Результат на этих образах

- `manifest_pineapple.xml`: target-level 8. У `compatibility_matrix.8.xml`
  действительно `type="framework"` и `level="8"`. Версия SELinux 34.0
  совпадает в манифесте и `plat_sepolicy_vers.txt`, прямо перечислена в
  `compatibility_matrix.device.xml`. Все три раздела донора содержат
  `mapping/34.0.cil`, а system и system_ext ещё и `34.0.compat.cil`.
- В `vendor_sepolicy.cil` найдено 1 437 уникальных внешних ссылок `_34_0`
  после исключения локальных объявлений. 57 имён объявлены в совокупности
  основных политик и указанных mappings донора, остальные 1 380 — в
  `vendor/etc/selinux/plat_pub_versioned.cil`. Необъявленных имён нет.
- У 22 имён нет явного `typeattributeset` с этим именем слева во всём
  проверенном наборе (код 1). Три встречаются напрямую в `allow` Lenovo:
  `log_blk_device_34_0`, `logoem_exec_34_0`, `proc_bootloader_log_34_0`.
  Например, правило `vendor_qti_init_shell` для `log_blk_device_34_0`
  относится к `blk_file`. При пустом атрибуте правило не даст ожидаемого
  доступа. Остальные имена, включая `lenovo_log_file_34_0`, могут встречаться
  только в наборах. Полный список выводится в JSON.

Это лексическая проверка плоского CIL, а не вычисление составов атрибутов:
объявление не доказывает привязку к реальному типу, а отсутствие привязки
может быть намеренным. Не анализируются прочие версии, ODM, выбор файлов
при загрузке, HAL, ядро, фрагменты VINTF и диапазоны версий. Нужны
`checkvintf`, совместная компиляция актуального набора `secilc` и проверка
назначения этих типов в исходной политике Lenovo. Результат не доказывает
сбой загрузки и не обосновывает ослабление SELinux или AVB.
