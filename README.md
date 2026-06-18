# MySQL Degisiklik Yedegi

Bu arac bilgisayar acildiginda MySQL kullanici veritabanlarinin dump'ini alir, onceki basarili yedegin hash'i ile karsilastirir ve sadece degisiklik varsa yeni bir `.sql` dosyasi olusturur.

## Gerekenler

- Python 3
- MySQL ile gelen `mysqldump`
- Yedek alacak MySQL kullanicisinin ilgili veritabaninda okuma yetkisi

## Kurulum

1. Ornek ayar dosyasini kopyalayin:

```powershell
Copy-Item .\config.example.json .\config.json
```

2. `config.json` icindeki alanlari kendi veritabani bilginize gore doldurun:

```json
{
  "host": "127.0.0.1",
  "port": 3306,
  "user": "root",
  "password": "sifreniz",
  "backup_scope": "all_non_system",
  "backup_format": "split_by_table",
  "database": "",
  "databases": [],
  "excluded_databases": [
    "information_schema",
    "mysql",
    "performance_schema",
    "sys"
  ],
  "output_dir": "backups",
  "file_prefix": "mysql_user_databases",
  "mysql_path": "",
  "mysqldump_path": "",
  "use_databases_option": true,
  "order_by_primary": true,
  "extra_mysqldump_args": []
}
```

`backup_scope: "all_non_system"` ayari tum kullanici veritabanlarini yedekler. MySQL ile kurulu gelen `information_schema`, `mysql`, `performance_schema` ve `sys` veritabanlari yedeklenmez.

`mysql` veya `mysqldump` PATH icinde degilse `mysql_path` ve `mysqldump_path` alanlarina tam yolu yazin:

```json
"mysql_path": "C:\\Program Files\\MySQL\\MySQL Server 8.0\\bin\\mysql.exe",
"mysqldump_path": "C:\\Program Files\\MySQL\\MySQL Server 8.0\\bin\\mysqldump.exe"
```

3. Elle test edin:

```powershell
.\run_backup.bat
```

Basarili calisirsa `backups` klasorunde ilk `.sql` dosyasi olusur. Ayni veride tekrar calistirirsaniz yeni dosya olusturmaz.

## Grafik Arayuz

Terminal yerine dark mode Tkinter panelini kullanabilirsiniz:

```powershell
py -3 .\mysql_backup_gui.py
```

Ya da `run_gui.bat` dosyasina cift tiklayin.

Panelde sunlar var:

- `Yedek`: Kullanici veritabanlarini listeler, tablo tablo yedek alir, ilerlemeyi progress bar ile gosterir ve Startup kisayolu ekler.
- `Eski Data -> SQL`: `C:\xampp\mysql\backupData` gibi eski MySQL data klasorunu SQL dump dosyasina cevirir.
- `Ayarlar`: Host, port, kullanici, sifre ve MySQL arac yollarini fareyle duzenler.
- `Log`: `logs\backup.log` dosyasini panelden okur.

## Windows Startup'a Ekleme

PowerShell'i bu klasorde acip sunu calistirin:

```powershell
powershell -ExecutionPolicy Bypass -File .\install_startup.ps1
```

Bu islem Windows Startup klasorune `run_backup.bat` icin kisayol ekler. Bundan sonra bilgisayar acildiginda yedek kontrolu otomatik calisir.
`run_backup.bat` calisirken konsolda tablo bazli progress bar gosterir ve ayni ciktinin kopyasini `logs\backup.log` dosyasina yazar.
Islem bitince Windows bildirimlerine sessiz bir sonuc gonderir:

- Degisiklik varsa yeni yedek klasorunun olustugunu bildirir.
- Degisiklik yoksa analiz tamamlandi ama yeni klasor olusturulmadi diye bildirir.

Startup'tan kaldirmak icin:

```powershell
powershell -ExecutionPolicy Bypass -File .\remove_startup.ps1
```

## Nasil Calisir?

`mysql_backup.py` once `SHOW DATABASES` ile veritabanlarini listeler ve `excluded_databases` icindeki sabit MySQL veritabanlarini cikarir. Varsayilan `backup_format` artik `split_by_table` oldugu icin kalan veritabanlarini tek dev SQL dosyasi yerine klasor ve tablo bazli yedekler.

- Hash ayniysa gecici klasor silinir, yeni yedek yazilmaz.
- Hash farkliysa `backups\mysql_user_databases_YYYYMMDD_HHMMSS\` formatinda yeni yedek klasoru kaydedilir.
- Her tablo `databases\<veritabani>\tables\<tablo>.sql` olarak ayri yazilir.
- View'lar varsa `databases\<veritabani>\views\` altina ayrilir.
- Klasorun ana dizinine `BACKUP_TREE.txt` yazilir. Bu dosya neyin nerede oldugunu ASCII agac olarak gosterir.
- Klasorun ana dizinine `backup_manifest.json` yazilir. Bu dosya tablo hash'lerini, boyutlari ve varsa hatalari saklar.
- Her calisma sonucu `logs\backup.log` dosyasina yazilir.

Ornek yedek agaci:

```text
mysql_user_databases_20260517_120000
|-- databases
|   |-- fivem
|   |   |-- tables
|   |   |   `-- users.sql
|   |   `-- _create_database.sql
|   `-- test
|       |-- tables
|       |   `-- sample.sql
|       `-- _create_database.sql
|-- BACKUP_TREE.txt
`-- backup_manifest.json
```

## Geri Yukleme

Tek dosyali eski yedegi geri yuklemek icin PowerShell'de `cmd /c` kullanin:

```powershell
cmd /c "C:\xampp\mysql\bin\mysql.exe -u root -p < .\backups\mysql_user_databases_YYYYMMDD_HHMMSS.sql"
```

Tablo bazli klasor yedegini geri yuklemek icin once ilgili veritabaninin `_create_database.sql` dosyasini, sonra tablo dosyalarini yukleyin:

```powershell
cmd /c "C:\xampp\mysql\bin\mysql.exe -u root -p < .\backups\mysql_user_databases_YYYYMMDD_HHMMSS\databases\fivem\_create_database.sql"
cmd /c "C:\xampp\mysql\bin\mysql.exe -u root -p fivem < .\backups\mysql_user_databases_YYYYMMDD_HHMMSS\databases\fivem\tables\users.sql"
```

## Notlar

- `config.json` sifre icerebilecegi icin `.gitignore` icine eklendi.
- Dump karsilastirmasinin gereksiz fark uretmemesi icin `--skip-comments` ve `--order-by-primary` kullanilir.
- Cok buyuk tablolarda `order_by_primary` yavaslatabilir. Gerekirse `config.json` icinde `false` yapabilirsiniz.
