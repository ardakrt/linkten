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

## Ayarlar

Ayarlar, başlıktaki hesap eylemlerinden açılan ayrı görev görünümüdür; mevcut siyah-beyaz zemin, ince ayırıcılar, ikincil gri açıklamalar ve beyaz ana eylemler korunur. Profil özeti adın veya e-postanın ilk harfini, görünen adı ve katılım tarihini gösterir. Sayfa başlığı mevcut görev başlığı ölçeğini; bölüm başlıkları 20 px, profil adı 24 px metni kullanır.

**Bölüm ve form kuralı:** Profil, E-posta ve Şifre ayrı kaydedilen bölümlerdir. Masaüstünde açıklama solda, form sağdadır; iki sütun 1:1.4 oranında ve 56 px aralıklıdır. Form alanı en fazla 960 px genişler. 640 px ve altında bölümler 20 px aralıkla alt alta gelir, kaydetme eylemleri tam genişlik olur. Bölümler kart yığını yerine üst çizgi ve dikey boşlukla ayrılır.

Profil yalnızca görünen adı düzenler. E-posta değişikliği mevcut şifreyi; şifre değişikliği mevcut şifre, yeni şifre ve tekrarını ister. Yerel etiketli girdiler mevcut 12 px köşe ve ince kenar dilini kullanır; odak görünürdür. Her form kendi canlı durum metnini taşır, yükleme ve kaydetme sırasında ilgili kontroller bekleme durumuna geçer. Eşleşmeyen şifre tekrarına odak verilir; Ayarlar açılınca başlığa, Videoya dön ile hesap eylemine odak döner.

Açık oturumlar aynı görünümün altındaki mevcut çizgili satır listesidir. Tek oturumu kapatma ve tüm cihazlardan çıkış eylemleri korunur; toplu çıkış sayfa içinde onaylanır. E-posta veya şifre kaydı sonrası diğer oturumların kapatıldığı form durumunda açıkça belirtilir. Profil verileri çevrimdışı uygulama kabuğuna kaydedilmez.

## Görünüm ve açık tema

Ayarlar içindeki Görünüm bölümü yerel radyo kontrolleriyle Açık / Koyu / Sistem seçeneklerini sunar. Koyu varsayılandır. Açık görünüm #f5f5f7 zemin, #19191d ana metin ve #565961 ikincil metin kullanır; cam yüzeyler beyaz, gölgeler hafiftir. Seçili kontrol koyu zemin üzerinde beyaz metindir; klavye odağı ayrı çizgiyle görünür. Mobilde üç seçenek aynı satırda kalır.

Tercih bu tarayıcıda saklanır, hesaplar veya cihazlar arasında eşitlenmez. Tema stil dosyasından önce uygulanır; Sistem seçeneği cihazın görünüm değişimini izler. Giriş, ana ekran, geçmiş ve Ayarlar aynı tema kurallarını paylaşır.

## Hareket dili

Görev görünümleri 320 ms fade ve 10 px yer değiştirmeyle açılır. Ayarlar bölümlerinin gecikmesi en fazla 120 ms, geçmiş ve işlem satırlarının gecikmesi en fazla 75 ms ile sınırlıdır. Kalite seçenekleri 30 ms aralıkla, en fazla 120 ms gecikmeyle belirir. Liste satırları yalnızca eklendiklerinde hareket eder; ilerleme güncellemeleri animasyonu yeniden başlatmaz.

İndirme hazır olduğunda onay halkası kısa bir ölçek geçişi, işaret ise çizgi animasyonu kullanır. Ana eylemlerin okları küçük bir yön hareketiyle karşılık verir. Tema geçişi destekleyen tarayıcılarda 300 ms görüntü karışımı, diğerlerinde kısa renk geçişi kullanır. Tekrarlanan tema değişimleri önceki geçişi sonlandırır. Hareket azaltma tercihinde giriş hareketleri ve tema animasyonu kaldırılır. Arka plan sürekli hareket etmez; yeni kütüphane yüklenmez.

Bağlantı alanında Yapıştır ikon düğmesi ve Kaliteleri bul eylemi tek gruptur. Pano düğmesi masaüstünde 46 px, mobilde 48 px genişliğindedir; erişilebilir adı ve araç ipucu vardır. Pano yalnızca düğmeye basınca okunur; yapıştırma mevcut otomatik kalite bulma akışını tetikler. Boş pano veya erişim reddi durumunda durum mesajı ve manuel yapıştırma yolu gösterilir.

Toplu çıkış eylemi oturum listesinin ardından 24 px boşluklu ayrı alt alanda sağa hizalanır. Onay sorusu ve Vazgeç aynı grupta kalır. Mobilde grup tam genişliğe yayılır.

## Mobil ana ekran

740 px ve altında başlık 76 px yüksekliğindedir; hesap eylemleri 44 px yüksekliğindeki Hesap düğmesinden açılır. Açılan liste 216 px genişliğindedir; dışarı tıklama, seçim ve Escape ile kapanır. Escape odağı Hesap düğmesine geri verir. Masaüstünde hesap eylemleri açık satır olarak kalır.

Mobil kahraman başlığı 36–44 px, sayfa yan boşlukları 20 px olur. Bağlantı girdisi kendi ince kenarlı 51 px yüksekliğindeki yüzeyine geçer; yapıştır ve kalite bulma eylemleri altında 48 px yüksekliğinde ayrı satırdadır. Girdi 16 px yazı kullanır. Cam yüzey ve iki temanın kimliği korunur.
