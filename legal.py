"""Public privacy policy and terms of use pages for Linkten."""
import html
import os

from flask import Response, has_request_context, redirect, request

UPDATED = '30 Kasım 2026'
DEFAULT_ORIGIN = os.environ.get('PUBLIC_ORIGIN', 'https://linkten.app').strip().rstrip('/')


def _contact():
    return os.environ.get('LEGAL_CONTACT_EMAIL', '').strip() or 'ardakarataskisisel@gmail.com'


def _origin():
    if has_request_context() and request.host:
        return f'{request.scheme}://{request.host}'
    return DEFAULT_ORIGIN


def _toc_items(sections):
    return '\n'.join(
        f'          <a href="#{html.escape(sec_id)}"><span class="legal-toc-num">{idx}</span><span>{html.escape(short)}</span></a>'
        for idx, (sec_id, short, _title, _content) in enumerate(sections, start=1)
    )


def _summary_cards(cards):
    return '\n'.join(
        f"""    <div class="legal-highlight">
      <strong>{html.escape(title)}</strong>
      <p>{html.escape(desc)}</p>
    </div>"""
        for title, desc in cards
    )


def _section_cards(sections):
    return '\n'.join(
        f"""      <section id="{html.escape(sec_id)}" class="glass legal-section" aria-labelledby="{html.escape(sec_id)}-heading">
        <div class="legal-section-head">
          <span class="legal-section-num" aria-hidden="true">{idx:02d}</span>
          <h2 id="{html.escape(sec_id)}-heading">{idx}. {html.escape(title)}</h2>
        </div>
        <div class="legal-section-body">
{content}
        </div>
      </section>"""
        for idx, (sec_id, _short, title, content) in enumerate(sections, start=1)
    )


def _shell(title, lead, summary_cards, sections, footer_note):
    contact = html.escape(_contact())
    is_privacy = title.startswith('Gizlilik')
    privacy_current = ' aria-current="page"' if is_privacy else ''
    terms_current = ' aria-current="page"' if not is_privacy else ''
    origin = _origin()
    slug = 'gizlilik' if is_privacy else 'kullanim-sartlari'
    og_image = html.escape(f'{origin}/static/og-{"privacy" if is_privacy else "terms"}.jpg?v=3')
    og_url = html.escape(f'{origin}/{slug}')
    og_desc = html.escape(
        'Linkten kullanırken verilerinin nasıl işlendiğini, ne kadar saklandığını ve haklarını incele.'
        if is_privacy else
        'Linkten kullanım kuralları, üye ve misafir indirme kotaları ile sorumluluk esasları.'
    )
    full_title = html.escape(f'{title} · Linkten')
    return f"""<!doctype html>
<html lang="tr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<meta name="theme-color" content="#08090b">
<title>{full_title}</title>
<meta name="description" content="{og_desc}">
<meta property="og:type" content="website">
<meta property="og:locale" content="tr_TR">
<meta property="og:site_name" content="Linkten">
<meta property="og:title" content="{full_title}">
<meta property="og:description" content="{og_desc}">
<meta property="og:url" content="{og_url}">
<meta property="og:image" content="{og_image}">
<meta property="og:image:secure_url" content="{og_image}">
<meta property="og:image:type" content="image/jpeg">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="{full_title}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{full_title}">
<meta name="twitter:description" content="{og_desc}">
<meta name="twitter:image" content="{og_image}">
<link rel="icon" type="image/svg+xml" href="static/linkten.svg?v=1">
<script src="static/theme.js?v=37"></script>
<link rel="stylesheet" href="static/style.css?v=110">
<script src="static/legal.js?v=2" defer></script>
</head>
<body class="legal-page">
<div class="ambient" aria-hidden="true"><div class="ambient-halo"></div><div class="ambient-arc"></div></div>
<a class="skip-link" href="#main">İçeriğe geç</a>
<header>
  <a class="brand" href="./" aria-label="Linkten ana sayfa"><img src="static/linkten.svg?v=1" width="36" height="36" alt="">Linkten</a>
  <div class="header-right">
    <button class="quiet theme-toggle" type="button" data-theme-toggle aria-label="Açık temaya geç" title="Açık temaya geç"><svg class="icon-sun" viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.93 4.93l1.41 1.41m11.32 11.32 1.41 1.41M2 12h2m16 0h2M4.93 19.07l1.41-1.41m11.32-11.32 1.41-1.41"/></svg><svg class="icon-moon" viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8Z"/></svg></button>
    <nav class="header-actions" aria-label="Yasal sayfalar">
      <a class="quiet" href="gizlilik"{privacy_current}>Gizlilik</a>
      <a class="quiet" href="kullanim-sartlari"{terms_current}>Kullanım Şartları</a>
      <a class="quiet" href="./">Uygulamaya dön</a>
    </nav>
  </div>
</header>
<main id="main">
  <section class="glass legal-card legal-hero" aria-labelledby="legalPageTitle">
    <div class="legal-hero-top">
      <div class="legal-hero-copy">
        <span class="legal-kicker">Linkten Yasal Bilgilendirme</span>
        <h1 id="legalPageTitle">{html.escape(title)}</h1>
        <p class="legal-lead">{lead}</p>
      </div>
      <div class="legal-updated-pill">
        <span>Son güncelleme</span>
        <strong>{UPDATED}</strong>
      </div>
    </div>
    <div class="legal-highlights">
{_summary_cards(summary_cards)}
    </div>
  </section>

  <div class="legal-layout">
    <aside class="legal-sidebar" aria-label="Bölüm listesi">
      <nav class="glass legal-toc" aria-label="İçindekiler">
        <p class="legal-toc-title">İçindekiler</p>
        <div class="legal-toc-links">
{_toc_items(sections)}
        </div>
        <div class="legal-toc-actions">
          <a class="quiet" href="ayarlar#guvenlik">Verilerim ve hesabım</a>
        </div>
      </nav>
    </aside>

    <div class="legal-sections">
{_section_cards(sections)}
      <aside class="glass legal-note" aria-label="İletişim ve veri talepleri">
        <strong>İletişim ve veri talepleri</strong>
        <p>{footer_note} Doğrudan ulaşmak için: <a href="mailto:{contact}">{contact}</a>.</p>
      </aside>
    </div>
  </div>
</main>
<footer><span class="footer-brand">Linkten</span><nav class="footer-links" aria-label="Yasal sayfalar"><a href="gizlilik">Gizlilik</a><a href="kullanim-sartlari">Kullanım Şartları</a></nav></footer>
</body>
</html>"""


def _privacy_content():
    contact = html.escape(_contact())
    lead = (
        'Linkten’ı kullanırken hangi kişisel verilerin işlendiğini, bu verilerin nerede ve ne kadar '
        'saklandığını, hangi haklara sahip olduğunu açık ve sade biçimde burada bulabilirsin.'
    )
    cards = (
        ('Reklam ve takip yok', 'Reklam, profilleme veya üçüncü taraf pazarlama çerezleri kullanılmaz; verilerin satılmaz.'),
        ('Geçici medya dosyaları', 'Hazırlanan video, ses ve fotoğraf dosyaları en fazla 1 saat sunucuda tutulur, sonra silinir.'),
        ('Tam veri kontrolü', 'Hesabındaki tüm verileri JSON olarak indirebilir veya hesabını kalıcı olarak silebilirsin.'),
    )
    sections = (
        (
            'veri-sorumlusu',
            'Veri sorumlusu',
            'Veri sorumlusu',
            f'<p>Linkten (<a href="https://linkten.app">linkten.app</a>) hizmetinin işletmecisi, '
            f'bu sitede işlenen kişisel veriler bakımından veri sorumlusudur. Her türlü soru ve veri talebi için iletişim: '
            f'<a href="mailto:{contact}">{contact}</a>.</p>',
        ),
        (
            'islenen-veriler',
            'İşlediğimiz veriler',
            'İşlediğimiz veriler',
            """<ul>
<li><strong>Hesap ve profil bilgileri:</strong> e-posta adresi, görünen ad, yüklediğin profil fotoğrafı (256×256 WebP’ye dönüştürülür; EXIF ve konum meta verileri yükleme anında temizlenir), şifrenin geri döndürülemez özeti, kayıt zamanı, kayıt IP adresi ve son giriş zamanı.</li>
<li><strong>Google ile giriş:</strong> Google’ın paylaştığı e-posta adresi ve ad; e-posta adresinin Google tarafından doğrulanıp doğrulanmadığı bilgisi. Google şifreni görmeyiz.</li>
<li><strong>Hesap tercihleri ve abonelik bilgileri:</strong> tema seçimin (açık, koyu veya sistem), varsayılan indirme türü (MP4/MP3), favori video/ses kalitesi, iOS Kestirmeler indirme modu ile aktif planın (Free veya Linkten+), ücretsiz dönem tarihleri ve plan değişiklik geçmişin sunucuda hesabına bağlı saklanır; ödeme veya kart bilgisi toplanmaz. Tema tercihlerin sayfa ilk yüklenirken görsel titreme olmaması için tarayıcında da önbelleğe alınır.</li>
<li><strong>Kullanım verileri:</strong> indirme geçmişi (başlık, platform, bağlantı, küçük resim, kalite, dosya türü/adı, boyut, indirme zamanı), işlem istatistikleri, hata kayıtları ve aktarılan veri miktarı.</li>
<li><strong>Bağlantı ve güvenlik verileri:</strong> açık tarayıcı oturumlarının cihaz bilgisi ve zamanları, Chrome eklentisi veya masaüstü uygulaması oturumları, iOS Kestirmeler erişim anahtarının özetlenmiş (hash) karşılığı ve son kullanım zamanı, e-posta doğrulama kodu istekleri, üyelik işlem kayıtları ve IP tabanlı hız sınırı sayaçları.</li>
</ul>
<p>Zorunlu çerezler: geçici işlem oturumunu taşıyan <code>video_panel</code> çerezi ve üyelik oturumunu taşıyan <code>video_auth</code> çerezi. Reklam, analitik veya profilleme çerezi kullanmıyoruz.</p>""",
        ),
        (
            'isleme-amaclari',
            'İşleme amaçları',
            'İşleme amaçları ve hukuki sebepler',
            """<ul>
<li>Hesabını oluşturmak, giriş yapmanı sağlamak, tercihlerini cihazların arasında eşitlemek ve hizmeti sunmak (sözleşmenin ifası).</li>
<li>E-posta adresini doğrulamak, şifre sıfırlama ve hesap güvenliği süreçlerini yürütmek (sözleşmenin ifası ve meşru menfaat).</li>
<li>Kötüye kullanımı, aşırı yükü ve güvenlik açıklarını önlemek; hız sınırları uygulamak (meşru menfaat).</li>
<li>Yasal yükümlülüklerimizi yerine getirmek ve yetkili kurumların hukuka uygun taleplerini yanıtlamak (yasal yükümlülük).</li>
<li>Zorunlu olmayan bir özellik için açık rıza gerekiyorsa, o özellik öncesinde ayrıca rızanı isteriz.</li>
</ul>""",
        ),
        (
            'saklama-sureleri',
            'Saklama süreleri',
            'Saklama süreleri',
            """<div class="legal-kv-grid">
  <div class="legal-kv"><span>Hazırlanan medya dosyaları</span><strong>En fazla 1 saat</strong></div>
  <div class="legal-kv"><span>Doğrulama kodları</span><strong>15 dakika</strong></div>
  <div class="legal-kv"><span>Oturum süresi</span><strong>12 saat veya 400 gün</strong></div>
  <div class="legal-kv"><span>Güvenlik ve işlem kayıtları</span><strong>En fazla 1 yıl</strong></div>
  <div class="legal-kv"><span>Hız sınırı sayaçları</span><strong>En fazla 2 gün</strong></div>
  <div class="legal-kv"><span>Şifreli yedek döngüsü</span><strong>En fazla 6 ay</strong></div>
</div>
<ul>
<li>“Beni hatırla” seçilmezse tarayıcı oturumun <strong>12 saat</strong>, seçilirse en fazla <strong>400 gün</strong> sürer. Çıkış yaptığında veya oturumu kapattığında hemen silinir.</li>
<li>Profil fotoğrafın, tercihlerin, indirme geçmişin ve hesap verilerin sen kaldırana veya hesabını silene kadar saklanır; kaldırdığında veya hesabını sildiğinde diskten ve veritabanından hemen silinir.</li>
<li>Şifrelenmiş yedekler günlük alınır; yedek döngüsü nedeniyle silinen hesap verileri yedeklerde en fazla <strong>6 ay</strong> daha kalabilir ve yalnızca geri yükleme amacıyla şifreli tutulur.</li>
</ul>""",
        ),
        (
            'paylasim-aktarim',
            'Paylaşım ve aktarım',
            'Paylaşım ve aktarım',
            """<p>Verilerini reklam amacıyla satmayız veya kiralamayız. Hizmeti çalıştırmak için yalnızca şu altyapı ve servis sağlayıcıları kullanırız:</p>
<ul>
<li><strong>Google:</strong> Google ile giriş doğrulaması ve Google Drive’daki şifreli veritabanı yedekleri.</li>
<li><strong>Resend:</strong> doğrulama, güvenlik ve kullanıcı talebine bağlı abonelik durum e-postalarının gönderimi (pazarlama veya reklam e-postası gönderilmez).</li>
<li><strong>Oracle Cloud &amp; Amazon Web Services (AWS):</strong> uygulama sunucusu, geçici medya işleme ve depolama altyapısı.</li>
<li><strong>Cloudflare:</strong> alan adı yönlendirmesi, DDoS koruması ve bağlantı kararlılığı için ağ/WARP katmanı.</li>
</ul>
<p>Bu sağlayıcıların sunucuları Türkiye dışında bulunabilir. Yurt dışına aktarım, hizmetin doğası gereği ve uygulanabilir veri koruma kurallarına uygun güvencelerle yapılır. Yetkili kamu kurumlarına yalnızca hukuka uygun talep hâlinde bilgi verilir.</p>""",
        ),
        (
            'haklarin',
            'Hakların',
            'Hakların',
            f'<p>Kişisel verilerinle ilgili olarak; verilerinin işlenip işlenmediğini öğrenme, işlenmişse buna ilişkin bilgi talep etme, '
            f'işlenme amacını öğrenme, eksik veya yanlış işlenmiş verilerin düzeltilmesini isteme, silinmesini veya yok edilmesini isteme, '
            f'aktarıldığı üçüncü kişileri öğrenme, otomatik sistemlerle analiz sonucu aleyhine bir sonucun ortaya çıkmasına itiraz etme '
            f've zararın giderilmesini talep etme haklarına sahipsin.</p>'
            f'<p>Hesabındaki tüm verileri <a href="ayarlar#guvenlik">Ayarlar → Güvenlik</a> bölümünden JSON olarak indirebilir, '
            f'hesabını yine oradan kalıcı olarak silebilirsin. Taleplerin için <a href="mailto:{contact}">{contact}</a> adresine yazabilirsin. '
            f'Başvurunun reddedilmesi hâlinde Kişisel Verileri Koruma Kurulu’na şikâyet edebilirsin.</p>',
        ),
        (
            'guvenlik',
            'Güvenlik',
            'Güvenlik',
            """<p>Bağlantılar TLS ile şifrelenir; şifreler güçlü tek yönlü özetle (PBKDF2) saklanır; oturum çerezleri <code>HttpOnly</code>, <code>Secure</code> ve <code>SameSite=Strict</code> olarak ayarlanır; giriş, kayıt ve kod isteklerinde hız sınırı uygulanır; yüklenen profil fotoğrafları sunucuda yeniden kodlanarak meta verilerden arındırılır; veritabanı yedekleri şifreli tutulur.</p>
<p>Hiçbir sistem %100 güvenli değildir; hesabında olağan dışı bir hareket görürsen açık oturumlarını kapatıp bize bildirebilirsin.</p>""",
        ),
        (
            'cocuklar',
            'Çocuklar',
            'Çocuklar',
            '<p>Hizmet, 18 yaşından küçüklerin veli izni olmadan kullanmasına yönelik değildir. 13 yaşından küçüklerin hesap oluşturmaması gerekir.</p>',
        ),
        (
            'degisiklikler',
            'Değişiklikler',
            'Değişiklikler',
            '<p>Bu politikayı hizmetteki değişikliklere göre güncelleyebiliriz. Önemli değişiklikleri sitede duyururuz; güncel sürüm her zaman bu sayfada yayımlanır.</p>',
        ),
    )
    footer_note = 'Hesabına ait verileri indirmek veya hesabını silmek için <a href="ayarlar#guvenlik">Ayarlar → Güvenlik</a> bölümünü kullanabilirsin.'
    return lead, cards, sections, footer_note


def _terms_content():
    lead = (
        'Linkten’ı kullanarak aşağıdaki şartları kabul etmiş olursun. Kuralları, teknik kotaları ve '
        'tarafların sorumluluklarını sade ve anlaşılır biçimde aşağıda inceleyebilirsin.'
    )
    cards = (
        ('Yetkili içerikler', 'Yalnızca indirme hakkına sahip olduğun veya hak sahibinin izin verdiği içerikler için kullan.'),
        ('Üye ve misafir kotaları', 'Üyelerde tek dosya 2 GB, 45 dakika, 8 GB alan; misafirde 15 dakika ve 300 MB sınırı uygulanır.'),
        ('İstediğin an çıkış', 'Hesabını dilediğin zaman Ayarlar → Güvenlik üzerinden kalıcı olarak silebilirsin.'),
    )
    sections = (
        (
            'hizmet',
            'Hizmet kapsamı',
            'Hizmet',
            '<p>Linkten, kullanıcıların kendi yetkili oldukları video, ses ve fotoğraf içeriklerini geçici olarak hazırlamasına '
            've web, iOS Kestirmeler, tarayıcı eklentisi veya masaüstü uygulaması üzerinden indirmesine yardımcı olan bir araçtır. '
            'Linkten bir video barındırma, arşivleme veya yayın platformu değildir; hazırlanan dosyalar en fazla <strong>1 saat</strong> tutulur ve sonra silinir.</p>',
        ),
        (
            'hesap-guvenlik',
            'Hesap ve güvenlik',
            'Hesap ve güvenlik',
            """<ul>
<li>Geçerli ve senin kontrolündeki bir e-posta adresiyle kayıt olmalısın; e-posta doğrulaması zorunludur.</li>
<li>Hesabının şifresini, oturum bilgilerini ve kişisel iOS Kestirme anahtarını gizli tutmalısın. Hesabında yapılan işlemlerden, aksi ispatlanmadıkça sen sorumlusun.</li>
<li>E-posta adresini veya şifreni değiştirdiğinde güvenlik gereği diğer tüm açık oturumların ve mevcut kestirme anahtarın otomatik iptal edilir.</li>
<li>Bir IP adresinden en fazla 2 hesap oluşturulabilir; bu sınır kötüye kullanımı önlemek içindir.</li>
<li>Profil fotoğrafı yüklerken yalnızca sana ait veya kullanım hakkın bulunan, yasalara uygun görseller (en fazla 5 MB) kullanmalısın.</li>
<li>Hesabını dilediğin an <a href="ayarlar#guvenlik">Ayarlar → Güvenlik</a> bölümünden kalıcı olarak silebilirsin.</li>
</ul>""",
        ),
        (
            'kabul-edilebilir-kullanim',
            'Kabul edilebilir kullanım',
            'Kabul edilebilir kullanım',
            """<p>Yalnızca indirme hakkına sahip olduğun veya hak sahibinin izin verdiği içerikleri indir. Aşağıdaki davranışlar yasaktır:</p>
<ul>
<li>Telif hakkı, marka veya diğer fikri mülkiyet haklarını ya da kaynak platformların kullanım şartlarını ihlal etmek.</li>
<li>Yasa dışı, zararlı, tehditkâr, nefret içeren veya kişisel verileri hukuka aykırı işleyen içerikleri indirmek veya paylaşmak.</li>
<li>DRM, ödeme duvarı, erişim kontrolü veya teknik korumaları aşmaya çalışmak.</li>
<li>Hizmeti aşırı yüklemek; otomatik saldırı, bot, spam, tarama, güvenlik testi veya açık izin olmadan toplu indirme amacıyla kullanmak.</li>
<li>Başka kullanıcıların hesaplarına, oturumlarına veya verilerine erişmeye çalışmak.</li>
</ul>
<p>Bu kurallara uymayan hesapları askıya alabilir veya kalıcı olarak kapatabiliriz.</p>""",
        ),
        (
            'teknik-sinirlar',
            'Planlar ve kotalar',
            'Planlar, teknik sınırlar ve kotalar',
            """<div class="legal-kv-grid">
  <div class="legal-kv"><span>Linkten Free · Geçici alan & hız</span><strong>8 GB · 60 işlem / saat</strong></div>
  <div class="legal-kv"><span>Linkten Free · Eşzamanlı işlem</span><strong>En fazla 4 işlem</strong></div>
  <div class="legal-kv"><span>Linkten+ (Ücretsiz) · Alan & hız</span><strong>20 GB · 200 işlem / saat</strong></div>
  <div class="legal-kv"><span>Linkten+ (Ücretsiz) · Eşzamanlı</span><strong>En fazla 12 işlem</strong></div>
  <div class="legal-kv"><span>Tek dosya & süre sınırı</span><strong>2 GB · 45 dk (Misafir 15 dk)</strong></div>
  <div class="legal-kv"><span>Misafir kotası</span><strong>300 MB · 10 işlem / saat · 1 işlem</strong></div>
</div>
<p><strong>Linkten+ ücretsiz dönem koşulları:</strong> Linkten+ şu an tamamen ücretsizdir; herhangi bir ödeme veya kart bilgisi istenmez ve ücret tahsil edilmez. Aylık dönemler yalnızca ücretsiz plan yenilemesi için işler; aboneliğini dilediğin zaman <a href="ayarlar#abonelik">Ayarlar → Abonelik</a> bölümünden tek tıkla iptal edebilir veya yeniden başlatabilirsin. İleride ücretli bir modele geçilmesi hâlinde açık onayın olmadan hiçbir ücretlendirme yapılmaz; mevcut ücretsiz planlar otomatik olarak Linkten Free planına geçer. Plan kapsamları ve adil kullanım kotaları, hizmetin kararlılığı için önceden duyurularak güncellenebilir.</p>""",
        ),
        (
            'fikri-mulkiyet',
            'Fikri mülkiyet',
            'Fikri mülkiyet',
            '<p>Linkten’ın arayüzü, yazılımı ve markası bize aittir. İndirdiğin içeriklerin tüm hakları ilgili hak sahiplerine aittir. '
            'İçerikleri yalnızca hizmet kapsamında geçici olarak işlememize izin verirsin; bunun dışında herhangi bir hak devri yapılmaz.</p>',
        ),
        (
            'ucuncu-taraf',
            'Üçüncü taraf hizmetler',
            'Üçüncü taraf hizmetler',
            '<p>Google ile giriş, e-posta gönderimi ve desteklenen içerik platformları üçüncü taraf hizmetlerdir. '
            'Bu hizmetlerin kendi şartları ve gizlilik politikaları geçerlidir; üçüncü taraf kesintilerinden veya platform değişikliklerinden sorumlu değiliz.</p>',
        ),
        (
            'sureklilik',
            'Hizmetin sürekliliği',
            'Hizmetin sürekliliği',
            '<p>Hizmeti “olduğu gibi” ve “mevcut olduğu ölçüde” sunarız. Bakım, güncelleme, altyapı sorunları veya üçüncü taraf kısıtlamaları nedeniyle '
            'kesinti olabilir; kesintisiz veya hatasız çalışacağına dair garanti vermeyiz.</p>',
        ),
        (
            'sorumluluk',
            'Sorumluluk',
            'Sorumluluk',
            '<p>Yürürlükteki hukukun izin verdiği ölçüde; hizmetin kullanımından doğan dolaylı, arızi veya sonuçsal zararlardan sorumlu değiliz. '
            'İndirdiğin içeriğin hukuka uygunluğu ve kullanım hakkı senin sorumluluğundadır. Bu hüküm, tüketici mevzuatından doğan vazgeçilemez haklarını sınırlamaz.</p>',
        ),
        (
            'hesap-sonlandirma',
            'Hesabın sonlandırılması',
            'Hesabın sonlandırılması',
            '<p>Şartları veya kabul edilebilir kullanım kurallarını ihlal etmen hâlinde hesabını askıya alabilir veya kapatabiliriz. '
            'Sen de dilediğin zaman hesabını silebilirsin. Hesap silindiğinde oturumlar, kestirme anahtarları, profil fotoğrafı, tercihler, '
            'indirme geçmişi ve hesaba bağlı diğer veriler hemen silinir; şifreli yedeklerdeki kopyalar ise yedek döngüsü sonunda temizlenir.</p>',
        ),
        (
            'uygulanacak-hukuk',
            'Uygulanacak hukuk',
            'Değişiklikler ve uygulanacak hukuk',
            '<p>Bu şartları gerektiğinde güncelleyebiliriz; önemli değişiklikleri sitede duyururuz. '
            'Bu şartlar Türkiye Cumhuriyeti hukukuna tabidir ve uyuşmazlıklarda Türkiye Cumhuriyeti mahkemeleri yetkilidir. '
            'Tüketici olarak yasal hakların saklıdır.</p>',
        ),
    )
    footer_note = 'Şartlar veya hesabınla ilgili soruların ve veri taleplerin için <a href="ayarlar#guvenlik">Ayarlar → Güvenlik</a> bölümünü inceleyebilirsin.'
    return lead, cards, sections, footer_note


def _privacy_body():
    lead, cards, sections, footer_note = _privacy_content()
    return _shell('Gizlilik Politikası', lead, cards, sections, footer_note)


def _terms_body():
    lead, cards, sections, footer_note = _terms_content()
    return _shell('Kullanım Şartları', lead, cards, sections, footer_note)


def register_legal(app, base):
    def privacy():
        return Response(_privacy_body(), mimetype='text/html; charset=utf-8')

    def privacy_slash():
        return redirect('../gizlilik', code=301)

    def terms():
        return Response(_terms_body(), mimetype='text/html; charset=utf-8')

    def terms_slash():
        return redirect('../kullanim-sartlari', code=301)

    app.add_url_rule(base + '/gizlilik', 'legal_privacy', privacy)
    app.add_url_rule(base + '/gizlilik/', 'legal_privacy_slash', privacy_slash)
    app.add_url_rule(base + '/kullanim-sartlari', 'legal_terms', terms)
    app.add_url_rule(base + '/kullanim-sartlari/', 'legal_terms_slash', terms_slash)
