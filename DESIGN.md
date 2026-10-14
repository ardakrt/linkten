# Akış — siyah-beyaz cam

Kullanıcının seçimi: siyah-beyaz, iOS 27 esintili glass malzeme ve fade animasyonları. Bu seçim tasarım yönünü sabitler; mevcut yeşil görünümün yerini alır.

## Görsel sistem
- Koyu kullanım zemini #08090b; ana metin #f6f6f7; ikincil metin #a9abb3. Renkli vurgu yok.
- Sistem yazı tipi: Apple cihazlarda yerel sistem ailesi, Windows üzerinde Segoe UI. Büyük başlıklar 54–78 px, -0.04em izleme; küçük metinlerde açık hiyerarşi.
- Cam, sabit ışık alanı üstünde saydam yüzey, 24 px backdrop blur, ince üst kenar yansıması ve aşağı düşen gölge ile anlatılır. Blur desteği olmadan koyu opak yüzey çalışır.
- Giriş ve indirme çalışma alanı büyük cam yüzeylerdir. Kontroller 12–18 px, ana yüzey 28 px köşe yarıçapı taşır. Beyaz dolu düğme ana eylemdir.
- Kullanıcı isteğiyle dekoratif cam indirme simgesi giriş ve video panelinden kaldırıldı. Marka ve eylem simgeleri korunur.

## Hareket
Yüzey 600 ms görünür varsayılandan açılır. Sonuç 500 ms, indirme alanı 550 ms mask/fade geçişi kullanır. Etkileşimlere ek bekleme konmaz. Sürekli dekoratif hareket yok. Yalnızca belirsiz iş ilerlemesi işlem boyunca hareket eder. Reduce Motion bütün hareketi kaldırır; durum metni ve ilerleme korunur.

## Korunan davranış
E-posta/şifre girişi, üyelik/onay akışı, beni hatırla, bağlantıyı yapıştırınca video bilgilerini alma, mevcut kaliteleri gösterme, seçime tıklanınca hemen hazırlama ve dosya indirme aynı API'leri kullanır. Sunucu ve yönetici paneli bu görsel değişiklikten etkilenmez.

## Uyarlama ve erişilebilirlik
740 px altında tek sütun; mobilde tam genişlik eylemler; kalite seçenekleri üç sütun. Görünür klavye odağı, skip link, anlamsal form etiketleri, canlı durum bildirimi, azaltılmış hareket ve azaltılmış saydamlık tercihleri desteklenir. CSS/JS bağımlılığı eklenmez.

İlerleme çubuğu: yerel progress öğesi ekran okuyucular için gerçek değeri taşır. Görsel dolgu transform: scaleX ile 850 ms linear geçiş yapar; yeni değer gelince mevcut görsel konumdan devam eder. Gerçek ilerlemeden ileriye tahmin yapılmaz. Belirsiz durum ayrı tarama animasyonudur. Hareket azaltma tercihi geçişi kaldırır.

## Akış markası ve geçmiş
Sade A harfi, kıvrımlı orta çizgiyle akış fikrini taşır; siyah çizgi beyaz 48×48 yuvarlatılmış zemin üzerinde okunur. Aynı SVG başlıkta ve favicon olarak kullanılır. Hesap eylemleri sağda yan yanadır. İndirme geçmişi ayrı bir görev görünümüdür; başlık, küçük görsel, video adı, kalite, boyut, tarih ve uygun indirme/yeniden hazırlama eylemiyle satır listesi kullanır. Mobilde eylem metin altına geçer. Kalıcı kayıtlar özel üyelik verisidir.


## Ses, toplu işlem ve uygulama kabuğu
MP4/MP3 seçimi küçük, yerel radyo düğmelerine bağlı bölüm kontrolüdür. Kalite düğmelerinde yalnızca çözünürlük/bit hızı ve biliniyorsa yaklaşık boyut okunur; yinelenen format/HD etiketleri ve bilinmeyen boyut metni gösterilmez; ilk kalite kendiliğinden seçilmez. Toplu bağlantı alanı details ile açılır, ekleme sonrası kapanır. İşlem listesi kart yığını yerine çizgilerle ayrılmış satırlar kullanır; her video kendi kalite ve iptal eylemini taşır. İlerleme güncellenirken düğmeler yeniden oluşturulmaz, klavye odağı korunur.
Geçmişte arama ve platform birlikte çalışır; mobilde filtreler alt alta gelir. İndirme/yeniden hazırlama ve kaldırma eylemleri aynı gruptadır. PWA yükleme yardımı alt bölümde küçük bir eylemdir; çevrimdışı bilgi ayrı durum satırıdır. Genel arayüz dışında özel içerik tarayıcı önbelleğine alınmaz.
Yönetimde kullanım toplamları çizgilerle ayrılmış bir tanım listesi, kullanıcı ölçümleri tablo, hatalar metin listesi olarak gösterilir. Telefon görünümünde tablo etiketli satırlara dönüşür. Değerler örnek veri değil gerçek üyelik ve aktarım kayıtlarıdır.

Hazırlama sırasında ana bağlantı alanı düzenlenebilir; düğme Sıraya ekle olur. Yeni linkler mevcut ilerleme panelini değiştirmeden işlem listesine gelir. Önceki tamamlanan/kalite bekleyen sonuç, yeni ana bağlantı açılırken aynı listeye aktarılır. Sayfanın tamamı yerine yalnızca sonuç bölümü aria-busy taşır.
İşlem listesi oturum açılışında sunucudan yüklenir. Her satırda duruma göre kalite, indirme, yeniden deneme, iptal ve öne/geri alma eylemi bulunur. Liste başlığında yenile ve bekleyenleri iptal et eylemleri yer alır. Aktarım ayrıntısı ikincil, tabular sayılı metindir; hız/ETA yalnızca gerçek veri varsa görünür. Yönetim sağlığı, mevcut çizgili tanım listesi ve platform tablosunu kullanır. Tarayıcı bildirimi eklenmez.
