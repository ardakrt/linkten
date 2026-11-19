"""Public privacy policy and terms of use pages for Akış."""
import html
import os
from urllib.parse import urlsplit

from flask import Response

UPDATED = '22 Ekim 2026'


def _contact():
    return os.environ.get('LEGAL_CONTACT_EMAIL', '').strip() or 'ardakarataskisisel@gmail.com'


def _public_origin():
    return os.environ.get('PUBLIC_URL', '').strip().rstrip('/') or 'https://video.ardakaratas.com.tr'


def _public_host():
    return urlsplit(_public_origin()).hostname or 'video.ardakaratas.com.tr'


def _shell(title, body, base):
    contact = html.escape(_contact())
    return f"""<!doctype html>
<html lang="tr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<meta name="theme-color" content="#08090b">
<title>{html.escape(title)} · Akış</title>
<style>
:root {{ color-scheme: dark; --bg:#07080a; --panel:#0f1117; --line:rgba(255,255,255,.09); --text:#f3f4f6; --muted:#9499a5; --accent:#c7f36b; }}
* {{ box-sizing:border-box; }}
body {{ margin:0; background:radial-gradient(900px 520px at 15% -10%,rgba(199,243,107,.08),transparent 70%),var(--bg); color:var(--text); font:15px/1.75 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Arial,sans-serif; }}
a {{ color:#d9f99d; text-decoration-thickness:1px; text-underline-offset:3px; }}
.wrap {{ max-width:860px; margin:0 auto; padding:28px 20px 64px; }}
header {{ display:flex; align-items:center; justify-content:space-between; gap:16px; margin-bottom:34px; }}
.brand {{ display:flex; align-items:center; gap:10px; color:var(--text); text-decoration:none; font-weight:700; letter-spacing:-.3px; }}
.logo {{ width:34px; height:34px; border:1px solid var(--line); border-radius:11px; display:grid; place-items:center; background:rgba(255,255,255,.04); }}
nav {{ display:flex; gap:14px; flex-wrap:wrap; font-size:13px; }}
nav a {{ color:var(--muted); text-decoration:none; }}
nav a[aria-current="page"] {{ color:var(--text); }}
.card {{ background:linear-gradient(180deg,rgba(255,255,255,.045),rgba(255,255,255,.018)); border:1px solid var(--line); border-radius:24px; padding:clamp(22px,5vw,44px); box-shadow:0 24px 80px rgba(0,0,0,.35); }}
h1 {{ margin:0 0 8px; font-size:clamp(28px,5vw,42px); line-height:1.1; letter-spacing:-1.2px; }}
.updated {{ margin:0 0 30px; color:var(--muted); font-size:13px; }}
h2 {{ margin:34px 0 10px; font-size:18px; letter-spacing:-.4px; }}
p, li {{ color:#c8ccd4; }}
ul {{ padding-left:22px; }}
li {{ margin:6px 0; }}
.note {{ margin-top:28px; padding:14px 16px; border:1px solid var(--line); border-radius:14px; background:rgba(199,243,107,.045); color:#d7e4bf; font-size:13px; }}
footer {{ margin-top:26px; display:flex; justify-content:space-between; gap:14px; flex-wrap:wrap; color:var(--muted); font-size:12px; }}
footer a {{ color:var(--muted); }}
@media (max-width:560px) {{ header {{ align-items:flex-start; flex-direction:column; }} }}
</style>
</head>
<body>
<div class="wrap">
<header>
  <a class="brand" href="{base}/"><span class="logo">A</span> Akış</a>
  <nav aria-label="Yasal sayfalar">
    <a href="{base}/gizlilik" {'aria-current="page"' if title.startswith('Gizlilik') else ''}>Gizlilik</a>
    <a href="{base}/kullanim-sartlari" {'aria-current="page"' if title.startswith('Kullanım') else ''}>Kullanım Şartları</a>
    <a href="{base}/">Uygulamaya dön</a>
  </nav>
</header>
<main class="card">
<h1>{html.escape(title)}</h1>
<p class="updated">Son güncelleme: {UPDATED}</p>
{body}
<p class="note">Soruların ve veri taleplerin için: <a href="mailto:{contact}">{contact}</a>. Hesabına ait verileri indirmek veya hesabını silmek için <a href="{base}/ayarlar#guvenlik">Ayarlar → Güvenlik</a> bölümünü kullanabilirsin.</p>
</main>
<footer><span>Akış · {html.escape(_public_host())}</span><span><a href="{base}/gizlilik">Gizlilik</a> · <a href="{base}/kullanim-sartlari">Kullanım Şartları</a></span></footer>
</div>
</body>
</html>"""


def _privacy_body(base):
    origin = html.escape(_public_origin())
    host = html.escape(_public_host())
    return f"""
<p>Bu sayfa, Akış’ı kullanırken hangi kişisel verilerin işlendiğini, neden işlendiğini, ne kadar saklandığını ve haklarını nasıl kullanabileceğini açıklar.</p>

<h2>1. Veri sorumlusu</h2>
<p>Akış (<a href="{origin}">{host}</a>) hizmetinin işletmecisi, bu sitede işlenen kişisel veriler bakımından veri sorumlusudur. İletişim: <a href="mailto:{html.escape(_contact())}">{html.escape(_contact())}</a>.</p>

<h2>2. İşlediğimiz veriler</h2>
<ul>
<li><strong>Hesap bilgileri:</strong> e-posta adresi, görünen ad, şifrenin geri döndürülemez özeti, kayıt zamanı, kayıt IP adresi ve son giriş zamanı.</li>
<li><strong>Google ile giriş:</strong> Google’ın paylaştığı e-posta adresi ve ad; e-posta adresinin Google tarafından doğrulanıp doğrulanmadığı bilgisi. Google şifreni görmeyiz.</li>
<li><strong>Kullanım verileri:</strong> indirme geçmişi (başlık, platform, bağlantı, küçük resim, kalite, dosya boyutu, indirme zamanı), işlem istatistikleri, hata kayıtları ve aktarılan veri miktarı.</li>
<li><strong>Güvenlik verileri:</strong> açık oturumların cihaz bilgisi ve zamanları, e-posta doğrulama kodu istekleri, üyelik işlem kayıtları ve kötüye kullanımı önlemek için IP tabanlı hız sınırı sayaçları.</li>
<li><strong>Tarayıcıda saklananlar:</strong> tema ve indirme tercihlerin tarayıcının yerel depolamasında tutulur; sunucuya gönderilmez.</li>
</ul>
<p>Zorunlu çerezler: giriş oturumunu taşıyan <code>video_panel</code> çerezi ve üyelik oturumunu taşıyan <code>video_auth</code> çerezi. Reklam, analitik veya profilleme çerezi kullanmıyoruz.</p>

<h2>3. İşleme amaçları ve hukuki sebepler</h2>
<ul>
<li>Hesabını oluşturmak, giriş yapmanı sağlamak ve hizmeti sunmak (sözleşmenin ifası).</li>
<li>E-posta adresini doğrulamak, şifre sıfırlama ve hesap güvenliği süreçlerini yürütmek (sözleşmenin ifası ve meşru menfaat).</li>
<li>Kötüye kullanımı, aşırı yükü ve güvenlik açıklarını önlemek; hız sınırları uygulamak (meşru menfaat).</li>
<li>Yasal yükümlülüklerimizi yerine getirmek ve yetkili kurumların hukuka uygun taleplerini yanıtlamak (yasal yükümlülük).</li>
<li>Zorunlu olmayan bir özellik için açık rıza gerekiyorsa, o özellik öncesinde ayrıca rızanı isteriz.</li>
</ul>

<h2>4. Saklama süreleri</h2>
<ul>
<li>Hazırlanan indirme dosyaları en fazla <strong>1 saat</strong> sunucuda tutulur; sonra silinir.</li>
<li>Doğrulama kodları <strong>15 dakika</strong> geçerlidir; süresi dolan kodlar temizlenir.</li>
<li>“Beni hatırla” seçilmezse oturum <strong>12 saat</strong>, seçilirse en fazla <strong>400 gün</strong> sürer. Çıkış yaptığında veya oturumu kapattığında silinir.</li>
<li>İndirme geçmişin ve hesap verilerin, sen silene kadar saklanır.</li>
<li>Güvenlik ve üyelik işlem kayıtları en fazla <strong>1 yıl</strong>; hız sınırı sayaçları en fazla <strong>2 gün</strong> saklanır.</li>
<li>Şifrelenmiş yedekler günlük alınır; yedek döngüsü nedeniyle silinen hesap verileri yedeklerde en fazla <strong>6 ay</strong> daha kalabilir. Yedekler şifreli olarak saklanır ve yalnızca geri yükleme amacıyla kullanılır.</li>
</ul>

<h2>5. Paylaşım ve aktarım</h2>
<p>Verilerini reklam amacıyla satmayız. Hizmeti çalıştırmak için şu hizmet sağlayıcıları kullanırız:</p>
<ul>
<li><strong>Google</strong> (Google ile giriş ve Google Drive’daki şifreli yedekler),</li>
<li><strong>Resend</strong> (doğrulama ve güvenlik e-postalarının gönderimi),</li>
<li><strong>Oracle Cloud</strong> (sunucu ve altyapı hizmeti).</li>
</ul>
<p>Bu sağlayıcıların sunucuları Türkiye dışında bulunabilir. Yurt dışına aktarım, hizmetin doğası gereği ve uygulanabilir veri koruma kurallarına uygun güvencelerle yapılır. Yetkili kamu kurumlarına yalnızca hukuka uygun talep hâlinde bilgi verilir.</p>

<h2>6. Hakların</h2>
<p>Kişisel verilerinle ilgili olarak; verilerinin işlenip işlenmediğini öğrenme, işlenmişse buna ilişkin bilgi talep etme, işlenme amacını öğrenme, eksik veya yanlış işlenmiş verilerin düzeltilmesini isteme, silinmesini veya yok edilmesini isteme, aktarıldığı üçüncü kişileri öğrenme, otomatik sistemlerle analiz sonucu aleyhine bir sonucun ortaya çıkmasına itiraz etme ve zararın giderilmesini talep etme haklarına sahipsin.</p>
<p>Hesabındaki verileri <a href="{base}/ayarlar#guvenlik">Ayarlar → Güvenlik</a> bölümünden indirebilir, hesabını yine oradan silebilirsin. Taleplerin için <a href="mailto:{html.escape(_contact())}">{html.escape(_contact())}</a> adresine yazabilirsin. Başvurunun reddedilmesi hâlinde Kişisel Verileri Koruma Kurulu’na şikâyet edebilirsin.</p>

<h2>7. Güvenlik</h2>
<p>Bağlantılar TLS ile şifrelenir; şifreler geri döndürülemez biçimde saklanır; oturum çerezleri HttpOnly, Secure ve SameSite olarak ayarlanır; giriş ve kod isteklerinde hız sınırı uygulanır; yedekler şifreli tutulur. Hiçbir sistem %100 güvenli değildir; hesabında olağan dışı bir hareket görürsen bize bildir.</p>

<h2>8. Çocuklar</h2>
<p>Hizmet, 18 yaşından küçüklerin veli izni olmadan kullanmasına yönelik değildir. 13 yaşından küçüklerin hesap oluşturmaması gerekir.</p>

<h2>9. Değişiklikler</h2>
<p>Bu politikayı hizmetteki değişikliklere göre güncelleyebiliriz. Önemli değişiklikleri sitede duyururuz. Güncel sürüm her zaman bu sayfada yayımlanır.</p>
"""


def _terms_body(base):
    return f"""
<p>Akış’ı kullanarak bu şartları kabul etmiş olursun. Şartları kabul etmiyorsan hizmeti kullanma.</p>

<h2>1. Hizmet</h2>
<p>Akış, kullanıcıların kendi yetkili oldukları içerikleri geçici olarak hazırlamasına ve indirmesine yardımcı olan bir araçtır. Akış bir video barındırma, arşivleme veya yayın platformu değildir. Hazırlanan dosyalar en fazla 1 saat tutulur ve sonra silinir.</p>

<h2>2. Hesap ve güvenlik</h2>
<ul>
<li>Geçerli ve senin kontrolündeki bir e-posta adresiyle kayıt olmalısın. E-posta adresini doğrulaman gerekir.</li>
<li>Hesabının şifresini ve oturum bilgilerini gizli tutmalısın. Hesabında yapılan işlemlerden, aksi ispatlanmadıkça sen sorumlusun.</li>
<li>Bir IP adresinden en fazla 2 hesap oluşturulabilir. Bu sınır kötüye kullanımı önlemek içindir.</li>
<li>Hesabını <a href="{base}/ayarlar#guvenlik">Ayarlar → Güvenlik</a> bölümünden silebilirsin. Silme işlemi geri alınamaz.</li>
</ul>

<h2>3. Kabul edilebilir kullanım</h2>
<p>Yalnızca indirme hakkına sahip olduğun veya hak sahibinin izin verdiği içerikleri indir. Aşağıdakiler yasaktır:</p>
<ul>
<li>Telif hakkı, marka veya diğer hakları ihlal etmek; platformların kullanım şartlarını ihlal etmek.</li>
<li>Yasa dışı, zararlı, tehditkâr, nefret içeren veya kişisel verileri hukuka aykırı işleyen içerikleri indirmek veya paylaşmak.</li>
<li>DRM, ödeme duvarı, erişim kontrolü veya teknik korumaları atlatmaya çalışmak.</li>
<li>Hizmeti aşırı yüklemek, otomatik saldırı, bot, spam, tarama veya güvenlik testi amacıyla kullanmak; açık izin olmadan toplu indirme yapmak.</li>
<li>Başka kullanıcıların hesaplarına, oturumlarına veya verilerine erişmeye çalışmak.</li>
</ul>
<p>Bu kurallara uymayan hesapları askıya alabilir veya kapatabiliriz.</p>

<h2>4. Teknik sınırlar ve kotalar</h2>
<ul>
<li>Dosya başına en fazla <strong>2 GB</strong>, video süresi en fazla <strong>30 dakika</strong>.</li>
<li>Misafir kullanımda toplam depolama <strong>300 MB</strong>; üyelerde <strong>8 GB</strong> geçici depolama.</li>
<li>Üyeler saatte en fazla <strong>60</strong>, misafirler <strong>10</strong> işlem hazırlayabilir; eşzamanlı hazırlama sınırları uygulanır.</li>
<li>Kotalar ve sınırlar, hizmetin sürdürülebilirliği için önceden bildirimle değiştirilebilir.</li>
</ul>

<h2>5. Fikri mülkiyet</h2>
<p>Akış’ın arayüzü, yazılımı ve markası bize aittir. İndirdiğin içeriklerin hakları ilgili hak sahiplerine aittir. İçerikleri yalnızca hizmet kapsamında geçici olarak işlememize izin verirsin; başka bir hak devri yapılmaz.</p>

<h2>6. Üçüncü taraf hizmetler</h2>
<p>Google ile giriş, e-posta gönderimi ve içerik platformları üçüncü taraf hizmetlerdir. Bu hizmetlerin kendi şartları ve gizlilik politikaları geçerlidir. Üçüncü taraf hizmetlerin kesintilerinden veya değişikliklerinden sorumlu değiliz.</p>

<h2>7. Hizmetin sürekliliği</h2>
<p>Hizmeti “olduğu gibi” ve “mevcut olduğu ölçüde” sunarız. Bakım, güncelleme, altyapı sorunları veya üçüncü taraf kısıtlamaları nedeniyle kesinti olabilir. Kesintisiz veya hatasız çalışacağına dair garanti vermeyiz.</p>

<h2>8. Sorumluluk</h2>
<p>Yürürlükteki hukukun izin verdiği ölçüde; hizmetin kullanımından doğan dolaylı, arızi veya sonuçsal zararlardan sorumlu değiliz. İndirdiğin içeriğin hukuka uygunluğu ve kullanım hakkı senin sorumluluğundadır. Bu hüküm, tüketici mevzuatından doğan vazgeçilemez haklarını sınırlamaz.</p>

<h2>9. Hesabın sonlandırılması</h2>
<p>Şartları veya kabul edilebilir kullanım kurallarını ihlal etmen hâlinde hesabını askıya alabilir veya kapatabiliriz. Sen de dilediğin zaman hesabını silebilirsin. Hesap silindiğinde oturumlar, indirme geçmişi ve hesaba bağlı veriler silinir; şifreli yedeklerdeki kopyalar yedek döngüsü sonunda temizlenir.</p>

<h2>10. Değişiklikler ve uygulanacak hukuk</h2>
<p>Bu şartları gerektiğinde güncelleyebiliriz. Önemli değişiklikleri sitede duyururuz. Bu şartlar Türkiye Cumhuriyeti hukukuna tabidir; uyuşmazlıklarda Türkiye Cumhuriyeti mahkemeleri yetkilidir. Tüketici olarak yasal hakların saklıdır.</p>

<h2>11. İletişim</h2>
<p>Sorular için: <a href="mailto:{html.escape(_contact())}">{html.escape(_contact())}</a>.</p>
"""


def register_legal(app, base):
    def privacy():
        return Response(_shell('Gizlilik Politikası', _privacy_body(base), base), mimetype='text/html; charset=utf-8')

    def terms():
        return Response(_shell('Kullanım Şartları', _terms_body(base), base), mimetype='text/html; charset=utf-8')

    app.add_url_rule(base + '/gizlilik', 'legal_privacy', privacy)
    app.add_url_rule(base + '/kullanim-sartlari', 'legal_terms', terms)
