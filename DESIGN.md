# Buffered downloads (v33)

Progressive transfer and automatic downloads were removed at user request. Quality selection prepares the whole file; the user downloads it with the finished attachment button.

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

**Bölüm ve form kuralı:** Ayarlar dört bağlantıyla gezilir: Tercihler, Hesap, Güvenlik ve Bağlantılar. Masaüstünde 192 px gezinme alanı içerikten 48 px ayrılır ve kaydırmada görünür kalır. 740 px ve altında gezinme iki sütuna geçer. Yalnızca seçili bölüm görünür; URL parçası doğrudan bağlantıyı ve tarayıcı geri/ileri kullanımını destekler. Form açıklaması alanların üstündedir. Profil, E-posta ve Şifre ayrı kaydedilir; değişiklik yoksa kaydet düğmesi devre dışıdır. Bölüm değiştirirken taslak korunur, sayfadan ayrılırken kaydedilmemiş hesap değişikliği için tarayıcı uyarısı kullanılır. Mobilde kaydetme eylemleri tam genişlik olur. Bölümler kart yığını yerine üst çizgi ve dikey boşlukla ayrılır.

Profil yalnızca görünen adı düzenler. E-posta değişikliği mevcut şifreyi; şifre değişikliği mevcut şifre, yeni şifre ve tekrarını ister. Yerel etiketli girdiler mevcut 12 px köşe ve ince kenar dilini kullanır; odak görünürdür. Her form kendi canlı durum metnini taşır, yükleme ve kaydetme sırasında ilgili kontroller bekleme durumuna geçer. Şifre alanları görünürlük düğmesi taşır; eşleşmeyen şifre tekrarına odak verilir. Bölüm değişince ilgili başlığa odak taşınır.

Açık oturumlar Güvenlik bölümündeki çizgili satır listesidir. Tek oturumu kapatma ve tüm cihazlardan çıkış eylemleri korunur; toplu çıkış sayfa içinde onaylanır. E-posta veya şifre kaydı sonrası diğer oturumların kapatıldığı form durumunda açıkça belirtilir. Profil verileri çevrimdışı uygulama kabuğuna kaydedilmez. Bağlantılar bölümü yayımlanmış iPhone kestirmesini ve tarayıcı eklentisini sunar; eski anahtarı yenileme ve erişimi kapatma sayfa içi onay ister.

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


## Bağlantı ve medya yardımcıları

Video bağlantısı etiketinin yanında yalnızca tanınan platformun tek renk SVG simgesi ve adı bulunur. Kalite düğmeleri yaklaşık boyutu Türkçe ondalık ayırıcıyla gösterir; bilinmeyen boyut saklanmaz.

Ses seçildiğinde kalite grubunun altında isteğe bağlı kısa örnek düğmesi, durum metni ve yerel audio kontrolü açılır. Otomatik oynatma kullanılmaz. Geçmiş filtreleri masaüstünde arama ve üç seçim alanını tek satırda, telefonda aramayı tam genişlikte ve seçimleri iki sütunda düzenler.

Güncel video bağlantı alanının hemen altında tek kartta görünür; video bilgileri, kalite seçimi, ilerleme ve indirme eylemi bu kartı paylaşır. Yeni bağlantı önceki işlem hazırlanırken de ana kartı devralır. Ana karttaki iş kuyrukta tekrarlanmaz. Diğer işler tek ve varsayılan kapalı İndirme listesi altında kısa başlık/durum/eylem satırlarıyla gösterilir. Listede kalite ve dosya adı formları tekrarlanmaz; Aç veya Kalite seç seçilen videoyu ana karta getirip listeyi kapatır. Hazır dosyanın İndir eylemi satırda kalır. Tamamlananlar ve bekleyenler durumlarına göre gruplanır; oturumda eklenmiş olmak bir işi aktif tutmaz.

Ana ekran başlığı masaüstünde en fazla 40 px, mobilde 28 px olur; içerik 920 px ile sınırlıdır. Platformlar giriş açıklamasında bir kez belirtilir. Dosya adını değiştir yerel details ile kalite seçeneklerinin altında isteğe bağlı açılır; varsayılan video adıdır. Tek dosya türü mevcutsa tür seçici gizlenir. Mobil kalite seçenekleri iki sütundur. Çoklu bağlantı formu ana ekrandan kaldırılmıştır.


## Dosya adı ve indirme tercihleri

Kalite seçeneklerinin altında isteğe bağlı dosya adı alanı bulunur; Dosya adını değiştir ile açılır.

Ayarlar içindeki İndirme tercihleri, mevcut bölüm düzeninde özel biçimlendirilmiş yerel radyo kontrolleri kullanır. MP4 ve MP3 simgeli iki parçalı bir seçim alanında, video ve ses kaliteleri doğrudan seçilebilir düğmelerde sunulur. Seçili tercih ters renk dolguyla, klavye odağı ayrı çizgiyle görünür. Kalite hedefleri en az 46 px yüksekliğindedir; dar ekranda ses seçenekleri iki sütuna iner. Tercihler bu tarayıcıda saklanır ve otomatik indirme başlatmaz. Ana ekrandaki favori kalite düğmesi ince belirgin kenar ve Favorin metniyle tanınır. Geçmiş satırlarında varsa dosya adı gösterilir; Yeniden hazırla kayıtlı seçeneklerle kuyruğa ekler.

## Hazırlama özeti ve bitmiş dosya önizlemesi

Ana ekranda kalite seçmek yalnızca seçimi günceller. Kalite, MP4/MP3 biçimi, ses ve tahmini boyut özeti masaüstünde dört, telefonda iki sütundur. Bilinmeyen boyut açıkça belirtilir; 500 MB üzerindeki tahminde daha düşük kalite istenir. Hazırlama yalnızca Dosyayı hazırla eylemiyle başlar. Dosya türü değişince kalite tekrar seçilir.

Tamamlanan işte Önizle, hazırlanmış dosyanın kendisini yerel video veya audio kontrolünde açar. Otomatik oynatma yoktur; önizleme kapanınca veya başka işe geçince medya durur ve kaynak kaldırılır. Tarayıcının çözemediği biçimlerde dosyayı indirme yolu ve açıklama görünür. Önizleme yeni indirme geçmişi kaydı oluşturmaz.

Fotoğraf gönderileri tamamlanınca video eylemleri yerine doğrudan galeri açılır. Galeri masaüstünde iki, telefonda tek sütundur; tek fotoğraf genişliği doldurur. Görseller kırpılmadan ve kendi en boy oranıyla gösterilir. Her görselin üzerinde 44 px indirme ve büyütme ikonları, altında sırası, boyutları ve kendine ait numaralı indirme düğmesi bulunur. Küçük dosya boyutları KB cinsinden gösterilir.

Büyütme sayfadan ayrılmadan yerel dialog içinde açılır; başlık sıra/toplam bilgisini, alt alan çözünürlüğü ve dosya boyutunu gösterir. Önceki/sonraki düğmeleri ve klavye okları görsel değiştirir; Escape veya kapat eylemi odağı büyütme düğmesine döndürür. Görüntüleyicideki indirme düğmesi o an seçili görseli indirir. Başka işe geçerken görüntüleyici kapanır ve kaynağı temizlenir. Hazırlanmış JPEG dosyası ve oturumla korunan aynı sunucu adresleri kullanılır; süresi dolmuş veya erişilemeyen dosyada yeniden hazırlama açıklaması gösterilir.


## Güncel video kartı
Video kapağı masaüstünde 208 px genişliğinde, kırpılmadan ve üstten hizalıdır. Başlık altında süre ve kalite tek satırda gruplanır. Hazır durumu, 48 px indirme ve önizleme eylemleri ile boyut bilgisi aynı bloktadır. Mobilde 88 px kapak yanında bilgiler, altlarında tam satır eylemler bulunur. Eksik kapak durumunda bilgi sütunu genişler. Stil yalnızca ana paneldeki sonuç kartına uygulanır; iki temanın mevcut renkleri korunur.


## Kalite seçimiyle hazırlama
Link yapıştırılınca kaliteler otomatik bulunur. Kaliteye tıklamak hazırlamayı başlatır; ayrı hazırlama düğmesi ve seçim özeti kaldırılmıştır. Dosya tamamlandığında Dosyayı indir düğmesi görünür; indirme yalnızca bu düğmeye basılınca başlar. Ana kart, işlem listesi ve paylaşılan bağlantılar otomatik dosya indirmesi başlatmaz. Dosya türü ve isteğe bağlı ad mevcut akışta korunur.
