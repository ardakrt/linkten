# Jellyfin oynatma ve Canlı TV / Playback and Live TV

## Türkçe

Bu bileşen Jellyfin'in kendi oynatma ve Canlı TV akışını düzenler. Dashboard arayüzünü değiştirmez.

### Oynatma

`ops/jellyfin/jellyfin-playback.env.example`, Podman konteynerine `--env-file /opt/jellyfin/playback.env` ile verilen iki yerel Jellyfin ayarını içerir. Dosyayı root erişimiyle sakla. Host systemd ortam değişkenleri tek başına konteynere aktarılmaz.

- FFmpeg analiz süresi: `5M` (5 milyon mikrosaniye).
- Probe boyutu: `16M` bayt.
- Bunlar analiz üst sınırlarıdır; video kalitesi ve kaynak bitrate'i değişmez.
- Mevcut doğrudan oynatma, ses dönüştürme izinleri, donanım ayarları ve geçici dosya korumaları korunur.

24 Ekim 2026 sunucu karşılaştırmasında H.264/AAC MP4 ve H.264/AC3/AAC MKV örneklerinin görüntü, ses ve altyazı izleri iki ayarda da aynı bulundu. TRT 1 HD'nin sınırsız sayılabilecek eski `200M / 1G` analizi 25 saniyelik test sınırına takıldı; `5M / 16M` analizi yaklaşık 0,3 saniyede tamamlandı. Bu, sunucudaki kaynak analizi ölçümüdür; tüm cihazlar için uçtan uca açılış süresi garantisi değildir. Geç başlayan veya seyrek izler içeren kaynaklar daha büyük analiz sınırı gerektirebilir. Böyle bir durumda önceki env değerlerini geri yükleyip yalnız Jellyfin'i yeniden başlat.

### Canlı TV

`ops/jellyfin/jellyfin_live.py`, mevcut `/opt/jellyfin/xtream.json` kimlik bilgilerini okur. Kaynak adresleri ve kimlik bilgileri çıktıya yazılmaz.

- Mevcut M3U'daki yayın adresleri ve `tvg-id` korunur; yeni bir tuner oluşturulmaz.
- Sağlayıcıdan kanal adı, logo ve kategori yenilenir. Sayıyla başlayan adlar Jellyfin'in kanal numarası ayrıştırıcısına karşı korunur. Aynı adlı farklı yayınlar alternatif olarak tutulur.
- Jellyfin'in mevcut yerel kanal logosu kayıtları, yalnız okunan veritabanından alınarak korunur. Bu, her rehber yenilemesinde aynı logoyu uzak sunucudan tekrar indirerek 429 beklemelerine girilmesini önler. Uzak metadata dizini taranmaz, veritabanına doğrudan yazılmaz ve yeni görsel kopyası oluşturulmaz. Bu işlem fiziksel görsel bütünlüğü kontrolü değildir. Sağlayıcı logo adresini değiştirirse normal yenilemeye izin verilir.
- Yalnız aynı kaynak adresi ve `tvg-id` olan tam tekrarlar ayıklanır; %5'ten büyük azalma otomatik uygulanmaz.
- Sağlayıcıda bulunmamak tek başına silme nedeni değildir. En fazla sekiz eksik kaynak kontrol edilir. En az altı saat arayla üç 404/410 ve en az 12 saatlik süre gerektiğinde kanal karantinaya alınır. Zaman aşımı, 401/403 ve 5xx kanalı gizlemez. Karantina kayıtları geri dönüş için özel durum dosyasında saklanır; toparlanan kaynaklar yeniden eklenir.
- Güncel ve gelecek program içermeyen XMLTV reddedilir; önceki rehber korunur.
- Rehberin ve M3U'nun tek önceki kopyası saklanır. Yenileme Jellyfin'in kendi `RefreshGuide` görevi üzerinden yapılır.
- Yalnız bu yerel kaynağa ait bir saatlik XMLTV önbelleği geçersiz kılınır; diğer rehberlere dokunulmaz.
- Canlı izleme veya kayıt sürüyorsa işlem ertelenir. Zamanlayıcı 30 dakikada bir fırsat arar, başarılı yenilemeden sonra altı saat veri indirmez.
- Sağlayıcı yanıtı başına 40 MiB sınır, servis için sekiz dakika ve 256 MiB bellek sınırı vardır. Tüm kaynakların oynatılabilirliğini veya sağlayıcının rehber eşleştirmelerinin doğruluğunu garanti etmez.

Kurulum: Python dosyasını `/opt/jellyfin/jellyfin_live.py`, unit dosyalarını `/etc/systemd/system/` altına koy. SELinux sistemlerinde `restorecon` uygula. `systemctl daemon-reload` ve `systemctl enable --now jellyfin-live.timer` ile etkinleştir. Kaynak ve rehber dosyaları `/opt/jellyfin/config/xtream-live.m3u` ile `xtream-epg.xml` olmalıdır. Önce üretim dosyalarını yedekle. Durdurmak için yalnız `jellyfin-live.timer` zamanlayıcısını devre dışı bırak; gerekirse `.previous` dosyalarından geri dön ve yerel rehber yenilemesini tetikle.

Test: `python -m unittest discover -s tests/ops -p test_jellyfin_live.py -v`.

## English

This changes Jellyfin's native playback and Live TV maintenance, without dashboard UI changes.

`ops/jellyfin/jellyfin-playback.env.example` contains the native `FFmpeg:analyzeduration` and `FFmpeg:probesize` settings. Pass the root-owned file into the existing Podman container with `--env-file /opt/jellyfin/playback.env`. Host environment variables alone are insufficient. The 5-million-microsecond / 16-million-byte probe bounds do not change output quality or bitrate. Existing playback permissions and transcode disk protections remain in place.

On 24 October 2026, two remote MP4/MKV samples retained the same video, audio and subtitle tracks. A TRT 1 HD source probe exceeded a 25-second test timeout with the old 200M/1G bounds and completed in approximately 0.3 seconds with 5M/16M. These are source-analysis measurements, not a guarantee of end-to-end startup time on every client. Sparse or late tracks may require restoring larger bounds and restarting Jellyfin.

`ops/jellyfin/jellyfin_live.py` reads the existing private Xtream configuration and preserves current playlist stream URLs and `tvg-id` values. It updates names, logos and categories, assigns stable explicit channel numbers, retains distinct alternative broadcasts and removes exact source/ID duplicates only. Unexpected reductions over 5% are rejected. Existing native artwork references are preserved through a read-only database lookup, avoiding repeated remote downloads and 429 delays. This does not walk the remote metadata mount or check physical artwork integrity. No database writes or duplicate artwork files are introduced. A changed provider logo URL allows normal image refresh.

Provider-removed channels are checked in batches of at most eight. Quarantine requires three 404/410 responses separated by at least six hours and spanning at least 12 hours. Authentication failures, timeouts and server errors never hide channels. Archived entries are retained privately and restored on recovery. XMLTV must contain currently airing and future programmes. Invalid or stale data leaves existing files untouched. One previous playlist/guide set is retained. Jellyfin's native `RefreshGuide` task imports the result; an active live session or recording defers maintenance.

The timer checks every 30 minutes, downloading at most once per six hours after a successful refresh. It expires only this local source's one-hour native XMLTV cache so new data is imported immediately. Each response is capped at 40 MiB; systemd caps execution at eight minutes and memory at 256 MiB. Channel playback and provider mapping accuracy are not universally guaranteed.

Install the Python module under `/opt/jellyfin`, the supplied service/timer under `/etc/systemd/system`, restore SELinux labels where applicable, reload systemd and enable `jellyfin-live.timer`. Existing files must be `/opt/jellyfin/config/xtream-live.m3u` and `xtream-epg.xml`. Back up first. Disable the timer and restore the `.previous` files to roll back Live TV changes. Run the focused unittest file above for regression coverage.

References: [Jellyfin transcoding](https://jellyfin.org/docs/general/post-install/transcoding/), [Live TV setup](https://jellyfin.org/docs/general/server/live-tv/setup-guide/).

