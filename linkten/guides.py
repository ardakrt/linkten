"""Evergreen SEO problem-solving guide hub (/rehber and /en/guides) for Linkten."""
from __future__ import annotations

import html
import json

from flask import Response, g, redirect

from . import seo

PUBLISHED_DATE = '2026-12-09'
MODIFIED_DATE = '2026-12-11'

GUIDES: list[dict] = [
    {
        'tr_slug': 'iphone-video-galeriye-kaydetme',
        'en_slug': 'save-videos-to-iphone-photos',
        'category': {'tr': 'iPhone & iOS', 'en': 'iPhone & iOS'},
        'read_min': {'tr': '4 dk okuma', 'en': '4 min read'},
        'tool_links': [
            ('iphone-video-indir', 'iPhone Video İndirici', 'iPhone Video Downloader'),
            ('instagram-video-indir', 'Instagram Reels İndir', 'Instagram Reels Downloader'),
            ('instagram-karusel-indir', 'Instagram Karusel ZIP İndir', 'Instagram Carousel Downloader'),
            ('youtube-video-indir', 'YouTube Video İndir', 'YouTube Video Downloader'),
        ],
        'tr': {
            'title': 'iPhone Galeriye Video ve Reels Kaydetme · Linkten',
            'desc': 'iPhone’da YouTube, Instagram Reels ve TikTok videolarını Fotoğraflar galerisine doğrudan kaydetme, Dosyalar çözümü ve H.264 uyumluluk rehberi.',
            'h1': 'iPhone’da Video ve Reels Doğrudan Galeriye Nasıl Kaydedilir?',
            'lead': 'Safari’den indirilen videoların Dosyalar klasöründe kalmaması ve siyah ekran vermemesi için iki pratik yöntem: Linkten iOS Kestirmesi ve Safari + H.264 ayarı.',
            'summary': [
                ('En hızlı yol', 'Linkten iOS Kestirmesi videoyu Paylaş menüsünden tek dokunuşla doğrudan Apple Fotoğraflar uygulamasına kaydeder.'),
                ('Safari alternatifi', 'Ek kurulum istemiyorsanız Safari İndirilenler menüsünden videoyu açıp Paylaş → Videoyu Kaydet diyerek galeriye aktarabilirsiniz.'),
                ('Ses ve görüntü uyumu', 'iPhone’da açılmayan VP9/AV1 yerine H.264 + AAC MP4 akışlarını seçmek siyah ekran ve sessiz oynatma hatasını önler.'),
            ],
            'sections': [
                ('kestirme', 'iOS Kestirmesi', '1. Yöntem: Linkten iOS Kestirmesi ile doğrudan Fotoğraflar’a kaydetme',
                 '<p>iOS güvenliği gereği tarayıcılar indirilen medya dosyalarını varsayılan olarak <strong>Dosyalar → İndirilenler</strong> klasörüne bırakır. <strong>Linkten iOS Kestirmesi</strong> ise bu ekstra adımı ortadan kaldırarak doğrudan iPhone’un Paylaş (Share Sheet) menüsüne yerleşir.</p>'
                 '<ol><li><a href="/iphone-video-indir">iPhone Video İndir</a> sayfasından resmi Linkten Kestirmesini Kestirmeler uygulamasına ekleyin.</li>'
                 '<li>YouTube, Instagram Reels, TikTok, Reddit veya X uygulamasında içeriğin <strong>Paylaş</strong> menüsünü açıp <strong>Linkten</strong> kestirmesine dokunun.</li>'
                 '<li>Kestirmenin sunduğu çözünürlük veya MP3 ses listesini seçin; çoklu fotoğraflarda tüm görseller sırayla işlenir.</li>'
                 '<li>İlk kullanımda iOS’un sorduğu bağlantı ve Fotoğraflar erişimine <em>Her Zaman İzin Ver</em> dedikten sonra sonraki tüm videolar doğrudan Fotoğraflar galerisine iner.</li></ol>'),
                ('safari', 'Safari Yöntemi', '2. Yöntem: Kestirme olmadan Safari’den galeriye aktarma',
                 '<p>Herhangi bir kestirme veya harici uygulama kurmadan yalnızca iPhone Safari ile de aynı sonucu saniyeler içinde alabilirsiniz:</p>'
                 '<ol><li>Video bağlantısını kopyalayıp <a href="/">linkten.app</a> kutusuna yapıştırın (veya Safari adres çubuğunda bağlantının başına <code>linkten.app/</code> yazın).</li>'
                 '<li>Listeden iOS uyumlu <strong>MP4 (1080p / 720p H.264)</strong> kalitesini seçip İndir’e dokunun.</li>'
                 '<li>Safari adres çubuğundaki mavi <strong>İndirilenler</strong> okuna dokunup inen videoyu açın.</li>'
                 '<li>Sol alttaki <strong>Paylaş</strong> simgesine basıp <strong>Videoyu Kaydet</strong> seçeneğini seçin; video anında Fotoğraflar uygulamanıza taşınır.</li></ol>'),
                ('karsilastirma', 'Yöntem Tablosu', 'iPhone video kaydetme yöntemleri karşılaştırması',
                 '<div class="legal-table-wrap"><table class="legal-table"><thead><tr><th>Yöntem</th><th>Nereye Kaydeder?</th><th>Ekran Kaydından Farkı</th><th>En İyi Senaryo</th></tr></thead><tbody>'
                 '<tr><td><strong>Linkten iOS Kestirmesi</strong></td><td>Doğrudan Apple Fotoğraflar</td><td>Orijinal FPS, tam çözünürlük, bildirim veya pil simgesi çıkmaz</td><td>Instagram Reels, TikTok ve X kliplerini tek dokunuşla arşivleme</td></tr>'
                 '<tr><td><strong>Safari + Videoyu Kaydet</strong></td><td>Önce Dosyalar, sonra Fotoğraflar</td><td>Sıfır kurulum; kaynak dosya bozulmadan MP4 olarak iner</td><td>Herhangi bir kestirme eklemeden tek seferlik indirmeler</td></tr>'
                 '<tr><td><strong>Ekran Kaydı (Karşılaştırma)</strong></td><td>Apple Fotoğraflar</td><td>Ses kalitesi düşer, UI ikonları görünür ve boyut büyür</td><td>Yalnızca korumasız kısa arayüz kayıtları</td></tr>'
                 '</tbody></table></div>'),
                ('sorunlar', 'Sık Hatalar', 'iPhone’da video açılmıyor, sessiz veya WhatsApp’a gönderilmiyor mu?',
                 '<p>YouTube 4K veya bazı yeni sosyal medya klipleri tarayıcı verimliliği için <code>WebM / VP9 / AV1</code> kodekleriyle sunulur. Apple Fotoğraflar ve iOS WhatsApp uygulaması bu kapsayıcıları doğrudan içe aktarmakta zorlanabilir. Linkten’de <strong>1080p / 720p MP4 (H.264 + AAC)</strong> seçeneğini tercih ettiğinizde dosya tüm iPhone galerisi, AirDrop ve WhatsApp paylaşımlarında sorunsuz oynar.</p>'
                 '<p>Eğer indirdiğiniz bir videoyu hemen hareketli çıkartmaya çevirmek isterseniz <a href="/video-whatsapp-cikartma-yap">WhatsApp Çıkartma Yap</a> sayfasını da kullanabilirsiniz.</p>'),
            ],
            'faqs': [
                ('iPhone’da indirdiğim video Fotoğraflar’da neden görünmüyor?', 'Safari tüm web indirmelerini güvenlik gereği Dosyalar → İndirilenler klasörüne koyar. Dosyalar’dan videoyu açıp Paylaş → Videoyu Kaydet demeniz ya da doğrudan Fotoğraflar’a kaydeden Linkten iOS Kestirmesini kullanmanız gerekir.'),
                ('Linkten iOS Kestirmesi güvenli mi ve Apple Kimliği şifresi ister mi?', 'Evet, tamamen güvenlidir; kestirme yalnızca seçtiğiniz herkese açık medya bağlantısını linkten.app sunucusuna iletir. Ekstra hesap veya Apple Kimliği şifresi istemez.'),
                ('Safari "Bu web sitesinden indirmeye izin verilsin mi?" uyarısı verirse ne yapmalıyım?', 'İndir seçeneğine basarak dosyayı Dosyalar’a kaydedebilirsiniz. Ardından Safari’de indirme simgesine dokunarak videoyu Fotoğraflar’a aktarabilirsiniz.'),
                ('Instagram karusel veya TikTok slayt fotoğrafları iPhone’a nasıl kaydedilir?', 'Çoklu fotoğraflarda her görseli tek tek Fotoğraflar’a kaydedebilir ya da tümünü tek ZIP dosyası halinde Dosyalar uygulamasına alıp Tek Dokunuşla açabilirsiniz.'),
                ('Hangi iPhone ve iOS sürümleriyle uyumlu?', 'iOS 15 ve üzeri tüm iPhone ile iPadOS cihazlarda Safari ve Apple Kestirmeler uygulaması üzerinden sorunsuz çalışır.'),
            ],
        },
        'en': {
            'title': 'Save Videos & Reels to iPhone Photos Guide · Linkten',
            'desc': 'Step-by-step guide to saving YouTube, Instagram Reels, and TikTok videos directly to Apple Photos on iPhone using the iOS Shortcut or Safari.',
            'h1': 'How to Save Videos and Reels Straight to iPhone Photos',
            'lead': 'Avoid videos getting stuck in the iOS Files app or failing to play: here is how the Linkten iOS Shortcut, Safari Share Sheet, and H.264 MP4 presets work.',
            'summary': [
                ('Fastest workflow', 'The Linkten iOS Shortcut saves clips directly from the Share Sheet into Apple Photos in one tap.'),
                ('Zero-setup Safari path', 'Download an MP4 in Safari, open Downloads, then tap Share > Save Video to move it to Photos.'),
                ('Native iOS playback', 'Choosing H.264 + AAC MP4 avoids blank previews caused by raw VP9 or AV1 browser streams.'),
            ],
            'sections': [
                ('shortcut', 'iOS Shortcut', 'Method 1: Save directly to Photos with the Linkten iOS Shortcut',
                 '<p>By default, iOS restricts Safari downloads to the <strong>Files → Downloads</strong> folder. The official <strong>Linkten iOS Shortcut</strong> bypasses that extra step right from the native iOS Share Sheet.</p>'
                 '<ol><li>Install the signed shortcut from the <a href="/en/iphone-video-downloader">iPhone Video Downloader</a> page into Apple Shortcuts.</li>'
                 '<li>In YouTube, Instagram, TikTok, Reddit, or X, tap <strong>Share</strong> and select <strong>Linkten</strong>.</li>'
                 '<li>Choose your target MP4 resolution or audio format right inside the Share Sheet prompt.</li>'
                 '<li>Tap <em>Always Allow</em> on the one-time iOS network and Photos prompt; every future clip lands straight in Apple Photos.</li></ol>'),
                ('safari', 'Safari Method', 'Method 2: Save to Photos from Safari without installing anything',
                 '<p>If you prefer zero setup on a shared or work iPhone, Safari handles everything cleanly in four taps:</p>'
                 '<ol><li>Paste any public video URL on <a href="/en/">linkten.app/en/</a> (or prepend <code>linkten.app/</code> right before the URL in Safari’s bar).</li>'
                 '<li>Pick a standard <strong>1080p or 720p MP4 (H.264)</strong> option and tap Download.</li>'
                 '<li>Tap the blue <strong>Downloads</strong> arrow in Safari’s address bar and open the finished clip.</li>'
                 '<li>Tap the bottom-left <strong>Share</strong> button and choose <strong>Save Video</strong> to move it into your Photos library.</li></ol>'),
                ('comparison', 'Comparison', 'Comparing iPhone video-saving methods',
                 '<div class="legal-table-wrap"><table class="legal-table"><thead><tr><th>Method</th><th>Destination</th><th>Video & Audio Quality</th><th>Best For</th></tr></thead><tbody>'
                 '<tr><td><strong>Linkten iOS Shortcut</strong></td><td>Apple Photos directly</td><td>Native FPS & audio, zero UI overlays</td><td>One-tap saving from Instagram, TikTok & X apps</td></tr>'
                 '<tr><td><strong>Safari + Save Video</strong></td><td>Files first → Photos</td><td>Original H.264 MP4 stream without re-recording</td><td>Occasional downloads with zero setup</td></tr>'
                 '<tr><td><strong>Screen Recording</strong></td><td>Apple Photos</td><td>Captures app chrome, lowers bitrate, larger files</td><td>Fallback only when no media stream exists</td></tr>'
                 '</tbody></table></div>'),
                ('codecs', 'Codec Tips', 'Fixing muted, blank, or unshareable videos on iPhone',
                 '<p>High-resolution 4K streams often ship as <code>WebM (VP9/AV1)</code>, which Apple Photos does not import natively and WhatsApp refuses to attach cleanly. Picking an <strong>MP4 (H.264 + AAC)</strong> stream guarantees smooth playback, AirDrop transfers, and messaging shares. Want a reaction sticker instead? Try our <a href="/en/video-to-whatsapp-sticker">WhatsApp Sticker Maker</a>.</p>'),
            ],
            'faqs': [
                ('Why did my downloaded video go to Files instead of Photos?', 'iOS isolates browser downloads inside the Files app by default. Open the clip from Safari Downloads and tap Share > Save Video, or install the Linkten iOS Shortcut to save straight to Photos.'),
                ('Does the iOS Shortcut require an account or Apple ID sign-in?', 'No account sign-in or password is required, and there are zero pop-up ads in the flow.'),
                ('What should I tap when Safari asks permission to download?', 'Tap Download to save into Safari Downloads, then open the blue download arrow and choose Share > Save Video.'),
                ('Can I save multi-photo Instagram carousels on iPhone too?', 'Yes — save individual slides directly to Photos or grab the entire album as a clean ZIP archive into Files via our Instagram Carousel Downloader.'),
                ('Which iOS versions are supported?', 'Any iPhone or iPad running iOS 15 or newer works cleanly with both Safari and the Apple Shortcuts app.'),
            ],
        },
    },
    {
        'tr_slug': 'youtube-4k-mp4-webm-ses-sorunu',
        'en_slug': 'youtube-4k-mp4-webm-codec-guide',
        'category': {'tr': 'Video Kalitesi', 'en': 'Video Codecs'},
        'read_min': {'tr': '5 dk okuma', 'en': '5 min read'},
        'tool_links': [
            ('youtube-video-indir', 'YouTube 4K Video İndir', 'YouTube 4K Downloader'),
            ('youtube-video-kirpma', 'YouTube Video Kırpma', 'YouTube Clip Trimmer'),
            ('reddit-sesli-video-indir', 'Reddit Sesli Video İndir', 'Reddit Video with Audio'),
        ],
        'tr': {
            'title': 'YouTube 4K MP4, WebM ve Ses Sorunu Rehberi · Linkten',
            'desc': 'YouTube 1080p ve 4K videolar neden bazen sessiz iner? DASH akış birleştirme, H.264, VP9 ve AV1 farklarını pratik tabloyla öğrenin.',
            'h1': 'YouTube 4K ve 1080p Videolarda Ses Neden Gelmez? MP4 & WebM Rehberi',
            'lead': 'YouTube 720p üzerindeki yüksek çözünürlüklerde görüntü ile sesi ayrı akışlarda (DASH) yayınlar; doğru birleştirme ve kodek seçimiyle her cihazda sorunsuz oynatma sağlayın.',
            'summary': [
                ('DASH mimarisi', 'YouTube 1080p, 1440p ve 4K videolarda ses ve görüntüyü ayrı tutar; Linkten bunları sunucuda otomatik birleştirir (muxing).'),
                ('En uyumlu format', 'Televizyon, iPhone ve kurgu programları için MP4 (H.264 + AAC) en sorunsuz seçenektir.'),
                ('En yüksek netlik', '4K 60 FPS arşivleme için VP9/AV1 kaynakları yüksek detay korur; VLC ve modern oynatıcılarda akıcı çalışır.'),
            ],
            'sections': [
                ('dash', 'DASH Akışları', 'YouTube 1080p ve 4K videolar neden ayrı ses akışıyla gelir?',
                 '<p>YouTube, bant genişliğini verimli kullanmak için 720p’nin üzerindeki tüm çözünürlüklerde görüntüyü ve sesi iki ayrı dosya halinde (DASH) iletir. Basit tarayıcı araçları yalnızca ham video akışını yakaladığı için inen dosya <strong>sessiz</strong> olur. Aynı durum Reddit videolarında da yaşanır.</p>'
                 '<p><a href="/youtube-video-indir">Linkten YouTube indiricisi</a> seçtiğiniz çözünürlüğü en temiz ses akışıyla sunucu tarafında otomatik olarak tek bir kapsayıcıda birleştirir (remuxing); görüntü yeniden sıkıştırılmadığı için kalite kaybı oluşmaz. Reddit klipleri için aynı işlem <a href="/reddit-sesli-video-indir">Reddit Sesli Video İndir</a> sayfasında da otomatik yapılır.</p>'),
                ('tablo', 'Kodek Tablosu', 'H.264, VP9 ve AV1 kodekleri karşılaştırması',
                 '<div class="legal-table-wrap"><table class="legal-table"><thead><tr><th>Kodek / Kapsayıcı</th><th>Çözünürlük</th><th>Dosya Boyutu</th><th>Uyumlu Cihaz ve Programlar</th></tr></thead><tbody>'
                 '<tr><td><strong>H.264 + AAC (.mp4)</strong></td><td>360p – 1080p60</td><td>Orta</td><td>iPhone Fotoğraflar, Android, Akıllı TV, WhatsApp, Premiere Pro, CapCut</td></tr>'
                 '<tr><td><strong>VP9 + Opus (.webm / .mp4)</strong></td><td>1080p – 4K60</td><td>Küçük-Orta</td><td>Chrome/Edge/Firefox, VLC, IINA, Android, DaVinci Resolve (güncel)</td></tr>'
                 '<tr><td><strong>AV1 + Opus (.mp4 / .webm)</strong></td><td>1080p – 4K60 / 8K</td><td>En Küçük</td><td>Yeni nesil iPhone/Mac (M3+), Windows 11 + VLC, güncel Android</td></tr>'
                 '</tbody></table></div>'),
                ('kodek', 'Cihaz Seçimi', 'Hangi cihazda hangi seçeneği seçmelisiniz?',
                 '<ul><li><strong>iPhone, TV USB veya CapCut/Premiere kurgusu:</strong> Şaşmaz biçimde <strong>1080p H.264 MP4</strong> seçin; her oynatıcıda sıfır takılmayla açılır.</li>'
                 '<li><strong>Masaüstü 4K arşiv veya renk düzenleme:</strong> <strong>2160p (4K)</strong> akışını indirin ve VLC ya da IINA ile açın; Windows dahili oynatıcısı eksik kodek uyarısı verirse VLC doğrudan çözer.</li>'
                 '<li><strong>Çoklu dublaj (Audio Tracks):</strong> Birden fazla konuşma dili olan YouTube videolarında Linkten’in ses dili seçicisinden Türkçe veya orijinal İngilizce dublajı ayrı seçebilirsiniz.</li></ul>'),
                ('kirpma', 'Klip Kırpma', 'Dev 4K dosyalar yerine yalnızca gerekli bölümü indirin',
                 '<p>1 saatlik 4K bir videonun tamamı birkaç gigabayt tutabilir. Yalnızca 20–30 saniyelik bir sahneye veya eğitim bölümüne ihtiyacınız varsa <a href="/youtube-video-kirpma">YouTube Video Kırpma</a> aracında başlangıç ve bitiş saniyesini ya da video bölümünü (chapter) seçerek yalnızca o kesiti saniyeler içinde indirebilirsiniz.</p>'),
            ],
            'faqs': [
                ('Linkten ile indirilen 1080p ve 4K videolarda ses olur mu?', 'Evet; Linkten video ve en uygun ses akışını indirme sırasında otomatik olarak birleştirir, sessiz video inmez.'),
                ('4K videoyu Windows Medya Oynatıcı açmıyorsa ne yapmalıyım?', 'Bazı 4K akışlar VP9 veya AV1 kodeği kullanır. Ücretsiz VLC Media Player kurabilir ya da tüm oynatıcılarda çalışan 1080p H.264 MP4 seçeneğini indirebilirsiniz.'),
                ('60 FPS videolar orijinal kare hızını korur mu?', 'Evet; kaynak video 60 FPS yüklendiyse 1080p60 ve 4K60 seçenekleri listede ayrı olarak görünür ve akıcılık korunur.'),
                ('Bir YouTube videosunun farklı dublaj dilini indirebilir miyim?', 'Evet; videoda birden çok dublaj akışı tanımlıysa indirme öncesi dil seçeneğini seçebilirsiniz.'),
                ('2 saatlik 4K videonun sadece 1 dakikasını nasıl indirebilirim?', 'Zaman çizelgesinden başlangıç ve bitiş saniyesini ayarlayıp Yalnızca seçili aralığı indir dediğinizde gereksiz gigabaytları indirmeden sadece kesiti alırsınız.'),
            ],
        },
        'en': {
            'title': 'YouTube 4K MP4 vs WebM & Audio Codec Guide · Linkten',
            'desc': 'Why do 1080p and 4K YouTube downloads sometimes have no audio? Learn how DASH muxing, H.264, VP9, and AV1 work across devices.',
            'h1': 'Why 4K YouTube Downloads Lose Audio: MP4, WebM & Codec Guide',
            'lead': 'YouTube separates video and audio streams above 720p using DASH. Here is how automatic muxing and choosing the right codec prevent muted or unplayable files.',
            'summary': [
                ('Automatic DASH muxing', 'Linkten merges high-resolution video and audio tracks cleanly into a single playable file.'),
                ('Universal playback', 'H.264 + AAC inside MP4 plays reliably on iPhones, TVs, Premiere, and CapCut.'),
                ('4K sharpness', 'VP9 and AV1 deliver crisp 4K60 detail at smaller sizes for modern players like VLC.'),
            ],
            'sections': [
                ('dash', 'DASH Streams', 'Why YouTube splits 1080p and 4K video from audio',
                 '<p>Above 720p, YouTube delivers adaptive video-only and audio-only DASH tracks. Basic grabbers download only the raw video track, producing silent MP4 files — the exact same reason Reddit clips sometimes save without sound.</p>'
                 '<p>The <a href="/en/youtube-video-downloader">Linkten YouTube Downloader</a> merges your chosen video resolution with the matching audio stream losslessly on the server. For Reddit posts, our <a href="/en/reddit-video-with-audio-downloader">Reddit Video with Audio Downloader</a> performs the same automatic muxing.</p>'),
                ('matrix', 'Codec Comparison', 'Comparing H.264, VP9, and AV1 side by side',
                 '<div class="legal-table-wrap"><table class="legal-table"><thead><tr><th>Codec / Container</th><th>Resolutions</th><th>File Size</th><th>Best Compatibility</th></tr></thead><tbody>'
                 '<tr><td><strong>H.264 + AAC (.mp4)</strong></td><td>360p – 1080p60</td><td>Medium</td><td>iPhone Photos, WhatsApp, Smart TVs, CapCut, Premiere Pro</td></tr>'
                 '<tr><td><strong>VP9 + Opus (.webm / .mp4)</strong></td><td>1080p – 4K60</td><td>Compact</td><td>Chrome, Edge, VLC, IINA, Android, modern DaVinci Resolve</td></tr>'
                 '<tr><td><strong>AV1 + Opus (.mp4 / .webm)</strong></td><td>1080p – 4K60 / 8K</td><td>Smallest</td><td>M3/A17 Pro Apple hardware, Windows 11 + VLC, recent Android</td></tr>'
                 '</tbody></table></div>'),
                ('codecs', 'Codec Choice', 'Picking the right option for your device',
                 '<ul><li><strong>iPhone, TV USB, or video editors:</strong> Pick <strong>1080p H.264 MP4</strong> for instant hardware decoding everywhere.</li>'
                 '<li><strong>Desktop 4K archive:</strong> Choose <strong>2160p (4K)</strong> and play with VLC or IINA if your built-in OS player lacks VP9/AV1 extensions.</li>'
                 '<li><strong>Multi-language dubbing:</strong> For dubbed YouTube videos, choose your preferred spoken audio track before starting the download.</li></ul>'),
                ('trim', 'Trim First', 'Download only the exact scene you need',
                 '<p>Instead of saving a multi-gigabyte 4K stream, use the <a href="/en/youtube-clip-downloader">YouTube Clip Downloader</a> to trim start and end timestamps — or click a YouTube chapter marker — before exporting.</p>'),
            ],
            'faqs': [
                ('Do 1080p and 4K downloads from Linkten include audio?', 'Yes. Linkten merges the best matching audio stream with your selected video resolution automatically before download.'),
                ('Why will my TV or iPhone not open a 4K VP9/AV1 file?', 'Older hardware decoders expect H.264 MP4. Pick 1080p H.264 MP4 for universal playback or play 4K files in VLC.'),
                ('Are 60 FPS streams preserved?', 'Yes. Whenever the source video supports 60 FPS, Linkten lists 1080p60 and 4K60 options explicitly.'),
                ('Can I pick a specific dubbed audio language on YouTube?', 'Yes. When multiple audio dubs exist on a video, Linkten surfaces an audio language selector.'),
                ('How do I grab just 30 seconds of a 2-hour 4K video?', 'Set your start and end timestamps on the timeline to trim and download only that section.'),
            ],
        },
    },
    {
        'tr_slug': 'youtube-altyazi-srt-vtt-rehberi',
        'en_slug': 'youtube-subtitles-srt-vtt-guide',
        'category': {'tr': 'Altyazı & Dil', 'en': 'Subtitles'},
        'read_min': {'tr': '4 dk okuma', 'en': '4 min read'},
        'tool_links': [
            ('youtube-altyazi-indir', 'YouTube Altyazı İndir', 'YouTube Subtitle Downloader'),
            ('youtube-video-indir', 'YouTube Video İndir', 'YouTube Video Downloader'),
            ('vimeo-video-indir', 'Vimeo Altyazı & Video İndir', 'Vimeo Video & Subtitles'),
        ],
        'tr': {
            'title': 'YouTube Altyazı (SRT & VTT) İndirme Rehberi · Linkten',
            'desc': 'YouTube videolarından UTF-8 Türkçe karakter destekli SRT ve VTT altyazı indirme, kurgu programlarına aktarma ve videoya gömme rehberi.',
            'h1': 'YouTube Altyazı (SRT ve VTT) İndirme, Düzenleme ve Gömme Rehberi',
            'lead': 'Ders videoları, dil çalışması veya video kurgusu için SRT ve WebVTT arasındaki farkları, MP4’e gömme yöntemini ve Türkçe karakter sorunlarını giderme adımlarını inceleyin.',
            'summary': [
                ('SRT vs VTT', 'SRT tüm masaüstü oynatıcılar ve CapCut/Premiere için standarttır; VTT ise web oynatıcıları ve HTML5 için uygundur.'),
                ('UTF-8 Türkçe desteği', 'Linkten tüm altyazıları UTF-8 kodlamasıyla indirir; ş, ğ, ü, ö, ç, İ karakterleri bozulmaz.'),
                ('Videoya gömülü seçenek', 'İsterseniz altyazıyı ayrı dosya yerine doğrudan MP4 içine gömülü alt akış olarak da alabilirsiniz.'),
            ],
            'sections': [
                ('fark', 'SRT ve VTT Farkı', 'SRT, WebVTT ve MP4 içi gömülü altyazı karşılaştırması',
                 '<div class="legal-table-wrap"><table class="legal-table"><thead><tr><th>Format</th><th>Zaman Damgası</th><th>En İyi Kullanım Alanı</th><th>Uyumlu Araçlar</th></tr></thead><tbody>'
                 '<tr><td><strong>.SRT (SubRip)</strong></td><td><code>00:01:12,500</code></td><td>Çevrimdışı izleme, montaj, ders notu</td><td>VLC, CapCut, Premiere Pro, DaVinci Resolve, Akıllı TV</td></tr>'
                 '<tr><td><strong>.VTT (WebVTT)</strong></td><td><code>00:01:12.500</code></td><td>Web siteleri, LMS eğitim portalları</td><td>HTML5 &lt;track&gt;, web video oynatıcıları</td></tr>'
                 '<tr><td><strong>MP4 Soft-Sub</strong></td><td>Dahili altyazı akışı</td><td>Tek dosyada açılır/kapanır altyazı</td><td>VLC, IINA, QuickTime, Jellyfin / Plex</td></tr>'
                 '</tbody></table></div>'),
                ('nasil', 'İndirme Adımları', 'Otomatik veya elle eklenmiş altyazı nasıl indirilir?',
                 '<ol><li><a href="/youtube-altyazi-indir">YouTube Altyazı İndir</a> sayfasına video bağlantısını yapıştırın (<code>youtube.com</code>, <code>youtu.be</code> veya Vimeo linkleri dahil).</li>'
                 '<li>Altyazılar listesinde hem içerik üreticisinin yüklediği orijinal altyazıları hem de YouTube’un otomatik oluşturduğu (auto-generated) konuşma dökümlerini görün.</li>'
                 '<li>İstediğiniz dili (Türkçe, İngilizce vb.) ve <strong>SRT</strong> veya <strong>VTT</strong> formatını seçip tek tıkla kaydedin.</li></ol>'),
                ('kurgu', 'Kurgu ve Not Alma', 'CapCut, Premiere Pro ve VLC’de Türkçe karakter sorunu yaşamama',
                 '<p>Eski altyazı araçları dosyaları ANSI/Windows-1252 kodlamasıyla kaydettiği için <code>ş, ğ, İ</code> gibi harfler bozulur. Linkten tüm altyazıları doğrudan <strong>UTF-8</strong> kodlamasıyla üretir. İndirdiğiniz <code>.srt</code> dosyasını VLC’de oynayan videonun üzerine sürükleyebilir, CapCut veya Premiere zaman çizelgesine aktararak otomatik zamanlı alt metin oluşturabilirsiniz.</p>'),
            ],
            'faqs': [
                ('SRT dosyasında Türkçe harfler neden bazen bozuk görünür?', 'Eski araçlar dosyayı ANSI kodlamasıyla kaydeder. Linkten her zaman UTF-8 çıktısı üretir; oynatıcı altyazı kodlama ayarınızın UTF-8 olması yeterlidir.'),
                ('Otomatik oluşturulan (auto-generated) YouTube altyazıları iner mi?', 'Evet; videoda elle yüklenmiş altyazı olmasa bile YouTube’un otomatik konuşma dökümleri ve desteklenen çeviri dilleri SRT veya VTT olarak indirilebilir.'),
                ('Altyazıyı doğrudan videonun içine gömebilir miyim?', 'Evet; MP4 indirme seçeneklerinde desteklenen dilleri videoya gömülü açılır-kapanır altyazı akışı olarak seçebilirsiniz.'),
                ('CapCut ve Adobe Premiere Pro .srt dosyasını doğrudan tanır mı?', 'Evet; .srt dosyasını proje paneline sürüklediğinizde tüm zaman damgaları ve cümleler zaman çizelgesine otomatik yerleşir.'),
                ('Sadece metin olarak özet veya transkript çıkarabilir miyim?', 'İndirdiğiniz .srt veya .vtt dosyasını herhangi bir not defteri ya da metin editöründe açarak konuşma dökümünü okuyabilirsiniz.'),
            ],
        },
        'en': {
            'title': 'YouTube Subtitles (SRT & VTT) Guide · Linkten',
            'desc': 'Learn when to choose SRT vs WebVTT captions, how to download manual or auto-generated YouTube subtitles, and how to import them into editors.',
            'h1': 'YouTube Subtitles (SRT & VTT): Download, Edit, and Embed Guide',
            'lead': 'Whether you are studying languages, transcribing lectures, or editing clips in Premiere and CapCut, here is how to get clean UTF-8 captions every time.',
            'summary': [
                ('SRT for editors & players', 'SRT works natively in VLC, Premiere Pro, DaVinci Resolve, and CapCut.'),
                ('WebVTT for web apps', 'VTT is built for HTML5 players and online course portals.'),
                ('Clean UTF-8 encoding', 'Accents and international scripts stay intact without garbled symbols.'),
            ],
            'sections': [
                ('compare', 'SRT vs VTT', 'Comparing SRT, WebVTT, and embedded MP4 captions',
                 '<div class="legal-table-wrap"><table class="legal-table"><thead><tr><th>Format</th><th>Timestamp Syntax</th><th>Primary Use</th><th>Compatible Apps</th></tr></thead><tbody>'
                 '<tr><td><strong>.SRT (SubRip)</strong></td><td><code>00:01:12,500</code></td><td>Editing timelines, offline study, TVs</td><td>VLC, CapCut, Premiere Pro, DaVinci Resolve, Plex</td></tr>'
                 '<tr><td><strong>.VTT (WebVTT)</strong></td><td><code>00:01:12.500</code></td><td>Browser video & e-learning portals</td><td>HTML5 &lt;track&gt;, web embeds</td></tr>'
                 '<tr><td><strong>MP4 Soft-Sub</strong></td><td>Muxed caption stream</td><td>Single file with toggleable captions</td><td>VLC, IINA, QuickTime, Jellyfin</td></tr>'
                 '</tbody></table></div>'),
                ('steps', 'Download Steps', 'How to download manual or auto-generated captions',
                 '<ol><li>Paste any YouTube or Vimeo link into the <a href="/en/youtube-subtitle-downloader">YouTube Subtitle Downloader</a>.</li>'
                 '<li>Select the caption language you need — both creator-uploaded subtitles and YouTube auto-generated transcripts are listed.</li>'
                 '<li>Export cleanly as UTF-8 <strong>SRT</strong> or <strong>VTT</strong>, or embed the caption track inside an MP4 download.</li></ol>'),
                ('editors', 'Editing Workflows', 'Importing transcripts cleanly into CapCut, Premiere, or notes',
                 '<p>Linkten exports every subtitle file in clean <strong>UTF-8</strong> so accents, umlauts, and non-Latin alphabets never garble. Drop the <code>.srt</code> straight onto your CapCut or Premiere timeline, or open it in a text editor to extract clean lecture notes.</p>'),
            ],
            'faqs': [
                ('Can I download auto-generated YouTube captions?', 'Yes. Linkten exposes both human-written captions and YouTube’s auto-generated transcripts.'),
                ('Do SRT files work in CapCut and Premiere Pro?', 'Yes. Drag the downloaded .srt file directly onto your timeline to auto-sync every caption line.'),
                ('Can I embed captions into the MP4 file?', 'Yes, you can include subtitle tracks directly when saving compatible MP4 videos.'),
                ('Why do accents stay clean instead of garbled symbols?', 'All exported SRT and VTT captions use strict UTF-8 encoding rather than legacy code pages.'),
                ('Does this also work for Vimeo videos?', 'Yes, public Vimeo videos with available caption tracks can export SRT and VTT files cleanly too.'),
            ],
        },
    },
    {
        'tr_slug': 'mp3-m4a-opus-flac-ses-kalitesi',
        'en_slug': 'mp3-vs-m4a-opus-flac-audio-guide',
        'category': {'tr': 'Ses Formatları', 'en': 'Audio Quality'},
        'read_min': {'tr': '4 dk okuma', 'en': '4 min read'},
        'tool_links': [
            ('youtube-mp3-indir', 'YouTube MP3 & FLAC İndir', 'YouTube to MP3 & FLAC'),
            ('spotify-muzik-indir', 'Spotify Müzik İndir', 'Spotify Downloader'),
            ('soundcloud-muzik-indir', 'SoundCloud MP3 İndir', 'SoundCloud Downloader'),
        ],
        'tr': {
            'title': 'MP3 320 kbps, M4A, Opus ve FLAC Rehberi · Linkten',
            'desc': 'Müzik, podcast ve DJ arşivleri için MP3, M4A (AAC), Opus ve kayıpsız FLAC arasındaki gerçek farklar: boyut, ses netliği ve cihaz uyumu.',
            'h1': 'MP3 320 kbps, M4A, Opus ve FLAC: Hangi Ses Formatını Seçmelisiniz?',
            'lead': 'Her format her senaryoda en iyisi değildir. Araç teybinden stüdyo kurgusuna ve DJ setlerine kadar doğru ses formatını seçmeniz için teknik karşılaştırma.',
            'summary': [
                ('Evrensel uyum: MP3 320 kbps', 'Araç USB’leri, eski oynatıcılar ve tüm telefonlarda sıfır sorunla çalışır.'),
                ('Apple & verimlilik: M4A / Opus', 'Aynı ses netliğini daha düşük dosya boyutunda sunar; M4A özellikle iPhone ve Mac’te doğaldır.'),
                ('Arşiv & prodüksiyon: FLAC', 'Sıkıştırma kaybı eklemeden düzenlemeye hazır ses verir; DAW ve örnekleyici (sampler) işleri için idealdir.'),
            ],
            'sections': [
                ('tablo', 'Karşılaştırma Tablosu', '4 dakika (~4 dk) bir şarkı için format karşılaştırması',
                 '<div class="legal-table-wrap"><table class="legal-table"><thead><tr><th>Format</th><th>Bit Hızı</th><th>4 dk Boyut</th><th>Ses Karakteri</th><th>En İyi Kullanım</th></tr></thead><tbody>'
                 '<tr><td><strong>MP3</strong></td><td>128 – 320 kbps</td><td>~9.2 MB (320k)</td><td>Kayıplı, evrensel standart</td><td>Araç USB’si, Pioneer/DJ deck, tüm telefonlar</td></tr>'
                 '<tr><td><strong>M4A (AAC)</strong></td><td>128 – 256 kbps</td><td>~6.0 – 7.5 MB</td><td>MP3’e göre daha temiz tizler</td><td>iPhone, iPad, Mac Apple Music arşivi</td></tr>'
                 '<tr><td><strong>Opus</strong></td><td>128 – 160 kbps</td><td>~4.2 MB</td><td>Yüksek sıkıştırma verimliliği</td><td>Yer tasarrufu, Android / VLC / podcast</td></tr>'
                 '<tr><td><strong>FLAC</strong></td><td>~850–1100 kbps</td><td>~26 – 34 MB</td><td>Kayıpsız (ek sıkıştırma yok)</td><td>DAW prodüksiyon, örnekleme, uzun süreli arşiv</td></tr>'
                 '</tbody></table></div>'),
                ('karsilastirma', 'Ses Seçenekleri', 'Hangi formatta ne zaman karar kılmalısınız?',
                 '<ul><li><strong>Araba ve DJ USB belleği:</strong> Neredeyse tüm araç teypleri yalnızca <strong>MP3 (320 kbps)</strong> ve bazen WAV okur; garanti sonuç için 320 kbps MP3 seçin.</li>'
                 '<li><strong>Spotify, YouTube Music ve SoundCloud albüm kapakları:</strong> Linkten parça adı, sanatçı bilgisi, albüm adı ve kare kapak görselini ID3/meta veri olarak dosyaya gömer.</li>'
                 '<li><strong>Loudnorm ve ses kırpma:</strong> Uzun DJ mikslerinden veya konser kayıtlarından yalnızca istediğiniz dakikaları kırparak MP3/FLAC olarak alabilirsiniz.</li></ul>'),
                ('nereden', 'Doğru Araç', 'Platforma göre ses indirme akışı',
                 '<p>Konser kayıtları ve YouTube klipleri için <a href="/youtube-mp3-indir">YouTube MP3 İndir</a>, çalma listeleri için <a href="/spotify-muzik-indir">Spotify Müzik İndir</a>, bağımsız DJ miksleri için <a href="/soundcloud-muzik-indir">SoundCloud İndir</a> sayfalarını kullanabilirsiniz. Şarkı bağlantınız yoksa ana sayfadaki müzik arama sekmesinden doğrudan adla aratmanız da yeterlidir.</p>'),
            ],
            'faqs': [
                ('YouTube’dan FLAC indirmek sesi kaynaktan daha kaliteli yapar mı?', 'Hayır; hiçbir dönüştürücü kaynakta olmayan yüksek frekansları geri üretemez. Ancak FLAC, indirme sırasında ikinci bir kayıplı MP3 sıkıştırması uygulanmasını engellediği için mevcut sesi bozulmadan korur.'),
                ('Araç teybi ve USB bellek için hangi formatı seçmeliyim?', 'Neredeyse tüm araç teypleri MP3 formatını sorunsuz okur; M4A veya Opus özellikle eski araç sistemlerinde görünmeyebilir.'),
                ('İndirilen şarkılarda albüm kapağı ve sanatçı etiketi görünür mü?', 'Evet; Linkten parça adı, sanatçı bilgisi, albüm ve kare kapak görselini ID3/meta veri olarak otomatik gömer.'),
                ('192 kbps ile 320 kbps MP3 arasında kulakla duyulan fark var mı?', 'İyi kulaklık ve araç ses sistemlerinde 320 kbps MP3 yüksek frekanslarda ve zillerde çok daha temiz ayrım sunar; yalnızca kota veya depolama kısıtlıysa 192 kbps tercih edilir.'),
                ('Spotify veya YouTube çalma listesini tek seferde ZIP olarak indirebilir miyim?', 'Evet; herkese açık çalma listesi veya albüm linki yapıştırdığınızda parçaları tek tek ya da toplu ZIP arşivi olarak alabilirsiniz.'),
            ],
        },
        'en': {
            'title': 'MP3 320 kbps vs M4A, Opus & FLAC Guide · Linkten',
            'desc': 'Practical comparison of MP3, M4A (AAC), Opus, and lossless FLAC for music libraries, car USB drives, iPhones, and audio production.',
            'h1': 'MP3 320 kbps, M4A, Opus, and FLAC: Which Format Should You Pick?',
            'lead': 'File size, device compatibility, and generational encoding loss all matter. Use this breakdown to match the right audio container to your listening setup.',
            'summary': [
                ('Universal playback: MP3', '320 kbps MP3 works on car stereos, phones, DJ decks, and legacy players.'),
                ('Modern efficiency: M4A & Opus', 'Smaller file sizes with clean highs; M4A fits Apple devices natively.'),
                ('Production ready: FLAC', 'Avoids extra lossy compression when sampling or editing tracks in a DAW.'),
            ],
            'sections': [
                ('table', 'Comparison Matrix', 'Format comparison for a typical 4-minute song',
                 '<div class="legal-table-wrap"><table class="legal-table"><thead><tr><th>Format</th><th>Bitrate</th><th>4-min Size</th><th>Audio Behavior</th><th>Best Use Case</th></tr></thead><tbody>'
                 '<tr><td><strong>MP3</strong></td><td>128 – 320 kbps</td><td>~9.2 MB (320k)</td><td>Lossy, universal support</td><td>Car USB drives, DJ CDJs, universal offline playback</td></tr>'
                 '<tr><td><strong>M4A (AAC)</strong></td><td>128 – 256 kbps</td><td>~6.0 – 7.5 MB</td><td>Cleaner high-end than MP3</td><td>iPhone, iPad, Apple Music desktop library</td></tr>'
                 '<tr><td><strong>Opus</strong></td><td>128 – 160 kbps</td><td>~4.2 MB</td><td>Best quality-per-megabyte</td><td>Android, VLC, compact podcast libraries</td></tr>'
                 '<tr><td><strong>FLAC</strong></td><td>~850–1100 kbps</td><td>~26 – 34 MB</td><td>Lossless container</td><td>DAW editing, sampling, zero re-encoding loss</td></tr>'
                 '</tbody></table></div>'),
                ('formats', 'Format Comparison', 'Practical tips for building clean offline libraries',
                 '<ul><li><strong>Car stereos & legacy players:</strong> Stick to <strong>320 kbps MP3</strong>; many car head units ignore Opus and older systems skip M4A.</li>'
                 '<li><strong>Clean ID3 tags & square cover art:</strong> Linkten embeds track title, artist, album metadata, and high-res artwork automatically across formats.</li>'
                 '<li><strong>Trim long DJ mixes or podcasts:</strong> Cut exact segments on the timeline so you only save the section you want.</li></ul>'),
                ('tools', 'Audio Tools', 'Pick your platform workflow',
                 '<p>Use <a href="/en/youtube-to-mp3">YouTube to MP3</a>, <a href="/en/spotify-downloader">Spotify Downloader</a>, or <a href="/en/soundcloud-downloader">SoundCloud Downloader</a> to save tagged tracks or full playlist ZIP bundles.</p>'),
            ],
            'faqs': [
                ('Does exporting FLAC improve a compressed source?', 'No converter can invent missing frequencies, but FLAC avoids adding a second round of lossy compression on top of the source stream.'),
                ('What works best on a car USB drive?', '320 kbps MP3 is supported by virtually every car head unit.'),
                ('Are track tags and artwork included?', 'Yes, Linkten embeds artist, title, album tags, and square cover art automatically.'),
                ('Is 320 kbps MP3 noticeably better than 128 kbps?', 'Yes. On decent headphones or car speakers, 320 kbps preserves cymbals, vocals, and stereo clarity cleanly.'),
                ('Can I save an entire playlist or album as a ZIP?', 'Yes — public playlists and albums can be downloaded individually or packed into a single ordered ZIP archive.'),
            ],
        },
    },
    {
        'tr_slug': 'instagram-reels-karusel-indirme-rehberi',
        'en_slug': 'instagram-reels-carousel-download-guide',
        'category': {'tr': 'Instagram & Threads', 'en': 'Instagram & Threads'},
        'read_min': {'tr': '4 dk okuma', 'en': '4 min read'},
        'tool_links': [
            ('instagram-video-indir', 'Instagram Video & Reels İndir', 'Instagram Reels Downloader'),
            ('instagram-karusel-indir', 'Instagram Karusel & ZIP İndir', 'Instagram Carousel Downloader'),
            ('threads-video-indir', 'Threads Video İndir', 'Threads Video Downloader'),
            ('iphone-video-indir', 'iPhone Video İndir', 'iPhone Video Downloader'),
        ],
        'tr': {
            'title': 'Instagram Reels ve Karusel İndirme Rehberi · Linkten',
            'desc': 'Instagram Reels videolarını orijinal HD kalitede, çoklu fotoğraf ve video karusellerini tek tek veya ZIP olarak reklamsız indirme ipuçları.',
            'h1': 'Instagram Reels, Fotoğraf ve Çoklu Karusel İndirme Rehberi',
            'lead': 'Tek linkle 10’a kadar fotoğraf ve videodan oluşan Instagram karusellerini orijinal çözünürlükte kaydetmenin, ZIP olarak indirmenin ve gizlilik kurallarının pratik özeti.',
            'summary': [
                ('Orijinal dikey HD Reels', 'Reels klipleri logolu yeniden sıkıştırma olmadan orijinal ses ve 1080p çözünürlükle iner.'),
                ('Çoklu karusel desteği', 'Bir gönderideki tüm fotoğraf ve videolar ayrı kartlar halinde listelenir; tek tek veya tek ZIP arşivi olarak alınabilir.'),
                ('Aynı akış Threads’te de geçerli', 'Threads gönderi ve karuselleri de aynı şekilde oturum açmadan indirilebilir.'),
            ],
            'sections': [
                ('reels', 'Reels İndirme', 'Instagram Reels videosu filigransız ve tam sesli nasıl indirilir?',
                 '<ol><li>Instagram’da Reels videosunun sağ altındaki paylaşım/üç nokta simgesinden <strong>Bağlantıyı Kopyala</strong> deyin (<code>?igsh=...</code> eklerini silmeniz gerekmez).</li>'
                 '<li><a href="/instagram-video-indir">Instagram Video İndir</a> sayfasındaki kutuya yapıştırın veya adres çubuğunda linkin başına <code>linkten.app/</code> yazın.</li>'
                 '<li>Orijinal HD MP4 video veya yalnızca arka plan müziği için MP3 / FLAC ses seçeneğini indirip kaydedin.</li></ol>'),
                ('karusel', 'Karusel ve Fotoğraflar', 'Çoklu gönderilerdeki tüm görselleri tek seferde alma',
                 '<p>Ekran görüntüsü almak fotoğraf çözünürlüğünü bozar ve arayüz simgelerini resmin içine gömer. Bir Instagram karusel linkini <a href="/instagram-karusel-indir">Instagram Karusel İndir</a> kutusuna yapıştırdığınızda gönderideki tüm slaytlar tek tek ayrılır: isterseniz tek bir kareyi orijinal JPG olarak, isterseniz <strong>Tümünü ZIP indir</strong> butonuyla hepsini tek arşivde toplayabilirsiniz. Aynı yapı <a href="/threads-video-indir">Threads Video İndir</a> için de geçerlidir.</p>'),
                ('tablo', 'İçerik Türleri', 'Instagram içerik türlerine göre desteklenen çıktılar',
                 '<div class="legal-table-wrap"><table class="legal-table"><thead><tr><th>Gönderi Türü</th><th>Çıktı Formatı</th><th>Toplu İndirme</th><th>Ses Ayrıştırma</th></tr></thead><tbody>'
                 '<tr><td><strong>Reels Klibi</strong></td><td>HD 1080p MP4 / GIF / WebP</td><td>Tekli video</td><td>MP3 / M4A / FLAC</td></tr>'
                 '<tr><td><strong>Fotoğraf Gönderisi</strong></td><td>Orijinal JPG (1080px+)</td><td>Doğrudan kaydet</td><td>—</td></tr>'
                 '<tr><td><strong>Çoklu Karusel (Foto/Video)</strong></td><td>Tekil JPG + MP4 akışları</td><td>Tümünü tek ZIP arşivi</td><td>Video slaytlarda MP3</td></tr>'
                 '</tbody></table></div>'),
                ('gizlilik', 'Gizli Hesaplar', 'Bazı gönderiler neden indirilemez?',
                 '<p>Linkten kullanıcıların Instagram şifresini veya oturum çerezlerini istemez. Bu nedenle yalnızca <strong>herkese açık (public)</strong> profillerdeki Reels, gönderi ve karuseller çözülür; gizli hesapların içerikleri mahremiyet gereği dışarıdan çekilmez. Ayrıca X tarafındaki çoklu medya ve GIF gönderileri için <a href="/x-gif-indir">X GIF İndir</a> aracımızı da kullanabilirsiniz.</p>'),
            ],
            'faqs': [
                ('Instagram’a giriş yapmam gerekiyor mu?', 'Hayır; herkese açık Instagram Reels ve gönderi linkleri hesap girişi olmadan indirilebilir.'),
                ('Karusel gönderisindeki tüm fotoğrafları tek tek indirmek zorunda mıyım?', 'Hayır; isterseniz tek tek seçebilir, isterseniz tüm öğeleri tek tıkla ZIP arşivi olarak indirebilirsiniz.'),
                ('Instagram Reels’ten sadece müziği MP3 alabilir miyim?', 'Evet; bağlantıyı yapıştırdıktan sonra Ses sekmesinden MP3, M4A veya kayıpsız FLAC indirebilirsiniz.'),
                ('Bağlantı sonundaki ?igsh=... ekini temizlemem gerekir mi?', 'Hayır; mobil uygulamadan kopyaladığınız ham bağlantıyı olduğu gibi yapıştırabilirsiniz, Linkten takip parametrelerini otomatik temizler.'),
                ('iPhone’da inen Reels doğrudan galeriye nasıl geçer?', 'Linkten iOS Kestirmesi kullanarak Paylaş menüsünden doğrudan Apple Fotoğraflar’a kaydedebilir veya Safari İndirilenler’den Videoyu Kaydet diyebilirsiniz.'),
            ],
        },
        'en': {
            'title': 'Instagram Reels & Carousel Download Guide · Linkten',
            'desc': 'How to save public Instagram Reels in original HD MP4, download multi-photo carousels as a ZIP, and extract clean audio without pop-up ads.',
            'h1': 'Instagram Reels, Photos & Multi-Item Carousel Download Guide',
            'lead': 'Save crisp vertical Reels, grab every slide from a carousel post in one ZIP without losing resolution to screenshots, and see how public vs. private links work.',
            'summary': [
                ('Original HD Reels', 'Downloads keep native resolution and full audio without watermarks.'),
                ('One-click carousel ZIP', 'Inspect every photo and video in a multi-slide post or grab them all together.'),
                ('Works on Threads too', 'Public Threads video and carousel links use the same clean workflow.'),
            ],
            'sections': [
                ('reels', 'Save Reels', 'Downloading public Instagram Reels in HD',
                 '<ol><li>Tap Share → <strong>Copy Link</strong> on any public Reel (no need to delete <code>?igsh=</code> tracking suffixes).</li>'
                 '<li>Paste it on the <a href="/en/instagram-video-downloader">Instagram Video Downloader</a> page or type <code>linkten.app/</code> before the URL.</li>'
                 '<li>Save the original 1080p MP4 or switch to MP3 / M4A / FLAC to extract just the soundtrack.</li></ol>'),
                ('carousel', 'Carousels & Threads', 'Saving multi-slide carousels without screenshots',
                 '<p>Screenshots crop pixels and stamp UI icons over photos. Pasting a multi-slide post into the <a href="/en/instagram-carousel-downloader">Instagram Carousel Downloader</a> separates every high-resolution JPG and MP4 clip cleanly so you can pick single slides or download a unified ZIP. Public <a href="/en/threads-video-downloader">Threads posts</a> work identically.</p>'),
                ('table', 'Post Matrix', 'Supported outputs by Instagram post type',
                 '<div class="legal-table-wrap"><table class="legal-table"><thead><tr><th>Post Format</th><th>Output Options</th><th>Batch Download</th><th>Audio Extraction</th></tr></thead><tbody>'
                 '<tr><td><strong>Reels Video</strong></td><td>HD 1080p MP4 / GIF / WebP</td><td>Single video</td><td>MP3 / M4A / FLAC</td></tr>'
                 '<tr><td><strong>Single Photo</strong></td><td>Full-resolution JPG</td><td>Direct save</td><td>—</td></tr>'
                 '<tr><td><strong>Mixed Carousel</strong></td><td>Individual JPG + MP4 cards</td><td>One-click ZIP bundle</td><td>MP3 from video slides</td></tr>'
                 '</tbody></table></div>'),
                ('privacy', 'Public vs Private', 'Why private account posts are blocked',
                 '<p>Linkten never asks for your Instagram login or cookies. Only public profile posts resolve cleanly; private follower-only accounts are always respected.</p>'),
            ],
            'faqs': [
                ('Do I need to log into Instagram?', 'No. Public Reels and posts download directly without asking for your Instagram password.'),
                ('Can I save private Instagram accounts?', 'No. Private follower-only content is respected and cannot be fetched externally.'),
                ('Can I extract just the audio from a Reel?', 'Yes, switch to the audio options to save MP3, M4A, or lossless FLAC.'),
                ('Do I need to strip ?igsh= parameters from mobile links?', 'No. Paste the copied link straight from the Instagram app and Linkten cleans tracking parameters automatically.'),
                ('How do I save Reels directly to iPhone Apple Photos?', 'Use the official Linkten iOS Shortcut from the Share Sheet, or tap Share > Save Video from Safari Downloads.'),
            ],
        },
    },
    {
        'tr_slug': 'tiktok-filigransiz-video-ve-gif-rehberi',
        'en_slug': 'tiktok-no-watermark-and-gif-sticker-guide',
        'category': {'tr': 'TikTok & GIF', 'en': 'TikTok & GIF'},
        'read_min': {'tr': '4 dk okuma', 'en': '4 min read'},
        'tool_links': [
            ('tiktok-video-indir', 'TikTok Filigransız İndir', 'TikTok Video Downloader'),
            ('tiktok-fotograf-slayt-indir', 'TikTok Fotoğraf Slayt İndir', 'TikTok Slideshow Downloader'),
            ('video-whatsapp-cikartma-yap', 'WhatsApp Çıkartma Yap', 'WhatsApp Sticker Maker'),
            ('video-gif-yap', 'Video’dan GIF & WebP Yap', 'Video to GIF & WebP Maker'),
        ],
        'tr': {
            'title': 'TikTok Filigransız Video ve GIF Rehberi · Linkten',
            'desc': 'TikTok videolarını logosuz HD MP4 kaydetme, fotoğraf slaytlarını alma ve herhangi bir video kesitinden WhatsApp WebP çıkartma veya GIF oluşturma.',
            'h1': 'TikTok Filigransız Video İndirme ve WhatsApp GIF / WebP Çıkartma Rehberi',
            'lead': 'TikTok kliplerini zıplayan logo olmadan kaydetmenin, fotoğraf slaytlarını ZIP olarak indirmenin ve 20 saniyeye kadar hareketli WhatsApp çıkartması üretmenin tam rehberi.',
            'summary': [
                ('Filigransız HD MP4', 'TikTok uygulamasının eklediği hareketli kullanıcı adı logosu olmadan temiz akış iner.'),
                ('Slayt ve ses desteği', 'TikTok fotoğraf modundaki (photo mode) gönderiler ve orijinal sesler ayrı ayrı indirilebilir.'),
                ('Doğrudan GIF & WebP', 'Kısa sahneleri ekstra uygulama kurmadan animasyonlu GIF veya WhatsApp hareketli çıkartmasına (WebP) dönüştürün.'),
            ],
            'sections': [
                ('filigransiz', 'Filigransız TikTok', 'TikTok videosu ve fotoğraf slaytı logosuz nasıl indirilir?',
                 '<ol><li>TikTok uygulamasında <strong>Paylaş → Bağlantıyı Kopyala</strong> deyin (<code>vm.tiktok.com</code> ve <code>vt.tiktok.com</code> kısa linkleri otomatik çözülür).</li>'
                 '<li><a href="/tiktok-video-indir">TikTok Video İndir</a> sayfasına yapıştırıp <strong>Filigransız HD MP4</strong> seçeneğini seçin.</li>'
                 '<li>Eğer gönderi kaydırmalı fotoğraf modundaysa <a href="/tiktok-fotograf-slayt-indir">TikTok Fotoğraf Slayt İndir</a> akışı tüm kareleri logosuz JPG veya tek ZIP arşivi olarak listeler; isterseniz arka plan müziğini MP3 alabilirsiniz.</li></ol>'),
                ('gif', 'GIF ve WebP Çıkartma', 'Video kesitinden WhatsApp hareketli çıkartması (WebP) üretme',
                 '<p>Komik bir TikTok, Reels, YouTube veya X sahnesini sohbetlerde paylaşmak için <a href="/video-whatsapp-cikartma-yap">WhatsApp Çıkartma Yap</a> veya <a href="/video-gif-yap">Video GIF Yap</a> aracında saniye aralığını (1–20 sn) seçip çıktı olarak <strong>Hareketli WebP</strong> veya <strong>GIF</strong> seçebilirsiniz. Çıktılar tamamen filigransızdır.</p>'),
                ('tablo', 'GIF vs WebP', 'Kısa animasyon çıktı formatları karşılaştırması',
                 '<div class="legal-table-wrap"><table class="legal-table"><thead><tr><th>Format</th><th>Maks. Süre</th><th>Renk & Dosya Boyutu</th><th>Nerede Kullanılır?</th></tr></thead><tbody>'
                 '<tr><td><strong>Hareketli WebP</strong></td><td>20 saniye</td><td>24-bit renk, çok hafif dosya</td><td>WhatsApp çıkartmaları, Telegram, modern web</td></tr>'
                 '<tr><td><strong>Animasyonlu GIF</strong></td><td>20 saniye</td><td>256 renk, evrensel uyum</td><td>Discord, X (Twitter), Slack, eski mesajlaşma uygulamaları</td></tr>'
                 '<tr><td><strong>Filigransız MP4</strong></td><td>Sınırsız</td><td>Tam HD çözünürlük + ses</td><td>CapCut / Premiere kurgusu, telefon galerisi</td></tr>'
                 '</tbody></table></div>'),
            ],
            'faqs': [
                ('vm.tiktok.com ve vt.tiktok.com kısa linkleri çalışır mı?', 'Evet; mobil uygulamadan kopyalanan tüm kısa bağlantılar otomatik olarak asıl videoya çözülür.'),
                ('GIF ve WebP çıkartmalarda Linkten logosu eklenir mi?', 'Hayır; oluşturulan GIF ve hareketli WebP çıkartmalar tamamen temiz ve logosuzdur.'),
                ('TikTok fotoğraf slaytındaki görseller logosuz iner mi?', 'Evet; fotoğraf modundaki her kare orijinal çözünürlükte, TikTok kullanıcı adı filigranı olmadan tekil JPG veya toplu ZIP şeklinde indirilebilir.'),
                ('En fazla kaç saniyelik GIF veya WebP çıkartma oluşturabilirim?', 'Akıcı dosya boyutu ve hızlı paylaşım için tek seferde 20 saniyeye kadar kesit üretebilirsiniz.'),
                ('WhatsApp için GIF mi yoksa Hareketli WebP mi seçmeliyim?', 'Çıkartma paketleri ve akıcı animasyon için Hareketli WebP çok daha hafif ve keskin renk sunar; sohbet içi klasik döngü için GIF kullanabilirsiniz.'),
            ],
        },
        'en': {
            'title': 'TikTok No-Watermark & WhatsApp GIF Guide · Linkten',
            'desc': 'Download clean watermark-free TikTok videos, save photo slideshows, and convert any short clip into a smooth GIF or animated WebP sticker.',
            'h1': 'Watermark-Free TikTok Downloads & Animated GIF / WebP Sticker Guide',
            'lead': 'Save crisp TikTok clips without the bouncing logo, download Photo Mode carousels as ZIP, and turn 1–20 second moments into lightweight GIFs or WhatsApp WebP stickers.',
            'summary': [
                ('No bouncing watermark', 'Clean HD MP4 streams directly from public TikTok posts and short vm/vt links.'),
                ('Photo slideshows & audio', 'Grab photo-mode slideshows or isolate trending sounds in MP3.'),
                ('Instant GIF & WebP', 'Clip any segment into a watermark-free GIF or animated WebP sticker.'),
            ],
            'sections': [
                ('tiktok', 'Clean TikToks', 'Saving watermark-free TikTok videos and photo slideshows',
                 '<p>Paste any TikTok URL (including mobile <code>vm.tiktok.com</code> or <code>vt.tiktok.com</code> links) into the <a href="/en/tiktok-video-downloader">TikTok Video Downloader</a> and pick the clean HD MP4 option.</p>'
                 '<p>For multi-photo TikTok Photo Mode carousels, our <a href="/en/tiktok-photo-slideshow-downloader">TikTok Photo Slideshow Downloader</a> extracts every slide as full-res JPG or a clean ZIP alongside the standalone MP3 audio.</p>'),
                ('gif', 'GIF & WebP Stickers', 'Turning clips into GIFs and WhatsApp stickers',
                 '<p>Open the <a href="/en/video-to-whatsapp-sticker">Video to WhatsApp Sticker Maker</a> or <a href="/en/video-to-gif-maker">Video to GIF Maker</a>, set your start and end timestamps (up to 20 seconds), and export either a classic GIF or a sharper, lighter animated WebP sticker.</p>'),
                ('table', 'Format Matrix', 'Choosing between Animated WebP, GIF, and Clean MP4',
                 '<div class="legal-table-wrap"><table class="legal-table"><thead><tr><th>Format</th><th>Max Clip</th><th>Color & File Size</th><th>Best Platform</th></tr></thead><tbody>'
                 '<tr><td><strong>Animated WebP</strong></td><td>20 seconds</td><td>24-bit color, smallest size</td><td>WhatsApp stickers, Telegram, modern web</td></tr>'
                 '<tr><td><strong>Animated GIF</strong></td><td>20 seconds</td><td>256 colors, universal</td><td>Discord, Slack, X / Twitter, forums</td></tr>'
                 '<tr><td><strong>Clean HD MP4</strong></td><td>Full clip</td><td>Original HD resolution + audio</td><td>CapCut, Premiere, Apple Photos</td></tr>'
                 '</tbody></table></div>'),
            ],
            'faqs': [
                ('Do short vm.tiktok.com share links work?', 'Yes, mobile short links expand and resolve automatically.'),
                ('Are watermarks added to exported GIFs or WebP stickers?', 'Never. Every exported GIF and WebP file is 100% watermark-free.'),
                ('Can I save TikTok photo slideshows without watermarks?', 'Yes — Photo Mode slides download at original resolution as individual JPGs or a ZIP archive plus the background MP3.'),
                ('What is the maximum GIF clip duration?', 'You can trim and export animated GIF or WebP clips up to 20 seconds long.'),
                ('Should I pick WebP or GIF for WhatsApp?', 'Choose Animated WebP for lighter file sizes and sharper sticker colors on WhatsApp and Telegram.'),
            ],
        },
    },
    {
        'tr_slug': 'linkten-nasil-calisir-guvenlik-ve-telif',
        'en_slug': 'how-linkten-works-privacy-and-copyright',
        'category': {'tr': 'Güvenlik & E-E-A-T', 'en': 'Trust & Architecture'},
        'read_min': {'tr': '4 dk okuma', 'en': '4 min read'},
        'tool_links': [
            ('chrome-video-indirme-eklentisi', 'Chrome Eklentisi', 'Chrome Extension'),
            ('iphone-video-indir', 'iPhone Kestirmesi', 'iOS Shortcut'),
            ('youtube-video-indir', 'YouTube Video İndir', 'YouTube Video Downloader'),
        ],
        'tr': {
            'title': 'Linkten Nasıl Çalışır? Güvenlik ve Telif · Linkten',
            'desc': 'Linkten’in reklamsız mimarisi, dosya gizliliği, geçici depolama politikası, Chrome eklentisi güvenliği ve sorumlu kullanım ilkeleri.',
            'h1': 'Linkten Nasıl Çalışır? Güvenlik, Gizlilik ve Sorumlu Kullanım İlkeleri',
            'lead': 'Neden pop-up reklam, sahte indirme butonu ve zararlı yönlendirme yok? Linkten’in teknik yaklaşımını, güvenlik sınırlarını ve telif ilkelerini şeffaf biçimde açıklıyoruz.',
            'summary': [
                ('Sıfır pop-up ve sahte buton', 'Linkten reklam ağları veya agresif yönlendirmeler çalıştırmaz; tek net arayüzle doğrudan indirme sunar.'),
                ('Kalıcı dosya arşivlemesi yok', 'Hazırlanan medya dosyaları yalnızca aktarım için geçici tutulur ve kısa süre içinde otomatik silinir.'),
                ('Şeffaf izinler', 'Chrome eklentisi ve iOS Kestirmesi yalnızca sizin tetiklediğiniz sayfa bağlantısını işler; arka planda gezinti izlemez.'),
            ],
            'sections': [
                ('mimari', 'Nasıl Çalışır?', 'Bağlantıyı yapıştırdığınızda arka planda ne olur?',
                 '<p>Linkten’e bir URL yapıştırdığınızda sunucu yalnızca herkese açık medya üst verilerini (çözünürlük, ses akışları, altyazı dilleri) okur ve size seçenekleri sunar. Seçtiğiniz format talep üzerine hazırlanır, HTTPS şifrelemesiyle cihazınıza aktarılır ve geçici önbellek süresi dolunca diskten otomatik silinir.</p>'
                 '<div class="legal-table-wrap"><table class="legal-table"><thead><tr><th>Özellik</th><th>Klasik Reklamlı İndiriciler</th><th>Linkten Mimarisi</th></tr></thead><tbody>'
                 '<tr><td><strong>Pop-up & Yönlendirme</strong></td><td>Sahte butonlar, bahis/reklam sekmeleri</td><td>Sıfır pop-up, sıfır sahte indirme tuşu</td></tr>'
                 '<tr><td><strong>Dosya Tutma Süresi</strong></td><td>Belirsiz</td><td>Yalnızca indirme aktarım süresi (~1 saat otomatik temizlik)</td></tr>'
                 '<tr><td><strong>Özel / Gizli Hesaplar</strong></td><td>Çerez veya giriş isteyebilir</td><td>Şifre/çerez istemez, yalnızca herkese açık medya işlenir</td></tr>'
                 '</tbody></table></div>'),
                ('gizlilik', 'Gizlilik & Güvenlik', 'Tarayıcı eklentisi ve veri koruma ilkelerimiz',
                 '<p>Temel indirme işlemleri için hesap açmanız gerekmez. <a href="/chrome-video-indirme-eklentisi">Chrome eklentimiz</a> Manifest V3 standartlarına uygundur ve yalnızca siz tıkladığınızda aktif sekme bağlantısını Linkten’e iletir; arka planda tarama geçmişi toplamaz. Ayrıntılı veri işleme politikamızı <a href="/gizlilik">Gizlilik Politikası</a> sayfasında inceleyebilirsiniz.</p>'),
                ('telif', 'Telif & Sorumluluk', 'Sorumlu kullanım ve telif haklarına saygı',
                 '<p>Linkten kişisel yedekleme, çevrimdışı eğitim, izinli içerik kurgusu ve kendi yayınladığınız medyaları arşivleme amacıyla tasarlanmıştır. Üçüncü taraflara ait telifli içeriklerin izinsiz yeniden dağıtımı kullanıcının sorumluluğundadır. Hak sahipleri ve sorularınız için <a href="/destek">Destek</a> sayfamızdan ve <a href="/kullanim-sartlari">Kullanım Şartları</a> belgemizden bize doğrudan ulaşabilirsiniz.</p>'),
            ],
            'faqs': [
                ('Linkten indirilen videoları sunucuda kalıcı olarak saklıyor mu?', 'Hayır. Hazırlanan dosyalar yalnızca indirme tamamlanana kadar geçici olarak tutulur ve otomatik temizleme göreviyle silinir.'),
                ('Linkten’de neden pop-up veya bahis reklamları yok?', 'Kullanıcı güvenliği ve temiz deneyim önceliğimizdir; üçüncü taraf pop-under reklam ağları ve sahte "İndir" butonları kullanmıyoruz.'),
                ('Chrome eklentisi tarama geçmişimi okuyor mu?', 'Hayır. Manifest V3 izinleri gereği yalnızca siz eklenti düğmesine bastığınızda açık sekmenin URL’sini okur.'),
                ('Ücretli üyelik veya hesap açmak zorunlu mu?', 'Hayır; tekli indirmeler hesap gerektirmez. İsteğe bağlı hesap açarak indirme geçmişinizi yönetebilirsiniz.'),
                ('Telif veya teknik destek talebi için nasıl ulaşabilirim?', 'destek@linkten.app e-posta adresinden veya doğrudan Destek sayfasındaki iletişim formundan bize ulaşabilirsiniz.'),
            ],
        },
        'en': {
            'title': 'How Linkten Works: Privacy & Copyright · Linkten',
            'desc': 'Inside Linkten’s ad-free architecture, temporary file retention, Chrome extension permissions, and responsible copyright principles.',
            'h1': 'How Linkten Works: Privacy, Security, and Responsible Use',
            'lead': 'Why there are no pop-up ads or fake download buttons: a transparent look at Linkten’s architecture, privacy guarantees, and copyright stance.',
            'summary': [
                ('Zero pop-ups or adware', 'Clean, fast interface with no deceptive buttons or third-party ad redirects.'),
                ('Temporary processing only', 'Prepared files are delivered over HTTPS and purged automatically after transfer.'),
                ('Minimal permissions', 'Our Chrome Extension and iOS Shortcut act strictly when triggered by you.'),
            ],
            'sections': [
                ('architecture', 'How It Works', 'What happens when you paste a link',
                 '<p>Linkten inspects publicly available stream metadata (resolutions, codecs, audio tracks, and captions), prepares your chosen format on demand, streams it over HTTPS, and removes temporary files automatically.</p>'
                 '<div class="legal-table-wrap"><table class="legal-table"><thead><tr><th>Dimension</th><th>Ad-Funded Sites</th><th>Linkten Architecture</th></tr></thead><tbody>'
                 '<tr><td><strong>Pop-ups & Redirects</strong></td><td>Aggressive new tabs & fake download buttons</td><td>Zero pop-ups, zero deceptive UI</td></tr>'
                 '<tr><td><strong>File Retention</strong></td><td>Often undisclosed</td><td>Temporary transfer window only (auto-purged ~1h)</td></tr>'
                 '<tr><td><strong>Account Privacy</strong></td><td>May ask for logins or cookies</td><td>No social logins required; public posts only</td></tr>'
                 '</tbody></table></div>'),
                ('privacy', 'Privacy & Extension', 'Account-free usage and minimal permissions',
                 '<p>No sign-in is required for everyday downloads. Our Manifest V3 <a href="/en/chrome-video-downloader-extension">Chrome Extension</a> only reads the active tab URL when you click it and never tracks browsing history in the background. See our <a href="/gizlilik">Privacy Policy</a> for full details.</p>'),
                ('copyright', 'Copyright', 'Responsible use and creator rights',
                 '<p>Linkten is built for personal backups, offline study, and permitted editing of media you own or have rights to save. Review our <a href="/kullanim-sartlari">Terms of Service</a> or contact us via <a href="/destek">Support</a> for any copyright inquiries.</p>'),
            ],
            'faqs': [
                ('Does Linkten keep copies of downloaded files?', 'No. Files are cached strictly for transfer and automatically purged shortly afterward.'),
                ('Why is Linkten free of pop-under ads?', 'We prioritize speed, safety, and trust over aggressive ad networks.'),
                ('Does the Chrome extension read my browsing history?', 'No. It uses Manifest V3 activeTab semantics and only inspects a page URL when you explicitly click the extension.'),
                ('Do I have to create an account?', 'No sign-up is needed for standard downloads; accounts are completely optional.'),
                ('How can rights holders or users reach support?', 'Email destek@linkten.app or use the Support page contact form anytime.'),
            ],
        },
    },
]


def all_guide_urls() -> list[str]:
    origin = seo.PUBLIC_ORIGIN.rstrip('/')
    urls = [f'{origin}/rehber', f'{origin}/en/guides']
    for item in GUIDES:
        urls.append(f"{origin}/rehber/{item['tr_slug']}")
        urls.append(f"{origin}/en/guides/{item['en_slug']}")
    return urls


def guide_sitemap_pairs() -> list[tuple[str, str]]:
    origin = seo.PUBLIC_ORIGIN.rstrip('/')
    pairs = [(f'{origin}/rehber', f'{origin}/en/guides')]
    for item in GUIDES:
        pairs.append((f"{origin}/rehber/{item['tr_slug']}", f"{origin}/en/guides/{item['en_slug']}"))
    return pairs


def _jsonld_tag(graph: list[dict]) -> str:
    raw = (
        json.dumps({'@context': 'https://schema.org', '@graph': graph}, ensure_ascii=False, separators=(',', ':'))
        .replace('&', r'\u0026')
        .replace('<', r'\u003c')
        .replace('>', r'\u003e')
    )
    return f'  <script type="application/ld+json">{raw}</script>'


def _render_shell(
    *,
    lang: str,
    title: str,
    desc: str,
    canonical: str,
    tr_alt: str,
    en_alt: str,
    body_html: str,
    jsonld_html: str,
) -> str:
    is_en = (lang == 'en')
    home_href = '/en/' if is_en else '/'
    guides_href = '/en/guides' if is_en else '/rehber'
    guides_lbl = 'Guides' if is_en else 'Rehberler'
    back_lbl = 'Back to app' if is_en else 'Uygulamaya dön'
    skip_lbl = 'Skip to content' if is_en else 'İçeriğe geç'
    og_locale = 'en_US' if is_en else 'tr_TR'
    og_alt_locale = 'tr_TR' if is_en else 'en_US'
    og_img = html.escape(seo.home_og_image(lang))
    other_href = tr_alt if is_en else en_alt
    other_lbl = 'Türkçe' if is_en else 'English'

    return f"""<!doctype html>
<html lang="{html.escape(lang)}">
<head>
  <meta charset="utf-8">
  <base href="/">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="robots" content="index, follow">
  <link rel="canonical" href="{html.escape(canonical)}">
  <link rel="alternate" hreflang="x-default" href="{html.escape(tr_alt)}">
  <link rel="alternate" hreflang="tr" href="{html.escape(tr_alt)}">
  <link rel="alternate" hreflang="en" href="{html.escape(en_alt)}">
  <meta name="theme-color" content="#08090b">
  <title>{html.escape(title)}</title>
  <meta name="description" content="{html.escape(desc)}">
  <meta property="og:type" content="article">
  <meta property="og:locale" content="{og_locale}">
  <meta property="og:locale:alternate" content="{og_alt_locale}">
  <meta property="og:site_name" content="Linkten">
  <meta property="og:title" content="{html.escape(title)}">
  <meta property="og:description" content="{html.escape(desc)}">
  <meta property="og:url" content="{html.escape(canonical)}">
  <meta property="og:image" content="{og_img}">
  <meta property="og:image:secure_url" content="{og_img}">
  <meta property="og:image:type" content="image/jpeg">
  <meta property="og:image:width" content="1200">
  <meta property="og:image:height" content="630">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{html.escape(title)}">
  <meta name="twitter:description" content="{html.escape(desc)}">
  <meta name="twitter:image" content="{og_img}">
  <link rel="icon" href="/favicon.ico" sizes="48x48">
  <link rel="icon" type="image/png" sizes="192x192" href="static/icon-192.png?v=2428916">
  <link rel="icon" type="image/svg+xml" href="static/linkten.svg?v=1442673">
  <script src="static/theme.js?v=6229472"></script>
  <link rel="preload" as="style" href="static/style.css?v=1050810">
  <link rel="stylesheet" href="static/style.css?v=1050810">
  <link rel="stylesheet" href="static/mobile.css?v=7643309">
{jsonld_html}
</head>
<body class="legal-page guide-page">
  <div class="ambient" aria-hidden="true">
    <div class="ambient-halo"></div>
    <div class="ambient-arc"></div>
  </div>
  <a class="skip-link" href="{html.escape(canonical)}#main">{html.escape(skip_lbl)}</a>
  <header>
    <a class="brand" href="{home_href}" aria-label="Linkten">
      <img src="static/linkten.svg?v=1442673" width="36" height="36" alt="">Linkten
    </a>
    <div class="header-right">
      <a class="quiet" href="{guides_href}">{html.escape(guides_lbl)}</a>
      <a class="quiet" href="{html.escape(other_href)}">{html.escape(other_lbl)}</a>
      <button class="quiet theme-toggle" type="button" data-theme-toggle aria-label="Tema değiştir">
        <svg class="icon-sun" viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.93 4.93l1.41 1.41m11.32 11.32 1.41 1.41M2 12h2m16 0h2M4.93 19.07l1.41-1.41m11.32-11.32 1.41-1.41"/></svg>
        <svg class="icon-moon" viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8Z"/></svg>
      </button>
      <a class="quiet" href="{home_href}">{html.escape(back_lbl)}</a>
    </div>
  </header>
  <main id="main" class="legal-main">
{body_html}
  </main>
  <footer>
    <span class="footer-brand">Linkten</span>
    <div class="footer-center">
      <nav class="footer-links" aria-label="Footer">
        <a href="{guides_href}">{html.escape(guides_lbl)}</a>
        <a href="gizlilik">{'Privacy' if is_en else 'Gizlilik'}</a>
        <a href="kullanim-sartlari">{'Terms' if is_en else 'Kullanım Şartları'}</a>
        <a href="destek">{'Support' if is_en else 'Destek'}</a>
      </nav>
    </div>
  </footer>
</body>
</html>"""


def render_hub(lang: str = 'tr') -> str:
    is_en = (lang == 'en')
    origin = seo.PUBLIC_ORIGIN.rstrip('/')
    tr_alt = f'{origin}/rehber'
    en_alt = f'{origin}/en/guides'
    canonical = en_alt if is_en else tr_alt
    title = 'Video & Audio Download Guides · Linkten' if is_en else 'Video, Ses ve İndirme Rehberleri · Linkten'
    desc = (
        'Practical guides for iPhone Photos downloads, YouTube 4K codecs, SRT subtitles, audio formats, Reels carousels, GIFs, and privacy.'
        if is_en else
        'iPhone galeriye kaydetme, YouTube 4K MP4/WebM ses çözümü, SRT altyazı, MP3/FLAC ses kalitesi, Reels karusel ve güvenlik rehberleri.'
    )
    h1 = 'Linkten Media & Download Guides' if is_en else 'Linkten İndirme ve Medya Rehberleri'
    lead = (
        'Step-by-step troubleshooting, codec comparisons, and device tips to save video, audio, and subtitles cleanly.'
        if is_en else
        'iPhone galeri kaydından 4K kodek seçimine, SRT altyazılardan ses formatlarına kadar pratik ve güncel rehberler.'
    )
    cards = []
    item_list = []
    for idx, item in enumerate(GUIDES, 1):
        copy = item['en' if is_en else 'tr']
        href = f"/en/guides/{item['en_slug']}" if is_en else f"/rehber/{item['tr_slug']}"
        abs_url = f'{origin}{href}'
        cat = item['category']['en' if is_en else 'tr']
        rmin = item['read_min']['en' if is_en else 'tr']
        cta = 'Read guide →' if is_en else 'Rehberi oku →'
        cards.append(
            f"""      <article class="glass legal-card">
        <p class="legal-kicker">{html.escape(cat)} · {html.escape(rmin)}</p>
        <h2><a href="{html.escape(href)}">{html.escape(copy['h1'])}</a></h2>
        <p>{html.escape(copy['lead'])}</p>
        <p><a class="quiet" href="{html.escape(href)}">{html.escape(cta)}</a></p>
      </article>"""
        )
        item_list.append({'@type': 'ListItem', 'position': idx, 'name': copy['h1'], 'url': abs_url})

    body_html = f"""    <section class="legal-hero">
      <p class="legal-kicker">{'KNOWLEDGE HUB' if is_en else 'REHBER MERKEZİ'}</p>
      <h1>{html.escape(h1)}</h1>
      <p class="legal-lead">{html.escape(lead)}</p>
    </section>
    <div class="legal-sections">
{chr(10).join(cards)}
    </div>"""

    graph = [
        {
            '@type': 'CollectionPage',
            '@id': f'{canonical}#collection',
            'name': title,
            'description': desc,
            'url': canonical,
            'inLanguage': lang,
            'isPartOf': {'@id': f'{origin}/#website'},
            'mainEntity': {'@type': 'ItemList', 'itemListElement': item_list},
        },
        {
            '@type': 'BreadcrumbList',
            'itemListElement': [
                {'@type': 'ListItem', 'position': 1, 'name': 'Linkten', 'item': f'{origin}/en/' if is_en else f'{origin}/'},
                {'@type': 'ListItem', 'position': 2, 'name': 'Guides' if is_en else 'Rehberler', 'item': canonical},
            ],
        },
    ]
    return _render_shell(
        lang=lang,
        title=title,
        desc=desc,
        canonical=canonical,
        tr_alt=tr_alt,
        en_alt=en_alt,
        body_html=body_html,
        jsonld_html=_jsonld_tag(graph),
    )


def render_article(item: dict, lang: str = 'tr') -> str:
    is_en = (lang == 'en')
    origin = seo.PUBLIC_ORIGIN.rstrip('/')
    tr_alt = f"{origin}/rehber/{item['tr_slug']}"
    en_alt = f"{origin}/en/guides/{item['en_slug']}"
    canonical = en_alt if is_en else tr_alt
    copy = item['en' if is_en else 'tr']
    cat = item['category']['en' if is_en else 'tr']
    rmin = item['read_min']['en' if is_en else 'tr']

    summary_html = '\n'.join(
        f"""      <article class="legal-highlight">
        <strong>{html.escape(h)}</strong>
        <p>{html.escape(b)}</p>
      </article>"""
        for h, b in copy['summary']
    )
    toc_html = '\n'.join(
        f'          <a class="legal-toc-link" href="{html.escape(canonical)}#{html.escape(sid)}">{html.escape(short)}</a>'
        for sid, short, _, _ in copy['sections']
    )
    sections_html = '\n'.join(
        f"""      <section id="{html.escape(sid)}" class="glass legal-card legal-section" aria-labelledby="{html.escape(sid)}-title">
        <h2 id="{html.escape(sid)}-title">{html.escape(stitle)}</h2>
        <div class="legal-section-body">{sbody}</div>
      </section>"""
        for sid, _, stitle, sbody in copy['sections']
    )
    chevron = '<svg class="support-faq-chevron" viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>'
    faqs_html = '\n'.join(
        f"""          <details class="support-faq-item">
            <summary class="support-faq-q"><span>{html.escape(q)}</span>{chevron}</summary>
            <div class="support-faq-body legal-section-body"><p>{html.escape(a)}</p></div>
          </details>"""
        for q, a in copy['faqs']
    )
    tool_pills = []
    for tr_slug, tr_lbl, en_lbl in item['tool_links']:
        href = f"/en/{seo.landing_pages.en_slug_for(tr_slug)}" if is_en else f"/{tr_slug}"
        lbl = en_lbl if is_en else tr_lbl
        tool_pills.append(f'<a class="seo-pill" href="{html.escape(href)}">{html.escape(lbl)}</a>')
    other_guides = []
    for other in GUIDES:
        if other['tr_slug'] == item['tr_slug']:
            continue
        ohref = f"/en/guides/{other['en_slug']}" if is_en else f"/rehber/{other['tr_slug']}"
        olbl = other['en' if is_en else 'tr']['h1']
        other_guides.append(f'<li><a href="{html.escape(ohref)}">{html.escape(olbl)}</a></li>')

    body_html = f"""    <section class="legal-hero">
      <p class="legal-kicker">{html.escape(cat)} · {html.escape(rmin)}</p>
      <h1>{html.escape(copy['h1'])}</h1>
      <p class="legal-lead">{html.escape(copy['lead'])}</p>
      <div class="legal-highlights">
{summary_html}
      </div>
    </section>
    <div class="legal-layout">
      <aside class="legal-toc" aria-label="{'Contents' if is_en else 'İçindekiler'}">
        <div class="glass legal-toc-card">
          <strong class="legal-toc-title">{'On this page' if is_en else 'Bu rehberde'}</strong>
          <nav class="legal-toc-nav">
{toc_html}
          </nav>
          <div class="legal-toc-actions">
            <a class="quiet" href="{'/en/guides' if is_en else '/rehber'}">{'All guides' if is_en else 'Tüm rehberler'}</a>
          </div>
        </div>
      </aside>
      <div class="legal-sections">
{sections_html}
      <section class="glass legal-card legal-section" aria-labelledby="guide-tools-title">
        <h2 id="guide-tools-title">{'Related Linkten Tools' if is_en else 'İlgili Linkten Araçları'}</h2>
        <div class="seo-pill-row">
          {''.join(tool_pills)}
        </div>
      </section>
      <section class="glass legal-card legal-section" aria-labelledby="guide-faq-title">
        <h2 id="guide-faq-title">{'Frequently Asked Questions' if is_en else 'Sıkça Sorulan Sorular'}</h2>
        <div class="support-faq-list">
{faqs_html}
        </div>
      </section>
      <section class="glass legal-card legal-section" aria-labelledby="guide-more-title">
        <h2 id="guide-more-title">{'More Guides' if is_en else 'Diğer Rehberler'}</h2>
        <ul>
          {''.join(other_guides)}
        </ul>
      </section>
      </div>
    </div>"""

    graph = [
        {
            '@type': 'Article',
            '@id': f'{canonical}#article',
            'headline': copy['h1'],
            'description': copy['desc'],
            'url': canonical,
            'inLanguage': lang,
            'datePublished': PUBLISHED_DATE,
            'dateModified': MODIFIED_DATE,
            'image': seo.home_og_image(lang),
            'author': {'@id': f'{origin}/#org'},
            'publisher': {'@id': f'{origin}/#org'},
            'mainEntityOfPage': {'@type': 'WebPage', '@id': canonical},
        },
        {
            '@type': 'BreadcrumbList',
            'itemListElement': [
                {'@type': 'ListItem', 'position': 1, 'name': 'Linkten', 'item': f'{origin}/en/' if is_en else f'{origin}/'},
                {'@type': 'ListItem', 'position': 2, 'name': 'Guides' if is_en else 'Rehberler', 'item': f'{origin}/en/guides' if is_en else f'{origin}/rehber'},
                {'@type': 'ListItem', 'position': 3, 'name': copy['h1'], 'item': canonical},
            ],
        },
        {
            '@type': 'FAQPage',
            '@id': f'{canonical}#faq',
            'mainEntity': [
                {'@type': 'Question', 'name': q, 'acceptedAnswer': {'@type': 'Answer', 'text': a}}
                for q, a in copy['faqs']
            ],
        },
    ]
    return _render_shell(
        lang=lang,
        title=copy['title'],
        desc=copy['desc'],
        canonical=canonical,
        tr_alt=tr_alt,
        en_alt=en_alt,
        body_html=body_html,
        jsonld_html=_jsonld_tag(graph),
    )


def register_guide_routes(flask_app, base: str = '') -> None:
    def _resp(html_str: str) -> Response:
        g.indexable_public_page = True
        r = Response(html_str, mimetype='text/html')
        r.headers['Cache-Control'] = 'public, max-age=600, stale-while-revalidate=1800'
        r.headers['X-Robots-Tag'] = 'index, follow'
        r.vary.add('Accept-Encoding')
        return r

    def _tr_hub():
        return _resp(render_hub('tr'))

    def _tr_hub_slash():
        return redirect('/rehber', code=301)

    def _en_hub():
        return _resp(render_hub('en'))

    def _en_hub_slash():
        return redirect('/en/guides', code=301)

    flask_app.add_url_rule('/rehber', 'guide_hub_tr', _tr_hub, methods=['GET'])
    flask_app.add_url_rule('/rehber/', 'guide_hub_tr_slash', _tr_hub_slash, methods=['GET'])
    flask_app.add_url_rule('/en/guides', 'guide_hub_en', _en_hub, methods=['GET'])
    flask_app.add_url_rule('/en/guides/', 'guide_hub_en_slash', _en_hub_slash, methods=['GET'])
    if base:
        flask_app.add_url_rule(f'{base}/rehber', 'guide_hub_tr_base', _tr_hub, methods=['GET'])
        flask_app.add_url_rule(f'{base}/rehber/', 'guide_hub_tr_base_slash', _tr_hub_slash, methods=['GET'])
        flask_app.add_url_rule(f'{base}/en/guides', 'guide_hub_en_base', _en_hub, methods=['GET'])
        flask_app.add_url_rule(f'{base}/en/guides/', 'guide_hub_en_base_slash', _en_hub_slash, methods=['GET'])

    for item in GUIDES:
        tr_s = item['tr_slug']
        en_s = item['en_slug']

        def _make_tr(_it=item):
            def _v():
                return _resp(render_article(_it, 'tr'))
            return _v

        def _make_tr_slash(_s=tr_s):
            def _v():
                return redirect(f'/rehber/{_s}', code=301)
            return _v

        def _make_en(_it=item):
            def _v():
                return _resp(render_article(_it, 'en'))
            return _v

        def _make_en_slash(_s=en_s):
            def _v():
                return redirect(f'/en/guides/{_s}', code=301)
            return _v

        flask_app.add_url_rule(f'/rehber/{tr_s}', f'guide_tr_{tr_s}', _make_tr(), methods=['GET'])
        flask_app.add_url_rule(f'/rehber/{tr_s}/', f'guide_tr_slash_{tr_s}', _make_tr_slash(), methods=['GET'])
        flask_app.add_url_rule(f'/en/guides/{en_s}', f'guide_en_{en_s}', _make_en(), methods=['GET'])
        flask_app.add_url_rule(f'/en/guides/{en_s}/', f'guide_en_slash_{en_s}', _make_en_slash(), methods=['GET'])
        if base:
            flask_app.add_url_rule(f'{base}/rehber/{tr_s}', f'guide_tr_base_{tr_s}', _make_tr(), methods=['GET'])
            flask_app.add_url_rule(f'{base}/rehber/{tr_s}/', f'guide_tr_base_slash_{tr_s}', _make_tr_slash(), methods=['GET'])
            flask_app.add_url_rule(f'{base}/en/guides/{en_s}', f'guide_en_base_{en_s}', _make_en(), methods=['GET'])
            flask_app.add_url_rule(f'{base}/en/guides/{en_s}/', f'guide_en_base_slash_{en_s}', _make_en_slash(), methods=['GET'])
