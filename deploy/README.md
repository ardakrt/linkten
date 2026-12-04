# deploy/

Üretim sunucusuna (Oracle, `/opt/video-downloader`) ait kurulum ve yapılandırma
dosyaları. Dosya adları **canlı sistemdeki adlarla birebir aynıdır**; örneğin
`akis-traffic.service` sunucudaki `/etc/systemd/system/akis-traffic.service`
dosyasıdır. Yeniden adlandırmayın — systemd unit'leri ve `ops/backup_akis.py`
bu adları kullanıyor.

## Kurulum

| Dosya | Hedef |
|---|---|
| `install.sh` | Tek seferlik kurulum (venv + bağımlılıklar + varlık derleme) |
| `video-downloader.service` | `/etc/systemd/system/video-downloader.service` |
| `video-downloader.conf` | nginx: IP üzerinden `/indir/` yönlendirmesi |
| `video-domain.conf` | nginx: alan adı site yapılandırması (TLS, gzip, byte sayacı) |
| `cloudflare-ips.conf` | nginx: Cloudflare gerçek IP güveni |
| `akis-logrotate` | `/etc/logrotate.d/akis-traffic` |
| `akis-traffic.service` + `.timer` | 30 saniyelik indirme bayt sayacı |
| `akis-oci-downloads.service` | OCI Object Storage indirme çalışanı |

Kurulumdan sonra varlıklar mutlaka derlenmelidir (bkz. kök `README.md`):

```bash
python3 scripts/optimize_static.py
```

## JellyPanel köprüsü (`dashboard/`)

`/opt/jellypanel-web/` altında çalışan dar yetkili köprü. `jellypanel-admin.service`
systemd unit'i `dashboard_admin.py`'yi root olarak başlatır; `install.py` kurulumu
yapar ve hedef dosyaları `/opt/backups/video-members-<zaman>` altına yedekler.

## Canlı ile fark (drift)

Bu dosyalar üretimden alınmış anlık kopyalardır ve bir kısmı canlıdan **geride**
olabilir. Son karşılaştırma (2026-12-03):

| Dosya | Durum |
|---|---|
| `akis-traffic.service`, `akis-traffic.timer`, `jellypanel-admin.service` | Canlı ile aynı |
| `video-domain.conf`, `cloudflare-ips.conf`, `akis-logrotate`, `akis-oci-downloads.service`, `dashboard/dashboard_admin.py` | Canlıda daha yeni sürüm var |

Değişiklik yapmadan önce canlı kopyayla karşılaştırın:

```bash
ssh oracle-sunucu "sudo diff -u /etc/nginx/conf.d/video-domain.conf -" < deploy/video-domain.conf
```

## Neden burada tek seferlik betik yok

`deploy/` altında bir dönem her dağıtım için üretilen tek kullanımlık betikler
(`install-*.py`, `verify-*.py`, `probe-*.py`, `*.tar`, `*.patch`) birikmişti.
Bunlar tarihsel kayıt olarak repodan çıkarıldı:

```
C:\Users\ardak\OneDrive\Belgeler\ChatGPT\linkten-deploy-arsiv\2026-12-03\
├── deploy-arsiv.zip   (146 dosya)
└── deploy\...         (aynı dosyalar, açılmış hâlde)
```

Tek seferlik paketler tekrar commit edilmesin diye `*.tar` ve `*.patch` yok sayılır.
Yeni bir dağıtım adımı gerekiyorsa tek kullanımlık betik yazmak yerine
`scripts/deploy.sh` gibi sürdürülebilir bir betiğe ekleyin.
