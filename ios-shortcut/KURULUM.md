# AKIŞ ile İndir — iPhone kestirmesi

Son güncelleme: 19 Ekim 2026 (Güncel sürüm: **v13**).  
Önceki sürüm günlükleri ve tarihsel doğrulama kayıtları için: [docs/archive/ios-shortcut-history.md](../docs/archive/ios-shortcut-history.md).

## Güncel sürüm: v13 — tekrar kodlamadan Fotoğraflar'a kayıt

[İmzalı AKIŞ v13 dosyasını indir](https://video.ardakaratas.com.tr/indir/static/ios/AKIS-v13.shortcut) (veya doğrudan Akış ayarlarındaki **Ayarlar → Bağlantılar → iPhone kestirmesini yükle** bağlantısını kullan). Önceki kestirmeyi bununla değiştir ve mevcut kişisel anahtarını ilk boş **Metin** alanına ekle. Anahtarını yeniden oluşturman gerekmez. Kurulu kestirme kendiliğinden güncellenmez.

Sunucu iPhone için H.264/AAC MP4 hazırladığı için kestirmedeki ikinci **Medyayı Kodla** adımı kaldırıldı. Dosya `.mp4` olarak adlandırılıp doğrudan Fotoğraflar'a kaydedilir. Yerel ağ veya Fotoğraflar izin hatası başarı bildiriminden önce kestirmeyi durdurur; kayıt eyleminin boş dönebilen çıktısı hata sayılmaz. Fotoğraf albümü akışı korunur. Durum sorgusu 1 saniye aralıkla yapılır (600 sorgu, yaklaşık 10 dakikalık bekleme bütçesi). Boyut uyarısı güncel 2 GB sınırını gösterir.

## iPhone'a kurulum

1. [İmzalı AKIŞ v13 dosyasını](https://video.ardakaratas.com.tr/indir/static/ios/AKIS-v13.shortcut) indir ve iPhone'da açıp Kestirmeler'in içe aktarma ekranında eklemeyi onayla (Mac gerekmez).
2. Akış hesabında **Ayarlar → Bağlantılar → iOS Kestirmeler → Bağlantıyı etkinleştir** bölümünden kişisel anahtarını kopyala. Mevcut anahtarın etkinse tekrar üretmen gerekmez; yeniden üretmek önceki anahtarı iptal eder.
3. Kestirmeyi düzenle; **ilk boş Metin adımına** anahtarını yapıştır (`akis_…` veya `Bearer akis_…` kabul edilir). Boş bırakılırsa çalışma sırasında sorar fakat kalıcı kaydetmez.
4. Desteklenen uygulamada **Paylaş → AKIŞ ile İndir** seç, videoda kaliteyi belirle; dosya Fotoğraflar'a kaydedilsin. İlk kullanımda sunucu bağlantısı ve Fotoğraflar izinleri istenebilir.

Paylaşım menüsünde görünmezse Kestirmeler'de kestirme ayrıntılarından **Paylaşım Sayfasında Göster** seçeneğinin açık olduğunu kontrol et.

## Anahtarın saklanması

- Yayımlanan dosyada, kaynakta ve imza hizmetine gönderilen şablonda kişisel anahtar yoktur. Kurulum alanı boştur.
- Anahtarını yalnızca kendi iPhone'unda gir. Anahtar, kurduğun kişisel kestirmenin Metin adımında saklanır; bu yöntem **Keychain değildir**. Kestirmeyi düzenleyen biri anahtarı görebilir ve iCloud eşzamanlaması açıksa kişisel kopya iCloud'a da eşzamanlanabilir.
- Anahtar eklenmiş kişisel kopyanı dışa aktarma, iCloud bağlantısıyla paylaşma veya ekran görüntüsünü paylaşma. Başkalarıyla yalnızca boş şablon bağlantısını paylaş.
- Anahtar yanlış veya iptal edilmişse kişisel kestirmeyi düzenleyip ilk Metin adımını güncelle.

## Hazır dosyanın yaptığı işler

1. Paylaşım girişinden ilk URL'yi alır (YouTube, X, TikTok, Instagram, Facebook).
2. `Authorization: Bearer <kişisel anahtar>` başlığıyla `POST /indir/api/shortcut/inspect` (`select_quality:true`) isteğini gönderir.
3. Video gönderilerinde sunucunun döndürdüğü mevcut kalite seçeneklerini listeler ve `POST /indir/api/shortcut/jobs/{id}/download` ile hazırlamayı başlatır.
4. `GET /indir/api/shortcut/jobs/{id}` ile durumu 1 saniye aralıklarla sorgular.
5. Tamamlandığında videoyu `GET /indir/api/shortcut/jobs/{id}/file`, fotoğraf gönderilerini ise `GET /indir/api/shortcut/jobs/{id}/items/{index}/file?encoding=base64` üzerinden alır ve Fotoğraflar'a kaydeder; yalnızca **kayıt eylemi başarıyla bittikten sonra** tamamlama bildirimi gösterir.

## Hatalar ve sınırlar

- Eksik/geçersiz anahtar, eksik/desteklenmeyen URL, 2 GB boyut sınırı aşımı (daha düşük kalite önerisi), geçici ağ hatası (tekrar dene menüsü) ve işlem iptali için açıklamalı uyarılar bulunur.
- Sunucudaki iş, telefonun kestirmesi dursa da tamamlanabilir; ancak dosyayı Fotoğraflar'a kaydetmek için kestirmenin indirme/kayıt sırasında çalışır kalması gerekir.
- iOS'un kendi çalışma göstergeleri veya sistem ağ/Fotoğraflar izin hataları kestirme tarafından kaldırılamaz.

## Kaynak ve yeniden üretim

- `AKIŞ ile İndir.shortcut`: imzalı dağıtım dosyası.
- `AKIŞ ile İndir_unsigned.shortcut`: inceleme/yeniden üretim girdisi; iPhone'a kurulum için kullanma.
- `akis-ile-indir.cherri`: okunabilir kaynak. Derlenen XML iş akışı `build-template.py` tarafından depo kökündeki `artifacts/ios-shortcut/workflow.plist` konumuna yazılır ve Git'e eklenmez.
- `build-template.py`: yerel Cherri ile derler; `matchText` için doğru `text` parametresini ve benzersiz kontrol gruplarını doğrular. `--derive-uuids` bu sürümde kontrol gruplarını çakıştırdığı için kullanılmaz.
- `verify-template.py`: gerçek derlenmiş plist için yapısal ve sahte API senaryoları (41 senaryo).
- `sign-template.py`: yalnızca anahtar alanı boş şablonu uzak [Shortcuty imza hizmetiyle](https://github.com/Shortcuty/Signing-Server-API-Documentation/blob/main/README.md) imzalar ve içeriği karşılaştırır; `python-aea` bağımlılığı gerekir.
- `signing-receipt.json`, `verification.json`: imza ve yerel doğrulama kayıtları.

Bu dizinde `python build-template.py`, ardından `python verify-template.py`, ardından `python sign-template.py` çalıştırılabilir. Son komut boş şablonu üçüncü taraf imza hizmetine yükler; kişisel anahtar eklenmiş dosyayla asla çalıştırılmamalıdır.
