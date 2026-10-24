# JellyPanel kontrol merkezi

## Platform
Web; telefon ve masaüstünden kullanılan özel yönetim paneli.

## Stack
Mevcut Python standart kütüphanesi HTTP geçidi, UID kontrolü yapılan Unix soketli yönetim aracısı, SQLite, sade HTML/CSS/JavaScript ve systemd zamanlayıcıları. Yeni web çatısı veya dış port yok.

## Users
Kendi Oracle sunucusunu yöneten mevcut yönetici. Mevcut yönetici oturumu kullanılır.

## Product Purpose
Akış, Jellyfin, Drive ve yedeklerin durumunu anlamak; sorunları takip etmek; kaynak geçmişini incelemek ve süreli bakım bildirimlerini yönetmek.

## Operating Context
dashboard.ardakaratas.com.tr. Web süreci yetkisizdir; ayrı yetkili süreç yalnızca sabit yerel işlemleri kabul eder. Minecraft, Jellyfin ve Akış'ın çalışması korunur.

## Capabilities and Constraints
Bildirim/olay merkezi, sade genel bakış, kalıcı kaynak geçmişi, Akış aşama süreleri, yedek takvimi, yönetim kaydı ve bakım modu. Bakım servisleri durdurmaz; yalnızca Telegram gönderimlerini kapsam ve süreyle susturur. Eski/eksik ölçümler sağlıklı veya doğrulanmış gibi sunulmaz. Mevcut oynatma, medya inceleme, üyelik ve asistan araçları korunur.

## Visual Commitment

Asistanın aynı sohbeti küçük pencerede veya sidebar'daki geniş çalışma alanında kullanılabilir. Yüzen düğmenin sürüklenmiş konumu bu tarayıcıda hatırlanır; ekran dışına taşmaz. Asistan işlem geçmişi ayrı bir bölümdür.
Mevcut Türkçe, siyah-beyaz, sistem yazı tipli ölçülü cam arayüzü genişletilir. Mevcut açık/koyu tema ve SVG simgeleri korunur. Operate modu; önce gerçek durum, sonra ilgili ayrıntılar.

Genel arama salt okunur ve kaynak bazında sınırlıdır. Servis haritası gerçek düğüm durumu ile tanımlı akışları ayırır. Disk tahmini yeterli güncel geçmiş oluşmadan süre vermez. Kişisel ana sayfa tercihleri yalnız tarayıcıda saklanır; sağlık uyarıları gizlenemez. Sidebar dört ana giriş ve üç kapatılabilir gruptan oluşur.

AI eşleştirme ekranında tek ana akış araştırır, uygun olanı uygulama kuyruğuna gönderir ve uygun olmayanı kalıcı ayırır. Eski teknik metadata ayrıntıları kapalı bir açıklama bölümündedir. Ayrılanların kararı yeniden oluşan kaynak kimliklerinde korunur; bağlantı hataları uygun olmayan içerik sayılmaz. İlerleme araştırma grubuna, sonuç sayaçları güncel katalog kararlarına aittir.

Kütüphane'de talep üzerine tek dizi için kaynak–indeks ve metadata bütünlüğü kontrolü ile sınırlı afiş önbelleği ölçümü bulunur. Oynatma'da içerik ve zamanla ilişkilendirilmiş, anahtarları ayıklanmış sorun raporları kaydedilir. Eksik ölçüm, eksik içerik veya kanıtlanmış oynatma hatası gibi sunulmaz. Asistan raporları salt okunur görür.
