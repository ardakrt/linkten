"""Six-language programmatic SEO landing pages for Linkten's top media platforms."""
import html as _html
import re

from . import i18n

# Canonical landing page slugs (single-segment paths so all relative assets/API links work identically).
PLATFORM_SLUG_BY_KEY = {
    'youtube': 'youtube-video-indir',
    'ytmusic': 'youtube-mp3-indir',
    'instagram': 'instagram-video-indir',
    'tiktok': 'tiktok-video-indir',
    'x': 'x-video-indir',
    'spotify': 'spotify-muzik-indir',
    'facebook': 'facebook-video-indir',
    'reddit': 'reddit-video-indir',
    'soundcloud': 'soundcloud-muzik-indir',
    'pinterest': 'pinterest-indir',
    'threads': 'threads-video-indir',
    'bluesky': 'bluesky-video-indir',
    'twitch': 'twitch-klip-indir',
    'vimeo': 'vimeo-video-indir',
}

FEATURE_SLUGS = (
    'iphone-video-indir',
    'youtube-altyazi-indir',
    'youtube-video-kirpma',
    'video-gif-yap',
    'chrome-video-indirme-eklentisi',
    'video-whatsapp-cikartma-yap',
    'tiktok-fotograf-slayt-indir',
    'reddit-sesli-video-indir',
    'instagram-karusel-indir',
    'x-gif-indir',
)

EN_SLUG_BY_TR_SLUG = {
    'youtube-video-indir': 'youtube-video-downloader',
    'youtube-mp3-indir': 'youtube-to-mp3',
    'instagram-video-indir': 'instagram-video-downloader',
    'tiktok-video-indir': 'tiktok-video-downloader',
    'x-video-indir': 'twitter-video-downloader',
    'spotify-muzik-indir': 'spotify-downloader',
    'facebook-video-indir': 'facebook-video-downloader',
    'reddit-video-indir': 'reddit-video-downloader',
    'soundcloud-muzik-indir': 'soundcloud-downloader',
    'pinterest-indir': 'pinterest-video-downloader',
    'threads-video-indir': 'threads-video-downloader',
    'bluesky-video-indir': 'bluesky-video-downloader',
    'twitch-klip-indir': 'twitch-clip-downloader',
    'vimeo-video-indir': 'vimeo-video-downloader',
    'iphone-video-indir': 'iphone-video-downloader',
    'youtube-altyazi-indir': 'youtube-subtitle-downloader',
    'youtube-video-kirpma': 'youtube-clip-downloader',
    'video-gif-yap': 'video-to-gif-maker',
    'chrome-video-indirme-eklentisi': 'chrome-video-downloader-extension',
    'video-whatsapp-cikartma-yap': 'video-to-whatsapp-sticker',
    'tiktok-fotograf-slayt-indir': 'tiktok-photo-slideshow-downloader',
    'reddit-sesli-video-indir': 'reddit-video-with-audio-downloader',
    'instagram-karusel-indir': 'instagram-carousel-downloader',
    'x-gif-indir': 'twitter-gif-downloader',
}

TR_SLUG_BY_EN_SLUG = {en: tr for tr, en in EN_SLUG_BY_TR_SLUG.items()}

SUBFOLDER_LANGS = ('en', 'de', 'es', 'fr', 'pt')

LOCALIZED_SLUGS_BY_LANG = {
    'en': EN_SLUG_BY_TR_SLUG,
    'de': {
        'youtube-video-indir': 'youtube-video-downloader',
        'youtube-mp3-indir': 'youtube-mp3-konverter',
        'instagram-video-indir': 'instagram-video-downloader',
        'tiktok-video-indir': 'tiktok-video-downloader',
        'x-video-indir': 'twitter-video-downloader',
        'spotify-muzik-indir': 'spotify-downloader',
        'facebook-video-indir': 'facebook-video-downloader',
        'reddit-video-indir': 'reddit-video-downloader',
        'soundcloud-muzik-indir': 'soundcloud-downloader',
        'pinterest-indir': 'pinterest-video-downloader',
        'threads-video-indir': 'threads-video-downloader',
        'bluesky-video-indir': 'bluesky-video-downloader',
        'twitch-klip-indir': 'twitch-clip-downloader',
        'vimeo-video-indir': 'vimeo-video-downloader',
        'iphone-video-indir': 'iphone-video-downloader',
        'youtube-altyazi-indir': 'youtube-untertitel-downloader',
        'youtube-video-kirpma': 'youtube-clip-schneiden',
        'video-gif-yap': 'video-zu-gif-konverter',
        'chrome-video-indirme-eklentisi': 'chrome-video-downloader-erweiterung',
        'video-whatsapp-cikartma-yap': 'video-zu-whatsapp-sticker',
        'tiktok-fotograf-slayt-indir': 'tiktok-foto-diashow-downloader',
        'reddit-sesli-video-indir': 'reddit-video-mit-ton-downloader',
        'instagram-karusel-indir': 'instagram-karussell-downloader',
        'x-gif-indir': 'twitter-gif-downloader',
    },
    'es': {
        'youtube-video-indir': 'descargar-videos-youtube',
        'youtube-mp3-indir': 'convertir-youtube-a-mp3',
        'instagram-video-indir': 'descargar-videos-instagram',
        'tiktok-video-indir': 'descargar-videos-tiktok',
        'x-video-indir': 'descargar-videos-twitter',
        'spotify-muzik-indir': 'descargar-musica-spotify',
        'facebook-video-indir': 'descargar-videos-facebook',
        'reddit-video-indir': 'descargar-videos-reddit',
        'soundcloud-muzik-indir': 'descargar-soundcloud-mp3',
        'pinterest-indir': 'descargar-videos-pinterest',
        'threads-video-indir': 'descargar-videos-threads',
        'bluesky-video-indir': 'descargar-videos-bluesky',
        'twitch-klip-indir': 'descargar-clips-twitch',
        'vimeo-video-indir': 'descargar-videos-vimeo',
        'iphone-video-indir': 'descargar-videos-iphone',
        'youtube-altyazi-indir': 'descargar-subtitulos-youtube',
        'youtube-video-kirpma': 'recortar-videos-youtube',
        'video-gif-yap': 'convertir-video-a-gif',
        'chrome-video-indirme-eklentisi': 'extension-chrome-descargar-videos',
        'video-whatsapp-cikartma-yap': 'crear-stickers-animados-whatsapp',
        'tiktok-fotograf-slayt-indir': 'descargar-fotos-tiktok-carrusel',
        'reddit-sesli-video-indir': 'descargar-videos-reddit-con-audio',
        'instagram-karusel-indir': 'descargar-carrusel-instagram',
        'x-gif-indir': 'descargar-gif-twitter',
    },
    'fr': {
        'youtube-video-indir': 'telecharger-video-youtube',
        'youtube-mp3-indir': 'convertisseur-youtube-mp3',
        'instagram-video-indir': 'telecharger-video-instagram',
        'tiktok-video-indir': 'telecharger-video-tiktok',
        'x-video-indir': 'telecharger-video-twitter',
        'spotify-muzik-indir': 'telecharger-musique-spotify',
        'facebook-video-indir': 'telecharger-video-facebook',
        'reddit-video-indir': 'telecharger-video-reddit',
        'soundcloud-muzik-indir': 'telecharger-soundcloud-mp3',
        'pinterest-indir': 'telecharger-video-pinterest',
        'threads-video-indir': 'telecharger-video-threads',
        'bluesky-video-indir': 'telecharger-video-bluesky',
        'twitch-klip-indir': 'telecharger-clip-twitch',
        'vimeo-video-indir': 'telecharger-video-vimeo',
        'iphone-video-indir': 'telecharger-video-iphone',
        'youtube-altyazi-indir': 'telecharger-sous-titres-youtube',
        'youtube-video-kirpma': 'decouper-video-youtube',
        'video-gif-yap': 'convertir-video-en-gif',
        'chrome-video-indirme-eklentisi': 'extension-chrome-telecharger-video',
        'video-whatsapp-cikartma-yap': 'creer-sticker-anime-whatsapp',
        'tiktok-fotograf-slayt-indir': 'telecharger-photos-diaporama-tiktok',
        'reddit-sesli-video-indir': 'telecharger-video-reddit-avec-son',
        'instagram-karusel-indir': 'telecharger-carrousel-instagram',
        'x-gif-indir': 'telecharger-gif-twitter',
    },
    'pt': {
        'youtube-video-indir': 'baixar-video-youtube',
        'youtube-mp3-indir': 'converter-youtube-para-mp3',
        'instagram-video-indir': 'baixar-video-instagram',
        'tiktok-video-indir': 'baixar-video-tiktok',
        'x-video-indir': 'baixar-video-twitter',
        'spotify-muzik-indir': 'baixar-musica-spotify',
        'facebook-video-indir': 'baixar-video-facebook',
        'reddit-video-indir': 'baixar-video-reddit',
        'soundcloud-muzik-indir': 'baixar-soundcloud-mp3',
        'pinterest-indir': 'baixar-video-pinterest',
        'threads-video-indir': 'baixar-video-threads',
        'bluesky-video-indir': 'baixar-video-bluesky',
        'twitch-klip-indir': 'baixar-clipe-twitch',
        'vimeo-video-indir': 'baixar-video-vimeo',
        'iphone-video-indir': 'baixar-video-iphone',
        'youtube-altyazi-indir': 'baixar-legendas-youtube',
        'youtube-video-kirpma': 'cortar-video-youtube',
        'video-gif-yap': 'converter-video-em-gif',
        'chrome-video-indirme-eklentisi': 'extensao-chrome-baixar-videos',
        'video-whatsapp-cikartma-yap': 'criar-figurinha-animada-whatsapp',
        'tiktok-fotograf-slayt-indir': 'baixar-fotos-carrossel-tiktok',
        'reddit-sesli-video-indir': 'baixar-video-reddit-com-audio',
        'instagram-karusel-indir': 'baixar-carrossel-instagram',
        'x-gif-indir': 'baixar-gif-twitter',
    },
}

TR_SLUG_BY_LOCALIZED = {
    lang: {loc: tr for tr, loc in mapping.items()}
    for lang, mapping in LOCALIZED_SLUGS_BY_LANG.items()
}

_CHROME_UI = {
    'tr': {
        'how_title': 'Nasıl indirilir?',
        'step1_t': 'Bağlantıyı kopyala',
        'step1_d': 'İndirmek istediğin içeriğin paylaşım linkini kopyala.',
        'step2_t': 'Yukarıya yapıştır',
        'step2_d': 'Linkten kutusuna yapıştır; kalite ve format seçenekleri anında açılsın.',
        'step3_t': 'Seç ve indir',
        'step3_d': 'İstediğin çözünürlük veya ses formatını seçip dosyayı cihazına kaydet.',
        'faq_title': 'Sıkça sorulan sorular',
        'tips_title': 'Pratik ipuçları ve uyumluluk rehberi',
        'related_title': 'Diğer platformlar ve araçlar',
        'all_home': 'Tüm platformlar (Ana sayfa)',
        'shortcut_kicker': 'Hızlı adres çubuğu kısayolu',
        'shortcut_desc': 'Herhangi bir video veya gönderi bağlantısının başına linkten.app/ yaz; siteye girip yapıştırmadan doğrudan indirme ekranı açılsın.',
        'specs_title': 'Desteklenen formatlar, bağlantılar ve cihazlar',
        'spec_formats': 'Çıktı formatları',
        'spec_links': 'Örnek bağlantılar',
        'spec_devices': 'Uyumlu cihazlar',
        'devices_val': 'iPhone (Safari & iPhone için Linkten Kestirmesi) · Android · Windows · macOS · Chrome Eklentisi',
        'home_platforms_title': 'Desteklenen platform indiricileri',
        'home_features_title': 'Öne çıkan araçlar ve rehberler',
        'home_guides_title': 'Faydalı medya ve indirme rehberleri',
    },
    'en': {
        'how_title': 'How to download',
        'step1_t': 'Copy the link',
        'step1_d': 'Copy the share link of the video, track, or post you want to save.',
        'step2_t': 'Paste it above',
        'step2_d': 'Paste it into the Linkten box to load quality and format options instantly.',
        'step3_t': 'Choose & download',
        'step3_d': 'Pick your preferred resolution or audio format and save the file to your device.',
        'faq_title': 'Frequently asked questions',
        'tips_title': 'Practical tips & compatibility guide',
        'related_title': 'Other platforms & tools',
        'all_home': 'All platforms (Home)',
        'shortcut_kicker': 'Instant address-bar shortcut',
        'shortcut_desc': 'Type linkten.app/ right before any media URL in your browser bar to jump straight to download options without copy-pasting.',
        'specs_title': 'Supported formats, links & devices',
        'spec_formats': 'Output formats',
        'spec_links': 'Supported URLs',
        'spec_devices': 'Compatible devices',
        'devices_val': 'iPhone (Safari & Linkten iOS Shortcut) · Android · Windows · macOS · Chrome Extension',
        'home_platforms_title': 'Supported platform downloaders',
        'home_features_title': 'Featured tools & guides',
        'home_guides_title': 'Practical media & format guides',
    },
    'de': {
        'how_title': 'So funktioniert der Download',
        'step1_t': 'Link kopieren',
        'step1_d': 'Kopiere den Teilen-Link des gewünschten Videos, Songs oder Beitrags.',
        'step2_t': 'Oben einfügen',
        'step2_d': 'Füge den Link in das Linkten-Feld ein, um alle Qualitäts- und Formatoptionen zu laden.',
        'step3_t': 'Auswählen & laden',
        'step3_d': 'Wähle deine gewünschte Auflösung oder Audioqualität und speichere die Datei.',
        'faq_title': 'Häufig gestellte Fragen',
        'tips_title': 'Praxistipps & Kompatibilität',
        'related_title': 'Weitere Plattformen & Tools',
        'all_home': 'Alle Plattformen (Startseite)',
        'shortcut_kicker': 'Schnellzugriff über die Adressleiste',
        'shortcut_desc': 'Schreibe einfach linkten.app/ vor eine beliebige Medien-URL, um direkt zu den Download-Optionen zu springen.',
        'specs_title': 'Unterstützte Formate, Links & Geräte',
        'spec_formats': 'Ausgabeformate',
        'spec_links': 'Beispiel-Links',
        'spec_devices': 'Kompatible Geräte',
        'devices_val': 'iPhone (Safari & iOS-Kurzbefehl) · Android · Windows · macOS · Chrome-Erweiterung',
        'home_platforms_title': 'Unterstützte Plattform-Downloader',
        'home_features_title': 'Tools & Anleitungen',
        'home_guides_title': 'Praxis-Ratgeber & Formatvergleiche',
    },
    'es': {
        'how_title': 'Cómo descargar',
        'step1_t': 'Copia el enlace',
        'step1_d': 'Copia el enlace para compartir del video, canción o publicación.',
        'step2_t': 'Pégalo arriba',
        'step2_d': 'Pégalo en el campo de Linkten para cargar al instante las opciones de calidad y formato.',
        'step3_t': 'Elige y descarga',
        'step3_d': 'Selecciona la resolución o el formato de audio que prefieras y guarda el archivo.',
        'faq_title': 'Preguntas frecuentes',
        'tips_title': 'Consejos prácticos y compatibilidad',
        'related_title': 'Otras plataformas y herramientas',
        'all_home': 'Todas las plataformas (Inicio)',
        'shortcut_kicker': 'Atajo instantáneo en la barra de direcciones',
        'shortcut_desc': 'Escribe linkten.app/ antes de cualquier enlace en tu navegador para abrir las opciones de descarga al instante.',
        'specs_title': 'Formatos, enlaces y dispositivos compatibles',
        'spec_formats': 'Formatos de salida',
        'spec_links': 'Enlaces compatibles',
        'spec_devices': 'Dispositivos',
        'devices_val': 'iPhone (Safari y Atajo de iOS) · Android · Windows · macOS · Extensión de Chrome',
        'home_platforms_title': 'Descargadores por plataforma',
        'home_features_title': 'Herramientas y guías',
        'home_guides_title': 'Guías prácticas y formatos',
    },
    'fr': {
        'how_title': 'Comment télécharger',
        'step1_t': 'Copiez le lien',
        'step1_d': 'Copiez le lien de partage de la vidéo, du titre ou de la publication.',
        'step2_t': 'Collez-le ci-dessus',
        'step2_d': 'Collez le lien dans Linkten pour afficher instantanément les options de qualité et de format.',
        'step3_t': 'Choisissez et enregistrez',
        'step3_d': 'Sélectionnez la résolution ou le format audio souhaité puis enregistrez le fichier.',
        'faq_title': 'Questions fréquentes',
        'tips_title': 'Conseils pratiques et compatibilité',
        'related_title': 'Autres plateformes et outils',
        'all_home': 'Toutes les plateformes (Accueil)',
        'shortcut_kicker': 'Raccourci dans la barre d’adresse',
        'shortcut_desc': 'Ajoutez linkten.app/ devant n’importe quelle URL média pour ouvrir directement les options de téléchargement.',
        'specs_title': 'Formats, liens et appareils pris en charge',
        'spec_formats': 'Formats de sortie',
        'spec_links': 'Liens acceptés',
        'spec_devices': 'Appareils compatibles',
        'devices_val': 'iPhone (Safari & Raccourci iOS) · Android · Windows · macOS · Extension Chrome',
        'home_platforms_title': 'Téléchargeurs par plateforme',
        'home_features_title': 'Outils et guides',
        'home_guides_title': 'Guides pratiques et formats',
    },
    'pt': {
        'how_title': 'Como baixar',
        'step1_t': 'Copie o link',
        'step1_d': 'Copie o link de compartilhamento do vídeo, música ou publicação.',
        'step2_t': 'Cole acima',
        'step2_d': 'Cole o link no campo do Linkten para carregar imediatamente as opções de qualidade e formato.',
        'step3_t': 'Escolha e baixe',
        'step3_d': 'Selecione a resolução ou o formato de áudio desejado e salve o arquivo no dispositivo.',
        'faq_title': 'Perguntas frequentes',
        'tips_title': 'Dicas práticas e compatibilidade',
        'related_title': 'Outras plataformas e ferramentas',
        'all_home': 'Todas as plataformas (Início)',
        'shortcut_kicker': 'Atalho rápido na barra de endereço',
        'shortcut_desc': 'Digite linkten.app/ antes de qualquer URL de mídia no navegador para abrir o download na hora.',
        'specs_title': 'Formatos, links e dispositivos compatíveis',
        'spec_formats': 'Formatos de saída',
        'spec_links': 'Links aceitos',
        'spec_devices': 'Dispositivos',
        'devices_val': 'iPhone (Safari e Atalho do iOS) · Android · Windows · macOS · Extensão Chrome',
        'home_platforms_title': 'Baixadores por plataforma',
        'home_features_title': 'Ferramentas e guias',
        'home_guides_title': 'Guias práticos e formatos',
    },
}

# Each platform landing page defines clean metadata & localized copy for all 6 languages.
LANDING_PAGES = {
    'youtube-video-indir': {
        'platform': 'YouTube',
        'placeholder': 'https://www.youtube.com/watch?v=...',
        'short_label': {'tr': 'YouTube Video', 'en': 'YouTube Video', 'de': 'YouTube Video', 'es': 'Video YouTube', 'fr': 'Vidéo YouTube', 'pt': 'Vídeo YouTube'},
        'copy': {
            'tr': {
                'title': 'YouTube Video İndir — 4K, 1080p MP4 & Altyazı · Linkten',
                'desc': 'YouTube videolarını ve Shorts içeriklerini 4K, 1080p veya 720p MP4 olarak hızlıca indir. Kırpma, bölüm seçimi ve SRT/VTT altyazı desteği.',
                'h1': 'YouTube video indir.',
                'h1_sub': '4K, 1080p ve Shorts.',
                'lead': 'YouTube bağlantılarını orijinal çözünürlükte MP4 indir, istediğin bölümü kırp veya altyazısını ayrı al.',
                'highlights': [
                    ('4K’ya kadar MP4', '2160p, 1440p, 1080p ve 720p seçeneklerini dosya boyutu tahminiyle gör.'),
                    ('Görsel kırpma & bölümler', 'Videonun tamamını indirmek yerine sadece seçtiğin aralığı veya bölümü kaydet.'),
                    ('Altyazı & oynatma listesi', 'SRT/VTT altyazılarını ekle, çalma listelerini toplu kuyruğa al.'),
                ],
                'faqs': [
                    ('YouTube videolarını hangi kalitelerde indirebilirim?', 'Videonun sunduğu 360p, 480p, 720p, 1080p, 1440p ve 4K (2160p) MP4 seçeneklerini doğrudan seçebilirsin.'),
                    ('YouTube Shorts ve uzun videolar destekleniyor mu?', 'Evet. Hem dikey Shorts bağlantıları hem de ücretsiz hesapla 45 dakika, Linkten+ ile 120 dakikaya kadar YouTube videoları desteklenir.'),
                    ('Sadece videonun bir kısmını kırpıp indirebilir miyim?', 'Evet. Sonuç kartındaki Kırp bölümünden başlangıç-bitiş saniyesini veya YouTube bölümlerini seçip yalnızca o kısmı indirebilirsin.'),
                    ('YouTube videosundan GIF veya WhatsApp çıkartması yapabilir miyim?', 'Evet. Kırpma aracında 20 saniyeye kadar aralık seçip doğrudan GIF ya da animasyonlu WebP çıkartması indirebilirsin.'),
                    ('iPhone ve Android telefona programsız video indirebilir miyim?', 'Evet. Tarayıcıdan doğrudan indirebilir veya iPhone’da iPhone için Linkten kestirmesiyle tek dokunuşta Fotoğraflar galerisine kaydedebilirsin.'),
                ],
            },
            'en': {
                'title': 'YouTube Video Downloader — 4K MP4 & Subtitles · Linkten',
                'desc': 'Download YouTube videos and Shorts in 4K, 1080p, or 720p MP4. Includes visual clip trimming, chapters, and SRT/VTT subtitles.',
                'h1': 'YouTube video downloader.',
                'h1_sub': '4K, 1080p & Shorts.',
                'lead': 'Save YouTube videos in native MP4 resolution, trim exact chapters, or grab SRT/VTT subtitles.',
                'highlights': [
                    ('Up to 4K MP4', 'Pick 2160p, 1440p, 1080p, or 720p with upfront file-size estimates.'),
                    ('Clip trim & chapters', 'Save only the exact clip or chapter you need instead of the full video.'),
                    ('Subtitles & playlists', 'Download SRT/VTT captions or queue entire YouTube playlists.'),
                ],
                'faqs': [
                    ('Which video resolutions are supported for YouTube?', 'You can choose any available resolution from 360p and 720p up to 1080p, 1440p, and 4K MP4.'),
                    ('Does it work with YouTube Shorts?', 'Yes. Paste any YouTube Shorts or standard watch link to load all available quality options.'),
                    ('Can I trim a YouTube clip before downloading?', 'Yes. Open the Trim section in the result card to pick start/end times or click a YouTube chapter directly.'),
                    ('Can I turn a YouTube clip into a GIF or WebP sticker?', 'Yes. Select up to 20 seconds in the clip trimmer to export a clean GIF or animated WebP sticker.'),
                    ('Does it work on iPhone without installing a shady app?', 'Yes. Download directly in Safari or save straight to Apple Photos with the Linkten iOS Shortcut.'),
                ],
            },
            'de': {
                'title': 'YouTube Video Downloader — 4K MP4 & Untertitel · Linkten',
                'desc': 'YouTube-Videos und Shorts in 4K, 1080p oder 720p MP4 herunterladen. Mit visuellem Zuschnitt, Kapiteln und SRT/VTT-Untertiteln.',
                'h1': 'YouTube-Videos laden.',
                'h1_sub': '4K, 1080p & Shorts.',
                'lead': 'Speichere YouTube-Videos in Originalauflösung als MP4, schneide Kapitel zu oder lade Untertitel.',
                'highlights': [
                    ('Bis zu 4K MP4', 'Wähle 2160p, 1440p, 1080p oder 720p inklusive Dateigrößenschätzung.'),
                    ('Zuschnitt & Kapitel', 'Lade nur den gewünschten Ausschnitt oder ein einzelnes Kapitel herunter.'),
                    ('Untertitel & Playlists', 'Inklusive SRT/VTT-Untertiteln und Stapelwarteschlange für Playlists.'),
                ],
                'faqs': [
                    ('Welche Auflösungen werden bei YouTube unterstützt?', 'Alle verfügbaren Stufen von 360p und 720p bis 1080p, 1440p und 4K MP4.'),
                    ('Funktionieren auch YouTube Shorts?', 'Ja, sowohl Shorts-Links als auch reguläre YouTube-Videos werden unterstützt.'),
                    ('Kann ich vor dem Download einen Ausschnitt wählen?', 'Ja, über die Zuschneiden-Funktion kannst du Start- und Endzeit oder Kapitel direkt auswählen.'),
                ],
            },
            'es': {
                'title': 'Descargar Videos de YouTube — 4K MP4 y Subtítulos · Linkten',
                'desc': 'Descarga videos de YouTube y Shorts en 4K, 1080p o 720p MP4. Incluye recorte visual por capítulos y subtítulos SRT/VTT.',
                'h1': 'Descargar videos de YouTube.',
                'h1_sub': '4K, 1080p y Shorts.',
                'lead': 'Guarda videos de YouTube en MP4 original, recorta capítulos exactos o descarga subtítulos.',
                'highlights': [
                    ('Hasta 4K en MP4', 'Elige 2160p, 1440p, 1080p o 720p con tamaño estimado antes de descargar.'),
                    ('Recorte y capítulos', 'Descarga solo el fragmento o capítulo que necesitas en lugar del video completo.'),
                    ('Subtítulos y listas', 'Incluye subtítulos SRT/VTT y cola por lotes para listas de reproducción.'),
                ],
                'faqs': [
                    ('¿Qué calidades están disponibles para YouTube?', 'Puedes descargar desde 360p y 720p hasta 1080p, 1440p y 4K MP4 según el video.'),
                    ('¿Funciona con YouTube Shorts?', 'Sí, tanto los enlaces de Shorts como los videos normales funcionan directamente.'),
                    ('¿Puedo recortar una parte del video antes de bajarlo?', 'Sí, abre la opción Recortar para elegir el segundo exacto o tocar un capítulo de YouTube.'),
                ],
            },
            'fr': {
                'title': 'Télécharger Vidéo YouTube — 4K MP4 & Sous-titres · Linkten',
                'desc': 'Téléchargez des vidéos YouTube et Shorts en 4K, 1080p ou 720p MP4. Découpe par chapitres et sous-titres SRT/VTT inclus.',
                'h1': 'Télécharger une vidéo YouTube.',
                'h1_sub': '4K, 1080p et Shorts.',
                'lead': 'Enregistrez des vidéos YouTube en MP4 haute définition, découpez un passage ou récupérez les sous-titres.',
                'highlights': [
                    ('Jusqu’en 4K MP4', 'Choisissez 2160p, 1440p, 1080p ou 720p avec estimation de taille.'),
                    ('Découpe & chapitres', 'Ne téléchargez que l’extrait ou le chapitre souhaité.'),
                    ('Sous-titres & playlists', 'Téléchargez les sous-titres SRT/VTT ou ajoutez une playlist entière à la file.'),
                ],
                'faqs': [
                    ('Quelles résolutions YouTube sont disponibles ?', 'Toutes les qualités disponibles du 360p et 720p jusqu’au 1080p, 1440p et 4K MP4.'),
                    ('Les YouTube Shorts sont-ils pris en charge ?', 'Oui, les liens Shorts ainsi que les vidéos classiques sont compatibles.'),
                    ('Puis-je découper un extrait avant de télécharger ?', 'Oui, utilisez l’outil Découper pour choisir l’intervalle ou sélectionner un chapitre.'),
                ],
            },
            'pt': {
                'title': 'Baixar Vídeos do YouTube — 4K MP4 e Legendas · Linkten',
                'desc': 'Baixe vídeos do YouTube e Shorts em 4K, 1080p ou 720p MP4. Com corte visual por capítulos e legendas SRT/VTT.',
                'h1': 'Baixar vídeo do YouTube.',
                'h1_sub': '4K, 1080p e Shorts.',
                'lead': 'Salve vídeos do YouTube em MP4 original, corte capítulos exatos ou baixe legendas SRT/VTT.',
                'highlights': [
                    ('Até 4K em MP4', 'Escolha 2160p, 1440p, 1080p ou 720p com estimativa de tamanho.'),
                    ('Corte e capítulos', 'Salve apenas o trecho ou capítulo exato em vez do vídeo inteiro.'),
                    ('Legendas e playlists', 'Baixe legendas SRT/VTT ou coloque playlists inteiras na fila.'),
                ],
                'faqs': [
                    ('Quais resoluções do YouTube são suportadas?', 'De 360p e 720p até 1080p, 1440p e 4K MP4 conforme disponível no vídeo.'),
                    ('Funciona com YouTube Shorts?', 'Sim, tanto links de Shorts quanto vídeos tradicionais funcionam diretamente.'),
                    ('Posso cortar um trecho antes de baixar?', 'Sim, abra a opção Cortar no cartão de resultado para escolher o tempo ou capítulo.'),
                ],
            },
        },
    },
    'youtube-mp3-indir': {
        'platform': 'YouTube Music',
        'placeholder': 'https://music.youtube.com/watch?v=...',
        'short_label': {'tr': 'YouTube MP3', 'en': 'YouTube MP3', 'de': 'YouTube MP3', 'es': 'YouTube MP3', 'fr': 'YouTube MP3', 'pt': 'YouTube MP3'},
        'copy': {
            'tr': {
                'title': 'YouTube MP3 İndir — 320 kbps MP3, M4A, Opus & FLAC · Linkten',
                'desc': 'YouTube ve YouTube Music bağlantılarını 320 kbps MP3, M4A, Opus veya kayıpsız FLAC olarak dönüştür ve indir. Albüm kapağı ve ses dengeleme dahil.',
                'h1': 'YouTube MP3 indir.',
                'h1_sub': '320 kbps, M4A & FLAC.',
                'lead': 'YouTube ve YouTube Music parçalarını yüksek kaliteli MP3, M4A, Opus veya FLAC formatında kapak görseliyle kaydet.',
                'highlights': [
                    ('4 ses formatı', '320/192/128 kbps MP3, M4A, Opus ve kayıpsız FLAC desteği.'),
                    ('Kapak & ses normalleştirme', 'Kare albüm kapağını göm ve ses yüksekliğini EBU R128 ile dengele.'),
                    ('Doğrudan şarkı arama', 'Linkin yoksa yukarıdan "Şarkı bul" sekmesine geçip adıyla ara.'),
                ],
                'faqs': [
                    ('YouTube videolarını 320 kbps MP3 olarak indirebilir miyim?', 'Evet. Sonuç kartında Ses sekmesini seçip 320 kbps MP3, M4A, Opus veya kayıpsız FLAC indirebilirsin.'),
                    ('Albüm kapağı ve sanatçı bilgileri dosyaya ekleniyor mu?', 'Evet. Kapak görseli gömme seçeneğiyle kare şarkı kapağı ve ID3 etiketleri ses dosyasına işlenir.'),
                    ('YouTube Music çalma listelerini toplu indirebilir miyim?', 'Evet. Çalma listesi linkini yapıştırdığında parçaları seçip tek seferde kuyruğa alabilir veya toplu ZIP indirebilirsin.'),
                    ('YouTube videolarını kayıpsız FLAC veya WAV olarak dönüştürebilir miyim?', 'Evet. Ses sekmesinde MP3’e ek olarak yüksek kaliteli M4A, Opus ve kayıpsız FLAC çıktıları bulunur.'),
                    ('Link yapıştırmadan sadece şarkı adıyla arama yapabilir miyim?', 'Evet. Ana kutunun üstündeki "Şarkı bul" sekmesine geçip sanatçı veya şarkı adıyla doğrudan arama yapabilirsin.'),
                ],
            },
            'en': {
                'title': 'YouTube to MP3 Converter — 320 kbps MP3 & FLAC · Linkten',
                'desc': 'Convert YouTube and YouTube Music links to 320 kbps MP3, M4A, Opus, or lossless FLAC with embedded cover art and loudness normalization.',
                'h1': 'YouTube to MP3.',
                'h1_sub': '320 kbps, M4A & FLAC.',
                'lead': 'Extract clean audio from YouTube and YouTube Music with cover art, chapter trimming, and EBU R128 normalization.',
                'highlights': [
                    ('4 audio formats', 'Export as 320/192/128 kbps MP3, M4A, Opus, or lossless FLAC.'),
                    ('Cover art & normalization', 'Embed square artwork and normalize loudness automatically.'),
                    ('Built-in track search', 'Switch to "Find song" above to search by title or artist directly.'),
                ],
                'faqs': [
                    ('Can I download 320 kbps MP3 from YouTube?', 'Yes. Switch to the Audio tab on the result card and choose 320 kbps MP3, M4A, Opus, or lossless FLAC.'),
                    ('Are album covers embedded in the audio file?', 'Yes. Enable cover art embedding to save square artwork and track tags directly inside your MP3/FLAC/M4A file.'),
                    ('Does it support YouTube Music playlists?', 'Yes. Paste any public YouTube or YouTube Music playlist URL to queue multiple tracks or download a ZIP bundle.'),
                    ('Can I normalize audio loudness automatically?', 'Yes. Enable EBU R128 loudness normalization so downloaded tracks play at a consistent volume.'),
                    ('Can I search songs without copying a YouTube link?', 'Yes. Switch to the "Find song" mode above to search Spotify and YouTube Music by title or artist.'),
                ],
            },
            'de': {
                'title': 'YouTube zu MP3 Konverter — 320 kbps & FLAC · Linkten',
                'desc': 'Wandle YouTube- und YouTube-Music-Links in 320 kbps MP3, M4A, Opus oder verlustfreies FLAC mit Albumcover um.',
                'h1': 'YouTube zu MP3.',
                'h1_sub': '320 kbps, M4A & FLAC.',
                'lead': 'Extrahiere Audio aus YouTube und YouTube Music inklusive Coverbild und Lautheitsnormalisierung.',
                'highlights': [
                    ('4 Audioformate', 'Export als 320/192/128 kbps MP3, M4A, Opus oder FLAC.'),
                    ('Cover & Lautheit', 'Quadratisches Cover einbetten und Lautstärke nach EBU R128 angleichen.'),
                    ('Direkte Songsuche', 'Nutze oben „Song finden“, um Titel ohne Link zu suchen.'),
                ],
                'faqs': [
                    ('Kann ich YouTube als 320 kbps MP3 laden?', 'Ja, wähle in der Ergebniskarte den Tab Audio und dein gewünschtes Format.'),
                    ('Wird das Albumcover eingebettet?', 'Ja, das quadratische Cover wird auf Wunsch direkt in die Audiodatei eingebettet.'),
                    ('Werden YouTube-Music-Playlists unterstützt?', 'Ja, öffentliche Playlists lassen sich komplett in die Warteschlange legen.'),
                ],
            },
            'es': {
                'title': 'YouTube a MP3 — 320 kbps, M4A y FLAC Gratis · Linkten',
                'desc': 'Convierte enlaces de YouTube y YouTube Music a MP3 de 320 kbps, M4A, Opus o FLAC sin pérdida con portada incluida.',
                'h1': 'YouTube a MP3.',
                'h1_sub': '320 kbps, M4A y FLAC.',
                'lead': 'Extrae audio limpio de YouTube y YouTube Music con carátula cuadrada y normalización de volumen.',
                'highlights': [
                    ('4 formatos de audio', 'Descarga en MP3 320/192/128 kbps, M4A, Opus o FLAC.'),
                    ('Portada y normalización', 'Incrusta la portada del álbum y equilibra el volumen automáticamente.'),
                    ('Buscador de canciones', 'Cambia a "Buscar canción" arriba para buscar por nombre o artista.'),
                ],
                'faqs': [
                    ('¿Puedo bajar MP3 a 320 kbps desde YouTube?', 'Sí, elige la pestaña Audio y selecciona MP3 320 kbps, M4A, Opus o FLAC.'),
                    ('¿Se guarda la portada en el archivo MP3?', 'Sí, activa la opción de incrustar portada para añadirla directamente al archivo.'),
                    ('¿Funciona con listas de YouTube Music?', 'Sí, pega una lista pública para enviar varias canciones a la cola.'),
                ],
            },
            'fr': {
                'title': 'Convertisseur YouTube MP3 — 320 kbps & FLAC · Linkten',
                'desc': 'Convertissez YouTube et YouTube Music en MP3 320 kbps, M4A, Opus ou FLAC sans perte avec pochette intégrée.',
                'h1': 'YouTube en MP3.',
                'h1_sub': '320 kbps, M4A et FLAC.',
                'lead': 'Extrayez l’audio de YouTube et YouTube Music avec pochette d’album et normalisation sonore.',
                'highlights': [
                    ('4 formats audio', 'Exportez en MP3 320/192/128 kbps, M4A, Opus ou FLAC.'),
                    ('Pochette & normalisation', 'Intégrez la pochette carrée et normalisez le volume audio.'),
                    ('Recherche de titres', 'Utilisez « Trouver un titre » ci-dessus sans même avoir de lien.'),
                ],
                'faqs': [
                    ('Puis-je télécharger en MP3 320 kbps ?', 'Oui, sélectionnez l’onglet Audio puis choisissez 320 kbps MP3, M4A, Opus ou FLAC.'),
                    ('La pochette est-elle ajoutée au fichier ?', 'Oui, l’option d’intégration de pochette enregistre l’image dans le fichier audio.'),
                    ('Les playlists YouTube Music fonctionnent-elles ?', 'Oui, collez l’URL d’une playlist publique pour mettre plusieurs titres en file.'),
                ],
            },
            'pt': {
                'title': 'Conversor YouTube para MP3 — 320 kbps, M4A e FLAC · Linkten',
                'desc': 'Converta links do YouTube e YouTube Music para MP3 320 kbps, M4A, Opus ou FLAC sem perdas com capa de álbum.',
                'h1': 'YouTube para MP3.',
                'h1_sub': '320 kbps, M4A e FLAC.',
                'lead': 'Extraia áudio limpo do YouTube e YouTube Music com capa incorporada e normalização de volume.',
                'highlights': [
                    ('4 formatos de áudio', 'Baixe em MP3 320/192/128 kbps, M4A, Opus ou FLAC.'),
                    ('Capa e normalização', 'Incorpore a capa quadrada e normalize o volume automaticamente.'),
                    ('Busca direta de músicas', 'Use "Buscar música" acima para pesquisar por título ou artista.'),
                ],
                'faqs': [
                    ('Posso baixar MP3 em 320 kbps do YouTube?', 'Sim, basta escolher a aba Áudio e selecionar MP3 320 kbps, M4A, Opus ou FLAC.'),
                    ('A capa do álbum vai junto no arquivo?', 'Sim, ative a opção de capa para salvar a imagem dentro do arquivo de áudio.'),
                    ('Funciona com playlists do YouTube Music?', 'Sim, cole o link da playlist pública para adicionar várias faixas de uma vez.'),
                ],
            },
        },
    },
    'instagram-video-indir': {
        'platform': 'Instagram',
        'placeholder': 'https://www.instagram.com/reel/...',
        'short_label': {'tr': 'Instagram Reels & Foto', 'en': 'Instagram Reels', 'de': 'Instagram Reels', 'es': 'Instagram Reels', 'fr': 'Instagram Reels', 'pt': 'Instagram Reels'},
        'copy': {
            'tr': {
                'title': 'Instagram Video, Reels & Fotoğraf İndir — HD · Linkten',
                'desc': 'Instagram Reels videolarını, çoklu karusel gönderilerini ve yüksek çözünürlüklü fotoğrafları tek tıkla MP4 veya ZIP olarak indir.',
                'h1': 'Instagram video indir.',
                'h1_sub': 'Reels, gönderi & fotoğraflar.',
                'lead': 'Instagram Reels videolarını tam kalitede MP4 kaydet, çoklu fotoğraf albümlerini tek tıkla ZIP olarak indir.',
                'highlights': [
                    ('Reels & çoklu video', 'Karusel gönderilerdeki her videoyu ayrı ayrı önizleyip seç.'),
                    ('HD fotoğraf & ZIP arşivi', 'Çoklu fotoğraf gönderilerini tek ZIP paketinde veya tek tek indir.'),
                    ('iPhone & Chrome uyumlu', 'iPhone için Linkten ile doğrudan Fotoğraflar galerisine kaydet.'),
                ],
                'faqs': [
                    ('Instagram Reels videoları orijinal kalitede mi iniyor?', 'Evet, Instagram’ın sunduğu en yüksek HD MP4 çözünürlüğü ve orijinal ses kanalı filigransız korunur.'),
                    ('Çoklu fotoğraf (karusel) gönderileri indirebilir miyim?', 'Evet. Gönderideki tüm fotoğraflar yüksek çözünürlüklü JPG veya tek bir ZIP arşivi olarak hazırlanır.'),
                    ('Gönderideki fon müziğini ayrı MP3 olarak alabilir miyim?', 'Evet. Reels videosunun veya müzikli fotoğraf gönderisinin sesini Ses sekmesinden 320 kbps MP3, M4A ya da FLAC olarak indirebilirsin.'),
                    ('iPhone’da Instagram Reels videosunu galeriye nasıl kaydederim?', 'Linki Safari’de Linkten’e yapıştırabilir veya iPhone için Linkten kestirmesiyle Instagram Paylaş menüsünden doğrudan Fotoğraflar’a kaydedebilirsin.'),
                    ('Instagram video indirmek için giriş yapmak veya program kurmak gerekiyor mu?', 'Hayır. Herkese açık Instagram Reels, video ve fotoğraf gönderilerini hesap açmadan ve reklamsız indirebilirsin.'),
                ],
            },
            'en': {
                'title': 'Instagram Video, Reels & Photo Downloader · Linkten',
                'desc': 'Download Instagram Reels, multi-video carousels, and full-resolution photo albums as MP4 or ZIP in one click.',
                'h1': 'Instagram downloader.',
                'h1_sub': 'Reels, posts & photos.',
                'lead': 'Save Instagram Reels in full MP4 quality or download multi-photo carousel posts as a clean ZIP archive.',
                'highlights': [
                    ('Reels & video carousels', 'Switch between multiple videos in a single Instagram post.'),
                    ('HD photos & ZIP export', 'Save individual high-res JPGs or download the whole album as a ZIP.'),
                    ('iPhone & Chrome ready', 'Save directly to iPhone Photos with Linkten for iPhone or use our Chrome extension.'),
                ],
                'faqs': [
                    ('Are Instagram Reels downloaded in original HD quality?', 'Yes, Linkten preserves the highest available HD MP4 resolution and original audio stream without watermarks.'),
                    ('Can I download multi-photo Instagram carousel posts?', 'Yes. All photos in a carousel can be downloaded individually or bundled into a single ZIP file.'),
                    ('Can I extract the audio from an Instagram Reel?', 'Yes. Pick the Audio tab in the result card to save the sound as 320 kbps MP3, M4A, Opus, or FLAC.'),
                    ('How do I save Instagram Reels to iPhone Photos?', 'Paste the link in Safari or trigger the Linkten iOS Shortcut right from Instagram’s Share Sheet to save straight to Photos.'),
                    ('Do I need to install an app or log in to Instagram?', 'No. Public Instagram Reels, videos, and photo carousels download directly in your browser with zero pop-up ads.'),
                ],
            },
            'de': {
                'title': 'Instagram Reels & Foto Downloader — HD MP4 · Linkten',
                'desc': 'Lade Instagram Reels, Karussell-Videos und hochauflösende Foto-Alben als MP4 oder ZIP herunter.',
                'h1': 'Instagram Downloader.',
                'h1_sub': 'Reels, Beiträge & Fotos.',
                'lead': 'Speichere Instagram Reels in voller MP4-Qualität oder lade Foto-Karussells gebündelt als ZIP.',
                'highlights': [
                    ('Reels & Karussell-Videos', 'Wähle einzelne Videos aus mehrteiligen Instagram-Beiträgen.'),
                    ('HD-Fotos & ZIP-Export', 'Lade Fotos einzeln oder das gesamte Album als ZIP-Datei herunter.'),
                    ('iPhone & Chrome bereit', 'Direkt über Linkten für iPhone oder die Chrome-Erweiterung nutzen.'),
                ],
                'faqs': [
                    ('Werden Instagram Reels in HD gespeichert?', 'Ja, die höchste verfügbare MP4-Auflösung und Tonspur bleiben erhalten.'),
                    ('Funktionieren Foto-Karussells mit mehreren Bildern?', 'Ja, alle Fotos werden in Originalqualität einzeln oder als ZIP bereitgestellt.'),
                    ('Kann ich nur den Ton eines Reels speichern?', 'Ja, wähle in der Ergebniskarte den Tab Audio für MP3, M4A, Opus oder FLAC.'),
                ],
            },
            'es': {
                'title': 'Descargar Reels y Fotos de Instagram — HD MP4 · Linkten',
                'desc': 'Descarga Reels de Instagram, carruseles con varios videos y álbumes de fotos en máxima calidad MP4 o ZIP.',
                'h1': 'Descargar de Instagram.',
                'h1_sub': 'Reels, posts y fotos.',
                'lead': 'Guarda Reels de Instagram en MP4 HD o descarga carruseles de fotos en un solo archivo ZIP.',
                'highlights': [
                    ('Reels y carruseles', 'Selecciona cada video por separado dentro de publicaciones múltiples.'),
                    ('Fotos HD y ZIP', 'Descarga cada foto en alta resolución o el álbum completo en ZIP.'),
                    ('Compatible con iPhone y Chrome', 'Guarda directo en Fotos de iPhone con Linkten para iPhone o la extensión de Chrome.'),
                ],
                'faqs': [
                    ('¿Los Reels de Instagram bajan en calidad HD original?', 'Sí, conservamos la mayor resolución MP4 y el audio original disponible.'),
                    ('¿Puedo descargar carruseles con varias fotos?', 'Sí, todas las fotos se descargan en JPG de alta calidad o en un ZIP.'),
                    ('¿Puedo extraer solo el audio de un Reel?', 'Sí, elige la pestaña Audio para descargarlo en MP3, M4A, Opus o FLAC.'),
                ],
            },
            'fr': {
                'title': 'Télécharger Reels & Photos Instagram — HD MP4 · Linkten',
                'desc': 'Téléchargez des Reels Instagram, carrousels vidéo et albums photo en haute définition MP4 ou ZIP.',
                'h1': 'Téléchargeur Instagram.',
                'h1_sub': 'Reels, posts et photos.',
                'lead': 'Enregistrez vos Reels Instagram en MP4 HD ou téléchargez des carrousels photo en une archive ZIP.',
                'highlights': [
                    ('Reels & carrousels', 'Choisissez chaque vidéo séparément dans un carrousel Instagram.'),
                    ('Photos HD & ZIP', 'Téléchargez chaque photo ou tout l’album dans un seul fichier ZIP.'),
                    ('iPhone & Chrome', 'Enregistrez directement dans Photos sur iPhone avec Linkten pour iPhone.'),
                ],
                'faqs': [
                    ('Les Reels Instagram sont-ils téléchargés en HD ?', 'Oui, Linkten conserve la meilleure résolution MP4 et la piste audio d’origine.'),
                    ('Les carrousels multi-photos sont-ils pris en charge ?', 'Oui, chaque image est disponible en haute qualité ou regroupée en ZIP.'),
                    ('Puis-je extraire l’audio d’un Reel Instagram ?', 'Oui, sélectionnez l’onglet Audio pour enregistrer en MP3, M4A, Opus ou FLAC.'),
                ],
            },
            'pt': {
                'title': 'Baixar Reels e Fotos do Instagram — HD MP4 · Linkten',
                'desc': 'Baixe Reels do Instagram, carrosséis de vídeo e álbuns de fotos em alta definição MP4 ou ZIP.',
                'h1': 'Baixar do Instagram.',
                'h1_sub': 'Reels, posts e fotos.',
                'lead': 'Salve Reels do Instagram em MP4 HD ou baixe carrosséis de fotos em um único arquivo ZIP.',
                'highlights': [
                    ('Reels e carrosséis', 'Escolha cada vídeo separadamente em publicações com vários vídeos.'),
                    ('Fotos HD e ZIP', 'Salve cada foto em alta resolução ou o álbum inteiro em ZIP.'),
                    ('iPhone e Chrome', 'Salve direto no app Fotos do iPhone com o Linkten para iPhone ou extensão Chrome.'),
                ],
                'faqs': [
                    ('Os Reels do Instagram são baixados em HD?', 'Sim, mantemos a maior resolução MP4 e o áudio original disponíveis.'),
                    ('Funciona com carrosséis de várias fotos?', 'Sim, você pode baixar as fotos individualmente ou todas juntas em ZIP.'),
                    ('Posso baixar só o áudio de um Reel?', 'Sim, basta selecionar a aba Áudio para salvar em MP3, M4A, Opus ou FLAC.'),
                ],
            },
        },
    },
    'tiktok-video-indir': {
        'platform': 'TikTok',
        'placeholder': 'https://www.tiktok.com/@kullanici/video/...',
        'short_label': {'tr': 'TikTok Filigransız', 'en': 'TikTok No Watermark', 'de': 'TikTok Ohne Logo', 'es': 'TikTok Sin Marca', 'fr': 'TikTok Sans Filigrane', 'pt': 'TikTok Sem Marca'},
        'copy': {
            'tr': {
                'title': 'TikTok Video İndir (Filigransız) — HD MP4 · Linkten',
                'desc': 'TikTok videolarını filigransız HD MP4, fotoğraf slaytlarını yüksek kaliteli JPG/ZIP ve TikTok seslerini MP3 olarak indir.',
                'h1': 'TikTok video indir.',
                'h1_sub': 'Filigransız HD & slaytlar.',
                'lead': 'TikTok videolarını logosuz ve net kalitede kaydet; fotoğraf slaytlarını ve arka plan müziğini ayrı indir.',
                'highlights': [
                    ('Filigransız HD MP4', 'Orijinal akışı logosuz ve iPhone uyumlu MP4 olarak indir.'),
                    ('Fotoğraf slaytları & ses', 'TikTok foto slaytlarını JPG/ZIP veya eşlik eden müziği MP3 olarak al.'),
                    ('Kısa link desteği', 'vm.tiktok.com ve vt.tiktok.com mobil paylaşım linklerini otomatik çözer.'),
                ],
                'faqs': [
                    ('TikTok videoları filigransız (logosuz) mı iniyor?', 'Evet, kaynak akış mevcut olduğunda TikTok logosu ve kullanıcı adı filigranı olmadan orijinal HD kalitede indirilir.'),
                    ('TikTok fotoğraf slaytlarını indirebilir miyim?', 'Evet. Fotoğraf slaytlarındaki tüm kareler yüksek çözünürlüklü JPG veya tek ZIP olarak hazırlanır.'),
                    ('vm.tiktok.com kısa bağlantıları çalışıyor mu?', 'Evet, mobil uygulamadan kopyaladığın tüm kısa TikTok linkleri otomatik açılır.'),
                    ('TikTok videosundaki sesi veya müziği MP3 olarak indirebilir miyim?', 'Evet. Sonuç kartında Ses sekmesine geçip TikTok sesini 320 kbps MP3, M4A veya FLAC olarak kaydedebilirsin.'),
                    ('iPhone ve Android’de reklamsız TikTok video indirilebilir mi?', 'Evet. Açılır pencere olmadan doğrudan indirilir; iPhone’da Linkten kestirmesiyle tek tıkla Fotoğraflar’a iner.'),
                ],
            },
            'en': {
                'title': 'TikTok Video Downloader (No Watermark) — HD · Linkten',
                'desc': 'Download TikTok videos without watermark in HD MP4, photo slideshows as JPG/ZIP, and TikTok audio as MP3.',
                'h1': 'TikTok downloader.',
                'h1_sub': 'No watermark HD & slides.',
                'lead': 'Save clean TikTok videos without watermark, export photo slideshows as ZIP, or grab the audio track as MP3.',
                'highlights': [
                    ('Clean HD MP4', 'Downloads the native watermark-free HD stream ready for every device.'),
                    ('Photo slides & audio', 'Save TikTok photo carousels as JPG/ZIP or extract the soundtrack as MP3.'),
                    ('Short link support', 'Automatically resolves vm.tiktok.com and vt.tiktok.com mobile links.'),
                ],
                'faqs': [
                    ('Are TikTok videos downloaded without a watermark?', 'Yes. Whenever the clean source stream is available, Linkten downloads it without the TikTok logo or username watermark.'),
                    ('Can I download TikTok photo slideshows?', 'Yes. Photo posts are extracted in full resolution and can be downloaded individually or as a ZIP archive.'),
                    ('Do mobile vm.tiktok.com share links work?', 'Yes, paste any short link copied directly from the TikTok app.'),
                    ('Can I extract TikTok sounds as MP3?', 'Yes. Switch to the Audio tab to download the background track or voiceover as 320 kbps MP3, M4A, or FLAC.'),
                    ('Is Linkten ad-free on mobile?', 'Yes. There are no pop-ups or redirect ads on iOS, Android, or desktop.'),
                ],
            },
            'de': {
                'title': 'TikTok Downloader Ohne Wasserzeichen — HD MP4 · Linkten',
                'desc': 'Lade TikTok-Videos ohne Wasserzeichen in HD MP4, Foto-Slideshows als JPG/ZIP und TikTok-Sounds als MP3 herunter.',
                'h1': 'TikTok Downloader.',
                'h1_sub': 'Ohne Wasserzeichen & HD.',
                'lead': 'Speichere TikTok-Videos sauber ohne Wasserzeichen, Foto-Slideshows als ZIP oder den Sound als MP3.',
                'highlights': [
                    ('Ohne Wasserzeichen', 'Lädt den sauberen HD-MP4-Stream für Smartphone und Desktop.'),
                    ('Foto-Slides & Audio', 'Alle Bilder einer TikTok-Slideshow als ZIP oder Musik als MP3.'),
                    ('Kurzlinks inklusive', 'Erkennt vm.tiktok.com und vt.tiktok.com automatisch.'),
                ],
                'faqs': [
                    ('Werden TikTok-Videos ohne Wasserzeichen geladen?', 'Ja, sofern der saubere Originalstream verfügbar ist, erfolgt der Download ohne Logo.'),
                    ('Funktionieren TikTok-Foto-Slideshows?', 'Ja, alle Fotos lassen sich einzeln oder gebündelt als ZIP laden.'),
                    ('Werden mobile Kurzlinks unterstützt?', 'Ja, alle geteilten vm.tiktok.com- und vt.tiktok.com-Links funktionieren direkt.'),
                ],
            },
            'es': {
                'title': 'Descargar TikTok sin Marca de Agua — HD MP4 · Linkten',
                'desc': 'Descarga videos de TikTok sin marca de agua en HD MP4, carruseles de fotos en ZIP y audios en MP3.',
                'h1': 'Descargar de TikTok.',
                'h1_sub': 'HD sin marca de agua.',
                'lead': 'Guarda videos de TikTok limpios sin marca de agua, presentaciones de fotos en ZIP o solo el audio MP3.',
                'highlights': [
                    ('HD sin marca de agua', 'Descarga el flujo MP4 original limpio y listo para cualquier dispositivo.'),
                    ('Carruseles y audio', 'Baja todas las fotos de un post en ZIP o extrae la música en MP3.'),
                    ('Enlaces cortos', 'Resuelve automáticamente vm.tiktok.com y vt.tiktok.com.'),
                ],
                'faqs': [
                    ('¿Los videos de TikTok se descargan sin marca de agua?', 'Sí, cuando el flujo limpio está disponible se descarga sin el logo de TikTok.'),
                    ('¿Se pueden descargar fotos de TikTok?', 'Sí, todas las imágenes del carrusel se descargan en JPG o en un archivo ZIP.'),
                    ('¿Funcionan los enlaces cortos del móvil?', 'Sí, puedes pegar directamente enlaces de vm.tiktok.com o vt.tiktok.com.'),
                ],
            },
            'fr': {
                'title': 'Télécharger TikTok sans Filigrane — HD MP4 · Linkten',
                'desc': 'Téléchargez des vidéos TikTok sans filigrane en HD MP4, des diaporamas photo en ZIP et des sons en MP3.',
                'h1': 'Téléchargeur TikTok.',
                'h1_sub': 'HD sans filigrane.',
                'lead': 'Enregistrez vos vidéos TikTok sans filigrane, exportez les diaporamas photo en ZIP ou récupérez l’audio en MP3.',
                'highlights': [
                    ('HD sans filigrane', 'Télécharge le flux MP4 natif propre et compatible iPhone/Android.'),
                    ('Diaporamas & audio', 'Récupérez les photos en JPG/ZIP ou la bande-son en MP3.'),
                    ('Liens courts', 'Prend en charge automatiquement vm.tiktok.com et vt.tiktok.com.'),
                ],
                'faqs': [
                    ('Les vidéos TikTok sont-elles sans filigrane ?', 'Oui, dès que le flux source propre est disponible, la vidéo est téléchargée sans logo.'),
                    ('Puis-je télécharger les diaporamas photo TikTok ?', 'Oui, toutes les images sont proposées en haute résolution ou en archive ZIP.'),
                    ('Les liens courts mobiles fonctionnent-ils ?', 'Oui, collez directement vos liens vm.tiktok.com ou vt.tiktok.com.'),
                ],
            },
            'pt': {
                'title': 'Baixar TikTok Sem Marca d’Água — HD MP4 e MP3 · Linkten',
                'desc': 'Baixe vídeos do TikTok sem marca d’água em HD MP4, slides de fotos em ZIP e áudios em MP3.',
                'h1': 'Baixar do TikTok.',
                'h1_sub': 'HD sem marca d’água.',
                'lead': 'Salve vídeos do TikTok limpos sem marca d’água, exporte slides de fotos em ZIP ou extraia o áudio em MP3.',
                'highlights': [
                    ('HD sem marca d’água', 'Baixa o arquivo MP4 original limpo e pronto para celular ou PC.'),
                    ('Slides e áudio', 'Baixe fotos do TikTok em JPG/ZIP ou a música em MP3.'),
                    ('Links curtos', 'Reconhece automaticamente vm.tiktok.com e vt.tiktok.com.'),
                ],
                'faqs': [
                    ('Os vídeos do TikTok vêm sem marca d’água?', 'Sim, quando o fluxo original limpo está disponível, baixamos sem o logo.'),
                    ('Funciona com slides de fotos do TikTok?', 'Sim, todas as fotos ficam disponíveis em JPG ou em um único arquivo ZIP.'),
                    ('Links curtos do app funcionam?', 'Sim, basta colar qualquer link vm.tiktok.com ou vt.tiktok.com.'),
                ],
            },
        },
    },
    'x-video-indir': {
        'platform': 'X',
        'placeholder': 'https://x.com/kullanici/status/...',
        'short_label': {'tr': 'X (Twitter) Video', 'en': 'X / Twitter Video', 'de': 'X / Twitter Video', 'es': 'Video X / Twitter', 'fr': 'Vidéo X / Twitter', 'pt': 'Vídeo X / Twitter'},
        'copy': {
            'tr': {
                'title': 'X (Twitter) Video, GIF & Fotoğraf İndir — HD MP4 · Linkten',
                'desc': 'X (Twitter) gönderilerindeki HD videoları, GIF’leri, çoklu video tweet’lerini ve fotoğrafları hızlıca MP4 veya JPG olarak indir.',
                'h1': 'X (Twitter) video indir.',
                'h1_sub': 'HD MP4, GIF & fotoğraf.',
                'lead': 'x.com ve twitter.com bağlantılarındaki videoları, GIF’leri ve çoklu medya gönderilerini kalite seçerek indir.',
                'highlights': [
                    ('Çoklu kalite seçimi', 'Kaynak, 1080p, 720p ve daha küçük mobil boyutlar arasından seç.'),
                    ('Çoklu video & GIF', 'Aynı gönderide birden fazla video varsa istediğini seçip indir.'),
                    ('Fotoğraf gönderileri', '4’lü fotoğraf tweet’lerini orijinal JPG veya tek ZIP olarak al.'),
                ],
                'faqs': [
                    ('Hem x.com hem twitter.com bağlantıları çalışıyor mu?', 'Evet, her iki alan adındaki herkese açık gönderiler otomatik tanınır.'),
                    ('X üzerindeki GIF’leri MP4 olarak indirebilir miyim?', 'Evet, X’teki tüm GIF’ler doğrudan oynatılabilir MP4 video olarak indirilir; istersen kırpıp GIF çıktısı da alabilirsin.'),
                    ('Bir gönderide birden fazla video varsa ne olur?', 'Linkten tüm videoları listeler; hangisini indirmek istediğini kart üzerinden seçebilirsin.'),
                    ('X (Twitter) videolarını kırpıp sadece bir bölümünü alabilir miyim?', 'Evet. Kırpma aracından başlangıç-bitiş saniyesini seçip sadece istediğin kesiti indirebilirsin.'),
                    ('iPhone’da X videolarını galeriye kaydedebilir miyim?', 'Evet. MP4 dosyaları iPhone uyumlu hazırlanır; iPhone için Linkten kestirmesiyle doğrudan Fotoğraflar’a kaydedilebilir.'),
                ],
            },
            'en': {
                'title': 'X (Twitter) Video, GIF & Photo Downloader — HD MP4 · Linkten',
                'desc': 'Download X (Twitter) videos, GIFs, multi-video posts, and high-res photos in HD MP4 or ZIP.',
                'h1': 'X (Twitter) video downloader.',
                'h1_sub': 'HD MP4, GIFs & photos.',
                'lead': 'Save videos, GIFs, and multi-media posts from x.com or twitter.com with selectable resolutions.',
                'highlights': [
                    ('Selectable resolutions', 'Pick Source, 1080p, 720p, or compact mobile MP4 sizes.'),
                    ('Multi-video & GIFs', 'Choose between multiple videos attached to the same post.'),
                    ('High-res photos', 'Download up to 4 photos per post as original JPGs or a ZIP archive.'),
                ],
                'faqs': [
                    ('Do both x.com and twitter.com links work?', 'Yes, public posts from both x.com and twitter.com are supported automatically.'),
                    ('Can I save GIFs from X?', 'Yes, X GIFs are downloaded as clean, universally playable MP4 files.'),
                    ('What if a post contains multiple videos?', 'Linkten detects every video in the post so you can pick the exact clip you want.'),
                    ('Can I trim an X video before downloading?', 'Yes. Use the visual clip trimmer to save only the exact seconds you want.'),
                    ('Does it work with Chrome extension and iPhone?', 'Yes. Trigger downloads directly from any X post using our Chrome extension or iOS Shortcut.'),
                ],
            },
            'de': {
                'title': 'X (Twitter) Video, GIF & Foto Downloader — HD MP4 · Linkten',
                'desc': 'Lade X-(Twitter-)Videos, GIFs, Multi-Video-Posts und Fotos in HD MP4 oder ZIP herunter.',
                'h1': 'X (Twitter) Downloader.',
                'h1_sub': 'HD MP4, GIFs & Fotos.',
                'lead': 'Speichere Videos, GIFs und Bilder von x.com oder twitter.com in der gewünschten Auflösung.',
                'highlights': [
                    ('Qualität wählbar', 'Wähle Quelle, 1080p, 720p oder kompakte MP4-Größen.'),
                    ('Mehrere Videos & GIFs', 'Wähle gezielt aus mehreren Videos eines Beitrags.'),
                    ('Original-Fotos', 'Speichere Beitragsfotos als JPG oder gebündelt als ZIP.'),
                ],
                'faqs': [
                    ('Funktionieren x.com und twitter.com Links?', 'Ja, beide Domains werden für öffentliche Beiträge direkt erkannt.'),
                    ('Kann ich X-GIFs speichern?', 'Ja, GIFs werden als direkt abspielbare MP4-Dateien heruntergeladen.'),
                    ('Was passiert bei mehreren Videos in einem Post?', 'Linkten listet alle Clips auf, damit du das gewünschte Video auswählen kannst.'),
                ],
            },
            'es': {
                'title': 'Descargar Videos y GIF de X (Twitter) — HD MP4 · Linkten',
                'desc': 'Descarga videos de X (Twitter), GIFs, publicaciones con varios videos y fotos en HD MP4 o ZIP.',
                'h1': 'Descargar videos de X.',
                'h1_sub': 'HD MP4, GIF y fotos.',
                'lead': 'Guarda videos, GIFs y fotos desde x.com o twitter.com eligiendo la calidad que prefieras.',
                'highlights': [
                    ('Elige la calidad', 'Selecciona Fuente, 1080p, 720p o versiones más ligeras.'),
                    ('Varios videos y GIFs', 'Escoge cualquier video si el post incluye más de uno.'),
                    ('Fotos en alta calidad', 'Descarga las fotos del post en JPG original o en ZIP.'),
                ],
                'faqs': [
                    ('¿Funcionan los enlaces de x.com y twitter.com?', 'Sí, ambos dominios se reconocen automáticamente.'),
                    ('¿Puedo descargar GIFs de X?', 'Sí, los GIFs se guardan como MP4 listos para reproducir y compartir.'),
                    ('¿Qué pasa si un post tiene varios videos?', 'Linkten te muestra cada video para que elijas cuál descargar.'),
                ],
            },
            'fr': {
                'title': 'Télécharger Vidéo & GIF X (Twitter) — HD MP4 · Linkten',
                'desc': 'Téléchargez des vidéos X (Twitter), GIFs, posts multi-vidéos et photos HD en MP4 ou ZIP.',
                'h1': 'Téléchargeur X (Twitter).',
                'h1_sub': 'HD MP4, GIF et photos.',
                'lead': 'Enregistrez vidéos, GIFs et photos depuis x.com ou twitter.com dans la résolution de votre choix.',
                'highlights': [
                    ('Qualité au choix', 'Choisissez Source, 1080p, 720p ou un format mobile léger.'),
                    ('Multi-vidéos & GIFs', 'Sélectionnez la vidéo voulue si le post en contient plusieurs.'),
                    ('Photos haute définition', 'Téléchargez les photos en JPG d’origine ou en ZIP.'),
                ],
                'faqs': [
                    ('Les liens x.com et twitter.com fonctionnent-ils ?', 'Oui, les deux domaines sont reconnus automatiquement.'),
                    ('Puis-je enregistrer des GIFs depuis X ?', 'Oui, les GIFs sont téléchargés en MP4 compatibles partout.'),
                    ('Et si un post contient plusieurs vidéos ?', 'Linkten liste chaque vidéo pour vous permettre de choisir celle à télécharger.'),
                ],
            },
            'pt': {
                'title': 'Baixar Vídeos e GIFs do X (Twitter) — HD MP4 · Linkten',
                'desc': 'Baixe vídeos do X (Twitter), GIFs, posts com vários vídeos e fotos em HD MP4 ou ZIP.',
                'h1': 'Baixar vídeo do X.',
                'h1_sub': 'HD MP4, GIFs e fotos.',
                'lead': 'Salve vídeos, GIFs e fotos do x.com ou twitter.com escolhendo a resolução ideal.',
                'highlights': [
                    ('Escolha a resolução', 'Selecione Original, 1080p, 720p ou versões compactas em MP4.'),
                    ('Múltiplos vídeos e GIFs', 'Escolha qual vídeo baixar quando o post tiver mais de um.'),
                    ('Fotos em alta resolução', 'Salve as fotos em JPG original ou todas juntas em ZIP.'),
                ],
                'faqs': [
                    ('Links de x.com e twitter.com funcionam?', 'Sim, ambos os domínios são suportados automaticamente.'),
                    ('Posso baixar GIFs do X?', 'Sim, os GIFs são salvos como arquivos MP4 prontos para qualquer player.'),
                    ('E se o post tiver mais de um vídeo?', 'O Linkten lista todos os vídeos para você escolher qual baixar.'),
                ],
            },
        },
    },
    'spotify-muzik-indir': {
        'platform': 'Spotify',
        'placeholder': 'https://open.spotify.com/track/...',
        'short_label': {'tr': 'Spotify MP3 & Liste', 'en': 'Spotify MP3 & Playlists', 'de': 'Spotify MP3 & Playlists', 'es': 'Spotify MP3 y Listas', 'fr': 'Spotify MP3 & Playlists', 'pt': 'Spotify MP3 e Playlists'},
        'copy': {
            'tr': {
                'title': 'Spotify Şarkı & Çalma Listesi İndir — MP3 · Linkten',
                'desc': 'Spotify şarkılarını, albümlerini ve çalma listelerini 320 kbps MP3, M4A, Opus veya FLAC olarak albüm kapağıyla indir.',
                'h1': 'Spotify müzik indir.',
                'h1_sub': 'Şarkı, albüm & listeler.',
                'lead': 'Spotify parça, albüm veya çalma listesi linkini yapıştır; şarkıları seçip kapak görseliyle MP3 indir.',
                'highlights': [
                    ('Parça, albüm & liste', 'Tek şarkıdan 100 parçalık çalma listesine kadar toplu kuyruk.'),
                    ('320 kbps MP3 & FLAC', 'MP3, M4A, Opus ve FLAC formatları + albüm kapağı gömme.'),
                    ('Akıllı eşleştirme', 'Spotify şarkısını otomatik eşleştirir ve sanatçı/albüm bilgisini korur.'),
                ],
                'faqs': [
                    ('Spotify çalma listesinin tamamını indirebilir miyim?', 'Evet. Herkese açık Spotify çalma listesi veya albüm linkini yapıştırdığında şarkıları seçip tek tıkla sıraya alabilir veya ZIP indirebilirsin.'),
                    ('Hangi ses kaliteleri sunuluyor?', '320 kbps, 192 kbps ve 128 kbps MP3 seçeneklerinin yanında M4A, Opus ve FLAC formatları da bulunur.'),
                    ('Şarkı adı yazarak da arama yapabilir miyim?', 'Evet. Yukarıdaki "Şarkı bul" sekmesinden Spotify ve YouTube Music içinde doğrudan arama yapabilirsin.'),
                    ('İndirilen MP3 dosyalarında albüm kapağı ve sanatçı adı oluyor mu?', 'Evet. Kare albüm kapağı, parça adı ve sanatçı etiketleri dosyaya düzenli olarak işlenir.'),
                    ('Toplu şarkıları tek ZIP dosyası halinde alabilir miyim?', 'Evet. Birden fazla şarkı seçtiğinde hepsi paralel hazırlanır ve tek tıkla ZIP paketi olarak iner.'),
                ],
            },
            'en': {
                'title': 'Spotify Track & Playlist Downloader — MP3 · Linkten',
                'desc': 'Download Spotify tracks, albums, and public playlists as 320 kbps MP3, M4A, Opus, or FLAC with embedded album artwork.',
                'h1': 'Spotify downloader.',
                'h1_sub': 'Tracks, albums & playlists.',
                'lead': 'Paste any Spotify track, album, or playlist link to batch-download songs with cover art and metadata.',
                'highlights': [
                    ('Tracks, albums & playlists', 'Download a single song or queue up to 100 tracks from a playlist.'),
                    ('320 kbps MP3 & FLAC', 'Supports MP3, M4A, Opus, and FLAC with square cover art embedding.'),
                    ('Built-in song search', 'Search Spotify and YouTube Music directly using the "Find song" tab.'),
                ],
                'faqs': [
                    ('Can I download an entire Spotify playlist?', 'Yes. Paste any public Spotify playlist or album URL to select tracks and batch-queue them or download as a ZIP.'),
                    ('What audio formats are available?', 'Choose 320/192/128 kbps MP3, M4A, Opus, or lossless FLAC.'),
                    ('Are track titles and cover art preserved?', 'Yes, Linkten keeps track/artist metadata and embeds the square cover artwork.'),
                    ('Can I search songs directly without a Spotify link?', 'Yes. Use the "Find song" tab above to search Spotify and YouTube Music by track, artist, or album.'),
                    ('Is loudness normalization supported?', 'Yes. Enable EBU R128 loudness normalization so every song in your library plays at balanced volume.'),
                ],
            },
            'de': {
                'title': 'Spotify Downloader — Songs & Playlists in MP3 · Linkten',
                'desc': 'Lade Spotify-Songs, Alben und öffentliche Playlists als 320 kbps MP3, M4A, Opus oder FLAC mit Albumcover herunter.',
                'h1': 'Spotify Downloader.',
                'h1_sub': 'Songs, Alben & Playlists.',
                'lead': 'Füge einen Spotify-Link ein und lade einzelne Titel oder ganze Playlists inklusive Cover herunter.',
                'highlights': [
                    ('Songs, Alben & Playlists', 'Einzelne Tracks oder ganze Playlists bequem in die Warteschlange legen.'),
                    ('320 kbps MP3 & FLAC', 'MP3, M4A, Opus und FLAC inklusive eingebettetem Albumcover.'),
                    ('Direkte Suche', 'Über „Song finden“ kannst du Titel auch ohne Link suchen.'),
                ],
                'faqs': [
                    ('Kann ich eine komplette Spotify-Playlist laden?', 'Ja, bei öffentlichen Playlists kannst du Titel auswählen und gemeinsam herunterladen.'),
                    ('Welche Formate gibt es?', '320/192/128 kbps MP3 sowie M4A, Opus und FLAC.'),
                    ('Bleiben Titel und Cover erhalten?', 'Ja, Metadaten und Coverbild werden sauber in die Datei übernommen.'),
                ],
            },
            'es': {
                'title': 'Descargar Música y Playlists de Spotify — MP3 · Linkten',
                'desc': 'Descarga canciones, álbumes y listas públicas de Spotify en MP3 320 kbps, M4A, Opus o FLAC con carátula.',
                'h1': 'Descargar de Spotify.',
                'h1_sub': 'Canciones, álbumes y listas.',
                'lead': 'Pega un enlace de Spotify para descargar canciones sueltas o playlists completas con portada.',
                'highlights': [
                    ('Canciones y listas', 'Descarga un tema o añade hasta 100 canciones de una playlist a la cola.'),
                    ('MP3 320 kbps y FLAC', 'Compatible con MP3, M4A, Opus y FLAC con carátula incrustada.'),
                    ('Búsqueda integrada', 'Usa "Buscar canción" arriba para encontrar canciones por nombre.'),
                ],
                'faqs': [
                    ('¿Puedo bajar una playlist completa de Spotify?', 'Sí, pega una lista o álbum público y selecciona las pistas para descargarlas en lote.'),
                    ('¿Qué calidades de audio hay?', 'MP3 en 320/192/128 kbps además de M4A, Opus y FLAC.'),
                    ('¿Se conserva la portada del álbum?', 'Sí, el archivo incluye metadatos y portada cuadrada.'),
                ],
            },
            'fr': {
                'title': 'Télécharger Musique & Playlists Spotify — MP3 · Linkten',
                'desc': 'Téléchargez des titres, albums et playlists publiques Spotify en MP3 320 kbps, M4A, Opus ou FLAC avec pochette.',
                'h1': 'Téléchargeur Spotify.',
                'h1_sub': 'Titres, albums & playlists.',
                'lead': 'Collez un lien Spotify pour télécharger un morceau ou toute une playlist avec sa pochette.',
                'highlights': [
                    ('Titres & playlists', 'Téléchargez un morceau ou mettez toute une playlist en file d’attente.'),
                    ('MP3 320 kbps & FLAC', 'Formats MP3, M4A, Opus et FLAC avec pochette carrée intégrée.'),
                    ('Recherche directe', 'Trouvez vos titres par nom depuis l’onglet « Trouver un titre ».'),
                ],
                'faqs': [
                    ('Puis-je télécharger toute une playlist Spotify ?', 'Oui, collez l’URL d’une playlist ou d’un album public pour sélectionner et télécharger les pistes.'),
                    ('Quels formats audio sont proposés ?', 'MP3 320/192/128 kbps, M4A, Opus et FLAC.'),
                    ('La pochette est-elle conservée ?', 'Oui, les informations du titre et la pochette sont intégrées au fichier.'),
                ],
            },
            'pt': {
                'title': 'Baixar Músicas e Playlists do Spotify — MP3 · Linkten',
                'desc': 'Baixe faixas, álbuns e playlists públicas do Spotify em MP3 320 kbps, M4A, Opus ou FLAC com capa.',
                'h1': 'Baixar do Spotify.',
                'h1_sub': 'Faixas, álbuns e playlists.',
                'lead': 'Cole um link do Spotify para baixar músicas individuais ou playlists inteiras com capa do álbum.',
                'highlights': [
                    ('Faixas e playlists', 'Baixe uma música ou coloque até 100 faixas de uma playlist na fila.'),
                    ('MP3 320 kbps e FLAC', 'Suporte a MP3, M4A, Opus e FLAC com capa quadrada incorporada.'),
                    ('Busca integrada', 'Pesquise por nome da música ou artista na aba "Buscar música".'),
                ],
                'faqs': [
                    ('Posso baixar uma playlist inteira do Spotify?', 'Sim, cole uma playlist ou álbum público para selecionar e baixar várias faixas.'),
                    ('Quais formatos de áudio estão disponíveis?', 'MP3 320/192/128 kbps, além de M4A, Opus e FLAC.'),
                    ('A capa do álbum é preservada?', 'Sim, o arquivo mantém nome/artista e capa incorporada.'),
                ],
            },
        },
    },
    'facebook-video-indir': {
        'platform': 'Facebook',
        'placeholder': 'https://www.facebook.com/watch/?v=...',
        'short_label': {'tr': 'Facebook Video', 'en': 'Facebook Video', 'de': 'Facebook Video', 'es': 'Video Facebook', 'fr': 'Vidéo Facebook', 'pt': 'Vídeo Facebook'},
        'copy': {
            'tr': {
                'title': 'Facebook Video & Reels İndir — HD MP4 & Ses · Linkten',
                'desc': 'Herkese açık Facebook videolarını, Watch yayınlarını ve Facebook Reels kliplerini HD MP4 veya MP3 olarak indir.',
                'h1': 'Facebook video indir.',
                'h1_sub': 'Watch & Reels HD MP4.',
                'lead': 'Facebook Watch ve Reels bağlantılarındaki videoları kalitesini seçerek doğrudan MP4 kaydet.',
                'highlights': [
                    ('HD & SD seçenekleri', 'Facebook’un sunduğu HD 1080p/720p veya hafif SD sürümleri gör.'),
                    ('Reels & kısa linkler', 'fb.watch ve Facebook Reels paylaşımları otomatik çözülür.'),
                    ('Ses ayıklama', 'İstersen videodaki sesi tek tıkla MP3/M4A olarak indir.'),
                ],
                'faqs': [
                    ('Facebook Reels ve fb.watch bağlantıları destekleniyor mu?', 'Evet, herkese açık Facebook video, Watch ve Reels bağlantılarının tamamı çalışır.'),
                    ('İndirilen dosyalar telefon ve bilgisayarda açılır mı?', 'Evet, iPhone, Android, Windows ve Mac ile tam uyumlu standart HD MP4 formatında indirilir.'),
                    ('Videonun sadece belirli bir bölümünü indirebilir miyim?', 'Evet, Kırp seçeneğiyle yalnızca istediğin saniyeleri kesip alabilirsin.'),
                    ('Facebook videosunun sesini MP3 olarak ayırabilir miyim?', 'Evet. Sonuç kartında Ses sekmesine geçip 320 kbps MP3, M4A veya FLAC indirebilirsin.'),
                    ('Hesap açmadan Facebook video indirilebilir mi?', 'Evet, herkese açık tüm Facebook videolarını misafir olarak ve reklamsız indirebilirsin.'),
                ],
            },
            'en': {
                'title': 'Facebook Video & Reels Downloader — HD MP4 & Audio · Linkten',
                'desc': 'Download public Facebook videos, Watch clips, and Facebook Reels in HD MP4 or MP3 audio.',
                'h1': 'Facebook video downloader.',
                'h1_sub': 'Watch & Reels in HD MP4.',
                'lead': 'Save public Facebook Watch videos and Reels in crisp MP4 quality or extract the audio track.',
                'highlights': [
                    ('HD & SD qualities', 'Choose between full HD 1080p/720p or smaller mobile-friendly MP4.'),
                    ('Reels & fb.watch links', 'Supports standard posts, Facebook Reels, and short fb.watch URLs.'),
                    ('Audio extraction', 'Convert any Facebook video into MP3, M4A, Opus, or FLAC.'),
                ],
                'faqs': [
                    ('Are Facebook Reels and fb.watch links supported?', 'Yes, public Facebook videos, Reels, and fb.watch short links all work directly.'),
                    ('What format are Facebook videos saved in?', 'Videos are saved as universally compatible HD MP4 files ready for iPhone, Android, and desktop.'),
                    ('Can I trim a Facebook video before downloading?', 'Yes, use the Trim section to download only the exact clip you need.'),
                    ('Can I convert a Facebook video to MP3?', 'Yes, switch to the Audio tab to download the audio track as 320 kbps MP3, M4A, or FLAC.'),
                    ('Do I need to install software or sign in?', 'No. Public Facebook Watch and Reels videos download directly in your browser without ads.'),
                ],
            },
            'de': {
                'title': 'Facebook Video & Reels Downloader — HD MP4 · Linkten',
                'desc': 'Lade öffentliche Facebook-Videos, Watch-Clips und Reels in HD MP4 oder als MP3-Audio herunter.',
                'h1': 'Facebook Downloader.',
                'h1_sub': 'Watch & Reels in HD.',
                'lead': 'Speichere öffentliche Facebook-Videos und Reels in HD MP4 oder extrahiere den Ton.',
                'highlights': [
                    ('HD & SD Optionen', 'Wähle zwischen HD 1080p/720p und kompaktem MP4.'),
                    ('Reels & fb.watch', 'Erkennt reguläre Posts, Reels und fb.watch-Kurzlinks.'),
                    ('Audio-Export', 'Speichere die Tonspur als MP3, M4A, Opus oder FLAC.'),
                ],
                'faqs': [
                    ('Funktionieren fb.watch und Reels?', 'Ja, alle öffentlichen Facebook-Video- und Reels-Links werden unterstützt.'),
                    ('Welches Format wird geladen?', 'Standard-MP4 für alle Geräte.'),
                    ('Kann ich das Video zuschneiden?', 'Ja, über die Zuschneiden-Option lässt sich ein beliebiger Ausschnitt laden.'),
                ],
            },
            'es': {
                'title': 'Descargar Videos y Reels de Facebook — HD MP4 · Linkten',
                'desc': 'Descarga videos públicos de Facebook, Facebook Watch y Reels en HD MP4 o audio MP3.',
                'h1': 'Descargar de Facebook.',
                'h1_sub': 'Watch y Reels en HD.',
                'lead': 'Guarda videos públicos de Facebook y Reels en MP4 HD o extrae solo el audio.',
                'highlights': [
                    ('Calidad HD y SD', 'Elige entre 1080p/720p HD o MP4 compacto.'),
                    ('Reels y fb.watch', 'Compatible con publicaciones, Reels y enlaces cortos fb.watch.'),
                    ('Extracción de audio', 'Convierte cualquier video a MP3, M4A, Opus o FLAC.'),
                ],
                'faqs': [
                    ('¿Funcionan los enlaces de Reels y fb.watch?', 'Sí, todos los enlaces públicos de Facebook funcionan directamente.'),
                    ('¿En qué formato se descarga?', 'En formato MP4 compatible con móviles y PC.'),
                    ('¿Se puede recortar el video?', 'Sí, usa Recortar para guardar solo los segundos que necesitas.'),
                ],
            },
            'fr': {
                'title': 'Télécharger Vidéos & Reels Facebook — HD MP4 · Linkten',
                'desc': 'Téléchargez des vidéos Facebook publiques, Watch et Reels en HD MP4 ou en audio MP3.',
                'h1': 'Téléchargeur Facebook.',
                'h1_sub': 'Watch & Reels en HD.',
                'lead': 'Enregistrez vos vidéos et Reels Facebook publics en MP4 HD ou extrayez l’audio.',
                'highlights': [
                    ('Qualité HD & SD', 'Choisissez 1080p/720p HD ou un MP4 plus léger.'),
                    ('Reels & fb.watch', 'Compatible avec les posts, Reels et liens courts fb.watch.'),
                    ('Extraction audio', 'Enregistrez le son en MP3, M4A, Opus ou FLAC.'),
                ],
                'faqs': [
                    ('Les liens Reels et fb.watch sont-ils pris en charge ?', 'Oui, toutes les vidéos et Reels publics Facebook fonctionnent.'),
                    ('Quel format est téléchargé ?', 'Un fichier MP4 compatible sur tous les appareils.'),
                    ('Puis-je découper la vidéo ?', 'Oui, utilisez l’option Découper avant de lancer le téléchargement.'),
                ],
            },
            'pt': {
                'title': 'Baixar Vídeos e Reels do Facebook — HD MP4 · Linkten',
                'desc': 'Baixe vídeos públicos do Facebook, Watch e Reels em HD MP4 ou áudio MP3.',
                'h1': 'Baixar do Facebook.',
                'h1_sub': 'Watch e Reels em HD.',
                'lead': 'Salve vídeos públicos e Reels do Facebook em MP4 HD ou extraia apenas o áudio.',
                'highlights': [
                    ('Opções HD e SD', 'Escolha entre HD 1080p/720p ou MP4 compacto.'),
                    ('Reels e fb.watch', 'Suporta posts, Reels e links curtos fb.watch.'),
                    ('Extração de áudio', 'Baixe o som em MP3, M4A, Opus ou FLAC.'),
                ],
                'faqs': [
                    ('Links de Reels e fb.watch funcionam?', 'Sim, vídeos e Reels públicos do Facebook funcionam normalmente.'),
                    ('Qual formato é baixado?', 'MP4 padrão compatível com celulares e computadores.'),
                    ('Posso cortar um trecho do vídeo?', 'Sim, basta ajustar o corte antes de baixar.'),
                ],
            },
        },
    },
    'reddit-video-indir': {
        'platform': 'Reddit',
        'placeholder': 'https://www.reddit.com/r/.../comments/...',
        'short_label': {'tr': 'Reddit Sesli Video', 'en': 'Reddit Video + Audio', 'de': 'Reddit Video + Ton', 'es': 'Video Reddit + Audio', 'fr': 'Vidéo Reddit + Audio', 'pt': 'Vídeo Reddit + Áudio'},
        'copy': {
            'tr': {
                'title': 'Reddit Video İndir (Sesli HD MP4) · Linkten',
                'desc': 'Reddit videolarını ses kanalıyla birleştirilmiş HD MP4 olarak indir. Mobil paylaşım linkleri ve GIF desteği.',
                'h1': 'Reddit video indir.',
                'h1_sub': 'Sesli HD MP4.',
                'lead': 'Reddit’in ayrı tuttuğu video ve ses akışlarını otomatik birleştirip tek parça HD MP4 olarak kaydet.',
                'highlights': [
                    ('Otomatik ses birleştirme', 'Sessiz inen Reddit videoları derdi yok; ses ve görüntü tek MP4’te birleşir.'),
                    ('Kısa & paylaşım linkleri', 'reddit.com/r/.../s/... mobil paylaşım linklerini otomatik açar.'),
                    ('Kalite seçimi & kırpma', 'İstediğin çözünürlüğü seç veya sadece önemli saniyeleri kırp.'),
                ],
                'faqs': [
                    ('Reddit videoları sesli olarak mı iniyor?', 'Evet. Linkten Reddit’in ayrı DASH video ve ses kanallarını otomatik birleştirip tek bir sesli MP4 üretir.'),
                    ('Reddit mobil uygulamasından kopyalanan /s/ linkleri çalışır mı?', 'Evet, hem tam gönderi bağlantıları hem de kısa mobil paylaşım linkleri desteklenir.'),
                    ('Sadece ses dosyasını indirebilir miyim?', 'Evet, Ses sekmesine geçip MP3, M4A, Opus veya FLAC alabilirsin.'),
                    ('Reddit GIF ve v.redd.it bağlantıları destekleniyor mu?', 'Evet, v.redd.it ve subreddit içindeki tüm herkese açık video/GIF gönderileri MP4 olarak iner.'),
                    ('iPhone’a sesli Reddit videosu nasıl kaydedilir?', 'Linkten çıktıyı iPhone uyumlu MP4 olarak hazırlar; doğrudan indirebilir veya iPhone için Linkten kestirmesiyle Fotoğraflar’a kaydedebilirsin.'),
                ],
            },
            'en': {
                'title': 'Reddit Video Downloader (With Audio) — HD MP4 · Linkten',
                'desc': 'Download Reddit videos with audio merged automatically into a single HD MP4 file. Supports mobile /s/ share links.',
                'h1': 'Reddit video downloader.',
                'h1_sub': 'HD MP4 with audio.',
                'lead': 'Automatically merges Reddit’s separate video and audio streams into one clean, playable HD MP4 file.',
                'highlights': [
                    ('Audio merged automatically', 'Never get a silent Reddit clip — video and audio are muxed into one MP4.'),
                    ('Mobile /s/ links supported', 'Works with both full subreddit URLs and short Reddit app share links.'),
                    ('Resolution & clip trim', 'Pick your resolution or trim the exact highlight before saving.'),
                ],
                'faqs': [
                    ('Do Reddit videos download with sound?', 'Yes. Linkten merges Reddit’s separate DASH video and audio tracks into a single MP4 with sound.'),
                    ('Do short Reddit /s/ mobile links work?', 'Yes, paste links copied directly from the Reddit mobile app or desktop browser.'),
                    ('Can I download just the audio from a Reddit video?', 'Yes, switch to the Audio tab to save it as MP3, M4A, Opus, or FLAC.'),
                    ('Does it support v.redd.it and Reddit GIFs?', 'Yes, public v.redd.it clips and Reddit GIF posts download cleanly as playable MP4.'),
                    ('Can I save Reddit videos with audio on iPhone?', 'Yes, every MP4 is encoded for native iOS playback and works with the Linkten iOS Shortcut.'),
                ],
            },
            'de': {
                'title': 'Reddit Video Downloader (Mit Ton) — HD MP4 · Linkten',
                'desc': 'Lade Reddit-Videos automatisch mit Ton als einzelne HD-MP4-Datei herunter. Unterstützt mobile /s/-Links.',
                'h1': 'Reddit Downloader.',
                'h1_sub': 'HD MP4 mit Ton.',
                'lead': 'Führt Reddits getrennte Video- und Tonspuren automatisch zu einer abspielbaren HD-MP4 zusammen.',
                'highlights': [
                    ('Ton automatisch vereint', 'Keine stummen Reddit-Clips mehr — Bild und Ton in einer MP4.'),
                    ('Mobile /s/-Links', 'Funktioniert mit normalen Subreddit-Links und App-Kurzlinks.'),
                    ('Auflösung & Zuschnitt', 'Qualität frei wählen oder Clip vor dem Speichern kürzen.'),
                ],
                'faqs': [
                    ('Haben heruntergeladene Reddit-Videos Ton?', 'Ja, Video- und Audiospur werden automatisch in eine MP4 zusammengefügt.'),
                    ('Funktionieren mobile /s/-Links?', 'Ja, direkt aus der Reddit-App kopierte Links funktionieren sofort.'),
                    ('Kann ich nur das Audio speichern?', 'Ja, über den Tab Audio als MP3, M4A, Opus oder FLAC.'),
                ],
            },
            'es': {
                'title': 'Descargar Videos de Reddit (Con Audio) — HD MP4 · Linkten',
                'desc': 'Descarga videos de Reddit con audio integrado automáticamente en un solo archivo HD MP4.',
                'h1': 'Descargar de Reddit.',
                'h1_sub': 'HD MP4 con audio.',
                'lead': 'Combina automáticamente el video y el audio separados de Reddit en un único MP4 HD listo para ver.',
                'highlights': [
                    ('Audio unido automáticamente', 'Sin videos mudos: video y sonido se fusionan en un solo MP4.'),
                    ('Enlaces móviles /s/', 'Compatible con enlaces completos y enlaces cortos de la app de Reddit.'),
                    ('Calidad y recorte', 'Elige la resolución o recorta solo el fragmento que quieras.'),
                ],
                'faqs': [
                    ('¿Los videos de Reddit se descargan con sonido?', 'Sí, fusionamos automáticamente las pistas de video y audio de Reddit en un MP4.'),
                    ('¿Funcionan los enlaces cortos /s/ del móvil?', 'Sí, pega directamente el enlace compartido desde la app de Reddit.'),
                    ('¿Puedo descargar solo el audio?', 'Sí, cambia a la pestaña Audio para bajarlo en MP3, M4A, Opus o FLAC.'),
                ],
            },
            'fr': {
                'title': 'Télécharger Vidéo Reddit (Avec Audio) — HD MP4 · Linkten',
                'desc': 'Téléchargez des vidéos Reddit avec le son fusionné automatiquement en un seul fichier HD MP4.',
                'h1': 'Téléchargeur Reddit.',
                'h1_sub': 'HD MP4 avec audio.',
                'lead': 'Fusionne automatiquement les flux vidéo et audio séparés de Reddit dans un fichier MP4 HD.',
                'highlights': [
                    ('Audio fusionné', 'Fini les vidéos Reddit muettes : image et son réunis en un seul MP4.'),
                    ('Liens mobiles /s/', 'Compatible avec les liens complets et les liens courts de l’app Reddit.'),
                    ('Qualité & découpe', 'Choisissez la résolution ou découpez un extrait précis.'),
                ],
                'faqs': [
                    ('Les vidéos Reddit ont-elles le son ?', 'Oui, Linkten combine automatiquement la piste vidéo et la piste audio en MP4.'),
                    ('Les liens courts /s/ fonctionnent-ils ?', 'Oui, collez simplement le lien copié depuis l’application Reddit.'),
                    ('Puis-je télécharger uniquement le son ?', 'Oui, choisissez l’onglet Audio pour MP3, M4A, Opus ou FLAC.'),
                ],
            },
            'pt': {
                'title': 'Baixar Vídeos do Reddit (Com Áudio) — HD MP4 · Linkten',
                'desc': 'Baixe vídeos do Reddit com áudio mesclado automaticamente em um único arquivo HD MP4.',
                'h1': 'Baixar do Reddit.',
                'h1_sub': 'HD MP4 com áudio.',
                'lead': 'Une automaticamente os fluxos separados de vídeo e áudio do Reddit em um único MP4 HD.',
                'highlights': [
                    ('Áudio mesclado', 'Sem vídeos mudos: imagem e som unidos em um só arquivo MP4.'),
                    ('Links móveis /s/', 'Funciona com links completos e links curtos do app Reddit.'),
                    ('Resolução e corte', 'Escolha a qualidade ou recorte o trecho exato antes de salvar.'),
                ],
                'faqs': [
                    ('Os vídeos do Reddit vêm com som?', 'Sim, o Linkten combina automaticamente vídeo e áudio em um único MP4.'),
                    ('Links curtos /s/ do celular funcionam?', 'Sim, basta colar o link copiado direto do app do Reddit.'),
                    ('Posso baixar apenas o áudio?', 'Sim, selecione a aba Áudio para salvar em MP3, M4A, Opus ou FLAC.'),
                ],
            },
        },
    },
    'soundcloud-muzik-indir': {
        'platform': 'SoundCloud',
        'placeholder': 'https://soundcloud.com/sanatci/parca',
        'short_label': {'tr': 'SoundCloud MP3', 'en': 'SoundCloud MP3', 'de': 'SoundCloud MP3', 'es': 'SoundCloud MP3', 'fr': 'SoundCloud MP3', 'pt': 'SoundCloud MP3'},
        'copy': {
            'tr': {
                'title': 'SoundCloud MP3 & FLAC İndir — Yüksek Kalite · Linkten',
                'desc': 'SoundCloud parçalarını ve remix’leri 320 kbps MP3, M4A, Opus veya FLAC formatında parça kapağıyla birlikte indir.',
                'h1': 'SoundCloud müzik indir.',
                'h1_sub': 'MP3, M4A, Opus & FLAC.',
                'lead': 'SoundCloud parçalarını ve DJ setlerini parça kapağı ve ses seviyesi dengelemesiyle indir.',
                'highlights': [
                    ('320 kbps & kayıpsız seçenek', 'MP3, M4A, Opus veya FLAC çıktısı seç.'),
                    ('Parça kapağı & normalleştirme', 'Kapak görselini göm ve setler arasında ses seviyesini eşitle.'),
                    ('Kırpma desteği', 'Uzun DJ setlerinin sadece istediğin bölümünü kesip kaydet.'),
                ],
                'faqs': [
                    ('SoundCloud parçalarını hangi formatlarda indirebilirim?', 'MP3 (320/192/128 kbps), M4A, Opus ve FLAC formatlarından dilediğini seçebilirsin.'),
                    ('SoundCloud mobil paylaşım linkleri (on.soundcloud.com) çalışır mı?', 'Evet, hem tam soundcloud.com hem de kısa on.soundcloud.com linkleri desteklenir.'),
                    ('Parçanın kapak görseli dosyaya ekleniyor mu?', 'Evet, kapak gömme seçeneği açık olduğunda parça kapağı doğrudan dosyaya işlenir.'),
                    ('Uzun SoundCloud DJ setlerinin sadece bir kısmını indirebilir miyim?', 'Evet. Kırpma aracından başlangıç ve bitiş süresini seçip sadece istediğin bölümü kaydedebilirsin.'),
                    ('Ses yüksekliğini diğer parçalarla eşitleyebilir miyim?', 'Evet, EBU R128 ses normalleştirme seçeneğini açarak dengeli ses seviyesi elde edebilirsin.'),
                ],
            },
            'en': {
                'title': 'SoundCloud to MP3 & FLAC Downloader — HD · Linkten',
                'desc': 'Download SoundCloud tracks and remixes as 320 kbps MP3, M4A, Opus, or FLAC with embedded artwork and loudness normalization.',
                'h1': 'SoundCloud downloader.',
                'h1_sub': 'MP3, M4A, Opus & FLAC.',
                'lead': 'Save SoundCloud tracks and DJ mixes in high-quality audio with cover artwork and optional trimming.',
                'highlights': [
                    ('320 kbps MP3 & FLAC', 'Pick MP3, M4A, Opus, or lossless FLAC output.'),
                    ('Artwork & loudnorm', 'Embed track cover art and normalize loudness across tracks.'),
                    ('Trim long mixes', 'Cut and download just your favorite segment of a long set.'),
                ],
                'faqs': [
                    ('Which audio formats are supported for SoundCloud?', 'You can export SoundCloud tracks as 320/192/128 kbps MP3, M4A, Opus, or FLAC.'),
                    ('Do on.soundcloud.com mobile links work?', 'Yes, both standard soundcloud.com URLs and mobile short links work.'),
                    ('Is the track cover art saved inside the file?', 'Yes, enable cover art embedding to attach the track artwork directly.'),
                    ('Can I trim a long SoundCloud DJ mix?', 'Yes. Pick exact start and end timestamps in the trimmer to download only the segment you want.'),
                    ('Is SoundCloud playlist downloading supported?', 'Yes, public SoundCloud sets and playlists can be queued directly.'),
                ],
            },
            'de': {
                'title': 'SoundCloud zu MP3 & FLAC Downloader — Mit Cover · Linkten',
                'desc': 'Lade SoundCloud-Tracks und Remixe als 320 kbps MP3, M4A, Opus oder FLAC inklusive Cover herunter.',
                'h1': 'SoundCloud Downloader.',
                'h1_sub': 'MP3, M4A, Opus & FLAC.',
                'lead': 'Speichere SoundCloud-Tracks und DJ-Sets in hoher Audioqualität mit Coverbild.',
                'highlights': [
                    ('320 kbps MP3 & FLAC', 'Wähle MP3, M4A, Opus oder verlustfreies FLAC.'),
                    ('Cover & Normalisierung', 'Cover einbetten und Lautheit nach EBU R128 angleichen.'),
                    ('Lange Sets kürzen', 'Schneide gezielt deinen Lieblingsabschnitt aus langen Mixen.'),
                ],
                'faqs': [
                    ('Welche Formate gibt es für SoundCloud?', '320/192/128 kbps MP3, M4A, Opus und FLAC.'),
                    ('Funktionieren on.soundcloud.com Kurzlinks?', 'Ja, sowohl reguläre Links als auch mobile Kurzlinks.'),
                    ('Wird das Cover eingebettet?', 'Ja, das Track-Cover kann direkt in die Audiodatei gespeichert werden.'),
                ],
            },
            'es': {
                'title': 'Descargar de SoundCloud a MP3 y FLAC — Con Portada · Linkten',
                'desc': 'Descarga canciones y remixes de SoundCloud en MP3 320 kbps, M4A, Opus o FLAC con portada incluida.',
                'h1': 'Descargar de SoundCloud.',
                'h1_sub': 'MP3, M4A, Opus y FLAC.',
                'lead': 'Guarda pistas y sesiones de SoundCloud en alta calidad con portada y recorte opcional.',
                'highlights': [
                    ('MP3 320 kbps y FLAC', 'Elige entre MP3, M4A, Opus o FLAC sin pérdida.'),
                    ('Portada y volumen', 'Incrusta la portada y normaliza el nivel de audio.'),
                    ('Recorta sesiones largas', 'Descarga solo el tramo que te gusta de un set largo.'),
                ],
                'faqs': [
                    ('¿Qué formatos admite SoundCloud?', 'MP3 (320/192/128 kbps), M4A, Opus y FLAC.'),
                    ('¿Funcionan los enlaces cortos on.soundcloud.com?', 'Sí, tanto enlaces normales como cortos del móvil.'),
                    ('¿Incluye la portada de la pista?', 'Sí, se incrusta directamente en el archivo de audio.'),
                ],
            },
            'fr': {
                'title': 'Télécharger SoundCloud en MP3 & FLAC · Linkten',
                'desc': 'Téléchargez des titres et remix SoundCloud en MP3 320 kbps, M4A, Opus ou FLAC avec pochette intégrée.',
                'h1': 'Téléchargeur SoundCloud.',
                'h1_sub': 'MP3, M4A, Opus & FLAC.',
                'lead': 'Enregistrez pistes et DJ sets SoundCloud en haute qualité avec pochette et découpe.',
                'highlights': [
                    ('MP3 320 kbps & FLAC', 'Choisissez MP3, M4A, Opus ou FLAC sans perte.'),
                    ('Pochette & normalisation', 'Intégrez la pochette et équilibrez le volume sonore.'),
                    ('Découpe de sets', 'Ne téléchargez que le passage souhaité d’un long mix.'),
                ],
                'faqs': [
                    ('Quels formats sont disponibles pour SoundCloud ?', 'MP3 320/192/128 kbps, M4A, Opus et FLAC.'),
                    ('Les liens courts on.soundcloud.com marchent-ils ?', 'Oui, les liens classiques et mobiles sont pris en charge.'),
                    ('La pochette est-elle incluse ?', 'Oui, l’image du titre est intégrée au fichier audio.'),
                ],
            },
            'pt': {
                'title': 'Baixar do SoundCloud para MP3 e FLAC — Com Capa · Linkten',
                'desc': 'Baixe faixas e remixes do SoundCloud em MP3 320 kbps, M4A, Opus ou FLAC com capa incorporada.',
                'h1': 'Baixar do SoundCloud.',
                'h1_sub': 'MP3, M4A, Opus e FLAC.',
                'lead': 'Salve músicas e DJ sets do SoundCloud em alta qualidade com capa e corte opcional.',
                'highlights': [
                    ('MP3 320 kbps e FLAC', 'Escolha MP3, M4A, Opus ou FLAC sem perdas.'),
                    ('Capa e normalização', 'Incorpore a capa da faixa e equilibre o volume.'),
                    ('Corte sets longos', 'Baixe apenas o trecho favorito de um set longo.'),
                ],
                'faqs': [
                    ('Quais formatos funcionam no SoundCloud?', 'MP3 320/192/128 kbps, M4A, Opus e FLAC.'),
                    ('Links curtos on.soundcloud.com funcionam?', 'Sim, tanto links completos quanto curtos do app.'),
                    ('A capa da faixa vai no arquivo?', 'Sim, a imagem é incorporada diretamente ao áudio.'),
                ],
            },
        },
    },
    'pinterest-indir': {
        'platform': 'Pinterest',
        'placeholder': 'https://www.pinterest.com/pin/...',
        'short_label': {'tr': 'Pinterest Video & Görsel', 'en': 'Pinterest Video & Pins', 'de': 'Pinterest Video & Pins', 'es': 'Pinterest Video y Pins', 'fr': 'Pinterest Vidéo & Pins', 'pt': 'Pinterest Vídeo e Pins'},
        'copy': {
            'tr': {
                'title': 'Pinterest Video & Pin İndir — HD MP4 · Linkten',
                'desc': 'Pinterest video pin’lerini ve kısa pin.it bağlantılarını orijinal HD MP4 kalitesinde hızlıca indir.',
                'h1': 'Pinterest video indir.',
                'h1_sub': 'HD MP4 & pin.it.',
                'lead': 'Pinterest video pin’lerini ve pin.it kısa bağlantılarını reklamsız ve orijinal çözünürlükte kaydet.',
                'highlights': [
                    ('Orijinal HD MP4', 'Video pin’leri bozulmadan en yüksek MP4 çözünürlüğünde iner.'),
                    ('pin.it kısa linkleri', 'Mobil uygulamadan paylaşılan pin.it bağlantıları anında çözülür.'),
                    ('Hızlı & reklamsız', 'Açılır pencere olmadan linki yapıştırıp dosyayı al.'),
                ],
                'faqs': [
                    ('pin.it kısa bağlantıları çalışıyor mu?', 'Evet. Pinterest mobil uygulamasından kopyaladığın pin.it bağlantıları otomatik açılır.'),
                    ('Pinterest videoları hangi formatta iniyor?', 'Tüm telefon ve bilgisayarlarda doğrudan oynayan HD MP4 formatında indirilir.'),
                    ('İstersen videonun sesini ayrı alabilir miyim?', 'Evet, sonuç kartından Ses sekmesini seçip MP3, M4A veya FLAC olarak kaydedebilirsin.'),
                    ('Pinterest video pinlerini kırpıp GIF yapabilir miyim?', 'Evet. Kırpma aracıyla istediğin saniyeleri kesebilir veya 20 saniyeye kadar GIF oluşturabilirsin.'),
                    ('iPhone’da Pinterest videoları galeriye nasıl indirilir?', 'Bağlantıyı Safari’de Linkten’e yapıştırabilir ya da iPhone için Linkten kestirmesiyle doğrudan Fotoğraflar’a kaydedebilirsin.'),
                ],
            },
            'en': {
                'title': 'Pinterest Video & Pin Downloader — HD MP4 · Linkten',
                'desc': 'Download Pinterest video pins and short pin.it links in original HD MP4 quality without pop-ups.',
                'h1': 'Pinterest downloader.',
                'h1_sub': 'HD MP4 & pin.it.',
                'lead': 'Save Pinterest video pins and pin.it short links cleanly in full MP4 resolution.',
                'highlights': [
                    ('Original HD MP4', 'Downloads the crispest available MP4 stream without re-compression.'),
                    ('pin.it short links', 'Automatically resolves mobile pin.it links copied from the Pinterest app.'),
                    ('Clean & fast', 'No pop-ups — paste the pin link, pick quality, and download.'),
                ],
                'faqs': [
                    ('Do short pin.it links work?', 'Yes, links shared from the Pinterest mobile app are resolved automatically.'),
                    ('What format are Pinterest videos saved in?', 'Standard HD MP4 compatible with iPhone, Android, macOS, and Windows.'),
                    ('Can I extract the audio from a Pinterest video pin?', 'Yes, switch to Audio in the result card to download as MP3, M4A, Opus, or FLAC.'),
                    ('Can I trim a Pinterest clip or export as GIF?', 'Yes, open the Trim option to download an exact slice or export a short GIF/WebP.'),
                    ('Is downloading from Pinterest free and ad-free?', 'Yes, paste any public pin URL and download cleanly with zero pop-ups.'),
                ],
            },
            'de': {
                'title': 'Pinterest Video & Pin Downloader — HD MP4 · Linkten',
                'desc': 'Lade Pinterest-Video-Pins und kurze pin.it-Links in originaler HD-MP4-Qualität herunter.',
                'h1': 'Pinterest Downloader.',
                'h1_sub': 'HD MP4 & pin.it.',
                'lead': 'Speichere Pinterest-Videos und pin.it-Links direkt in voller MP4-Auflösung.',
                'highlights': [
                    ('Original HD MP4', 'Höchste verfügbare MP4-Qualität für alle Geräte.'),
                    ('pin.it Kurzlinks', 'Erkennt mobile pin.it-Links aus der Pinterest-App automatisch.'),
                    ('Schnell & sauber', 'Ohne Pop-ups direkt einfügen und herunterladen.'),
                ],
                'faqs': [
                    ('Funktionieren pin.it-Kurzlinks?', 'Ja, aus der Pinterest-App geteilte Links werden sofort aufgelöst.'),
                    ('In welchem Format wird geladen?', 'Standard-HD-MP4 für Smartphone und Desktop.'),
                    ('Kann ich den Ton extra speichern?', 'Ja, im Tab Audio als MP3, M4A, Opus oder FLAC.'),
                ],
            },
            'es': {
                'title': 'Descargar Videos y Pins de Pinterest — HD MP4 · Linkten',
                'desc': 'Descarga videos de Pinterest y enlaces cortos pin.it en calidad HD MP4 original sin ventanas emergentes.',
                'h1': 'Descargar de Pinterest.',
                'h1_sub': 'HD MP4 y pin.it.',
                'lead': 'Guarda video pins de Pinterest y enlaces pin.it en resolución MP4 HD al instante.',
                'highlights': [
                    ('HD MP4 original', 'Descarga la mayor resolución MP4 disponible.'),
                    ('Enlaces cortos pin.it', 'Reconoce automáticamente enlaces compartidos desde la app.'),
                    ('Limpio y rápido', 'Sin anuncios intrusivos: pega el enlace y descarga.'),
                ],
                'faqs': [
                    ('¿Funcionan los enlaces cortos pin.it?', 'Sí, se resuelven automáticamente al pegarlos.'),
                    ('¿En qué formato se guardan los videos?', 'En MP4 HD compatible con todos los dispositivos.'),
                    ('¿Puedo descargar solo el audio?', 'Sí, elige la pestaña Audio para guardarlo en MP3, M4A, Opus o FLAC.'),
                ],
            },
            'fr': {
                'title': 'Télécharger Vidéos & Épingles Pinterest — HD MP4 · Linkten',
                'desc': 'Téléchargez des vidéos Pinterest et liens courts pin.it en qualité HD MP4 d’origine.',
                'h1': 'Téléchargeur Pinterest.',
                'h1_sub': 'HD MP4 & pin.it.',
                'lead': 'Enregistrez vos vidéos Pinterest et liens pin.it en haute définition MP4 sans pop-up.',
                'highlights': [
                    ('HD MP4 d’origine', 'Télécharge le meilleur flux MP4 disponible.'),
                    ('Liens courts pin.it', 'Résout automatiquement les liens copiés depuis l’app Pinterest.'),
                    ('Rapide & propre', 'Collez l’épingle, choisissez la qualité et enregistrez.'),
                ],
                'faqs': [
                    ('Les liens courts pin.it fonctionnent-ils ?', 'Oui, ils sont reconnus et résolus automatiquement.'),
                    ('Quel format est téléchargé ?', 'Du MP4 HD lisible sur iPhone, Android, Mac et PC.'),
                    ('Puis-je extraire le son d’une vidéo Pinterest ?', 'Oui, via l’onglet Audio en MP3, M4A, Opus ou FLAC.'),
                ],
            },
            'pt': {
                'title': 'Baixar Vídeos e Pins do Pinterest — HD MP4 · Linkten',
                'desc': 'Baixe vídeos do Pinterest e links curtos pin.it em qualidade HD MP4 original.',
                'h1': 'Baixar do Pinterest.',
                'h1_sub': 'HD MP4 e pin.it.',
                'lead': 'Salve vídeos do Pinterest e links pin.it em resolução MP4 HD sem anúncios invasivos.',
                'highlights': [
                    ('HD MP4 original', 'Baixa a maior qualidade MP4 disponível sem perda.'),
                    ('Links curtos pin.it', 'Reconhece automaticamente links compartilhados pelo app.'),
                    ('Rápido e limpo', 'Cole o link do pin, escolha a qualidade e baixe.'),
                ],
                'faqs': [
                    ('Links curtos pin.it funcionam?', 'Sim, links copiados do app do Pinterest funcionam direto.'),
                    ('Em qual formato o vídeo é salvo?', 'MP4 HD compatível com celulares e computadores.'),
                    ('Posso baixar só o áudio do vídeo?', 'Sim, basta selecionar a aba Áudio para MP3, M4A, Opus ou FLAC.'),
                ],
            },
        },
    },
    'threads-video-indir': {
        'platform': 'Threads',
        'placeholder': 'https://www.threads.net/@kullanici/post/...',
        'short_label': {'tr': 'Threads Video & Foto', 'en': 'Threads Video & Photos', 'de': 'Threads Video & Fotos', 'es': 'Video y Fotos Threads', 'fr': 'Vidéo & Photos Threads', 'pt': 'Vídeo e Fotos Threads'},
        'copy': {
            'tr': {
                'title': 'Threads Video & Fotoğraf İndir — HD MP4 & ZIP · Linkten',
                'desc': 'Threads (threads.net / threads.com) videolarını HD MP4, çoklu fotoğraf gönderilerini yüksek kaliteli JPG veya tek ZIP olarak reklamsız indir.',
                'h1': 'Threads video indir.',
                'h1_sub': 'HD MP4 & çoklu fotoğraf.',
                'lead': 'Herkese açık Threads gönderilerindeki videoları tam kalitede MP4 indir, fotoğraf albümlerini tek tıkla ZIP olarak kaydet.',
                'highlights': [
                    ('HD MP4 video', 'Threads gönderilerindeki videoları orijinal çözünürlükte ve sesli olarak kaydet.'),
                    ('Çoklu fotoğraf & karusel', 'Tek gönderideki tüm Threads fotoğraflarını orijinal JPG veya tek ZIP paketiyle al.'),
                    ('threads.net & threads.com', 'Mobil uygulamadan paylaşılan tüm Threads bağlantılarını otomatik tanır.'),
                ],
                'faqs': [
                    ('Threads videoları orijinal kalitede ve sesli mi iniyor?', 'Evet. Herkese açık Threads gönderilerindeki videolar en yüksek MP4 çözünürlüğünde ve sesli olarak indirilir.'),
                    ('Threads çoklu fotoğraf (karusel) gönderileri indirebilir miyim?', 'Evet. Gönderide birden fazla fotoğraf varsa tek tek JPG olarak veya hepsini tek ZIP dosyasında indirebilirsin.'),
                    ('Hem threads.net hem threads.com bağlantıları çalışıyor mu?', 'Evet, her iki alan adındaki herkese açık Threads gönderileri desteklenir.'),
                    ('Threads videosunun sadece sesini MP3 olarak alabilir miyim?', 'Evet. Sonuç kartında Ses sekmesine geçip 320 kbps MP3, M4A, Opus veya FLAC indirebilirsin.'),
                    ('iPhone’da Threads videosunu galeriye programsız kaydedebilir miyim?', 'Evet. Safari üzerinden indirebilir ya da iPhone için Linkten kestirmesiyle doğrudan Fotoğraflar’a kaydedebilirsin.'),
                ],
            },
            'en': {
                'title': 'Threads Video & Photo Downloader — HD MP4 & ZIP · Linkten',
                'desc': 'Download Threads (threads.net / threads.com) videos in HD MP4 and multi-photo carousel posts as high-res JPG or ZIP, completely ad-free.',
                'h1': 'Threads video downloader.',
                'h1_sub': 'HD MP4 & photo carousels.',
                'lead': 'Save public Threads videos in full MP4 quality or download multi-photo Threads posts as a clean ZIP archive.',
                'highlights': [
                    ('Original HD MP4', 'Downloads Threads videos in native resolution with full audio.'),
                    ('Multi-photo & ZIP', 'Grab every photo in a Threads carousel individually or as one ZIP file.'),
                    ('threads.net & threads.com', 'Works seamlessly with links copied from the Threads mobile app or web.'),
                ],
                'faqs': [
                    ('Are Threads videos downloaded in HD with audio?', 'Yes. Public Threads videos download in the highest available MP4 quality with original sound.'),
                    ('Can I download multi-photo Threads posts?', 'Yes. All images in a carousel post can be saved as full-resolution JPGs or bundled into a single ZIP.'),
                    ('Do both threads.net and threads.com URLs work?', 'Yes, public post links from both domains are recognized automatically.'),
                    ('Can I extract MP3 audio from a Threads video?', 'Yes. Switch to the Audio tab on the result card to save as 320 kbps MP3, M4A, Opus, or FLAC.'),
                    ('Does it work on iPhone without extra apps?', 'Yes. Download directly in Safari or save to Apple Photos using the Linkten iOS Shortcut.'),
                ],
            },
            'de': {
                'title': 'Threads Video & Foto Downloader — HD MP4 & ZIP · Linkten',
                'desc': 'Lade öffentliche Threads-Videos in HD MP4 und Foto-Karussells als JPG oder ZIP werbefrei herunter.',
                'h1': 'Threads Downloader.',
                'h1_sub': 'HD MP4 & Fotos.',
                'lead': 'Speichere Threads-Videos in voller MP4-Qualität oder mehrere Fotos gebündelt als ZIP.',
                'highlights': [
                    ('Original HD MP4', 'Lädt Threads-Videos in bester verfügbarer Auflösung mit Ton.'),
                    ('Foto-Karussells & ZIP', 'Alle Bilder eines Beitrags einzeln oder als ZIP-Archiv speichern.'),
                    ('threads.net & threads.com', 'Erkennt alle geteilten Links aus der Threads-App automatisch.'),
                ],
                'faqs': [
                    ('Werden Threads-Videos in HD geladen?', 'Ja, öffentliche Videos werden in maximaler MP4-Qualität gespeichert.'),
                    ('Funktionieren mehrere Fotos in einem Post?', 'Ja, als einzelne JPGs oder gebündelt als ZIP.'),
                    ('Kann ich nur den Ton herunterladen?', 'Ja, im Tab Audio als MP3, M4A, Opus oder FLAC.'),
                ],
            },
            'es': {
                'title': 'Descargar Videos y Fotos de Threads — HD MP4 y ZIP · Linkten',
                'desc': 'Descarga videos de Threads en HD MP4 y publicaciones con varias fotos en JPG o ZIP sin anuncios.',
                'h1': 'Descargar de Threads.',
                'h1_sub': 'HD MP4 y fotos.',
                'lead': 'Guarda videos públicos de Threads en MP4 HD o descarga carruseles de fotos en un archivo ZIP.',
                'highlights': [
                    ('HD MP4 original', 'Descarga videos de Threads con calidad y sonido originales.'),
                    ('Carruseles y ZIP', 'Baja todas las fotos de un post en JPG o en un solo ZIP.'),
                    ('threads.net y threads.com', 'Compatible con cualquier enlace público copiado desde la app.'),
                ],
                'faqs': [
                    ('¿Los videos de Threads bajan en HD?', 'Sí, conservamos la mayor calidad MP4 y el audio original.'),
                    ('¿Puedo bajar varias fotos de un post?', 'Sí, individualmente en JPG o todas juntas en ZIP.'),
                    ('¿Puedo extraer solo el audio?', 'Sí, cambia a la pestaña Audio para MP3, M4A, Opus o FLAC.'),
                ],
            },
            'fr': {
                'title': 'Télécharger Vidéos & Photos Threads — HD MP4 & ZIP · Linkten',
                'desc': 'Téléchargez des vidéos Threads en HD MP4 et des carrousels photo en JPG ou ZIP sans publicité.',
                'h1': 'Téléchargeur Threads.',
                'h1_sub': 'HD MP4 & photos.',
                'lead': 'Enregistrez vos vidéos Threads en MP4 HD ou téléchargez des séries de photos en archive ZIP.',
                'highlights': [
                    ('HD MP4 d’origine', 'Conserve la meilleure résolution vidéo et la piste audio.'),
                    ('Photos & ZIP', 'Téléchargez chaque photo en haute qualité ou tout l’album en ZIP.'),
                    ('threads.net & threads.com', 'Reconnaît automatiquement les liens copiés depuis l’application.'),
                ],
                'faqs': [
                    ('Les vidéos Threads sont-elles en HD ?', 'Oui, téléchargées en MP4 HD avec le son d’origine.'),
                    ('Les carrousels photo sont-ils pris en charge ?', 'Oui, en JPG individuel ou en archive ZIP.'),
                    ('Puis-je extraire le son en MP3 ?', 'Oui, via l’onglet Audio en MP3, M4A, Opus ou FLAC.'),
                ],
            },
            'pt': {
                'title': 'Baixar Vídeos e Fotos do Threads — HD MP4 e ZIP · Linkten',
                'desc': 'Baixe vídeos do Threads em HD MP4 e carrosséis de fotos em JPG ou ZIP sem anúncios.',
                'h1': 'Baixar do Threads.',
                'h1_sub': 'HD MP4 e fotos.',
                'lead': 'Salve vídeos públicos do Threads em MP4 HD ou baixe várias fotos em um único arquivo ZIP.',
                'highlights': [
                    ('HD MP4 original', 'Baixa o vídeo do Threads na maior resolução com áudio.'),
                    ('Carrosséis e ZIP', 'Salve cada foto em JPG ou o álbum completo em ZIP.'),
                    ('threads.net e threads.com', 'Reconhece automaticamente links copiados do app Threads.'),
                ],
                'faqs': [
                    ('Os vídeos do Threads vêm em HD?', 'Sim, na melhor resolução MP4 disponível com som original.'),
                    ('Funciona com várias fotos no mesmo post?', 'Sim, baixe individualmente ou todas juntas em ZIP.'),
                    ('Posso baixar só o áudio?', 'Sim, basta selecionar a aba Áudio para MP3, M4A, Opus ou FLAC.'),
                ],
            },
        },
    },
    'bluesky-video-indir': {
        'platform': 'Bluesky',
        'placeholder': 'https://bsky.app/profile/.../post/...',
        'short_label': {'tr': 'Bluesky Video', 'en': 'Bluesky Video', 'de': 'Bluesky Video', 'es': 'Video Bluesky', 'fr': 'Vidéo Bluesky', 'pt': 'Vídeo Bluesky'},
        'copy': {
            'tr': {
                'title': 'Bluesky (bsky.app) Video & GIF İndir — HD MP4 · Linkten',
                'desc': 'Bluesky (bsky.app) gönderilerindeki videoları ve klipleri reklamsız, sesli HD MP4 veya GIF olarak saniyeler içinde indir.',
                'h1': 'Bluesky video indir.',
                'h1_sub': 'bsky.app HD MP4 & ses.',
                'lead': 'Bluesky (bsky.app) gönderi bağlantısını yapıştır; videoyu orijinal kalitede MP4 indir, kırp veya sesini MP3 al.',
                'highlights': [
                    ('Orijinal HD MP4', 'Bluesky videolarını tüm cihazlarla uyumlu sesli MP4 olarak indir.'),
                    ('Görsel kırpma & GIF', 'Gönderideki videonun sadece istediğin saniyelerini kırp ya da GIF yap.'),
                    ('Reklamsız & hızlı', 'bsky.app bağlantısını yapıştır, beklemeden dosyanı al.'),
                ],
                'faqs': [
                    ('Bluesky (bsky.app) videoları hangi formatta iniyor?', 'Videolar iPhone, Android, Windows ve macOS üzerinde sorunsuz oynayan standart HD MP4 formatında indirilir.'),
                    ('Bluesky videosunun sadece belirli bir kısmını kırpabilir miyim?', 'Evet. Sonuç kartındaki Kırp bölümünden başlangıç ve bitiş saniyelerini seçip sadece o kesiti indirebilirsin.'),
                    ('Bluesky gönderisindeki videodan GIF veya WebP çıkartması yapabilir miyim?', 'Evet, 20 saniyeye kadar kırptığın aralığı doğrudan GIF veya WhatsApp WebP çıkartması olarak kaydedebilirsin.'),
                    ('Bluesky videosunun sesini MP3 olarak indirebilir miyim?', 'Evet. Ses sekmesine geçerek 320 kbps MP3, M4A, Opus veya FLAC alabilirsin.'),
                    ('İndirmek için Bluesky hesabıyla giriş yapmak gerekiyor mu?', 'Hayır. Herkese açık tüm bsky.app video gönderilerini giriş yapmadan ve reklamsız indirebilirsin.'),
                ],
            },
            'en': {
                'title': 'Bluesky (bsky.app) Video Downloader — HD MP4 & GIF · Linkten',
                'desc': 'Download Bluesky (bsky.app) videos cleanly in HD MP4 with audio, trim clips, export GIFs, or extract MP3 audio — 100% ad-free.',
                'h1': 'Bluesky video downloader.',
                'h1_sub': 'bsky.app HD MP4 & audio.',
                'lead': 'Paste any public bsky.app post link to download native HD MP4 videos, trim clips, or extract clean audio.',
                'highlights': [
                    ('Native HD MP4', 'Saves Bluesky videos in universally playable MP4 with full sound.'),
                    ('Clip trim & GIF export', 'Cut exact seconds or turn any Bluesky clip into a GIF or WebP sticker.'),
                    ('Zero pop-ups', 'Clean, fast downloads directly in your browser, Chrome extension, or iPhone.'),
                ],
                'faqs': [
                    ('What format are Bluesky videos saved in?', 'Videos download as standard HD MP4 files ready for iPhone, Android, macOS, and Windows.'),
                    ('Can I trim a Bluesky video before saving?', 'Yes. Open the Trim panel on the result card to cut exact start and end timestamps.'),
                    ('Can I convert a Bluesky video into a GIF?', 'Yes, select up to 20 seconds in the trimmer to export a GIF or animated WebP sticker.'),
                    ('Can I download just the audio from a Bluesky post?', 'Yes. Switch to the Audio tab for 320 kbps MP3, M4A, Opus, or FLAC.'),
                    ('Do I need to sign in to Bluesky?', 'No. Public bsky.app posts download directly without logging in or seeing ads.'),
                ],
            },
            'de': {
                'title': 'Bluesky (bsky.app) Video Downloader — HD MP4 · Linkten',
                'desc': 'Lade Bluesky-Videos (bsky.app) werbefrei als HD MP4 mit Ton, als GIF oder als MP3 herunter.',
                'h1': 'Bluesky Downloader.',
                'h1_sub': 'bsky.app HD MP4.',
                'lead': 'Füge einen öffentlichen bsky.app-Link ein und lade Videos direkt als HD MP4 oder MP3.',
                'highlights': [
                    ('HD MP4 mit Ton', 'Kompatible MP4-Dateien für alle Smartphones und Desktops.'),
                    ('Zuschnitt & GIF', 'Wähle gezielt Sekunden aus oder exportiere als GIF/WebP.'),
                    ('Ohne Werbung', 'Direkt im Browser oder über den iOS-Kurzbefehl speichern.'),
                ],
                'faqs': [
                    ('In welchem Format werden Bluesky-Videos geladen?', 'Als Standard-HD-MP4 mit Ton.'),
                    ('Kann ich das Video zuschneiden?', 'Ja, direkt über die Zuschneiden-Funktion.'),
                    ('Kann ich nur das Audio speichern?', 'Ja, im Tab Audio als MP3, M4A, Opus oder FLAC.'),
                ],
            },
            'es': {
                'title': 'Descargar Videos de Bluesky (bsky.app) — HD MP4 · Linkten',
                'desc': 'Descarga videos de Bluesky (bsky.app) en HD MP4 con sonido, recorta clips o extrae MP3 sin anuncios.',
                'h1': 'Descargar de Bluesky.',
                'h1_sub': 'bsky.app HD MP4.',
                'lead': 'Pega cualquier publicación pública de bsky.app para bajar el video en MP4 HD o extraer el audio.',
                'highlights': [
                    ('HD MP4 con audio', 'Listo para reproducir en iPhone, Android y ordenador.'),
                    ('Recorte y GIF', 'Recorta segundos exactos o exporta un GIF/WebP de hasta 20 s.'),
                    ('Sin anuncios', 'Rápido, limpio y sin ventanas emergentes.'),
                ],
                'faqs': [
                    ('¿En qué formato se descargan los videos de Bluesky?', 'En MP4 HD compatible con todos los dispositivos.'),
                    ('¿Puedo recortar el video?', 'Sí, usando la herramienta de recorte antes de descargar.'),
                    ('¿Puedo bajar solo el audio?', 'Sí, en la pestaña Audio en MP3, M4A, Opus o FLAC.'),
                ],
            },
            'fr': {
                'title': 'Télécharger Vidéo Bluesky (bsky.app) — HD MP4 · Linkten',
                'desc': 'Téléchargez des vidéos Bluesky (bsky.app) en HD MP4 avec le son, découpez un extrait ou exportez en MP3 sans pub.',
                'h1': 'Téléchargeur Bluesky.',
                'h1_sub': 'bsky.app HD MP4.',
                'lead': 'Collez un lien public bsky.app pour enregistrer la vidéo en MP4 HD ou extraire la piste audio.',
                'highlights': [
                    ('HD MP4 avec son', 'Compatible iPhone, Android, Mac et Windows.'),
                    ('Découpe & GIF', 'Ne gardez que l’extrait voulu ou créez un GIF/WebP.'),
                    ('Sans publicité', 'Téléchargement propre et rapide dans le navigateur.'),
                ],
                'faqs': [
                    ('Quel format est téléchargé pour Bluesky ?', 'Du MP4 HD standard avec audio.'),
                    ('Puis-je découper la vidéo ?', 'Oui, grâce à l’outil Découper intégré.'),
                    ('Puis-je récupérer uniquement le son ?', 'Oui, en MP3, M4A, Opus ou FLAC depuis l’onglet Audio.'),
                ],
            },
            'pt': {
                'title': 'Baixar Vídeo do Bluesky (bsky.app) — HD MP4 · Linkten',
                'desc': 'Baixe vídeos do Bluesky (bsky.app) em HD MP4 com áudio, corte trechos ou salve em MP3 sem anúncios.',
                'h1': 'Baixar do Bluesky.',
                'h1_sub': 'bsky.app HD MP4.',
                'lead': 'Cole qualquer link público do bsky.app para salvar o vídeo em MP4 HD ou extrair o som.',
                'highlights': [
                    ('HD MP4 com som', 'Pronto para iPhone, Android e computador.'),
                    ('Corte e GIF', 'Recorte os segundos exatos ou gere um GIF/WebP.'),
                    ('Sem anúncios', 'Download direto, rápido e sem pop-ups.'),
                ],
                'faqs': [
                    ('Em qual formato o vídeo do Bluesky é salvo?', 'MP4 HD compatível com todos os dispositivos.'),
                    ('Posso cortar um trecho?', 'Sim, ajuste início e fim antes de baixar.'),
                    ('Posso baixar apenas o áudio?', 'Sim, pela aba Áudio em MP3, M4A, Opus ou FLAC.'),
                ],
            },
        },
    },
    'twitch-klip-indir': {
        'platform': 'Twitch',
        'placeholder': 'https://clips.twitch.tv/...',
        'short_label': {'tr': 'Twitch Klip & VOD', 'en': 'Twitch Clips & VODs', 'de': 'Twitch Clips & VODs', 'es': 'Clips y VODs Twitch', 'fr': 'Clips & VODs Twitch', 'pt': 'Clipes e VODs Twitch'},
        'copy': {
            'tr': {
                'title': 'Twitch Klip & VOD İndir — 1080p 60fps MP4 · Linkten',
                'desc': 'Twitch kliplerini (clips.twitch.tv) ve yayın tekrarlarını (VOD) 1080p 60fps MP4 olarak indir. Kırpma, GIF ve MP3 ses ayırma dahil.',
                'h1': 'Twitch klip indir.',
                'h1_sub': '1080p 60fps klipler & VOD.',
                'lead': 'Twitch klip ve yayın tekrar bağlantılarını yapıştır; 1080p 60fps MP4 indir veya uzun VOD yayınından istediğin anı kırp.',
                'highlights': [
                    ('1080p 60fps kaynak', 'Oyun kliplerini akıcı 60fps ve orijinal ses kalitesiyle MP4 kaydet.'),
                    ('VOD kırpma desteği', 'Uzun yayın tekrarının tamamını indirmeden sadece seçtiğin aralığı kes.'),
                    ('clips.twitch.tv & kanal linki', 'Hem kısa clips.twitch.tv hem de twitch.tv/kanal/clip/... linkleri çalışır.'),
                ],
                'faqs': [
                    ('Twitch klipleri 1080p 60fps olarak iniyor mu?', 'Evet. Klibin sunduğu en yüksek kaynak çözünürlük (1080p60, 720p60 vb.) doğrudan seçilebilir.'),
                    ('Uzun Twitch yayın tekrarlarından (VOD) sadece bir sahne indirebilir miyim?', 'Evet. VOD bağlantısını yapıştırıp Kırp seçeneğiyle sadece istediğin saniye aralığını indirebilirsin.'),
                    ('Hem clips.twitch.tv hem twitch.tv/kanal/clip/... bağlantıları çalışır mı?', 'Evet, iki klip bağlantı biçimi ve herkese açık VOD linkleri otomatik tanınır.'),
                    ('Twitch klibinden GIF veya ses dosyası oluşturabilir miyim?', 'Evet. Kırpma aracında GIF/WebP çıktısı alabilir veya Ses sekmesinden MP3 indirebilirsin.'),
                    ('Klip indirmek için Twitch hesabına giriş yapmak şart mı?', 'Hayır, herkese açık Twitch kliplerini ve VOD’larını reklamsız ve hesapsız indirebilirsin.'),
                ],
            },
            'en': {
                'title': 'Twitch Clip & VOD Downloader — 1080p 60fps MP4 · Linkten',
                'desc': 'Download Twitch clips (clips.twitch.tv) and VOD highlights in 1080p 60fps MP4 with exact clip trimming, GIF export, and MP3 audio.',
                'h1': 'Twitch clip downloader.',
                'h1_sub': '1080p 60fps clips & VODs.',
                'lead': 'Save Twitch clips in smooth 1080p 60fps MP4 or trim exact highlight moments out of public Twitch VODs.',
                'highlights': [
                    ('1080p 60fps source', 'Preserves smooth 60fps gameplay quality and original stream audio.'),
                    ('Trim VOD highlights', 'Cut and download just the exact moment from a Twitch VOD.'),
                    ('All Twitch clip URLs', 'Supports clips.twitch.tv, channel clip links, and public VODs.'),
                ],
                'faqs': [
                    ('Can I download Twitch clips in 1080p 60fps?', 'Yes. Choose the highest source resolution available (1080p60, 720p60, etc.) directly in the result card.'),
                    ('Can I cut a short segment from a Twitch VOD?', 'Yes. Paste a public VOD URL and use the visual trimmer to save only the exact timestamps you need.'),
                    ('Do both clips.twitch.tv and twitch.tv/channel/clip links work?', 'Yes, both clip URL formats and public VOD URLs are recognized automatically.'),
                    ('Can I export a Twitch clip as a GIF or MP3?', 'Yes. Create a GIF/WebP sticker up to 20 seconds or switch to Audio for 320 kbps MP3.'),
                    ('Is Linkten free and ad-free for Twitch downloads?', 'Yes, download public Twitch clips cleanly without pop-ups or redirects.'),
                ],
            },
            'de': {
                'title': 'Twitch Clip & VOD Downloader — 1080p 60fps MP4 · Linkten',
                'desc': 'Lade Twitch-Clips und VOD-Ausschnitte in 1080p 60fps MP4 inklusive Zuschnitt und GIF-Export herunter.',
                'h1': 'Twitch Clip Downloader.',
                'h1_sub': '1080p 60fps & VODs.',
                'lead': 'Speichere Twitch-Clips flüssig in 1080p 60fps MP4 oder schneide Highlights aus VODs.',
                'highlights': [
                    ('1080p 60fps Quelle', 'Bewahrt volle 60fps-Bildrate und Originalton.'),
                    ('VOD-Zuschnitt', 'Lade gezielt deinen Wunsch-Ausschnitt aus einem VOD.'),
                    ('Alle Clip-Links', 'Unterstützt clips.twitch.tv und Kanal-Clip-URLs.'),
                ],
                'faqs': [
                    ('Werden Twitch-Clips in 1080p 60fps geladen?', 'Ja, die höchste verfügbare Quelle lässt sich direkt wählen.'),
                    ('Kann ich einen Teil eines VODs herausschneiden?', 'Ja, mit der Zuschneiden-Funktion im Ergebnisfenster.'),
                    ('Kann ich Clips als GIF oder MP3 speichern?', 'Ja, bis 20 s als GIF/WebP oder als MP3 im Audio-Tab.'),
                ],
            },
            'es': {
                'title': 'Descargar Clips y VODs de Twitch — 1080p 60fps MP4 · Linkten',
                'desc': 'Descarga clips de Twitch (clips.twitch.tv) y fragmentos de VOD en 1080p 60fps MP4 con recorte y GIF.',
                'h1': 'Descargar clips de Twitch.',
                'h1_sub': '1080p 60fps y VODs.',
                'lead': 'Guarda clips de Twitch en 1080p 60fps MP4 o recorta momentos exactos de un VOD público.',
                'highlights': [
                    ('Calidad 1080p 60fps', 'Conserva la fluidez de 60fps y el audio original.'),
                    ('Recorte de VODs', 'Descarga solo el fragmento exacto que quieres guardar.'),
                    ('Todos los enlaces', 'Compatible con clips.twitch.tv y enlaces de canal.'),
                ],
                'faqs': [
                    ('¿Los clips de Twitch bajan en 1080p 60fps?', 'Sí, puedes elegir la resolución fuente más alta disponible.'),
                    ('¿Puedo recortar una parte de un VOD?', 'Sí, pega el VOD y ajusta inicio y fin con Recortar.'),
                    ('¿Puedo exportarlo como GIF o MP3?', 'Sí, crea un GIF/WebP de hasta 20 s o baja el audio en MP3.'),
                ],
            },
            'fr': {
                'title': 'Télécharger Clips & VODs Twitch — 1080p 60fps MP4 · Linkten',
                'desc': 'Téléchargez des clips Twitch et extraits de VOD en 1080p 60fps MP4 avec découpe et export GIF.',
                'h1': 'Téléchargeur Twitch.',
                'h1_sub': 'Clips 1080p 60fps & VOD.',
                'lead': 'Enregistrez vos clips Twitch en 1080p 60fps MP4 ou découpez un moment précis dans une VOD.',
                'highlights': [
                    ('Source 1080p 60fps', 'Préserve la fluidité 60fps et le son d’origine.'),
                    ('Découpe de VOD', 'Ne téléchargez que l’extrait exact qui vous intéresse.'),
                    ('Tous les liens', 'Prend en charge clips.twitch.tv et les liens de chaîne.'),
                ],
                'faqs': [
                    ('Les clips Twitch sont-ils en 1080p 60fps ?', 'Oui, vous pouvez choisir la qualité source la plus élevée.'),
                    ('Puis-je découper un extrait d’une VOD ?', 'Oui, utilisez l’outil Découper avant de lancer le téléchargement.'),
                    ('Puis-je exporter en GIF ou MP3 ?', 'Oui, en GIF/WebP jusqu’à 20 s ou en MP3 depuis l’onglet Audio.'),
                ],
            },
            'pt': {
                'title': 'Baixar Clipes e VODs da Twitch — 1080p 60fps MP4 · Linkten',
                'desc': 'Baixe clipes da Twitch e trechos de VOD em 1080p 60fps MP4 com corte de vídeo, GIF e MP3.',
                'h1': 'Baixar clipes da Twitch.',
                'h1_sub': '1080p 60fps e VODs.',
                'lead': 'Salve clipes da Twitch em 1080p 60fps MP4 ou recorte o momento exato de uma VOD pública.',
                'highlights': [
                    ('Fonte 1080p 60fps', 'Mantém a fluidez de 60fps e o áudio original da live.'),
                    ('Corte em VODs', 'Baixe apenas o trecho exato sem baixar a transmissão inteira.'),
                    ('Todos os links', 'Suporta clips.twitch.tv e links diretos do canal.'),
                ],
                'faqs': [
                    ('Os clipes da Twitch baixam em 1080p 60fps?', 'Sim, selecione a maior resolução original disponível.'),
                    ('Posso cortar um momento de uma VOD?', 'Sim, cole a VOD pública e escolha o trecho com Cortar.'),
                    ('Posso salvar como GIF ou MP3?', 'Sim, exporte GIF/WebP de até 20 s ou extraia MP3 na aba Áudio.'),
                ],
            },
        },
    },
    'vimeo-video-indir': {
        'platform': 'Vimeo',
        'placeholder': 'https://vimeo.com/...',
        'short_label': {'tr': 'Vimeo HD MP4', 'en': 'Vimeo HD MP4', 'de': 'Vimeo HD MP4', 'es': 'Vimeo HD MP4', 'fr': 'Vimeo HD MP4', 'pt': 'Vimeo HD MP4'},
        'copy': {
            'tr': {
                'title': 'Vimeo Video İndir — 4K, 1080p HD MP4 & Ses · Linkten',
                'desc': 'Herkese açık Vimeo videolarını 4K, 1080p veya 720p MP4 olarak reklamsız indir. Altyazı, görsel kırpma ve MP3/FLAC ses ayırma desteği.',
                'h1': 'Vimeo video indir.',
                'h1_sub': '4K, 1080p MP4 & ses.',
                'lead': 'Vimeo bağlantılarını yüksek çözünürlüklü MP4 indir, altyazısını al veya istediğin bölümü kırparak kaydet.',
                'highlights': [
                    ('4K & 1080p kalite', 'Vimeo’nun sunduğu yüksek bit hızındaki 4K, 1440p, 1080p ve 720p seçeneklerini gör.'),
                    ('Kırpma & altyazı', 'Videonun sadece seçtiğin aralığını indir ya da mevcut SRT/VTT altyazılarını ekle.'),
                    ('Kayıpsız ses ayırma', 'Vimeo videosundaki sesi 320 kbps MP3, M4A veya FLAC olarak kaydet.'),
                ],
                'faqs': [
                    ('Vimeo videoları hangi çözünürlüklerde indirilebilir?', 'Videonun sunduğu 360p, 720p, 1080p, 1440p ve 4K (2160p) MP4 seçeneklerini doğrudan seçebilirsin.'),
                    ('Vimeo videolarını reklamsız ve programsız indirebilir miyim?', 'Evet, herkese açık tüm Vimeo bağlantıları tarayıcında ekstra eklenti veya yazılım kurmadan iner.'),
                    ('Vimeo videosunun sadece belirli bir bölümünü kesebilir miyim?', 'Evet, sonuç kartındaki Kırp bölümünden başlangıç ve bitiş saniyesini belirleyip yalnızca o kısmı indirebilirsin.'),
                    ('Vimeo videosundan ses veya altyazı ayrı alınabiliyor mu?', 'Evet. Ses sekmesinden MP3/M4A/FLAC, altyazı mevcutsa SRT/VTT altyazı çıktısı alabilirsin.'),
                    ('Şifre korumalı veya özel Vimeo videoları indirilebilir mi?', 'Hayır, Linkten yalnızca herkese açık veya erişime açık bağlantıları destekler.'),
                ],
            },
            'en': {
                'title': 'Vimeo Video Downloader — 4K, 1080p HD MP4 & Audio · Linkten',
                'desc': 'Download public Vimeo videos in 4K, 1080p, or 720p MP4 without ads. Includes visual clip trimming, subtitles, and MP3/FLAC audio extraction.',
                'h1': 'Vimeo video downloader.',
                'h1_sub': '4K, 1080p MP4 & audio.',
                'lead': 'Save public Vimeo videos in crisp native MP4 resolution, grab subtitles, or trim the exact clip you need.',
                'highlights': [
                    ('4K & 1080p quality', 'Pick high-bitrate 4K, 1440p, 1080p, or 720p MP4 with size estimates.'),
                    ('Trim & subtitles', 'Download only the exact clip range or include SRT/VTT captions.'),
                    ('Clean audio export', 'Extract Vimeo soundtracks as 320 kbps MP3, M4A, Opus, or FLAC.'),
                ],
                'faqs': [
                    ('Which resolutions are supported for Vimeo downloads?', 'Choose any available resolution from 360p and 720p up to 1080p, 1440p, and 4K MP4.'),
                    ('Can I download Vimeo videos without installing software?', 'Yes. Public Vimeo links download straight in your browser with zero pop-ups.'),
                    ('Can I trim a Vimeo video before downloading?', 'Yes, set start and end times in the Trim tool to save only the segment you need.'),
                    ('Can I extract audio or subtitles from a Vimeo video?', 'Yes. Use the Audio tab for MP3/FLAC/M4A or grab available SRT/VTT subtitles.'),
                    ('Does it support password-protected private Vimeo videos?', 'No, Linkten only processes publicly accessible Vimeo videos.'),
                ],
            },
            'de': {
                'title': 'Vimeo Video Downloader — 4K, 1080p HD MP4 · Linkten',
                'desc': 'Lade öffentliche Vimeo-Videos in 4K, 1080p oder 720p MP4 mit Zuschnitt, Untertiteln und Audio-Export herunter.',
                'h1': 'Vimeo Downloader.',
                'h1_sub': '4K & 1080p MP4.',
                'lead': 'Speichere öffentliche Vimeo-Videos in hoher MP4-Qualität oder extrahiere den Ton.',
                'highlights': [
                    ('4K & 1080p MP4', 'Wähle die gewünschte Auflösung inklusive Dateigröße.'),
                    ('Zuschnitt & Untertitel', 'Ausschnitt festlegen oder SRT/VTT-Untertitel mitladen.'),
                    ('Audio-Export', 'Tonspur als MP3, M4A, Opus oder FLAC speichern.'),
                ],
                'faqs': [
                    ('Welche Auflösungen unterstützt Vimeo?', 'Alle verfügbaren Stufen bis 1080p, 1440p und 4K MP4.'),
                    ('Kann ich das Video zuschneiden?', 'Ja, direkt über die Zuschneiden-Funktion.'),
                    ('Funktionieren passwortgeschützte Videos?', 'Nein, nur öffentlich zugängliche Vimeo-Videos.'),
                ],
            },
            'es': {
                'title': 'Descargar Videos de Vimeo — 4K, 1080p HD MP4 · Linkten',
                'desc': 'Descarga videos públicos de Vimeo en 4K, 1080p o 720p MP4 con recorte visual, subtítulos y audio MP3.',
                'h1': 'Descargar de Vimeo.',
                'h1_sub': '4K y 1080p MP4.',
                'lead': 'Guarda videos públicos de Vimeo en MP4 de alta calidad, recorta fragmentos o extrae el audio.',
                'highlights': [
                    ('Calidad 4K y 1080p', 'Elige entre 4K, 1440p, 1080p o 720p MP4.'),
                    ('Recorte y subtítulos', 'Descarga solo el tramo que necesitas o añade subtítulos SRT/VTT.'),
                    ('Audio limpio', 'Exporta el sonido en MP3 320 kbps, M4A, Opus o FLAC.'),
                ],
                'faqs': [
                    ('¿Qué calidades admite Vimeo?', 'Desde 360p y 720p hasta 1080p, 1440p y 4K MP4 según el video.'),
                    ('¿Puedo recortar el video antes de bajarlo?', 'Sí, ajusta el inicio y el fin con la opción Recortar.'),
                    ('¿Funciona con videos privados con contraseña?', 'No, solo se admiten videos públicos de Vimeo.'),
                ],
            },
            'fr': {
                'title': 'Télécharger Vidéo Vimeo — 4K, 1080p HD MP4 · Linkten',
                'desc': 'Téléchargez des vidéos Vimeo publiques en 4K, 1080p ou 720p MP4 avec découpe, sous-titres et audio MP3.',
                'h1': 'Téléchargeur Vimeo.',
                'h1_sub': '4K & 1080p MP4.',
                'lead': 'Enregistrez des vidéos Vimeo publiques en haute définition MP4 ou extrayez la piste audio.',
                'highlights': [
                    ('4K & 1080p MP4', 'Choisissez la résolution souhaitée avec estimation de taille.'),
                    ('Découpe & sous-titres', 'Gardez uniquement un extrait ou récupérez les sous-titres SRT/VTT.'),
                    ('Export audio', 'Enregistrez le son en MP3, M4A, Opus ou FLAC.'),
                ],
                'faqs': [
                    ('Quelles résolutions Vimeo sont disponibles ?', 'Toutes les qualités publiques jusqu’au 1080p, 1440p et 4K MP4.'),
                    ('Puis-je découper la vidéo ?', 'Oui, avec l’outil Découper avant le téléchargement.'),
                    ('Les vidéos privées protégées par mot de passe fonctionnent-elles ?', 'Non, uniquement les vidéos Vimeo publiques.'),
                ],
            },
            'pt': {
                'title': 'Baixar Vídeo do Vimeo — 4K, 1080p HD MP4 · Linkten',
                'desc': 'Baixe vídeos públicos do Vimeo em 4K, 1080p ou 720p MP4 com corte visual, legendas e áudio MP3.',
                'h1': 'Baixar do Vimeo.',
                'h1_sub': '4K e 1080p MP4.',
                'lead': 'Salve vídeos públicos do Vimeo em MP4 de alta resolução, corte trechos ou extraia o áudio.',
                'highlights': [
                    ('Qualidade 4K e 1080p', 'Escolha 4K, 1440p, 1080p ou 720p MP4 com tamanho estimado.'),
                    ('Corte e legendas', 'Salve apenas o trecho desejado ou inclua legendas SRT/VTT.'),
                    ('Extração de áudio', 'Baixe o som em MP3 320 kbps, M4A, Opus ou FLAC.'),
                ],
                'faqs': [
                    ('Quais resoluções do Vimeo são suportadas?', 'De 360p e 720p até 1080p, 1440p e 4K MP4 conforme disponível.'),
                    ('Posso cortar um trecho antes de baixar?', 'Sim, ajuste os segundos exatos na opção Cortar.'),
                    ('Funciona com vídeos privados com senha?', 'Não, apenas vídeos públicos do Vimeo são suportados.'),
                ],
            },
        },
    },
    'iphone-video-indir': {
        'platform': 'iPhone & iOS',
        'placeholder': 'https://www.instagram.com/reel/...',
        'short_label': {'tr': 'iPhone Video Kestirmesi', 'en': 'iPhone iOS Shortcut', 'de': 'iPhone Kurzbefehl', 'es': 'Atajo de iPhone', 'fr': 'Raccourci iPhone', 'pt': 'Atalho para iPhone'},
        'copy': {
            'tr': {
                'title': 'iPhone Video İndirme Kestirmesi — Galeriye Kaydet · Linkten',
                'desc': 'iPhone’da reklamsız ve uygulamasız video indir. Instagram Reels, TikTok, YouTube ve X videolarını iOS Kestirme ile doğrudan Fotoğraflar’a kaydet.',
                'h1': 'iPhone video indir.',
                'h1_sub': 'Paylaş menüsünden Fotoğraflar’a.',
                'lead': 'Safari’den doğrudan indir ya da iPhone için Linkten kestirmesini kur; Instagram, TikTok, YouTube ve X videoları tek dokunuşta Fotoğraflar galerine insin.',
                'highlights': [
                    ('Doğrudan Fotoğraflar’a kayıt', 'Dosyalar uygulamasıyla uğraşmadan iOS uyumlu H.264/AAC MP4 olarak Fotoğraflar’a kaydeder.'),
                    ('Paylaş menüsünde 1 dokunuş', 'Instagram, TikTok, X veya YouTube’da Paylaş → Linkten’e dokun; uygulama değiştirmeden insin.'),
                    ('Reklamsız & App Store gerektirmez', 'Ücretsiz hesapla API anahtarını bağla; pop-up ve şüpheli uygulama olmadan kullan.'),
                ],
                'faqs': [
                    ('iPhone’da Instagram Reels ve TikTok videolarını galeriye nasıl indiririm?', 'İki yol var: Bağlantıyı Safari’de Linkten’e yapıştırıp indirebilir ya da ücretsiz hesapla Ayarlar → Bağlantılar bölümünden "iPhone için Linkten" kestirmesini kurup Paylaş menüsünden tek dokunuşta Fotoğraflar’a kaydedebilirsin.'),
                    ('İndirilen videolar iPhone Fotoğraflar uygulamasında sesli açılır mı?', 'Evet. Linkten videoları iOS’un yerel olarak desteklediği MP4/AAC formatında hazırlar; siyah ekran veya sessiz oynatma sorunu yaşanmaz.'),
                    ('iPhone’da YouTube veya Spotify’dan MP3 şarkı indirebilir miyim?', 'Evet. Kestirme ya da Safari üzerinden 320 kbps MP3, M4A veya FLAC indirip Dosyalar uygulamasına kaydedebilirsin.'),
                    ('Çoklu Instagram veya TikTok fotoğraf gönderilerini iPhone’a indirebilir miyim?', 'Evet. Çoklu fotoğraf gönderileri iPhone Fotoğraflar’a ayrı ayrı kaydedilebilir veya ZIP olarak indirilebilir.'),
                    ('iOS Kestirmesi güvenli mi ve ücretli mi?', 'Kestirme tamamen ücretsizdir ve yalnızca kendi hesabına özel API anahtarıyla çalışır; istediğin zaman Ayarlar ekranından anahtarı iptal edebilirsin.'),
                ],
            },
            'en': {
                'title': 'iPhone Video Downloader & iOS Shortcut · Linkten',
                'desc': 'Download Instagram Reels, TikTok, YouTube, and X videos straight to iPhone Photos without pop-ups. Works in Safari or the Linkten iOS Shortcut.',
                'h1': 'iPhone video downloader.',
                'h1_sub': 'Straight to Apple Photos.',
                'lead': 'Download cleanly in Safari or install Linkten for iPhone to save Reels, TikToks, YouTube clips, and X videos straight to Photos from the iOS Share Sheet.',
                'highlights': [
                    ('Saves directly to Photos', 'Outputs native iOS-compatible MP4/AAC files that play smoothly in Apple Photos.'),
                    ('One-tap iOS Share Sheet', 'Tap Share → Linkten inside Instagram, TikTok, YouTube, or X without leaving the app.'),
                    ('Ad-free & no App Store bloat', 'Connect your free account API key once and download cleanly with zero pop-ups.'),
                ],
                'faqs': [
                    ('How do I save Instagram Reels or TikTok videos to iPhone Photos?', 'Either paste the link in Safari on Linkten or install the Linkten iOS Shortcut from Settings → Connections to save directly to Photos from the Share Sheet.'),
                    ('Do downloaded videos play with audio on iPhone?', 'Yes. Linkten prepares native iOS-compatible MP4 video and AAC audio so every clip plays properly in Apple Photos.'),
                    ('Can I download MP3 or FLAC music on iPhone?', 'Yes. Export 320 kbps MP3, M4A, or lossless FLAC right to the Apple Files app.'),
                    ('Does it support multi-photo Instagram and TikTok posts on iPhone?', 'Yes. Photo carousels can be saved cleanly to your device or downloaded as a ZIP archive.'),
                    ('Is the Linkten iOS Shortcut free and safe?', 'Yes, it is free with a Linkten account and uses a revocable personal API key managed in your Settings.'),
                ],
            },
            'de': {
                'title': 'iPhone Video Downloader & iOS Kurzbefehl · Linkten',
                'desc': 'Lade Instagram Reels, TikTok, YouTube und X Videos werbefrei über Safari oder den iOS-Kurzbefehl direkt in iPhone Fotos.',
                'h1': 'iPhone Video Downloader.',
                'h1_sub': 'Direkt in Apple Fotos.',
                'lead': 'Speichere Videos über Safari oder den Linkten iOS-Kurzbefehl direkt aus dem Teilen-Menü in Fotos.',
                'highlights': [
                    ('Direkt in Fotos', 'iOS-kompatibles MP4 mit Ton ohne Umwege.'),
                    ('Teilen-Menü', 'Ein Tipp auf Teilen → Linkten in jeder App.'),
                    ('Ohne Werbung', 'Keine fragwürdigen App-Store-Apps nötig.'),
                ],
                'faqs': [
                    ('Wie speichere ich Videos direkt in iPhone Fotos?', 'Entweder direkt über Safari oder mit dem kostenlosen Linkten iOS-Kurzbefehl im Teilen-Menü.'),
                    ('Spielen die Videos auf dem iPhone mit Ton ab?', 'Ja, alle MP4-Dateien sind nativ iOS-kompatibel.'),
                    ('Ist der Kurzbefehl kostenlos?', 'Ja, mit einem kostenlosen Linkten-Konto.'),
                ],
            },
            'es': {
                'title': 'Descargar Videos en iPhone — Atajo iOS · Linkten',
                'desc': 'Guarda Reels de Instagram, TikTok, YouTube y X en la galería Fotos del iPhone sin anuncios ni apps extrañas.',
                'h1': 'Descargar videos en iPhone.',
                'h1_sub': 'Directo a la app Fotos.',
                'lead': 'Usa Safari o el Atajo de iOS de Linkten para guardar videos desde el menú Compartir directamente en Fotos.',
                'highlights': [
                    ('Directo a Fotos', 'MP4 compatible con iOS y audio nativo.'),
                    ('Un toque en Compartir', 'Descarga sin salir de Instagram, TikTok o YouTube.'),
                    ('Sin anuncios ni apps', 'Gratis y sin ventanas emergentes.'),
                ],
                'faqs': [
                    ('¿Cómo guardo videos en Fotos del iPhone?', 'Pega el enlace en Safari o instala el Atajo de Linkten desde Ajustes → Conexiones.'),
                    ('¿Los videos se reproducen con audio en iOS?', 'Sí, el formato MP4/AAC es 100 % nativo para iPhone.'),
                    ('¿El Atajo de iOS es gratuito?', 'Sí, es gratis con una cuenta de Linkten.'),
                ],
            },
            'fr': {
                'title': 'Télécharger Vidéo sur iPhone — Raccourci iOS · Linkten',
                'desc': 'Enregistrez Reels Instagram, TikTok, YouTube et X directement dans Photos sur iPhone sans pub ni application douteuse.',
                'h1': 'Téléchargeur iPhone.',
                'h1_sub': 'Directement dans Photos.',
                'lead': 'Téléchargez depuis Safari ou installez le Raccourci iOS Linkten pour enregistrer vos vidéos en un geste.',
                'highlights': [
                    ('Directement dans Photos', 'Fichiers MP4/AAC 100 % compatibles iOS.'),
                    ('Menu Partager', 'Touchez Partager → Linkten sans quitter votre app.'),
                    ('Sans publicité', 'Propre, rapide et sans pop-up.'),
                ],
                'faqs': [
                    ('Comment enregistrer une vidéo dans Photos sur iPhone ?', 'Collez le lien dans Safari ou installez le Raccourci Linkten depuis Paramètres → Connexions.'),
                    ('Les vidéos ont-elles le son sur iPhone ?', 'Oui, elles sont préparées en MP4 natif iOS avec audio AAC.'),
                    ('Le Raccourci iOS est-il gratuit ?', 'Oui, inclus gratuitement avec votre compte Linkten.'),
                ],
            },
            'pt': {
                'title': 'Baixar Vídeos no iPhone — Atalho iOS · Linkten',
                'desc': 'Salve Reels do Instagram, TikTok, YouTube e X direto no app Fotos do iPhone sem anúncios ou apps suspeitos.',
                'h1': 'Baixar vídeos no iPhone.',
                'h1_sub': 'Direto para o app Fotos.',
                'lead': 'Baixe pelo Safari ou instale o Atalho do iOS do Linkten para salvar vídeos com um toque pelo menu Compartilhar.',
                'highlights': [
                    ('Direto no app Fotos', 'MP4 compatível com iOS e áudio garantido.'),
                    ('Menu Compartilhar', 'Um toque em Compartilhar → Linkten sem sair do app.'),
                    ('Sem anúncios', 'Rápido, limpo e gratuito.'),
                ],
                'faqs': [
                    ('Como salvar vídeos no app Fotos do iPhone?', 'Cole o link no Safari ou instale o Atalho do Linkten em Configurações → Conexões.'),
                    ('Os vídeos tocam com som no iPhone?', 'Sim, o arquivo MP4/AAC é totalmente compatível com o iOS.'),
                    ('O Atalho para iPhone é gratuito?', 'Sim, disponível grátis com sua conta Linkten.'),
                ],
            },
        },
    },
    'youtube-altyazi-indir': {
        'platform': 'Subtitles (SRT / VTT)',
        'placeholder': 'https://www.youtube.com/watch?v=...',
        'short_label': {'tr': 'YouTube Altyazı (SRT/VTT)', 'en': 'YouTube Subtitles (SRT)', 'de': 'YouTube Untertitel (SRT)', 'es': 'Subtítulos YouTube (SRT)', 'fr': 'Sous-titres YouTube (SRT)', 'pt': 'Legendas YouTube (SRT)'},
        'copy': {
            'tr': {
                'title': 'YouTube Altyazı İndir — SRT & VTT Metin · Linkten',
                'desc': 'YouTube ve Vimeo videolarının Türkçe, İngilizce ve otomatik altyazılarını tek tıkla SRT veya VTT olarak indir ya da MP4 videoya göm.',
                'h1': 'YouTube altyazı indir.',
                'h1_sub': 'SRT, VTT & gömülü MP4.',
                'lead': 'YouTube bağlantısını yapıştır; mevcut tüm dillerdeki altyazıları ayrı SRT/VTT dosyası olarak al veya doğrudan MP4 videonun içine göm.',
                'highlights': [
                    ('SRT & VTT çıktısı', 'Premiere Pro, CapCut, DaVinci Resolve ve VLC ile uyumlu temiz zaman kodlu altyazılar.'),
                    ('Videoya altyazı gömme', 'İstersen seçtiğin dildeki altyazıyı doğrudan MP4 video dosyasına gömülü indir.'),
                    ('Manuel & otomatik diller', 'Videonun sunduğu Türkçe, İngilizce ve diğer tüm altyazı kanallarını anında listeler.'),
                ],
                'faqs': [
                    ('YouTube altyazılarını SRT formatında nasıl indiririm?', 'YouTube video linkini yukarıya yapıştır; sonuç kartındaki Altyazılar bölümünden istediğin dili seçip doğrudan SRT veya VTT indirebilirsin.'),
                    ('Otomatik oluşturulan YouTube altyazıları da indirilebiliyor mu?', 'Evet. Videoda manuel altyazı yoksa YouTube’un otomatik oluşturduğu altyazı kanalları da seçilebilir.'),
                    ('Altyazıyı doğrudan MP4 videonun içine gömebilir miyim?', 'Evet. Video indirirken altyazı dilini seçtiğinde seçili altyazı MP4 dosyasına gömülü olarak hazırlanır.'),
                    ('İndirilen SRT dosyası CapCut, Premiere Pro ve VLC’de açılır mı?', 'Evet. Standart UTF-8 zaman kodlu SRT/VTT çıktısı tüm kurgu yazılımları ve medya oynatıcılarıyla tam uyumludur.'),
                    ('Birden fazla dilde altyazı indirebilir miyim?', 'Evet, videoda sunulan tüm diller arasından istediğin altyazıları ayrı ayrı seçip indirebilirsin.'),
                ],
            },
            'en': {
                'title': 'YouTube Subtitle Downloader — SRT & VTT · Linkten',
                'desc': 'Download YouTube and Vimeo subtitles in SRT or VTT format, or embed captions directly into your MP4 download — free and ad-free.',
                'h1': 'YouTube subtitle downloader.',
                'h1_sub': 'SRT, VTT & embedded MP4.',
                'lead': 'Paste any YouTube video URL to download clean SRT/VTT caption files in available languages or embed subtitles directly into your MP4.',
                'highlights': [
                    ('Clean SRT & VTT files', 'UTF-8 timestamped captions ready for Premiere Pro, CapCut, DaVinci Resolve, and VLC.'),
                    ('Embed into MP4', 'Attach your chosen subtitle track directly inside the downloaded MP4 video.'),
                    ('Manual & auto captions', 'Lists available creator subtitles as well as auto-generated caption tracks.'),
                ],
                'faqs': [
                    ('How do I download YouTube subtitles as SRT?', 'Paste the YouTube link above, open the Subtitles section in the result card, pick your language, and download as SRT or VTT.'),
                    ('Are auto-generated YouTube captions supported?', 'Yes. When creator captions are unavailable, Linkten also surfaces available auto-generated caption tracks.'),
                    ('Can I embed subtitles inside the MP4 video file?', 'Yes. Select a subtitle track before downloading the video to embed it cleanly into the MP4.'),
                    ('Do downloaded SRT files work in CapCut, Premiere Pro, and VLC?', 'Yes. Files are exported in standard UTF-8 SRT/VTT with clean timestamps.'),
                    ('Is there any ad pop-up or signup requirement?', 'No. Download public YouTube subtitles directly without pop-ups or installing extensions.'),
                ],
            },
            'de': {
                'title': 'YouTube Untertitel Downloader — SRT & VTT · Linkten',
                'desc': 'Lade YouTube-Untertitel als SRT oder VTT herunter oder bette sie direkt in deine MP4-Datei ein.',
                'h1': 'YouTube Untertitel laden.',
                'h1_sub': 'SRT, VTT & MP4.',
                'lead': 'Füge einen YouTube-Link ein und speichere verfügbare Untertitel als SRT/VTT oder eingebettet im Video.',
                'highlights': [
                    ('SRT & VTT Export', 'Saubere UTF-8-Zeitcodes für VLC, Premiere und CapCut.'),
                    ('In MP4 einbetten', 'Untertitel direkt mit dem MP4-Video speichern.'),
                    ('Alle Sprachen', 'Zeigt manuelle und automatische Untertitelspuren an.'),
                ],
                'faqs': [
                    ('Wie lade ich YouTube-Untertitel als SRT?', 'Link einfügen, Sprache im Untertitel-Bereich wählen und als SRT/VTT laden.'),
                    ('Funktionieren automatische Untertitel?', 'Ja, verfügbare automatische Spuren werden ebenfalls angezeigt.'),
                    ('Kann ich Untertitel ins Video einbetten?', 'Ja, direkt beim MP4-Download auswählbar.'),
                ],
            },
            'es': {
                'title': 'Descargar Subtítulos de YouTube — SRT y VTT · Linkten',
                'desc': 'Descarga subtítulos de YouTube en formato SRT o VTT o incrústalos directamente en el video MP4.',
                'h1': 'Descargar subtítulos YouTube.',
                'h1_sub': 'SRT, VTT y MP4.',
                'lead': 'Pega un enlace de YouTube para bajar subtítulos en SRT/VTT o integrarlos en tu archivo MP4.',
                'highlights': [
                    ('Archivos SRT y VTT', 'Compatibles con CapCut, Premiere Pro y VLC.'),
                    ('Incrustar en MP4', 'Añade la pista de subtítulos dentro del video descargado.'),
                    ('Todos los idiomas', 'Detecta subtítulos manuales y automáticos disponibles.'),
                ],
                'faqs': [
                    ('¿Cómo descargo subtítulos de YouTube en SRT?', 'Pega el enlace, elige el idioma en la sección Subtítulos y descarga el archivo SRT o VTT.'),
                    ('¿Funcionan los subtítulos automáticos?', 'Sí, también se muestran las pistas automáticas disponibles.'),
                    ('¿Puedo incrustar subtítulos en el MP4?', 'Sí, selecciónalos antes de iniciar la descarga del video.'),
                ],
            },
            'fr': {
                'title': 'Télécharger Sous-titres YouTube — SRT & VTT · Linkten',
                'desc': 'Téléchargez les sous-titres YouTube au format SRT ou VTT, ou intégrez-les directement dans la vidéo MP4.',
                'h1': 'Sous-titres YouTube.',
                'h1_sub': 'SRT, VTT & MP4.',
                'lead': 'Collez un lien YouTube pour récupérer les sous-titres SRT/VTT ou les intégrer dans votre MP4.',
                'highlights': [
                    ('Fichiers SRT & VTT', 'Compatibles CapCut, Premiere Pro et VLC.'),
                    ('Intégration MP4', 'Ajoutez les sous-titres directement dans la vidéo.'),
                    ('Toutes les langues', 'Liste les sous-titres manuels et automatiques disponibles.'),
                ],
                'faqs': [
                    ('Comment télécharger des sous-titres YouTube en SRT ?', 'Collez l’URL, choisissez la langue dans Sous-titres puis téléchargez en SRT ou VTT.'),
                    ('Les sous-titres automatiques sont-ils pris en charge ?', 'Oui, lorsqu’ils sont disponibles sur la vidéo.'),
                    ('Puis-je intégrer les sous-titres dans le MP4 ?', 'Oui, en sélectionnant la piste avant le téléchargement.'),
                ],
            },
            'pt': {
                'title': 'Baixar Legendas do YouTube — SRT e VTT · Linkten',
                'desc': 'Baixe legendas do YouTube em SRT ou VTT, ou incorpore diretamente no seu vídeo MP4 sem anúncios.',
                'h1': 'Baixar legendas do YouTube.',
                'h1_sub': 'SRT, VTT e MP4.',
                'lead': 'Cole um link do YouTube para baixar legendas SRT/VTT em qualquer idioma disponível ou embutir no MP4.',
                'highlights': [
                    ('Arquivos SRT e VTT', 'Prontos para CapCut, Premiere Pro e VLC.'),
                    ('Embutir no MP4', 'Inclua a legenda direto no arquivo de vídeo.'),
                    ('Manuais e automáticas', 'Lista legendas oficiais e geradas automaticamente.'),
                ],
                'faqs': [
                    ('Como baixar legendas do YouTube em SRT?', 'Cole o link, abra a seção Legendas e escolha o idioma desejado em SRT ou VTT.'),
                    ('Funciona com legendas automáticas?', 'Sim, faixas geradas automaticamente também aparecem quando disponíveis.'),
                    ('Posso embutir a legenda no vídeo MP4?', 'Sim, basta selecionar o idioma antes de baixar o vídeo.'),
                ],
            },
        },
    },
    'youtube-video-kirpma': {
        'platform': 'Clip Trimmer',
        'placeholder': 'https://www.youtube.com/watch?v=...',
        'short_label': {'tr': 'Video Kırp & İndir', 'en': 'Video Clip Trimmer', 'de': 'Video-Ausschnitt laden', 'es': 'Recortar y Descargar', 'fr': 'Découper une Vidéo', 'pt': 'Cortar e Baixar Vídeo'},
        'copy': {
            'tr': {
                'title': 'YouTube Video Kırparak İndir — Kesit Al · Linkten',
                'desc': 'Uzun YouTube, Twitch, X ve Vimeo videolarının tamamını indirme. Görsel zaman çizelgesi ve bölüm seçimiyle sadece istediğin aralığı MP4/MP3 indir.',
                'h1': 'Videoyu kırpıp indir.',
                'h1_sub': 'Sadece istediğin saniyeyi al.',
                'lead': 'Uzun bir videonun tamamını indirip düzenlemekle uğraşma; başlangıç-bitiş saniyesini veya YouTube bölümünü seç, yalnızca o kesiti HD MP4 ya da MP3 indir.',
                'highlights': [
                    ('Görsel zaman çizelgesi', 'Sürükle-bırak kırpma çubuğuyla tam saniyeyi seç ve önizle.'),
                    ('Tek tıkla YouTube bölümleri', 'Videodaki bölümler (chapters) otomatik listelenir; tek tıklamayla o bölümü kes.'),
                    ('SponsorBlock tanıtım atlama', 'İstersen sponsorlu reklam ve giriş bölümlerini otomatik atlayarak temiz kayıt al.'),
                ],
                'faqs': [
                    ('YouTube videosunun sadece belirli bir dakikasını nasıl indiririm?', 'Linki yapıştırdıktan sonra sonuç kartında "Kırp" seçeneğini aç, başlangıç ve bitiş saniyesini ayarla ve indir — sadece seçtiğin aralık hazırlanır.'),
                    ('YouTube bölümlerini (chapters) ayrı ayrı indirebilir miyim?', 'Evet. Videoda zaman damgalı bölümler varsa Linkten bunları listeler; tıkladığın bölümün başlangıç-bitişi otomatik dolur.'),
                    ('Sadece video mu yoksa MP3 sesi de kırparak indirebilir miyim?', 'Her ikisi de mümkün. Ses sekmesine geçip uzun bir konserden veya podcast’ten sadece istediğin bölümü MP3/FLAC olarak kırpabilirsin.'),
                    ('YouTube dışında hangi platformlarda kırpma çalışıyor?', 'YouTube, Twitch VOD, X (Twitter), Instagram, TikTok, Reddit, SoundCloud ve Vimeo dahil tüm desteklenen platformlarda çalışır.'),
                    ('Kırpılan videoda kalite düşer mi?', 'Hayır. Seçtiğin çözünürlükte (4K, 1080p, 720p vb.) yüksek kaliteli temiz MP4 çıktı hazırlanır.'),
                ],
            },
            'en': {
                'title': 'YouTube Clip Downloader — Trim & Save MP4 · Linkten',
                'desc': 'Download only the exact part of a YouTube, Twitch, X, or Vimeo video. Visual timeline scrubber, one-click YouTube chapters, and SponsorBlock skipping.',
                'h1': 'Trim & download clips.',
                'h1_sub': 'Save only the seconds you need.',
                'lead': 'Skip downloading gigabytes of a long video — pick exact start/end timestamps or click a YouTube chapter to save just that clip in HD MP4 or MP3.',
                'highlights': [
                    ('Visual timeline scrubber', 'Drag start and end handles to frame the exact clip before downloading.'),
                    ('One-click YouTube chapters', 'Automatically loads video chapters so you can grab a single segment in one click.'),
                    ('SponsorBlock auto-skip', 'Optionally remove sponsor reads and intros automatically during export.'),
                ],
                'faqs': [
                    ('How do I download just part of a YouTube video?', 'Paste the link above, open the Trim controls in the result card, choose your start and end timestamps, and download only that section.'),
                    ('Can I download individual YouTube chapters?', 'Yes. When a video has chapters, Linkten displays them so clicking any chapter automatically fills its start and end times.'),
                    ('Can I trim audio-only MP3 or FLAC clips too?', 'Yes. Switch to the Audio tab to cut a highlight from a podcast, DJ mix, or concert into MP3, M4A, or FLAC.'),
                    ('Which platforms support clip trimming?', 'Trimming works across YouTube, Twitch VODs, X (Twitter), Instagram, TikTok, Reddit, SoundCloud, and Vimeo.'),
                    ('Does trimming reduce video quality?', 'No. Your clip is exported cleanly at your chosen resolution up to 4K/1080p MP4.'),
                ],
            },
            'de': {
                'title': 'YouTube Clip Downloader — Videos schneiden · Linkten',
                'desc': 'Lade gezielt einen Zeitabschnitt oder ein Kapitel aus YouTube-, Twitch- oder Vimeo-Videos als HD MP4 oder MP3 herunter.',
                'h1': 'Video-Ausschnitt laden.',
                'h1_sub': 'Genau die Sekunden, die du brauchst.',
                'lead': 'Wähle Start- und Endzeit oder ein YouTube-Kapitel aus und speichere nur diesen Clip in HD MP4 oder MP3.',
                'highlights': [
                    ('Visueller Zuschnitt', 'Start- und Endpunkt direkt auf der Zeitleiste festlegen.'),
                    ('YouTube-Kapitel', 'Einzelne Kapitel mit einem Klick als Clip auswählen.'),
                    ('SponsorBlock', 'Sponsorensegmente optional automatisch überspringen.'),
                ],
                'faqs': [
                    ('Wie lade ich nur einen Teil eines YouTube-Videos?', 'Link einfügen, Zuschneiden öffnen, Start- und Endzeit wählen und laden.'),
                    ('Kann ich einzelne YouTube-Kapitel speichern?', 'Ja, vorhandene Kapitel lassen sich direkt anklicken.'),
                    ('Funktioniert das Zuschneiden auch für MP3?', 'Ja, ideal für lange Podcasts oder DJ-Sets.'),
                ],
            },
            'es': {
                'title': 'Recortar y Descargar Parte de un Video de YouTube · Linkten',
                'desc': 'Descarga solo los segundos o capítulos exactos de un video de YouTube, Twitch o Vimeo en HD MP4 o MP3.',
                'h1': 'Recortar y descargar.',
                'h1_sub': 'Solo el fragmento que necesitas.',
                'lead': 'Elige el segundo de inicio y fin o haz clic en un capítulo de YouTube para bajar únicamente ese clip.',
                'highlights': [
                    ('Recorte visual', 'Ajusta inicio y fin fácilmente en la línea de tiempo.'),
                    ('Capítulos de YouTube', 'Selecciona cualquier capítulo con un clic.'),
                    ('SponsorBlock', 'Omite segmentos patrocinados automáticamente si lo deseas.'),
                ],
                'faqs': [
                    ('¿Cómo descargo solo una parte de un video de YouTube?', 'Pega el enlace, abre Recortar, fija inicio y fin y descarga solo ese fragmento.'),
                    ('¿Puedo descargar capítulos individuales?', 'Sí, si el video incluye capítulos puedes seleccionarlos directamente.'),
                    ('¿Funciona también para audio MP3?', 'Sí, perfecto para recortar podcasts o conciertos.'),
                ],
            },
            'fr': {
                'title': 'Découper et Télécharger un Extrait Vidéo YouTube · Linkten',
                'desc': 'Téléchargez uniquement le passage ou le chapitre exact d’une vidéo YouTube, Twitch ou Vimeo en HD MP4 ou MP3.',
                'h1': 'Découper une vidéo.',
                'h1_sub': 'Gardez uniquement l’extrait voulu.',
                'lead': 'Choisissez le début et la fin ou cliquez sur un chapitre YouTube pour enregistrer uniquement cet extrait.',
                'highlights': [
                    ('Découpe visuelle', 'Réglez précisément l’intervalle sur la frise chronologique.'),
                    ('Chapitres YouTube', 'Sélectionnez un chapitre complet en un clic.'),
                    ('SponsorBlock', 'Ignorez automatiquement les passages sponsorisés en option.'),
                ],
                'faqs': [
                    ('Comment télécharger seulement un extrait YouTube ?', 'Collez le lien, ouvrez Découper, réglez début/fin puis lancez le téléchargement.'),
                    ('Puis-je télécharger un chapitre précis ?', 'Oui, les chapitres YouTube sont détectés automatiquement.'),
                    ('La découpe fonctionne-t-elle en MP3 ?', 'Oui, pour extraire un passage audio en MP3 ou FLAC.'),
                ],
            },
            'pt': {
                'title': 'Cortar e Baixar Trecho de Vídeo do YouTube · Linkten',
                'desc': 'Baixe apenas os segundos ou capítulos exatos de um vídeo do YouTube, Twitch ou Vimeo em HD MP4 ou MP3.',
                'h1': 'Cortar e baixar clipes.',
                'h1_sub': 'Apenas o trecho que você precisa.',
                'lead': 'Defina o início e o fim ou toque em um capítulo do YouTube para baixar só aquele recorte em MP4 ou MP3.',
                'highlights': [
                    ('Corte visual', 'Escolha os segundos exatos direto na linha do tempo.'),
                    ('Capítulos do YouTube', 'Selecione um capítulo inteiro com um clique.'),
                    ('SponsorBlock', 'Pule trechos patrocinados automaticamente se quiser.'),
                ],
                'faqs': [
                    ('Como baixar apenas uma parte de um vídeo do YouTube?', 'Cole o link, abra Cortar, defina início e fim e baixe só aquele trecho.'),
                    ('Posso baixar capítulos separados?', 'Sim, os capítulos do YouTube aparecem prontos para seleção.'),
                    ('Funciona para cortar áudio MP3?', 'Sim, ótimo para podcasts e shows longos.'),
                ],
            },
        },
    },
    'video-gif-yap': {
        'platform': 'GIF & WebP Sticker',
        'placeholder': 'https://www.youtube.com/watch?v=...',
        'short_label': {'tr': 'Linkten GIF & Çıkartma', 'en': 'URL to GIF & WebP', 'de': 'Link zu GIF & WebP', 'es': 'Video a GIF y WebP', 'fr': 'Vidéo en GIF & WebP', 'pt': 'Vídeo para GIF e WebP'},
        'copy': {
            'tr': {
                'title': 'Video GIF & WhatsApp WebP Çıkartma Yap · Linkten',
                'desc': 'YouTube, Instagram Reels, TikTok, X ve Twitch linklerinden 20 saniyeye kadar yüksek kaliteli GIF veya animasyonlu WhatsApp WebP çıkartması yap.',
                'h1': 'Linkten GIF & çıkartma yap.',
                'h1_sub': '20 sn GIF & WhatsApp WebP.',
                'lead': 'Videoyu indirip başka sitelere yükleme; linki yapıştır, istediğin sahneyi kırp ve tek tıkla akıcı GIF veya WhatsApp WebP çıkartması olarak indir.',
                'highlights': [
                    ('Doğrudan linkten GIF', 'YouTube, X, Reels, TikTok, Reddit ve Twitch kliplerini 20 saniyeye kadar GIF’e çevir.'),
                    ('WhatsApp WebP çıkartma', 'Animasyonlu WebP formatında hafif ve keskin WhatsApp/Telegram çıkartmaları üret.'),
                    ('Filigransız & reklamsız', 'Üzerinde site logosu veya reklam etiketi olmadan temiz çıktı al.'),
                ],
                'faqs': [
                    ('YouTube veya Instagram videosundan nasıl GIF yaparım?', 'Video linkini yukarıya yapıştır, sonuç kartında Kırp aracından en fazla 20 saniyelik sahneyi seç ve çıktı olarak GIF’i seçip indir.'),
                    ('WhatsApp için hareketli WebP çıkartması oluşturabilir miyim?', 'Evet. GIF yanında doğrudan animasyonlu WebP formatını seçip WhatsApp veya Telegram çıkartması olarak kullanabilirsin.'),
                    ('GIF süresi en fazla kaç saniye olabilir?', 'Dosya boyutunu ideal tutmak ve yüksek akıcılık sağlamak için 20 saniyeye kadar aralık seçebilirsin.'),
                    ('Oluşturulan GIF’lerde Linkten filigranı oluyor mu?', 'Hayır, çıktılar tamamen logosuz ve filigransız olarak indirilir.'),
                    ('Hangi sitelerden GIF yapılabiliyor?', 'YouTube, Instagram Reels, TikTok, X (Twitter), Twitch, Reddit, Bluesky, Threads ve Vimeo dahil tüm desteklenen platformlardan GIF üretebilirsin.'),
                ],
            },
            'en': {
                'title': 'Video to GIF & WhatsApp WebP Sticker Maker · Linkten',
                'desc': 'Convert any YouTube, Instagram Reels, TikTok, X, or Twitch link into a crisp 20-second GIF or animated WhatsApp WebP sticker — free and watermark-free.',
                'h1': 'Turn any link into a GIF.',
                'h1_sub': 'Up to 20s GIF & WebP stickers.',
                'lead': 'No need to download and re-upload — paste any video link, trim the exact moment, and export a clean GIF or animated WebP sticker in one click.',
                'highlights': [
                    ('Direct URL to GIF', 'Create smooth GIFs up to 20 seconds directly from YouTube, X, Reels, TikTok, or Twitch.'),
                    ('Animated WebP stickers', 'Export lightweight animated WebP files ready for WhatsApp, Telegram, and Discord.'),
                    ('Zero watermarks', 'Every GIF and WebP downloads completely clean with no branding stamp.'),
                ],
                'faqs': [
                    ('How do I make a GIF from a YouTube or X link?', 'Paste the video URL above, select up to 20 seconds in the clip trimmer, choose GIF output, and download.'),
                    ('Can I create animated WhatsApp WebP stickers?', 'Yes. Choose the animated WebP option to generate crisp, lightweight stickers directly from any clip.'),
                    ('What is the maximum GIF length?', 'You can convert any trimmed segment up to 20 seconds for crisp playback and manageable file size.'),
                    ('Does Linkten add a watermark to GIFs?', 'Never. All GIF and WebP exports are 100% watermark-free.'),
                    ('Which sites can I convert to GIF?', 'YouTube, Instagram Reels, TikTok, X (Twitter), Twitch clips, Reddit, Bluesky, Threads, and Vimeo.'),
                ],
            },
            'de': {
                'title': 'Video zu GIF & WebP Sticker Konverter · Linkten',
                'desc': 'Erstelle aus YouTube-, Reels-, TikTok-, X- oder Twitch-Links bis zu 20 Sekunden lange GIFs oder animierte WebP-Sticker ohne Wasserzeichen.',
                'h1': 'Link zu GIF & Sticker.',
                'h1_sub': 'Bis 20 s GIF & WebP.',
                'lead': 'Link einfügen, Szene zuschneiden und direkt als sauberes GIF oder animierten WebP-Sticker laden.',
                'highlights': [
                    ('Direkt aus der URL', 'Kein vorheriges Herunterladen und erneutes Hochladen nötig.'),
                    ('Animiertes WebP', 'Ideal für WhatsApp-, Telegram- und Discord-Sticker.'),
                    ('Ohne Wasserzeichen', 'Sauberer Export ohne fremdes Logo.'),
                ],
                'faqs': [
                    ('Wie erstelle ich ein GIF aus einem Video-Link?', 'URL einfügen, bis zu 20 Sekunden zuschneiden und GIF oder WebP als Ausgabe wählen.'),
                    ('Gibt es ein Wasserzeichen?', 'Nein, alle GIFs und WebP-Sticker sind komplett ohne Logo.'),
                    ('Wie lang darf das GIF sein?', 'Bis zu 20 Sekunden pro Clip.'),
                ],
            },
            'es': {
                'title': 'Convertir Video a GIF y Sticker WebP · Linkten',
                'desc': 'Crea GIFs de hasta 20 segundos o stickers animados WebP para WhatsApp desde enlaces de YouTube, Reels, TikTok, X o Twitch sin marca de agua.',
                'h1': 'Video a GIF y Sticker.',
                'h1_sub': 'GIF y WebP hasta 20 s.',
                'lead': 'Pega el enlace, recorta la escena exacta y descarga tu GIF o sticker animado WebP en un clic.',
                'highlights': [
                    ('Directo desde el enlace', 'Sin descargar y volver a subir el video.'),
                    ('Stickers WebP animados', 'Listos para WhatsApp, Telegram y Discord.'),
                    ('Sin marca de agua', 'Exportación completamente limpia.'),
                ],
                'faqs': [
                    ('¿Cómo creo un GIF desde un enlace de YouTube o X?', 'Pega la URL, recorta hasta 20 segundos y elige GIF o WebP.'),
                    ('¿Añade marca de agua?', 'No, todos los archivos salen 100 % limpios.'),
                    ('¿Cuál es la duración máxima?', 'Hasta 20 segundos por clip.'),
                ],
            },
            'fr': {
                'title': 'Convertir Vidéo en GIF & Sticker WebP · Linkten',
                'desc': 'Transformez un lien YouTube, Reels, TikTok, X ou Twitch en GIF de 20 secondes ou sticker animé WebP sans filigrane.',
                'h1': 'Créer un GIF depuis un lien.',
                'h1_sub': 'GIF & WebP jusqu’à 20 s.',
                'lead': 'Collez l’URL, découpez le passage souhaité et exportez un GIF fluide ou un sticker WebP animé.',
                'highlights': [
                    ('Direct depuis l’URL', 'Plus besoin de télécharger puis ré-uploader.'),
                    ('Stickers WebP animés', 'Prêts pour WhatsApp, Telegram et Discord.'),
                    ('Sans filigrane', 'Aucun logo ajouté sur vos créations.'),
                ],
                'faqs': [
                    ('Comment créer un GIF depuis YouTube ou X ?', 'Collez le lien, sélectionnez jusqu’à 20 secondes puis choisissez GIF ou WebP.'),
                    ('Y a-t-il un filigrane ?', 'Non, les exports sont 100 % sans logo.'),
                    ('Quelle est la durée maximale ?', 'Jusqu’à 20 secondes par extrait.'),
                ],
            },
            'pt': {
                'title': 'Transformar Link de Vídeo em GIF e Figurinha WebP · Linkten',
                'desc': 'Converta links do YouTube, Reels, TikTok, X ou Twitch em GIF de até 20 segundos ou figurinha animada WebP sem marca d’água.',
                'h1': 'Link para GIF e Figurinha.',
                'h1_sub': 'GIF e WebP até 20 s.',
                'lead': 'Cole o link do vídeo, recorte a cena exata e baixe um GIF nítido ou figurinha animada WebP na hora.',
                'highlights': [
                    ('Direto do link', 'Sem baixar o vídeo para enviar em outro site.'),
                    ('Figurinhas WebP', 'Prontas para WhatsApp, Telegram e Discord.'),
                    ('Sem marca d’água', 'Exportação limpa e gratuita.'),
                ],
                'faqs': [
                    ('Como fazer GIF de um link do YouTube ou X?', 'Cole o link, corte até 20 segundos e selecione saída GIF ou WebP.'),
                    ('Fica marca d’água no GIF?', 'Não, todos os GIFs e WebPs são totalmente limpos.'),
                    ('Qual o tempo máximo do GIF?', 'Até 20 segundos por recorte.'),
                ],
            },
        },
    },
    'chrome-video-indirme-eklentisi': {
        'platform': 'Chrome Extension',
        'placeholder': 'https://www.youtube.com/watch?v=...',
        'short_label': {'tr': 'Chrome Eklentisi', 'en': 'Chrome Extension', 'de': 'Chrome-Erweiterung', 'es': 'Extensión Chrome', 'fr': 'Extension Chrome', 'pt': 'Extensão Chrome'},
        'copy': {
            'tr': {
                'title': 'Chrome Video İndirme Eklentisi — Reklamsız · Linkten',
                'desc': 'YouTube, Instagram, TikTok, X, Spotify ve 14 platformda sekmeyi değiştirmeden tek tıkla 4K MP4, 320 kbps MP3 ve FLAC indir. Reklamsız eklenti.',
                'h1': 'Chrome video indirme eklentisi.',
                'h1_sub': 'Sekmeden çıkmadan 14 platform.',
                'lead': 'İzlediğin videoyu veya dinlediğin parçayı yeni sekme açmadan doğrudan Chrome eklentisi üzerinden 4K MP4, MP3, FLAC veya fotoğraf ZIP olarak indir.',
                'highlights': [
                    ('14 platformda tek tık', 'YouTube, Instagram, TikTok, X, Spotify, Reddit, Twitch ve daha fazlasını aktif sekmeden algılar.'),
                    ('Adres çubuğunda şarkı ara', 'Chrome adres çubuğuna "lnk" yazıp Spotify ve YouTube Music’ten anında şarkı indir.'),
                    ('Senkron geçmiş & kuyruk', 'İndirmelerin Linkten hesabınla senkron kalır; tek tıkla 24 saatlik paylaşım linki üret.'),
                ],
                'faqs': [
                    ('Linkten Chrome eklentisi hangi tarayıcılarda çalışır?', 'Google Chrome, Brave, Microsoft Edge, Opera ve Vivaldi dahil tüm Chromium tabanlı masaüstü tarayıcılarda çalışır.'),
                    ('Eklenti YouTube, Instagram ve TikTok’ta çalışıyor mu?', 'Evet. YouTube, YouTube Music, Instagram, TikTok, X, Spotify, Facebook, Reddit, SoundCloud, Pinterest, Threads, Bluesky, Twitch ve Vimeo desteklenir.'),
                    ('Chrome eklentisi güvenli mi ve izleme yapıyor mu?', 'Evet. Modern Manifest V3 mimarisiyle yalnızca tıkladığın aktif medya bağlantısını işler; tarama geçmişini izlemez ve reklam göstermez.'),
                    ('Eklentiyi nasıl kurabilirim?', 'Ücretsiz Linkten hesabına giriş yaptıktan sonra Ayarlar → Bağlantılar sayfasından eklenti paketini ve 1 dakikalık kurulum adımlarını görebilirsin.'),
                    ('Eklentiyle kırpma, altyazı ve FLAC indirme yapabilir miyim?', 'Evet. Eklenti içinden 4K MP4, 320 kbps MP3, FLAC, kırpma, altyazı ve çoklu fotoğraf ZIP seçeneklerinin tamamına erişebilirsin.'),
                ],
            },
            'en': {
                'title': 'Chrome Video Downloader Extension — Ad-Free · Linkten',
                'desc': 'Download 4K MP4 videos, 320 kbps MP3, lossless FLAC, and photo galleries from 14 platforms without leaving your tab. Clean Manifest V3 Chrome extension.',
                'h1': 'Chrome video downloader.',
                'h1_sub': '14 platforms without leaving your tab.',
                'lead': 'Save videos, audio, and photo carousels directly from your active Chrome tab — plus omnibox song search, synced history, and 1-click share links.',
                'highlights': [
                    ('1-click on 14 platforms', 'Automatically detects the active tab on YouTube, Instagram, TikTok, X, Spotify, Reddit, and Twitch.'),
                    ('Omnibox song search', 'Type "lnk" in the Chrome address bar to search and download songs straight to MP3/FLAC.'),
                    ('Synced queue & share links', 'Stay synced across desktop and iPhone with instant 24-hour share links.'),
                ],
                'faqs': [
                    ('Which browsers support the Linkten extension?', 'It works on Google Chrome, Brave, Microsoft Edge, Opera, and Vivaldi (all Chromium Manifest V3 browsers).'),
                    ('Which platforms work with the Chrome extension?', 'All 14 Linkten platforms: YouTube, YouTube Music, Instagram, TikTok, X, Spotify, Facebook, Reddit, SoundCloud, Pinterest, Threads, Bluesky, Twitch, and Vimeo.'),
                    ('Does the extension track browsing history or inject ads?', 'No. Built on Manifest V3, it runs only when you invoke it and never injects ads or tracks your browsing.'),
                    ('How do I install the Chrome extension?', 'Sign in to your free Linkten account and open Settings → Connections to grab the extension package and quick setup guide.'),
                    ('Are FLAC, clip trimming, and photo ZIP downloads supported in the extension?', 'Yes, all studio download options including 4K MP4, 320 kbps MP3, FLAC, trimming, and ZIP carousels are built in.'),
                ],
            },
            'de': {
                'title': 'Chrome Video Downloader Erweiterung · Linkten',
                'desc': 'Lade 4K MP4, 320 kbps MP3 und FLAC direkt im aktuellen Chrome-Tab von 14 Plattformen herunter — werbefrei.',
                'h1': 'Chrome-Erweiterung.',
                'h1_sub': '14 Plattformen direkt im Tab.',
                'lead': 'Speichere Videos, Musik und Fotogalerien direkt im aktiven Tab mit synchronisiertem Verlauf.',
                'highlights': [
                    ('1 Klick für 14 Plattformen', 'Erkennt YouTube, Instagram, TikTok, X, Spotify und mehr automatisch.'),
                    ('Omnibox-Musiksuche', 'Tippe „lnk“ in die Adressleiste für direkte Songsuche.'),
                    ('Synchroner Verlauf', 'Nahtlos verknüpft mit deinem Linkten-Konto.'),
                ],
                'faqs': [
                    ('Welche Browser werden unterstützt?', 'Chrome, Brave, Edge, Opera und alle Chromium-Browser.'),
                    ('Ist die Erweiterung werbefrei?', 'Ja, Manifest V3 ohne Tracking oder Werbung.'),
                    ('Wie installiere ich die Erweiterung?', 'Kostenlos anmelden und unter Einstellungen → Verbindungen laden.'),
                ],
            },
            'es': {
                'title': 'Extensión Chrome para Descargar Videos · Linkten',
                'desc': 'Descarga videos 4K MP4, MP3 320 kbps y FLAC desde 14 plataformas sin salir de tu pestaña de Chrome.',
                'h1': 'Extensión para Chrome.',
                'h1_sub': '14 plataformas sin cambiar de pestaña.',
                'lead': 'Guarda videos, música y fotos directamente desde la pestaña activa con historial sincronizado.',
                'highlights': [
                    ('1 clic en 14 plataformas', 'Detecta automáticamente YouTube, Instagram, TikTok, X, Spotify y más.'),
                    ('Búsqueda en la barra', 'Escribe "lnk" en Chrome para buscar y descargar canciones.'),
                    ('Cola sincronizada', 'Comparte tu historial entre PC y iPhone.'),
                ],
                'faqs': [
                    ('¿En qué navegadores funciona?', 'Chrome, Brave, Edge, Opera y navegadores Chromium.'),
                    ('¿Tiene anuncios o rastreadores?', 'No, usa Manifest V3 limpio y sin anuncios.'),
                    ('¿Cómo la instalo?', 'Inicia sesión gratis y abre Ajustes → Conexiones.'),
                ],
            },
            'fr': {
                'title': 'Extension Chrome Téléchargeur Vidéo · Linkten',
                'desc': 'Téléchargez vidéos 4K MP4, MP3 320 kbps et FLAC depuis 14 plateformes directement depuis votre onglet Chrome.',
                'h1': 'Extension Chrome.',
                'h1_sub': '14 plateformes en un clic.',
                'lead': 'Enregistrez vidéos, musiques et photos sans quitter l’onglet actif, avec historique synchronisé.',
                'highlights': [
                    ('14 plateformes en 1 clic', 'Détecte YouTube, Instagram, TikTok, X, Spotify et plus.'),
                    ('Recherche Omnibox', 'Tapez « lnk » dans la barre d’adresse pour trouver un titre.'),
                    ('Historique synchronisé', 'Synchronisé avec votre compte Linkten et votre iPhone.'),
                ],
                'faqs': [
                    ('Quels navigateurs sont compatibles ?', 'Chrome, Brave, Edge, Opera et tous les navigateurs Chromium.'),
                    ('L’extension contient-elle des publicités ?', 'Non, architecture Manifest V3 propre et sans suivi.'),
                    ('Comment l’installer ?', 'Connectez-vous gratuitement puis ouvrez Paramètres → Connexions.'),
                ],
            },
            'pt': {
                'title': 'Extensão Chrome para Baixar Vídeos · Linkten',
                'desc': 'Baixe vídeos 4K MP4, MP3 320 kbps e FLAC de 14 plataformas direto da sua aba do Chrome sem anúncios.',
                'h1': 'Extensão para Chrome.',
                'h1_sub': '14 plataformas sem sair da aba.',
                'lead': 'Salve vídeos, músicas e galerias de fotos direto da aba ativa com histórico sincronizado.',
                'highlights': [
                    ('1 clique em 14 plataformas', 'Detecta YouTube, Instagram, TikTok, X, Spotify e mais.'),
                    ('Busca na barra de endereço', 'Digite "lnk" no Chrome para buscar e baixar músicas.'),
                    ('Fila sincronizada', 'Sincronizado com sua conta Linkten no PC e iPhone.'),
                ],
                'faqs': [
                    ('Em quais navegadores funciona?', 'Chrome, Brave, Edge, Opera e navegadores Chromium.'),
                    ('A extensão tem anúncios ou rastreamento?', 'Não, usa Manifest V3 limpo e sem anúncios.'),
                    ('Como instalar?', 'Faça login grátis e acesse Configurações → Conexões.'),
                ],
            },
        },
    },
    'video-whatsapp-cikartma-yap': {
        'platform': 'WhatsApp Sticker',
        'placeholder': 'https://www.tiktok.com/@kullanici/video/...',
        'short_label': {'tr': 'WhatsApp Çıkartma', 'en': 'WhatsApp Sticker', 'de': 'WhatsApp Sticker', 'es': 'Stickers WhatsApp', 'fr': 'Sticker WhatsApp', 'pt': 'Figurinhas WhatsApp'},
        'copy': {
            'tr': {
                'title': 'WhatsApp Hareketli Sticker Yap — WebP & GIF · Linkten',
                'desc': 'TikTok, YouTube ve Instagram Reels videolarından 20 saniyeye kadar filigransız hareketli WhatsApp WebP çıkartması ve GIF oluştur.',
                'h1': 'Videodan WhatsApp çıkartması yap.',
                'h1_sub': 'Filigransız hareketli WebP.',
                'lead': 'Herhangi bir video linkinin istediğin saniye aralığını kes ve WhatsApp uyumlu hafif WebP sticker olarak indir.',
                'highlights': [
                    ('Doğrudan hareketli WebP', 'WhatsApp çıkartma paketleriyle uyumlu akıcı animasyonlu WebP çıktısı üretir.'),
                    ('Saniye hassasiyetinde kesim', 'Uzun videolardan 1 ila 20 saniye arası tam tepki anını görsel çubukla seç.'),
                    ('Sıfır filigran ve sıfır reklam', 'Hazırlanan sticker ve GIF dosyalarının köşesine hiçbir site logosu basılmaz.'),
                ],
                'faqs': [
                    ('Videodan hareketli WhatsApp WebP çıkartması nasıl yapılır?', 'YouTube, Reels, TikTok veya X linkini yapıştır, zaman çubuğundan en fazla 20 saniyelik sahneyi seç ve Hareketli WebP indir.'),
                    ('WhatsApp çıkartmalarında filigran veya yazı çıkar mı?', 'Hayır; Linkten ürettiği WebP ve GIF dosyalarına hiçbir logo ya da reklam etiketi eklemez.'),
                    ('En fazla kaç saniyelik çıkartma hazırlanabilir?', 'Tek seferde 20 saniyeye kadar animasyonlu WebP veya GIF kesiti oluşturabilirsin; kısa 2–5 saniyelik anlar daha hafiftir.'),
                    ('Hangi platformlardaki videolar çıkartmaya çevrilebilir?', 'YouTube, Shorts, Instagram Reels, TikTok, X, Twitch klipleri, Reddit ve Bluesky dahil 14 platformun tümü desteklenir.'),
                    ('İndirilen WebP dosyası WhatsApp’a nasıl aktarılır?', 'Android veya iPhone’da WebP çıkartmasını sohbet/çıkartma aktarma uygulamasına ya da WhatsApp Web çıkartma aracına ekleyebilirsin.'),
                ],
            },
            'en': {
                'title': 'Video to WhatsApp Animated Sticker Maker · Linkten',
                'desc': 'Turn TikTok, Instagram Reels, X, and YouTube clips into watermark-free animated WebP WhatsApp stickers and GIFs up to 20 seconds.',
                'h1': 'Video to WhatsApp sticker.',
                'h1_sub': 'Watermark-free WebP clips.',
                'lead': 'Trim any 1–20 second reaction from a video URL and export lightweight animated WebP stickers cleanly.',
                'highlights': [
                    ('Animated WebP ready', 'Outputs lightweight 24-bit animated WebP stickers compatible with WhatsApp & Telegram.'),
                    ('Exact timestamp trimmer', 'Pick start and end seconds cleanly from Shorts, Reels, TikTok, or X posts.'),
                    ('Zero logos or pop-ups', 'Clean watermark-free stickers without signing up or dodging deceptive ads.'),
                ],
                'faqs': [
                    ('How do I turn a video link into a WhatsApp sticker?', 'Paste any public video link, set start and end timestamps (up to 20s), and choose Animated WebP export.'),
                    ('Are watermarks stamped on exported WebP stickers?', 'Never. All animated WebP and GIF exports are completely clean and free of logos.'),
                    ('What is the maximum sticker clip duration?', 'You can convert clips up to 20 seconds, though 2–5 second loops stay smallest and load fastest.'),
                    ('Which social platforms are supported?', 'YouTube, Shorts, Instagram Reels, TikTok, X, Reddit, Twitch clips, Bluesky, Facebook, and Vimeo all work.'),
                    ('Can I also save a classic GIF instead of WebP?', 'Yes — both Animated WebP stickers and universal GIF exports are available on the same options card.'),
                ],
            },
            'de': {
                'title': 'Video zu WhatsApp Sticker (WebP) konvertieren · Linkten',
                'desc': 'Verwandle TikTok-, Reels- und YouTube-Szenen werbefrei in animierte WhatsApp-WebP-Sticker ohne Wasserzeichen.',
                'h1': 'WhatsApp Sticker aus Video.',
                'h1_sub': 'Animiertes WebP ohne Logo.',
                'lead': 'Schneide 1–20 Sekunden aus jedem Videolink und speichere leichte animierte WebP-Sticker.',
                'highlights': [
                    ('Animiertes WebP-Format', 'Leichte, flüssige WebP-Dateien ideal für WhatsApp & Telegram.'),
                    ('Sekundengenauer Schnitt', 'Wähle den gewünschten Moment per Schieberegler vor dem Export.'),
                    ('Ohne Wasserzeichen', 'Völlig saubere Sticker ohne Logos oder Pop-ups.'),
                ],
                'faqs': [
                    ('Wie lange darf ein Sticker sein?', 'Bis zu 20 Sekunden; 2–5 Sekunden wirken am flüssigsten.'),
                    ('Gibt es ein Wasserzeichen?', 'Nein, alle WebP- und GIF-Exporte sind zu 100 % wasserzeichenfrei.'),
                    ('Welche Plattformen funktionieren?', 'YouTube, Instagram Reels, TikTok, X, Twitch, Reddit und 8 weitere.'),
                ],
            },
            'es': {
                'title': 'Crear Stickers Animados para WhatsApp · Linkten',
                'desc': 'Convierte clips de TikTok, Reels y YouTube en stickers WebP animados para WhatsApp sin marca de agua.',
                'h1': 'Video a sticker de WhatsApp.',
                'h1_sub': 'WebP animado sin logos.',
                'lead': 'Recorta de 1 a 20 segundos de cualquier video y descárgalo como sticker WebP ligero.',
                'highlights': [
                    ('WebP animado ligero', 'Colores nítidos y tamaño reducido compatible con WhatsApp y Telegram.'),
                    ('Recorte visual exacto', 'Elige los segundos exactos antes de generar tu sticker.'),
                    ('Sin marca de agua', 'Exportación limpia sin logos añadidos ni anuncios.'),
                ],
                'faqs': [
                    ('¿Cuánto puede durar el sticker?', 'Hasta 20 segundos; los clips de 2 a 5 segundos cargan más rápido.'),
                    ('¿Lleva marca de agua?', 'Nunca; todos los archivos WebP y GIF salen totalmente limpios.'),
                    ('¿Qué redes son compatibles?', 'TikTok, Instagram Reels, YouTube, X, Reddit, Twitch y más.'),
                ],
            },
            'fr': {
                'title': 'Créer un Sticker Animé WhatsApp (WebP) · Linkten',
                'desc': 'Transformez des extraits TikTok, Reels ou YouTube en stickers WebP animés pour WhatsApp sans filigrane.',
                'h1': 'Vidéo en sticker WhatsApp.',
                'h1_sub': 'WebP animé sans logo.',
                'lead': 'Découpez un passage de 1 à 20 secondes et exportez-le en sticker WebP léger.',
                'highlights': [
                    ('Format WebP animé', 'Animation fluide et légère pensée pour WhatsApp et Telegram.'),
                    ('Découpe à la seconde', 'Choisissez le moment exact avant d’exporter.'),
                    ('Zéro filigrane', 'Aucune marque ni logo ajouté sur vos créations.'),
                ],
                'faqs': [
                    ('Quelle est la durée maximale ?', 'Jusqu’à 20 secondes, idéalement 2 à 5 secondes pour WhatsApp.'),
                    ('Y a-t-il un filigrane ?', 'Non, tous les exports WebP et GIF sont 100 % propres.'),
                    ('Quelles plateformes marchent ?', 'YouTube, Reels, TikTok, X, Twitch, Reddit et plus.'),
                ],
            },
            'pt': {
                'title': 'Criar Figurinha Animada de Vídeo (WebP) · Linkten',
                'desc': 'Transforme trechos de TikTok, Reels e YouTube em figurinhas WebP animadas para WhatsApp sem marca d’água.',
                'h1': 'Vídeo para figurinha WhatsApp.',
                'h1_sub': 'WebP animado sem marca.',
                'lead': 'Corte de 1 a 20 segundos de qualquer vídeo e baixe como figurinha WebP leve.',
                'highlights': [
                    ('WebP animado otimizado', 'Cores nítidas e arquivo leve compatível com WhatsApp e Telegram.'),
                    ('Corte exato em segundos', 'Escolha início e fim da cena antes de converter.'),
                    ('Sem marca d’água', 'Arquivos limpos sem anúncios ou logos adicionados.'),
                ],
                'faqs': [
                    ('Qual a duração máxima?', 'Até 20 segundos; trechos de 2 a 5 segundos ficam mais leves.'),
                    ('Tem marca d’água?', 'Não, todas as figurinhas WebP e GIFs são totalmente limpas.'),
                    ('Quais plataformas funcionam?', 'TikTok, Reels, YouTube, X, Reddit, Twitch e mais.'),
                ],
            },
        },
    },
    'tiktok-fotograf-slayt-indir': {
        'platform': 'TikTok Photo',
        'placeholder': 'https://www.tiktok.com/@kullanici/photo/...',
        'short_label': {'tr': 'TikTok Fotoğraf Slayt', 'en': 'TikTok Photo Slides', 'de': 'TikTok Fotos', 'es': 'Fotos TikTok', 'fr': 'Photos TikTok', 'pt': 'Fotos TikTok'},
        'copy': {
            'tr': {
                'title': 'TikTok Fotoğraf Slaytı ve Çoklu Görsel İndir · Linkten',
                'desc': 'TikTok kaydırmalı fotoğraf slaytlarını (Photo Mode) logosuz orijinal JPG veya tek ZIP arşivi olarak indir; arka plan müziğini MP3 al.',
                'h1': 'TikTok fotoğraf slaytı indir.',
                'h1_sub': 'Logosuz JPG ve tek ZIP.',
                'lead': 'TikTok çoklu fotoğraf gönderilerindeki tüm görselleri filigransız kaydet veya arka plan sesini MP3 indir.',
                'highlights': [
                    ('Tüm slaytları tek ZIP’te al', '10+ görsel içeren TikTok fotoğraf karusellerini tek tek ya da tek ZIP paketiyle indir.'),
                    ('Filigransız tam çözünürlük', 'Ekran görüntüsü kırpma derdi olmadan orijinal JPG kalitesi korunur.'),
                    ('Arka plan müziği dahil', 'Aynı gönderide çalan TikTok sesini tek tıkla 320 kbps MP3 olarak sakla.'),
                ],
                'faqs': [
                    ('TikTok fotoğraf slaytları filigransız indirilebilir mi?', 'Evet; Photo Mode gönderilerindeki tüm görseller kullanıcı adı ve TikTok logosu olmadan orijinal JPG olarak iner.'),
                    ('Slayttaki tüm fotoğrafları tek seferde ZIP indirebilir miyim?', 'Evet; birden fazla slayt algılandığında her fotoğrafı ayrı seçebilir veya Tümünü ZIP indir butonunu kullanabilirsiniz.'),
                    ('Slaytın arka plan müziğini ayrıca MP3 alabilir miyim?', 'Evet; görsellerin yanında gönderinin ses akışını MP3, M4A veya FLAC olarak indirme seçeneği de açılır.'),
                    ('vm.tiktok.com kısa mobil bağlantıları destekleniyor mu?', 'Evet; TikTok uygulamasından Paylaş → Bağlantıyı Kopyala ile aldığınız kısa linkler otomatik çözülür.'),
                    ('iPhone’da TikTok slayt fotoğraflarını nasıl kaydedebilirim?', 'Linkten iOS Kestirmesi veya Safari üzerinden görselleri doğrudan Apple Fotoğraflar galerinize alabilirsiniz.'),
                ],
            },
            'en': {
                'title': 'TikTok Photo Slideshow Downloader (No Logo) · Linkten',
                'desc': 'Download TikTok Photo Mode slideshows in original JPG resolution without watermarks, pack every slide into a ZIP, or save the MP3 track.',
                'h1': 'TikTok photo slideshow.',
                'h1_sub': 'Watermark-free JPG & ZIP.',
                'lead': 'Save every photo from swipeable TikTok carousels at full resolution or extract the background sound as MP3.',
                'highlights': [
                    ('Individual slides or ZIP', 'Preview every slide in a TikTok Photo Mode post and download individually or together.'),
                    ('Original JPG clarity', 'Zero floating TikTok username stamps and no screenshot resolution loss.'),
                    ('Background audio included', 'Grab the trending soundtrack cleanly as 320 kbps MP3, M4A, or FLAC.'),
                ],
                'faqs': [
                    ('Can I save TikTok photo slideshows without the watermark?', 'Yes — Linkten extracts the clean source images without corner TikTok badges or UI overlays.'),
                    ('Can I download all slides at once in a ZIP?', 'Yes, multi-slide posts provide a single ZIP download alongside individual JPG cards.'),
                    ('Can I download the audio from a TikTok photo post?', 'Yes, you can also extract the background sound as MP3, M4A, or FLAC.'),
                    ('Do vm.tiktok.com and vt.tiktok.com short links work?', 'Yes, mobile short links copied from the TikTok app expand automatically.'),
                    ('Does it work on iPhone Safari without an app?', 'Yes, open Linkten in Safari or use the official iOS Shortcut to save straight to Apple Photos.'),
                ],
            },
            'de': {
                'title': 'TikTok Foto-Diashow ohne Wasserzeichen · Linkten',
                'desc': 'Lade TikTok-Foto-Karussells in voller JPG-Auflösung oder als ZIP ohne Logo herunter.',
                'h1': 'TikTok Foto-Diashow.',
                'h1_sub': 'Ohne Logo als JPG oder ZIP.',
                'lead': 'Alle Bilder eines TikTok-Foto-Posts einzeln oder als ZIP samt Tonspur speichern.',
                'highlights': [
                    ('Einzeln oder als ZIP', 'Alle Slides eines Karussells gebündelt laden.'),
                    ('Volle JPG-Qualität', 'Saubere Bilder ohne TikTok-Benutzernamen.'),
                    ('Inklusive Musik-MP3', 'Hintergrundton separat als MP3/FLAC sichern.'),
                ],
                'faqs': [
                    ('Sind die Fotos wasserzeichenfrei?', 'Ja, alle Slides werden im Original ohne TikTok-Logo geladen.'),
                    ('Gibt es einen ZIP-Download?', 'Ja, alle Fotos lassen sich zusammen als ZIP speichern.'),
                    ('Funktionieren vm.tiktok.com Links?', 'Ja, mobile Kurzlinks werden automatisch aufgelöst.'),
                ],
            },
            'es': {
                'title': 'Descargar Fotos y Carrusel de TikTok · Linkten',
                'desc': 'Guarda presentaciones de fotos de TikTok sin marca de agua en JPG original o ZIP, más audio MP3.',
                'h1': 'Carrusel de fotos TikTok.',
                'h1_sub': 'JPG original o ZIP sin logo.',
                'lead': 'Descarga todas las imágenes de una publicación de fotos de TikTok o extrae el audio en MP3.',
                'highlights': [
                    ('Todas en un ZIP', 'Descarga fotos sueltas o todo el carrusel junto.'),
                    ('Sin marca de agua', 'Imágenes limpias en resolución original sin recortes.'),
                    ('Audio MP3 incluido', 'Guarda la música de fondo como MP3 o FLAC.'),
                ],
                'faqs': [
                    ('¿Salen las fotos sin marca de agua?', 'Sí, se extraen las imágenes originales limpias.'),
                    ('¿Puedo bajar todo en un archivo ZIP?', 'Sí, los carruseles muestran un botón para descargar todo en ZIP.'),
                    ('¿Acepta enlaces vm.tiktok.com?', 'Sí, los enlaces cortos móviles funcionan automáticamente.'),
                ],
            },
            'fr': {
                'title': 'Télécharger Photos & Diaporama TikTok · Linkten',
                'desc': 'Téléchargez les diaporamas photo TikTok sans filigrane en JPG original ou en ZIP avec audio MP3.',
                'h1': 'Diaporama photo TikTok.',
                'h1_sub': 'JPG ou ZIP sans filigrane.',
                'lead': 'Enregistrez chaque photo d’un carrousel TikTok en qualité native ou récupérez la musique en MP3.',
                'highlights': [
                    ('À l’unité ou en ZIP', 'Téléchargez une photo précise ou tout le diaporama d’un coup.'),
                    ('Zéro filigrane', 'Images nettes sans logo ni capture d’écran floue.'),
                    ('Piste audio MP3', 'Extrayez la musique du diaporama en MP3 ou FLAC.'),
                ],
                'faqs': [
                    ('Les photos ont-elles un filigrane ?', 'Non, les images originales sont enregistrées sans badge TikTok.'),
                    ('Puis-je tout prendre en ZIP ?', 'Oui, un bouton ZIP regroupe toutes les diapositives.'),
                    ('Les liens courts vm.tiktok.com marchent ?', 'Oui, ils sont résolus automatiquement.'),
                ],
            },
            'pt': {
                'title': 'Baixar Fotos e Carrossel do TikTok · Linkten',
                'desc': 'Baixe slides de fotos do TikTok sem marca d’água em JPG original ou ZIP com áudio MP3.',
                'h1': 'Fotos e slides do TikTok.',
                'h1_sub': 'JPG limpo ou pacote ZIP.',
                'lead': 'Salve todas as imagens de carrosséis de fotos do TikTok na qualidade original ou baixe o MP3.',
                'highlights': [
                    ('Fotos soltas ou ZIP', 'Baixe cada foto separada ou todo o álbum em ZIP.'),
                    ('Sem marca d’água', 'Qualidade JPG nativa sem o logo flutuante do TikTok.'),
                    ('Música de fundo MP3', 'Extraia também o áudio da postagem em MP3 ou FLAC.'),
                ],
                'faqs': [
                    ('As fotos saem sem marca d’água?', 'Sim, todas as imagens são baixadas limpas na resolução original.'),
                    ('Tem opção de baixar tudo em ZIP?', 'Sim, o botão de ZIP empacota todos os slides de uma vez.'),
                    ('Funciona com links vm.tiktok.com?', 'Sim, links curtos copiados do app são aceitos automaticamente.'),
                ],
            },
        },
    },
    'reddit-sesli-video-indir': {
        'platform': 'Reddit Audio+Video',
        'placeholder': 'https://www.reddit.com/r/.../comments/...',
        'short_label': {'tr': 'Reddit Sesli Video', 'en': 'Reddit with Audio', 'de': 'Reddit mit Ton', 'es': 'Reddit con Audio', 'fr': 'Reddit avec Son', 'pt': 'Reddit com Áudio'},
        'copy': {
            'tr': {
                'title': 'Reddit Sesli Video İndir — MP4 & Galeri ZIP · Linkten',
                'desc': 'Reddit v.redd.it ve /s/ paylaşımlarını sesle birleştirilmiş tek HD MP4 dosyası olarak indir; çoklu Reddit galerilerini ZIP kaydet.',
                'h1': 'Reddit sesli video indir.',
                'h1_sub': 'Görüntü ve ses birleştirilir.',
                'lead': 'Reddit’te ayrı tutulan DASH video ve ses akışlarını otomatik birleştirip sessiz inme sorununu çözer.',
                'highlights': [
                    ('Otomatik ses birleştirme', 'Reddit’in ayrı sunduğu video ve sesi FFmpeg ile kayıpsız tek MP4 içinde birleştirir.'),
                    ('Mobil /s/ link tam desteği', 'Reddit uygulamasından kopyalanan kısa /s/... ve v.redd.it linklerini doğrudan çözer.'),
                    ('Çoklu galeri & MP3', 'Reddit fotoğraf galerilerini ZIP olarak, videoların sesini MP3 olarak kaydeder.'),
                ],
                'faqs': [
                    ('Reddit videoları normalde neden sessiz iner?', 'Reddit yüksek kaliteli videoların görüntü (DASH) ve ses akışlarını ayrı dosyalarda saklar. Linkten indirme sırasında ikisini otomatik birleştirir.'),
                    ('Reddit mobil uygulamasındaki /s/ kısa linkleri çalışır mı?', 'Evet; Reddit uygulamasından Paylaş → Bağlantıyı Kopyala dediğiniz /s/... bağlantıları doğrudan asıl gönderiye çözülür.'),
                    ('v.redd.it doğrudan medya bağlantıları desteklenir mi?', 'Evet; hem subreddit gönderi URL’leri hem v.redd.it bağlantıları tek kutuda hazırlanır.'),
                    ('Reddit çoklu fotoğraf galerileri tek seferde indirilebilir mi?', 'Evet; birden çok resim içeren gönderiler tekil JPG veya toplu ZIP arşivi olarak indirilebilir.'),
                    ('Sadece sesli Reddit videosunun sesini MP3 alabilir miyim?', 'Evet; ses içeren Reddit kliplerini 320 kbps MP3, M4A veya FLAC formatında kaydedebilirsiniz.'),
                ],
            },
            'en': {
                'title': 'Reddit Video Downloader with Audio (MP4) · Linkten',
                'desc': 'Download Reddit videos with audio merged cleanly into one HD MP4. Works with mobile /s/ share links, v.redd.it, and Reddit photo galleries.',
                'h1': 'Reddit video with audio.',
                'h1_sub': 'Video & sound merged cleanly.',
                'lead': 'Never get a muted Reddit download again: Linkten automatically muxes DASH video and audio streams.',
                'highlights': [
                    ('Zero muted downloads', 'Reddit splits video and audio tracks; Linkten merges both seamlessly into one MP4.'),
                    ('Mobile /s/ link support', 'Paste modern reddit.com/r/.../s/... share links or v.redd.it URLs straight from the app.'),
                    ('Galleries & MP3 audio', 'Save multi-image Reddit posts as ZIP or extract audio as 320 kbps MP3.'),
                ],
                'faqs': [
                    ('Why do Reddit downloads often have no sound?', 'Reddit hosts video and audio in separate DASH streams. Linkten automatically merges both into one playable MP4 file.'),
                    ('Do Reddit mobile /s/ share links work?', 'Yes — shortened /s/... links copied from the iOS and Android Reddit apps resolve automatically.'),
                    ('Are v.redd.it URLs supported too?', 'Yes, paste standard thread URLs or direct v.redd.it links interchangeably.'),
                    ('Can I download multi-photo Reddit galleries?', 'Yes, gallery posts list every high-resolution photo individually and offer a ZIP bundle.'),
                    ('Are pop-up ads shown or logins required?', 'Never. Public Reddit threads download directly in one clean ad-free screen.'),
                ],
            },
            'de': {
                'title': 'Reddit Video mit Ton herunterladen (MP4) · Linkten',
                'desc': 'Lade Reddit-Videos inklusive Tonspur als eine MP4-Datei herunter. Unterstützt /s/-Links und Galerien.',
                'h1': 'Reddit Video mit Ton.',
                'h1_sub': 'Automatisch gemuxt als MP4.',
                'lead': 'Linkten verbindet getrennte Reddit-Video- und Audiostreams automatisch zu einer sauberen MP4.',
                'highlights': [
                    ('Video + Ton kombiniert', 'Nie wieder stumme Reddit-Downloads dank Server-Muxing.'),
                    ('Mobile /s/-Kurzlinks', 'Teilen-Links aus der Reddit-App werden direkt aufgelöst.'),
                    ('Galerien als ZIP', 'Mehrteilige Bild-Posts einzeln oder als ZIP laden.'),
                ],
                'faqs': [
                    ('Warum haben Reddit-Videos sonst keinen Ton?', 'Reddit trennt Bild und Ton in DASH-Streams; Linkten führt beide automatisch zusammen.'),
                    ('Funktionieren /s/-App-Links?', 'Ja, mobile Kurzlinks werden direkt unterstützt.'),
                    ('Kann ich Bild-Galerien laden?', 'Ja, als Einzelbilder oder gebündelte ZIP-Datei.'),
                ],
            },
            'es': {
                'title': 'Descargar Videos de Reddit con Audio · Linkten',
                'desc': 'Guarda videos de Reddit con el audio combinado en un MP4 HD. Compatible con enlaces móviles /s/.',
                'h1': 'Videos de Reddit con audio.',
                'h1_sub': 'Video y sonido unidos en MP4.',
                'lead': 'Linkten fusiona automáticamente las pistas de video y audio de Reddit para evitar clips sin sonido.',
                'highlights': [
                    ('Audio incluido siempre', 'Combina video y audio DASH de Reddit automáticamente.'),
                    ('Enlaces móviles /s/', 'Funciona con URLs cortas de la app y v.redd.it.'),
                    ('Galerías y MP3', 'Descarga álbumes en ZIP o extrae el sonido en MP3.'),
                ],
                'faqs': [
                    ('¿Por qué otros sitios descargan Reddit sin audio?', 'Reddit separa video y sonido; Linkten los une al instante en el servidor.'),
                    ('¿Funcionan los enlaces /s/ del móvil?', 'Sí, se resuelven directamente sin pasos extra.'),
                    ('¿Puedo bajar galerías de varias fotos?', 'Sí, foto por foto o todo en un archivo ZIP.'),
                ],
            },
            'fr': {
                'title': 'Télécharger Vidéo Reddit avec Son (MP4) · Linkten',
                'desc': 'Téléchargez les vidéos Reddit avec audio fusionné en MP4 HD. Compatible liens mobiles /s/.',
                'h1': 'Vidéo Reddit avec son.',
                'h1_sub': 'Image et audio fusionnés en MP4.',
                'lead': 'Linkten assemble automatiquement les flux vidéo et audio séparés de Reddit sans perte de qualité.',
                'highlights': [
                    ('Fini les vidéos muettes', 'Fusion automatique des pistes vidéo et audio Reddit.'),
                    ('Liens mobiles /s/', 'Accepte les liens courts de l’application et v.redd.it.'),
                    ('Galeries en ZIP', 'Téléchargez les albums multi-photos en ZIP ou le son en MP3.'),
                ],
                'faqs': [
                    ('Pourquoi les vidéos Reddit sont souvent muettes ?', 'Reddit sépare la vidéo de l’audio ; Linkten les fusionne automatiquement.'),
                    ('Les liens /s/ de l’app fonctionnent-ils ?', 'Oui, ils sont pris en charge directement.'),
                    ('Puis-je sauver une galerie photo ?', 'Oui, image par image ou en archive ZIP.'),
                ],
            },
            'pt': {
                'title': 'Baixar Vídeo do Reddit com Áudio (MP4) · Linkten',
                'desc': 'Baixe vídeos do Reddit com áudio unido em um único MP4 HD. Aceita links móveis /s/ e galerias.',
                'h1': 'Vídeo do Reddit com áudio.',
                'h1_sub': 'Vídeo e som unidos em MP4.',
                'lead': 'O Linkten junta automaticamente as faixas separadas do Reddit para você nunca baixar clipes mudos.',
                'highlights': [
                    ('Com áudio garantido', 'Une vídeo e áudio DASH do Reddit sem perda de qualidade.'),
                    ('Links curtos /s/', 'Funciona com links do app do Reddit e v.redd.it.'),
                    ('Galerias e MP3', 'Baixe álbuns de fotos em ZIP ou extraia o áudio em MP3.'),
                ],
                'faqs': [
                    ('Por que vídeos do Reddit baixam sem som?', 'O Reddit separa imagem e áudio; o Linkten combina os dois em um MP4.'),
                    ('Aceita links /s/ do celular?', 'Sim, os links compartilhados do app funcionam direto.'),
                    ('Consigo baixar galerias de fotos?', 'Sim, individualmente ou todas juntas em ZIP.'),
                ],
            },
        },
    },
    'instagram-karusel-indir': {
        'platform': 'Instagram Carousel',
        'placeholder': 'https://www.instagram.com/p/...',
        'short_label': {'tr': 'Instagram Karusel ZIP', 'en': 'Instagram Carousel', 'de': 'Instagram Karussell', 'es': 'Carrusel IG', 'fr': 'Carrousel IG', 'pt': 'Carrossel IG'},
        'copy': {
            'tr': {
                'title': 'Instagram Karusel & Çoklu Fotoğraf ZIP İndir · Linkten',
                'desc': 'Instagram çoklu fotoğraf ve video karusellerini ekran görüntüsü almadan orijinal çözünürlükte tek tek veya tek ZIP arşivi olarak indir.',
                'h1': 'Instagram karusel indir.',
                'h1_sub': 'Tüm slaytlar tek ZIP’te.',
                'lead': 'Birden fazla fotoğraf ve video içeren Instagram gönderilerindeki tüm kareleri tam netlikte tek tıkla al.',
                'highlights': [
                    ('Tek tıkla tümünü ZIP al', '10+ slayttan oluşan karuselleri tek tek uğraşmadan tek arşivde indir.'),
                    ('Karma fotoğraf & video desteği', 'Aynı gönderideki hem JPG fotoğrafları hem HD MP4 klipleri ayrı ayrı listeler.'),
                    ('Oturum ve şifre gerekmez', 'Herkese açık gönderi bağlantısını yapıştırman yeterli; ?igsh= eki sorun çıkarmaz.'),
                ],
                'faqs': [
                    ('Instagram karusel gönderisindeki tüm fotoğrafları tek seferde nasıl indiririm?', 'Gönderi linkini yapıştırdığında tüm slaytlar ayrı kartlarda açılır; istersen tekil görselleri seçebilir, istersen Tümünü ZIP indir butonuna basabilirsin.'),
                    ('Fotoğraf ve video karışık karuseller de desteklenir mi?', 'Evet; karma gönderilerdeki tüm JPG kareler ve MP4 video klipler aynı anda çözülür.'),
                    ('Ekran görüntüsü almaya göre kalite farkı var mı?', 'Evet; ekran görüntüsü çözünürlüğü kırpar ve simge ekler. Linkten doğrudan Instagram sunucusundaki tam çözünürlüklü dosyayı indirir.'),
                    ('Gizli hesapların karusel gönderileri indirilebilir mi?', 'Hayır; yalnızca herkese açık hesapların gönderileri işlenir, özel hesapların gizliliği korunur.'),
                    ('Mobil bağlantının sonundaki ?igsh= ekini silmeli miyim?', 'Gerekmez; kopyaladığın bağlantıyı olduğu gibi yapıştırabilirsin.'),
                ],
            },
            'en': {
                'title': 'Instagram Carousel & Bulk Photo Downloader · Linkten',
                'desc': 'Save every photo and video from multi-slide Instagram carousel posts in full resolution individually or inside one clean ZIP archive.',
                'h1': 'Instagram carousel.',
                'h1_sub': 'Every slide in one ZIP.',
                'lead': 'Skip blurry screenshots: inspect every photo and clip in a multi-item Instagram post and save cleanly.',
                'highlights': [
                    ('One-click ZIP archive', 'Download an entire multi-photo carousel bundle instead of saving slides one by one.'),
                    ('Mixed photo & video slides', 'Handles posts combining high-resolution JPG images and vertical MP4 clips.'),
                    ('No Instagram login needed', 'Paste any public post link with zero pop-ups or tracking cookie prompts.'),
                ],
                'faqs': [
                    ('How do I download all photos from an Instagram carousel at once?', 'Paste the public post URL and every slide appears in a preview grid with both individual downloads and a unified ZIP button.'),
                    ('Does it handle carousels with both photos and videos?', 'Yes — both high-res JPG slides and MP4 video clips inside the same post are extracted cleanly.'),
                    ('Is the quality better than taking screenshots?', 'Yes. You get the full original resolution files without phone bezels, crop marks, or overlay icons.'),
                    ('Can I download carousels from private Instagram profiles?', 'No. Only public profile posts are accessible; private follower-only accounts are respected.'),
                    ('Should I remove ?igsh= tracking strings from the URL?', 'No, paste the raw Instagram link directly and Linkten cleans tracking parameters automatically.'),
                ],
            },
            'de': {
                'title': 'Instagram Karussell & Fotos als ZIP laden · Linkten',
                'desc': 'Speichere alle Fotos und Videos aus mehrteiligen Instagram-Karussell-Posts einzeln oder als ZIP.',
                'h1': 'Instagram Karussell.',
                'h1_sub': 'Alle Slides als ZIP laden.',
                'lead': 'Schluss mit Screenshots: Alle Bilder und Clips eines Karussells in voller Auflösung herunterladen.',
                'highlights': [
                    ('Ein-Klick-ZIP-Archiv', 'Alle Slides gebündelt in einem sauberen Archiv speichern.'),
                    ('Foto & Video gemischt', 'Erkennt sowohl JPG-Bilder als auch MP4-Clips im selben Post.'),
                    ('Ohne Instagram-Login', 'Funktioniert direkt mit öffentlichen Links ohne Konto.'),
                ],
                'faqs': [
                    ('Kann ich alle Bilder auf einmal laden?', 'Ja, über die ZIP-Schaltfläche lädst du alle Slides zusammen.'),
                    ('Werden gemischte Posts unterstützt?', 'Ja, Fotos und Videos im selben Karussell werden komplett gelistet.'),
                    ('Brauche ich einen Account?', 'Nein, öffentliche Beiträge funktionieren ohne Anmeldung.'),
                ],
            },
            'es': {
                'title': 'Descargar Carrusel y Fotos de Instagram · Linkten',
                'desc': 'Guarda todas las fotos y videos de carruseles de Instagram en resolución original o en un único ZIP.',
                'h1': 'Carrusel de Instagram.',
                'h1_sub': 'Todas las fotos en un ZIP.',
                'lead': 'Evita capturas borrosas: extrae cada imagen y video de publicaciones múltiples al instante.',
                'highlights': [
                    ('Archivo ZIP en un clic', 'Baja todas las diapositivas del carrusel juntas en ZIP.'),
                    ('Fotos y videos mixtos', 'Soporta álbumes que combinan imágenes JPG y clips MP4.'),
                    ('Sin iniciar sesión', 'Pega cualquier enlace público sin dar tu contraseña.'),
                ],
                'faqs': [
                    ('¿Puedo descargar todo el carrusel de una vez?', 'Sí, tienes descarga individual y un botón para bajar todo en ZIP.'),
                    ('¿Funciona con publicaciones mixtas de foto y video?', 'Sí, separa cada imagen JPG y clip MP4 automáticamente.'),
                    ('¿Requiere contraseña de Instagram?', 'No, funciona directo con publicaciones públicas.'),
                ],
            },
            'fr': {
                'title': 'Télécharger Carrousel & Photos Instagram · Linkten',
                'desc': 'Enregistrez toutes les photos et vidéos d’un carrousel Instagram en qualité native ou en un seul ZIP.',
                'h1': 'Carrousel Instagram.',
                'h1_sub': 'Toutes les slides en un ZIP.',
                'lead': 'Oubliez les captures d’écran : récupérez chaque photo et vidéo d’une publication multiple.',
                'highlights': [
                    ('Archive ZIP en 1 clic', 'Téléchargez tout le carrousel d’un coup sans sauver une par une.'),
                    ('Photos & vidéos mixtes', 'Prend en charge les carrousels mêlant images JPG et clips MP4.'),
                    ('Sans connexion Instagram', 'Collez simplement un lien public sans mot de passe.'),
                ],
                'faqs': [
                    ('Puis-je tout télécharger en une fois ?', 'Oui, chaque slide s’affiche et peut être regroupée en ZIP.'),
                    ('Ça marche avec photos et vidéos mêlées ?', 'Oui, chaque média du post est extrait séparément.'),
                    ('Dois-je me connecter ?', 'Non, les publications publiques fonctionnent sans compte.'),
                ],
            },
            'pt': {
                'title': 'Baixar Carrossel e Fotos do Instagram · Linkten',
                'desc': 'Baixe todas as fotos e vídeos de carrosséis do Instagram em alta resolução ou tudo junto em um ZIP.',
                'h1': 'Carrossel do Instagram.',
                'h1_sub': 'Todas as fotos em um ZIP.',
                'lead': 'Chega de tirar print: salve cada foto e vídeo de posts múltiplos com resolução original.',
                'highlights': [
                    ('Pacote ZIP em 1 clique', 'Baixe todos os slides de uma só vez ou escolha imagens avulsas.'),
                    ('Fotos e vídeos juntos', 'Lista imagens JPG e vídeos MP4 do mesmo carrossel.'),
                    ('Sem login no Instagram', 'Funciona direto em posts públicos sem pedir senha.'),
                ],
                'faqs': [
                    ('Consigo baixar todas as fotos de uma vez?', 'Sim, o botão de ZIP empacota todos os itens do carrossel.'),
                    ('Aceita carrossel com foto e vídeo misturados?', 'Sim, todos os arquivos JPG e MP4 são extraídos juntos.'),
                    ('Precisa fazer login?', 'Não, basta colar o link de um perfil público.'),
                ],
            },
        },
    },
    'x-gif-indir': {
        'platform': 'X GIF',
        'placeholder': 'https://x.com/kullanici/status/...',
        'short_label': {'tr': 'X (Twitter) GIF', 'en': 'X (Twitter) GIF', 'de': 'X (Twitter) GIF', 'es': 'GIF de X', 'fr': 'GIF de X', 'pt': 'GIF do X'},
        'copy': {
            'tr': {
                'title': 'X (Twitter) GIF İndir — MP4, GIF & WebP · Linkten',
                'desc': 'X (Twitter) gönderilerindeki hareketli GIF’leri yüksek kaliteli MP4, gerçek animasyonlu GIF veya WhatsApp WebP çıkartması olarak indir.',
                'h1': 'X (Twitter) GIF indir.',
                'h1_sub': 'MP4, gerçek GIF veya WebP.',
                'lead': 'X üzerinde MP4 döngüsü olarak sunulan GIF’leri doğrudan cihazına kaydet veya gerçek GIF’e çevir.',
                'highlights': [
                    ('MP4 veya gerçek .gif seçimi', 'X GIF’lerini orijinal keskinlikte MP4 ya da klasik .gif dosyası olarak al.'),
                    ('WhatsApp WebP dönüştürme', 'Aynı tweet GIF’ini doğrudan hareketli WhatsApp çıkartması (WebP) olarak indir.'),
                    ('x.com & twitter.com uyumlu', 'Eski ve yeni tüm tweet linkleri ile takip ekleri otomatik çözülür.'),
                ],
                'faqs': [
                    ('X (Twitter)’dan kaydedilen GIF neden bilgisayarda MP4 açılıyor?', 'X platformu bant genişliği ve kalite için yüklenen GIF’leri teknik olarak döngüsel MP4 videoya çevirir. Linkten hem orijinal MP4’ü hem de istersen gerçek .gif dönüşümünü sunar.'),
                    ('Tweet GIF’ini WhatsApp çıkartması olarak indirebilir miyim?', 'Evet; çıktıyı Hareketli WebP olarak seçtiğinde WhatsApp uyumlu dosya hazırlanır.'),
                    ('Bir tweette birden fazla video veya görsel varsa hepsi iner mi?', 'Evet; karma tweet gönderilerindeki tüm video, GIF ve yüksek çözünürlüklü fotoğraflar ayrı ayrı listelenir.'),
                    ('Mobil X uygulamasından kopyalanan linkteki ?s=20 gibi ekleri silmeli miyim?', 'Hayır; paylaşım linkini olduğu gibi yapıştırman yeterli.'),
                    ('iPhone’da X GIF’i nasıl kaydedilir?', 'MP4 sürümünü indirip Fotoğraflar’a kaydedebilir ya da Linkten iOS Kestirmesi ile tek dokunuşta galeriye alabilirsin.'),
                ],
            },
            'en': {
                'title': 'X (Twitter) GIF Downloader — MP4 & GIF · Linkten',
                'desc': 'Download GIFs from X (Twitter) posts as crisp looping MP4, true animated .gif files, or lightweight WhatsApp WebP stickers — zero ads.',
                'h1': 'X (Twitter) GIF saver.',
                'h1_sub': 'Looping MP4 or real GIF.',
                'lead': 'Save X post GIFs at native clarity as MP4 or convert them directly into animated GIF or WebP stickers.',
                'highlights': [
                    ('MP4 or real .gif export', 'Download the crisp native looping MP4 or convert cleanly into a shareable .gif.'),
                    ('Instant WhatsApp stickers', 'Switch output to Animated WebP to turn any X reaction GIF into a sticker.'),
                    ('x.com & twitter.com ready', 'Handles both x.com and legacy twitter.com links plus tracking parameters.'),
                ],
                'faqs': [
                    ('Why does Twitter/X store GIFs as MP4 videos?', 'X converts uploaded GIFs into MP4 loops for speed and sharpness. Linkten lets you save either the clean MP4 or convert back to a standard .gif file.'),
                    ('Can I export an X GIF as a WhatsApp sticker?', 'Yes — pick Animated WebP export on the options card to download a ready sticker.'),
                    ('What if a tweet has multiple videos or photos?', 'Every video, GIF, and full-res JPG image attached to the tweet is listed individually.'),
                    ('Do mobile share URLs with ?s=20 work directly?', 'Yes, paste the raw x.com or twitter.com link without trimming query strings.'),
                    ('Does it work without logging into X?', 'Yes, public X posts work instantly without an account or pop-up ads.'),
                ],
            },
            'de': {
                'title': 'X (Twitter) GIF Downloader — MP4 & WebP · Linkten',
                'desc': 'Lade animierte GIFs von X (Twitter) als scharfes MP4, echtes GIF oder WhatsApp-WebP-Sticker.',
                'h1': 'X (Twitter) GIF laden.',
                'h1_sub': 'Als MP4, GIF oder WebP.',
                'lead': 'Speichere X-GIFs in Originalqualität oder wandle sie direkt in animierte GIF- bzw. WebP-Sticker um.',
                'highlights': [
                    ('MP4 & echtes .gif', 'Wähle zwischen nativem MP4-Loop oder universellem GIF.'),
                    ('WhatsApp WebP bereit', 'Direkter Export als leichter WebP-Sticker.'),
                    ('x.com & twitter.com', 'Unterstützt alte und neue Tweet-Links automatisch.'),
                ],
                'faqs': [
                    ('Warum speichert X GIFs als MP4?', 'Für bessere Qualität wandelt X GIFs in MP4 um; Linkten bietet MP4 und echtes GIF.'),
                    ('Funktionieren mobile Links mit ?s=20?', 'Ja, Linkten bereinigt Parameter automatisch.'),
                    ('Gibt es Werbung?', 'Nein, 100 % werbefrei ohne Login.'),
                ],
            },
            'es': {
                'title': 'Descargar GIF de X (Twitter) en MP4 y GIF · Linkten',
                'desc': 'Guarda GIFs de X (Twitter) en MP4 nítido, archivo .gif real o sticker WebP para WhatsApp sin anuncios.',
                'h1': 'Descargar GIF de X.',
                'h1_sub': 'En MP4, GIF o WebP.',
                'lead': 'Baja GIFs de publicaciones en X con calidad nativa o conviértelos en GIF/WebP animados.',
                'highlights': [
                    ('MP4 o .gif real', 'Elige entre el bucle MP4 original o formato GIF clásico.'),
                    ('Stickers para WhatsApp', 'Exporta el GIF del tuit directo en WebP animado.'),
                    ('x.com y twitter.com', 'Compatible con cualquier enlace de publicación pública.'),
                ],
                'faqs': [
                    ('¿Por qué los GIFs de X son archivos MP4?', 'X convierte los GIFs en MP4; Linkten te deja bajar el MP4 o convertirlo a .gif.'),
                    ('¿Sirven enlaces con ?s=20?', 'Sí, no hace falta limpiar el enlace antes de pegarlo.'),
                    ('¿Puedo descargar imágenes adjuntas?', 'Sí, todas las fotos y videos del tuit se muestran por separado.'),
                ],
            },
            'fr': {
                'title': 'Télécharger GIF X (Twitter) en MP4 · Linkten',
                'desc': 'Téléchargez les GIF de X (Twitter) en MP4 net, vrai fichier .gif ou sticker WebP animé.',
                'h1': 'Télécharger GIF X.',
                'h1_sub': 'En MP4, GIF ou WebP.',
                'lead': 'Enregistrez les GIF de X en qualité native ou convertissez-les en GIF/WebP animés sans pub.',
                'highlights': [
                    ('MP4 ou vrai .gif', 'Choisissez la boucle MP4 nette ou la conversion .gif.'),
                    ('Stickers WhatsApp WebP', 'Exportez directement en sticker animé WebP.'),
                    ('x.com & twitter.com', 'Prend en charge les liens anciens et récents.'),
                ],
                'faqs': [
                    ('Pourquoi X enregistre les GIF en MP4 ?', 'X compresse les GIF en boucles MP4 ; Linkten propose MP4 et vrai GIF.'),
                    ('Les paramètres ?s=20 posent problème ?', 'Non, ils sont gérés automatiquement.'),
                    ('Faut-il un compte X ?', 'Non, les posts publics fonctionnent sans connexion.'),
                ],
            },
            'pt': {
                'title': 'Baixar GIF do X (Twitter) em MP4 e WebP · Linkten',
                'desc': 'Baixe GIFs do X (Twitter) em MP4 nítido, arquivo .gif real ou figurinha WebP animada sem anúncios.',
                'h1': 'Baixar GIF do X (Twitter).',
                'h1_sub': 'Em MP4, GIF ou WebP.',
                'lead': 'Salve GIFs do X na qualidade original em MP4 ou converta para GIF ou figurinha WebP.',
                'highlights': [
                    ('MP4 ou .gif real', 'Escolha o loop MP4 nativo ou a conversão clássica em .gif.'),
                    ('Figurinha para WhatsApp', 'Exporte direto como WebP animado pronto para conversar.'),
                    ('x.com e twitter.com', 'Reconhece links antigos e novos sem limpar parâmetros.'),
                ],
                'faqs': [
                    ('Por que o X usa MP4 para GIFs?', 'O X converte GIFs em MP4 por velocidade; o Linkten entrega MP4 e .gif.'),
                    ('Links móveis com ?s=20 funcionam?', 'Sim, cole o link completo direto do aplicativo.'),
                    ('Precisa fazer login no X?', 'Não, basta colar qualquer post público.'),
                ],
            },
        },
    },
}

_SPECS_BY_SLUG = {
    'youtube-video-indir': {
        'formats': 'MP4 (4K 2160p, 1440p, 1080p, 720p) · GIF / WebP · SRT / VTT · MP3 / FLAC',
        'links': 'youtube.com/watch?v=... · youtu.be/... · youtube.com/shorts/... · youtube.com/playlist?list=...',
    },
    'youtube-mp3-indir': {
        'formats': 'MP3 (320 / 192 / 128 kbps) · M4A · Opus · FLAC · ZIP (Playlist)',
        'links': 'music.youtube.com/watch?v=... · youtube.com/watch?v=... · music.youtube.com/playlist?list=...',
    },
    'instagram-video-indir': {
        'formats': 'HD MP4 (Reels & Video) · JPG (Original) · ZIP (Carousel) · MP3 / FLAC',
        'links': 'instagram.com/reel/... · instagram.com/p/... · instagram.com/reels/...',
    },
    'tiktok-video-indir': {
        'formats': 'HD MP4 (No Watermark) · JPG / ZIP (Photo Slides) · MP3 / M4A / FLAC',
        'links': 'tiktok.com/@user/video/... · tiktok.com/@user/photo/... · vm.tiktok.com/... · vt.tiktok.com/...',
    },
    'x-video-indir': {
        'formats': 'HD MP4 (1080p / 720p / Source) · GIF / WebP · JPG / ZIP · MP3',
        'links': 'x.com/user/status/... · twitter.com/user/status/...',
    },
    'spotify-muzik-indir': {
        'formats': 'MP3 (320 / 192 / 128 kbps) · M4A · Opus · FLAC · ZIP (Album / Playlist)',
        'links': 'open.spotify.com/track/... · open.spotify.com/album/... · open.spotify.com/playlist/...',
    },
    'facebook-video-indir': {
        'formats': 'HD MP4 (1080p / 720p / SD) · GIF / WebP · MP3 / M4A / FLAC',
        'links': 'facebook.com/watch/?v=... · facebook.com/reel/... · fb.watch/...',
    },
    'reddit-video-indir': {
        'formats': 'HD MP4 (Video + Audio Muxed) · GIF / WebP · MP3 / FLAC',
        'links': 'reddit.com/r/.../comments/... · reddit.com/r/.../s/... · v.redd.it/...',
    },
    'soundcloud-muzik-indir': {
        'formats': 'MP3 (320 / 192 / 128 kbps) · M4A · Opus · FLAC (Cover Art + Loudnorm)',
        'links': 'soundcloud.com/artist/track · soundcloud.com/artist/sets/... · on.soundcloud.com/...',
    },
    'pinterest-indir': {
        'formats': 'HD MP4 · GIF / WebP · MP3 / M4A / FLAC',
        'links': 'pinterest.com/pin/... · pin.it/...',
    },
    'threads-video-indir': {
        'formats': 'HD MP4 · JPG (Original) · ZIP (Carousel) · MP3 / FLAC',
        'links': 'threads.net/@user/post/... · threads.com/@user/post/...',
    },
    'bluesky-video-indir': {
        'formats': 'HD MP4 · GIF / WebP · MP3 / M4A / FLAC',
        'links': 'bsky.app/profile/.../post/...',
    },
    'twitch-klip-indir': {
        'formats': '1080p 60fps MP4 · Trimmed VOD MP4 · GIF / WebP · MP3',
        'links': 'clips.twitch.tv/... · twitch.tv/channel/clip/... · twitch.tv/videos/...',
    },
    'vimeo-video-indir': {
        'formats': 'MP4 (4K / 1440p / 1080p / 720p) · SRT / VTT · MP3 / FLAC',
        'links': 'vimeo.com/... · player.vimeo.com/video/...',
    },
    'iphone-video-indir': {
        'formats': 'iOS-ready H.264/AAC MP4 · Apple Photos Direct Save · MP3 / M4A / FLAC · ZIP',
        'links': 'YouTube · Instagram Reels · TikTok · X · Spotify · Threads · Reddit · +7',
    },
    'youtube-altyazi-indir': {
        'formats': 'SRT (UTF-8) · VTT (WebVTT) · MP4 with Embedded Subtitles',
        'links': 'youtube.com/watch?v=... · youtu.be/... · youtube.com/shorts/... · vimeo.com/...',
    },
    'youtube-video-kirpma': {
        'formats': 'Trimmed 4K / 1080p MP4 · Trimmed 320 kbps MP3 / FLAC · Chapter Slices',
        'links': 'youtube.com/watch?v=... · twitch.tv/videos/... · x.com/... · vimeo.com/...',
    },
    'video-gif-yap': {
        'formats': 'Animated GIF (up to 20s) · Animated WebP Sticker (WhatsApp / Telegram)',
        'links': 'youtube.com/... · instagram.com/reel/... · tiktok.com/... · x.com/... · clips.twitch.tv/...',
    },
    'chrome-video-indirme-eklentisi': {
        'formats': '4K MP4 · 320 kbps MP3 · FLAC · Photo ZIP · Omnibox Song Search (Manifest V3)',
        'links': 'Chrome · Brave · Microsoft Edge · Opera · Vivaldi',
    },
    'video-whatsapp-cikartma-yap': {
        'formats': 'Animated WebP Sticker (WhatsApp / Telegram) · Animated GIF (up to 20s)',
        'links': 'youtube.com/... · instagram.com/reel/... · tiktok.com/... · x.com/... · clips.twitch.tv/...',
    },
    'tiktok-fotograf-slayt-indir': {
        'formats': 'Full-res JPG (No Watermark) · ZIP Archive · MP3 / M4A / FLAC (Background Sound)',
        'links': 'tiktok.com/@user/photo/... · vm.tiktok.com/... · vt.tiktok.com/...',
    },
    'reddit-sesli-video-indir': {
        'formats': 'HD MP4 (DASH Video + Audio Muxed) · Photo Gallery ZIP · GIF / WebP · MP3 / FLAC',
        'links': 'reddit.com/r/.../comments/... · reddit.com/r/.../s/... · v.redd.it/...',
    },
    'instagram-karusel-indir': {
        'formats': 'Full-res JPG Slides · HD MP4 Clips · One-Click ZIP Bundle · MP3 / FLAC',
        'links': 'instagram.com/p/... · instagram.com/reel/... · threads.net/@user/post/...',
    },
    'x-gif-indir': {
        'formats': 'Looping HD MP4 · Animated GIF (.gif) · Animated WebP Sticker · JPG / ZIP',
        'links': 'x.com/user/status/... · twitter.com/user/status/...',
    },
}


def landing_slugs() -> tuple[str, ...]:
    return tuple(LANDING_PAGES.keys())


def platform_landing_slugs() -> tuple[str, ...]:
    feature_set = set(FEATURE_SLUGS)
    return tuple(s for s in LANDING_PAGES.keys() if s not in feature_set)


def feature_landing_slugs() -> tuple[str, ...]:
    return tuple(s for s in FEATURE_SLUGS if s in LANDING_PAGES)


def slug_for_lang(tr_slug: str, lang: str | None) -> str | None:
    clean_slug = str(tr_slug or '').strip().strip('/')
    clean_lang = i18n.normalize_lang(lang) or i18n.DEFAULT_LANG
    if clean_lang == i18n.DEFAULT_LANG:
        return clean_slug if clean_slug in LANDING_PAGES else None
    mapping = LOCALIZED_SLUGS_BY_LANG.get(clean_lang)
    if not mapping:
        return None
    return mapping.get(clean_slug)


def tr_slug_from_lang(lang: str | None, loc_slug: str) -> str | None:
    clean_lang = i18n.normalize_lang(lang) or i18n.DEFAULT_LANG
    clean_slug = str(loc_slug or '').strip().strip('/')
    if clean_lang == i18n.DEFAULT_LANG:
        return clean_slug if clean_slug in LANDING_PAGES else None
    return (TR_SLUG_BY_LOCALIZED.get(clean_lang) or {}).get(clean_slug)


def en_slug_for(tr_slug: str) -> str | None:
    return slug_for_lang(tr_slug, 'en')


def tr_slug_from_en(en_slug: str) -> str | None:
    return tr_slug_from_lang('en', en_slug)


def href_for_slug(tr_slug: str, lang: str | None) -> str:
    """Build relative href from app root for a landing page in the active language."""
    clean = i18n.normalize_lang(lang) or i18n.DEFAULT_LANG
    if clean in SUBFOLDER_LANGS:
        loc_s = slug_for_lang(tr_slug, clean)
        if loc_s:
            return f'{clean}/{loc_s}'
    if clean != i18n.DEFAULT_LANG:
        return f'{tr_slug}?lang={clean}'
    return tr_slug


def home_href_for_lang(lang: str | None) -> str:
    clean = i18n.normalize_lang(lang) or i18n.DEFAULT_LANG
    if clean in SUBFOLDER_LANGS:
        return f'{clean}/'
    if clean != i18n.DEFAULT_LANG:
        return f'./?lang={clean}'
    return './'


def get_how_steps(lang: str | None) -> list[tuple[str, str]]:
    clean = i18n.normalize_lang(lang) or i18n.DEFAULT_LANG
    ui = _CHROME_UI.get(clean) or _CHROME_UI['en']
    return [
        (ui['step1_t'], ui['step1_d']),
        (ui['step2_t'], ui['step2_d']),
        (ui['step3_t'], ui['step3_d']),
    ]


def render_home_platforms_nav_html(lang: str | None) -> str:
    """Render a clean, crawlable platform, feature tools, and guides strip on the homepage."""
    from . import guides
    clean = i18n.normalize_lang(lang) or i18n.DEFAULT_LANG
    ui = _CHROME_UI.get(clean) or _CHROME_UI['en']
    platform_links = []
    for slug in platform_landing_slugs():
        meta = LANDING_PAGES[slug]
        lbl = meta['short_label'].get(clean) or meta['short_label']['en']
        platform_links.append(
            f'<a class="seo-pill" href="{_html.escape(href_for_slug(slug, clean))}">{_html.escape(lbl)}</a>'
        )
    feature_links = []
    for slug in feature_landing_slugs():
        meta = LANDING_PAGES[slug]
        lbl = meta['short_label'].get(clean) or meta['short_label']['en']
        feature_links.append(
            f'<a class="seo-pill" href="{_html.escape(href_for_slug(slug, clean))}">{_html.escape(lbl)}</a>'
        )
    guide_links = []
    g_lang = 'tr' if clean == 'tr' else 'en'
    hub_href = 'rehber' if clean == 'tr' else 'en/guides'
    hub_lbl = 'Tüm rehberler' if clean == 'tr' else 'All guides'
    guide_links.append(f'<a class="seo-pill" href="{hub_href}">{_html.escape(hub_lbl)}</a>')
    for g_item in guides.GUIDES:
        ghref = f"rehber/{g_item['tr_slug']}" if clean == 'tr' else f"en/guides/{g_item['en_slug']}"
        gcopy = g_item[g_lang]
        gshort = (gcopy.get('title') or gcopy['h1']).split('·')[0].strip()
        guide_links.append(f'<a class="seo-pill" href="{_html.escape(ghref)}">{_html.escape(gshort)}</a>')
    platform_pills = '\n          '.join(platform_links)
    feature_pills = '\n          '.join(feature_links)
    guide_pills = '\n          '.join(guide_links)
    guides_title = ui.get('home_guides_title') or ('Practical guides' if clean != 'tr' else 'Faydalı medya ve indirme rehberleri')
    return (
        f'\n      <div class="seo-home-platforms">\n'
        f'        <div class="seo-shortcut-banner">\n'
        f'          <div class="seo-shortcut-copy">\n'
        f'            <span class="seo-shortcut-kicker">{_html.escape(ui["shortcut_kicker"])}</span>\n'
        f'            <p>{_html.escape(ui["shortcut_desc"])}</p>\n'
        f'          </div>\n'
        f'          <code class="seo-shortcut-code">linkten.app/https://youtu.be/...</code>\n'
        f'        </div>\n'
        f'        <nav aria-labelledby="seoHomePlatformsTitle">\n'
        f'          <h2 id="seoHomePlatformsTitle" class="seo-section-title">{_html.escape(ui["home_platforms_title"])}</h2>\n'
        f'          <div class="seo-pill-row">\n'
        f'            {platform_pills}\n'
        f'          </div>\n'
        f'        </nav>\n'
        f'        <nav class="seo-home-features" aria-labelledby="seoHomeFeaturesTitle">\n'
        f'          <h2 id="seoHomeFeaturesTitle" class="seo-section-title">{_html.escape(ui["home_features_title"])}</h2>\n'
        f'          <div class="seo-pill-row">\n'
        f'            {feature_pills}\n'
        f'          </div>\n'
        f'        </nav>\n'
        f'        <nav class="seo-home-guides" aria-labelledby="seoHomeGuidesTitle">\n'
        f'          <h2 id="seoHomeGuidesTitle" class="seo-section-title">{_html.escape(guides_title)}</h2>\n'
        f'          <div class="seo-pill-row">\n'
        f'            {guide_pills}\n'
        f'          </div>\n'
        f'        </nav>\n'
        f'      </div>'
    )


def get_landing_page(slug: str) -> dict | None:
    return LANDING_PAGES.get(str(slug or '').strip().strip('/'))


def get_landing_copy(slug: str, lang: str | None) -> dict | None:
    page = get_landing_page(slug)
    if not page:
        return None
    clean = i18n.normalize_lang(lang) or i18n.DEFAULT_LANG
    copy = page['copy'].get(clean) or page['copy'].get('en') or page['copy']['tr']
    return {
        'slug': slug,
        'en_slug': en_slug_for(slug) or slug,
        'platform': page['platform'],
        'placeholder': page['placeholder'],
        **copy,
    }



_PLATFORM_TIPS = {
    'youtube-mp3-indir': {
        'tr': [
            ('MP3 320 kbps, M4A, Opus ve FLAC farkı', 'Standart telefon ve araç oynatıcıları için 320 kbps MP3 veya M4A en yüksek uyumluluğu sunar. Arşivleme veya stüdyo düzenlemesi için kayıpsız FLAC ya da yüksek verimli Opus seçebilirsiniz.'),
            ('ID3 etiketleri ve kapak görseli', 'YouTube Music ve resmi sanatçı kanallarından indirilen ses dosyalarına şarkı adı, sanatçı bilgisi ve kare albüm kapağı otomatik gömülür.'),
            ('Bölüm veya nakarat kesiti alma', 'Uzun konser veya podcast kayıtlarının tamamını indirmek yerine yerleşik kırpma çubuğuyla yalnızca istediğiniz dakikaları MP3 olarak kaydedebilirsiniz.'),
        ],
        'en': [
            ('Choosing MP3 320 kbps vs. M4A, Opus, or FLAC', '320 kbps MP3 and M4A offer universal playback on cars, phones, and DJ gear, while Opus gives smaller file sizes and FLAC preserves uncompressed audio for editing.'),
            ('Automatic ID3 metadata and cover art', 'Tracks pulled from YouTube Music or official topic channels automatically embed track title, artist tags, and square artwork.'),
            ('Clip just a segment from long uploads', 'Instead of saving a two-hour podcast or live set, set start and end timestamps to export only the exact audio clip you need.'),
        ],
    },
    'x-video-indir': {
        'tr': [
            ('x.com ve twitter.com tam desteği', 'Hem yeni x.com hem eski twitter.com gönderi bağlantıları aynı şekilde tanınır; paylaşım linkindeki takip parametrelerini temizlemeniz gerekmez.'),
            ('Tek gönderide birden fazla medya', 'Aynı tweette hem video hem birden fazla yüksek çözünürlüklü fotoğraf varsa tüm öğeler listelenir ve tek tek ya da toplu ZIP olarak indirilebilir.'),
            ('GIF gönderileri ve sessiz döngüler', 'X üzerindeki GIF animasyonları teknik olarak MP4 akışıdır; bunları doğrudan MP4 kaydedebilir veya gerçek GIF/WebP çıkartmaya dönüştürebilirsiniz.'),
        ],
        'en': [
            ('Both x.com and twitter.com links work', 'Paste either modern x.com or legacy twitter.com post URLs directly without stripping query parameters or tracking tokens.'),
            ('Multi-media posts and high-res photos', 'When a post contains mixed videos and full-resolution images, Linkten lists every item individually or bundles photos in a clean ZIP.'),
            ('X GIFs saved as MP4 or real GIF', 'Posts labeled GIF on X are served as looping MP4 videos; save them in full quality as MP4 or convert them to animated GIF/WebP stickers.'),
        ],
    },
    'spotify-muzik-indir': {
        'tr': [
            ('Şarkı, albüm ve çalma listesi desteği', 'Tekil Spotify parça bağlantılarının yanında albüm ve herkese açık çalma listelerini de yapıştırıp parçaları düzenli sırayla indirebilirsiniz.'),
            ('Tam etiket ve albüm kapağı', 'İndirilen MP3, M4A ve FLAC dosyalarına parça adı, sanatçı, albüm adı ve yüksek çözünürlüklü kapak görseli eksiksiz işlenir.'),
            ('Uygulama veya ek hesap gerekmez', 'Spotify oturumu açmanıza gerek kalmadan yalnızca herkese açık paylaşım bağlantısını yapıştırarak tarayıcıdan doğrudan indirebilirsiniz.'),
        ],
        'en': [
            ('Tracks, albums, and public playlists', 'Paste a single Spotify track link, a full album, or any public playlist URL to inspect and download songs in order.'),
            ('Clean metadata and album artwork', 'Every MP3, M4A, or FLAC download is tagged with title, artist, album metadata, and crisp cover art for your offline music library.'),
            ('No account sign-in needed', 'Works straight in your browser using public Spotify share links without asking for your Spotify login credentials.'),
        ],
    },
    'facebook-video-indir': {
        'tr': [
            ('Facebook Watch, Reels ve fb.watch kısaltmaları', 'Standart gönderi videoları, dikey Facebook Reels klipleri ve kısaltılmış fb.watch paylaşım linkleri tek kutuda çözülür.'),
            ('HD 1080p ve SD kalite seçimi', 'Kaynak video yüksek çözünürlüklü yüklendiyse sıkıştırma eklemeden orijinal 1080p/720p MP4 akışını seçebilirsiniz.'),
            ('Yalnızca herkese açık gönderiler', 'Sayfa ve kamuya açık profil videoları sorunsuz iner; yalnızca arkadaşlara veya gizli gruplara açık videolar gizlilik gereği dışarıdan alınmaz.'),
        ],
        'en': [
            ('Watch, Reels, and fb.watch short links', 'Supports standard feed videos, vertical Facebook Reels, and shortened fb.watch share URLs in one step.'),
            ('Original HD 1080p and SD streams', 'Pick the highest available 1080p or 720p MP4 stream directly from the source without re-encoding artifacts.'),
            ('Public posts and Pages only', 'Public pages and open profile videos download reliably, while private friend-only or closed group videos remain protected.'),
        ],
    },
    'reddit-video-indir': {
        'tr': [
            ('Sesli Reddit MP4 birleştirme', 'Reddit videoları görüntü ve sesi ayrı akışlarda (DASH) saklar; Linkten bu iki akışı otomatik birleştirerek sessiz inme sorununu tamamen çözer.'),
            ('v.redd.it ve mobil paylaşım linkleri', 'Reddit uygulamasından gelen /s/... kısa bağlantıları ve doğrudan v.redd.it gönderi URL’leri otomatik çözülür.'),
            ('Çoklu galeri gönderileri', 'Birden fazla fotoğraf içeren Reddit galeri gönderilerindeki tüm görseller orijinal çözünürlükte tek tek veya ZIP olarak kaydedilir.'),
        ],
        'en': [
            ('Automatic video + audio muxing', 'Reddit stores video and audio in separate DASH streams; Linkten merges both automatically so your MP4 never downloads muted.'),
            ('Works with /s/ mobile links and v.redd.it', 'Paste mobile app share links, standard subreddit post URLs, or v.redd.it links without hunting for raw stream URLs.'),
            ('Multi-image Reddit galleries', 'Gallery posts with multiple images can be downloaded individually at full resolution or bundled in one ZIP file.'),
        ],
    },
    'soundcloud-muzik-indir': {
        'tr': [
            ('DJ setleri, remixler ve podcast kayıtları', 'SoundCloud üzerindeki uzun DJ setleri, bağımsız parçalar ve herkese açık çalma listeleri yüksek kaliteli MP3 veya FLAC olarak kaydedilir.'),
            ('Parça bilgisi ve kapak görseli', 'Sanatçı adı, parça başlığı ve SoundCloud kapak görseli indirilen ses dosyasına otomatik gömülür.'),
            ('Kısa link ve mobil paylaşım uyumu', 'on.soundcloud.com mobil kısaltmaları ile standart soundcloud.com bağlantıları aynı hızda işlenir.'),
        ],
        'en': [
            ('DJ mixes, remixes, and indie tracks', 'Save full DJ sets, unreleased remixes, podcasts, and public SoundCloud playlists in clean MP3, M4A, or FLAC.'),
            ('Embedded artwork and track tags', 'Artist name, track title, and original SoundCloud cover art are embedded automatically into your audio file.'),
            ('Supports on.soundcloud.com short links', 'Mobile share links from the SoundCloud app resolve automatically alongside standard desktop URLs.'),
        ],
    },
    'pinterest-indir': {
        'tr': [
            ('Video Pinler ve Idea Pinleri', 'Pinterest üzerindeki standart video pinleri ve çok adımlı Idea Pin klipleri filigransız HD MP4 olarak indirilir.'),
            ('Orijinal çözünürlükte görseller', 'Yüksek çözünürlüklü tasarım, duvar kağıdı ve tarif görselleri sıkıştırılmadan orijinal JPG/PNG boyutunda kaydedilir.'),
            ('pin.it kısa bağlantıları', 'Mobil uygulamadan kopyalanan pin.it kısaltılmış linkleri ekstra yönlendirme beklemeden doğrudan çözülür.'),
        ],
        'en': [
            ('Video Pins and Idea Pins without logos', 'Download Pinterest video clips and Idea Pins as clean HD MP4 files ready for offline inspiration boards.'),
            ('Full-resolution original images', 'Save high-resolution photos, posters, and references in their original dimensions without thumbnail compression.'),
            ('Instant pin.it short-link support', 'Short pin.it URLs copied from the Pinterest mobile app are expanded and parsed automatically.'),
        ],
    },
    'twitch-klip-indir': {
        'tr': [
            ('60 FPS oyun klipleri ve yayın kesitleri', 'clips.twitch.tv ve twitch.tv/kanal/clip/... bağlantıları orijinal 1080p60 akıcılığında ve temiz sesle MP4 olarak iner.'),
            ('Uzun VOD yayınlarından parça kırpma', 'Saatlerce süren geçmiş yayınların (VOD) tamamını indirmek yerine yalnızca istediğiniz oyun anını saniye hassasiyetiyle kesip kaydedebilirsiniz.'),
            ('Sosyal medya paylaşımına hazır format', 'İndirilen MP4 klipler doğrudan Shorts, Reels veya TikTok kurgu programlarına uyumlu standart H.264 formatındadır.'),
        ],
        'en': [
            ('Smooth 1080p60 gaming clips', 'Download clips.twitch.tv and channel clip links at original 60 FPS frame rates with crisp game and mic audio.'),
            ('Trim highlights from long VODs', 'Cut just the winning round or funny moment from a multi-hour Twitch VOD without downloading gigabytes of footage.'),
            ('Edit-ready H.264 MP4 output', 'Saved clips drop cleanly into Premiere, CapCut, DaVinci Resolve, or mobile editors for Shorts and Reels.'),
        ],
    },
    'vimeo-video-indir': {
        'tr': [
            ('4K, 1080p ve yüksek bit hızlı kaynaklar', 'Vimeo’nun yüksek bit hızlı portföy, kısa film ve belgesel videoları kalite kaybı olmadan orijinal MP4 akışıyla indirilir.'),
            ('Altyazı ve ses ayırma seçenekleri', 'Videoda gömülü veya harici altyazı varsa SRT/VTT olarak indirebilir, yalnızca ses gerekiyorsa MP3/FLAC dışa aktarabilirsiniz.'),
            ('Herkese açık ve liste dışı linkler', 'Herkese açık Vimeo videoları doğrudan çözülür; parola korumalı veya alan adı kısıtlı özel içerikler gizlilik gereği indirilmez.'),
        ],
        'en': [
            ('High-bitrate 4K and 1080p masters', 'Preserve Vimeo’s clean bitrate on short films, showreels, and tutorials with original MP4 video and audio streams.'),
            ('Subtitle and audio extraction', 'Grab available SRT/VTT captions or extract crisp MP3/FLAC audio tracks from interviews and talks.'),
            ('Public Vimeo links supported', 'Publicly accessible Vimeo videos resolve cleanly while password-locked or domain-restricted private videos remain protected.'),
        ],
    },
    'iphone-video-indir': {
        'tr': [
            ('Fotoğraflar vs. Dosyalar klasörü', 'Linkten iOS Kestirmesi indirilen MP4 videoları doğrudan Apple Fotoğraflar galerisine kaydeder. Safari üzerinden indirdiğiniz dosyalar ise Dosyalar > İndirilenler klasörüne düşer; tek dokunuşla "Videoyu Kaydet" diyerek galeriye aktarabilirsiniz.'),
            ('İlk kurulum izinleri', 'iPhone Kestirme ilk çalıştığında iOS, linkten.app bağlantısına ve Fotoğraflar erişimine tek seferlik onay ister. "Her Zaman İzin Ver" seçildiğinde sonraki indirmeler Paylaş menüsünden arka planda tamamlanır.'),
            ('iOS uyumlu MP4 akışı', 'Bazı 4K YouTube veya WebM videoları iPhone Fotoğraflar uygulamasında açılmaz. Linkten, mobil iOS cihazlar için uyumlu H.264/AAC MP4 akışlarını önceliklendirerek siyah ekran veya sessiz video sorununu önler.'),
        ],
        'en': [
            ('Apple Photos vs. Files app', 'The Linkten iOS Shortcut saves downloaded MP4 videos straight to your Apple Photos library. If you download via Safari instead, files land in the Files app under Downloads where you can tap Share > Save Video.'),
            ('One-time iOS Shortcut permissions', 'On the first run, iOS asks permission to connect to linkten.app and save to Photos. Choosing Always Allow makes future downloads from the Share Sheet finish seamlessly.'),
            ('Native iOS H.264 compatibility', 'Raw VP9 or AV1 streams often fail to import into Apple Photos. Linkten prioritizes iOS-compatible MP4 containers with AAC audio so clips play cleanly with sound on every iPhone and iPad.'),
        ],
    },
    'threads-video-indir': {
        'tr': [
            ('Tekli video ve çoklu karusel gönderiler', 'Threads üzerindeki tekil videolar doğrudan HD MP4 olarak hazırlanır. Birden fazla fotoğraf ve video içeren karusel gönderilerinde her öğeyi tek tek seçebilir veya tümünü ZIP arşivi olarak indirebilirsiniz.'),
            ('Mobil uygulamadan doğru link alma', 'Threads uygulamasında gönderinin altındaki uçak (Paylaş) simgesine dokunup "Bağlantıyı Kopyala" seçeneğini kullanın. Kısaltılmış threads.net ve threads.com bağlantılarının ikisi de otomatik tanınır.'),
            ('Ses ve gizlilik kuralları', 'Herkese açık Threads profillerindeki videolar orijinal ses akışıyla birlikte iner. Yalnızca takipçilere açık (gizli) hesapların içerikleri sunucu tarafından çekilemez.'),
        ],
        'en': [
            ('Single videos and multi-item carousels', 'Standard Threads video posts download directly as HD MP4 files. Multi-photo or mixed video carousels let you pick individual items or grab everything together in a clean ZIP archive.'),
            ('Copying links cleanly on mobile', 'Tap the Share icon under any Threads post and select Copy Link. Both threads.net and threads.com URLs are recognized automatically without trimming tracking parameters.'),
            ('Original audio and public visibility', 'Public Threads videos keep their original audio stream intact. Private accounts restricted to approved followers cannot be fetched externally.'),
        ],
    },
    'bluesky-video-indir': {
        'tr': [
            ('HLS akışından tek parça MP4', 'Bluesky videoları tarayıcıda parçalı HLS (.m3u8) akışı olarak yayınlanır. Linkten bu parçaları sunucu tarafında kayıpsız birleştirerek her telefonda ve bilgisayarda açılan tek parça MP4 dosyası üretir.'),
            ('Bluesky GIF ve kısa döngüler', 'Gönderideki animasyonlu GIF veya kısa video döngülerini orijinal akıcılığıyla MP4 olarak saklayabilir, isterseniz saniye aralığını kırparak yalnızca istediğiniz kısmı alabilirsiniz.'),
            ('Özel alan adlı (custom handle) hesaplar', 'bsky.app profil adresi özel alan adı (ör. kullanici.com) kullanan hesapların gönderi bağlantıları da standart Bluesky post URL yapısıyla birebir desteklenir.'),
        ],
        'en': [
            ('Seamless HLS-to-MP4 assembly', 'Bluesky streams video as segmented HLS (.m3u8) playlists that regular browsers cannot save directly. Linkten remuxes the stream losslessly into a standard single-file MP4.'),
            ('Animated GIFs and short loops', 'Save looping Bluesky video clips or GIF embeds at original frame rate, or trim the exact seconds you need before saving.'),
            ('Custom domain handles supported', 'Posts from Bluesky accounts using custom domain handles work identically as long as you paste the public bsky.app post link.'),
        ],
    },
    'youtube-altyazi-indir': {
        'tr': [
            ('SRT ve VTT format farkı', 'Video düzenleme programları (Premiere, CapCut, DaVinci Resolve) ve medya oynatıcılar (VLC, Jellyfin) için evrensel standart olan SRT formatını; web oynatıcılar ve HTML5 gömüleri için VTT formatını tercih edin.'),
            ('Manuel vs. otomatik oluşturulan altyazı', 'İçerik üreticisinin eklediği insan yapımı altyazılar noktalama ve zamanlama açısından en temiz sonucu verir. Yalnızca otomatik konuşma tanıma mevcutsa Linkten mevcut tüm çeviri dillerini listeler.'),
            ('Metin olarak veya videoya gömülü', 'Altyazıyı yalnızca hafif bir .srt/.vtt dosyası olarak indirebilir ya da seçtiğiniz MP4 videonun içine yumuşak altyazı (soft-sub) akışı olarak gömebilirsiniz.'),
        ],
        'en': [
            ('SRT vs. VTT subtitle formats', 'Pick SRT for desktop video editors (Premiere, CapCut, DaVinci Resolve) and players like VLC or Jellyfin. Choose WebVTT (VTT) when embedding captions into web players.'),
            ('Manual captions vs. auto-generated tracks', 'Creator-uploaded subtitles give the cleanest timing and punctuation. When only auto-captions exist, Linkten still surfaces every available language and auto-translation track.'),
            ('Standalone text or embedded stream', 'Download lightweight standalone .srt/.vtt caption files for study or translation, or mux the selected subtitle track directly into your MP4 video.'),
        ],
    },
    'youtube-video-kirpma': {
        'tr': [
            ('Saatlik yayından yalnızca 30 saniye', '2 saatlik bir podcast veya canlı yayın kaydının tamamını indirip yer harcamak yerine başlangıç ve bitiş saniyesini seçerek yalnızca ihtiyacınız olan kesiti saniyeler içinde indirin.'),
            ('Bölüm (Chapter) işaretleriyle hızlı seçim', 'Videoda YouTube bölümleri tanımlıysa zaman çizelgesinde bölüm başlıkları görünür; tek tıkla istediğiniz bölümün tam başlangıç ve bitişini seçebilirsiniz.'),
            ('Klip kesiti olarak ses veya video', 'Seçtiğiniz zaman aralığını hem HD MP4 video kesiti hem de MP3/M4A ses kaydı olarak dışa aktarabilirsiniz; sunuma veya sosyal medyaya hemen hazır olur.'),
        ],
        'en': [
            ('Grab 30 seconds from a 2-hour stream', 'Skip downloading multi-gigabyte podcasts or VODs just to keep one quote. Set exact start and end timestamps and save only the segment you actually need.'),
            ('One-click YouTube chapter selection', 'When a video includes chapter markers, Linkten displays them on the timeline so you can select an entire topic segment with a single click.'),
            ('Export clips as MP4 video or MP3 audio', 'Trimmed segments can be downloaded as clean MP4 clips for editing or as MP3/M4A audio snippets for notes and sampling.'),
        ],
    },
    'video-gif-yap': {
        'tr': [
            ('WhatsApp animasyonlu WebP çıkartması', 'WhatsApp hareketli çıkartmaları WebP formatı ve düşük dosya boyutu ister. Linkten, seçtiğiniz video aralığını otomatik boyutlandırıp şeffaf/akıcı animasyonlu WebP olarak hazırlar.'),
            ('GIF akıcılığı ve dosya boyutu dengesi', 'Kısa tepki GIF’lerinde 2–6 saniyelik kesitler hem daha keskin görünür hem Discord, Telegram ve X üzerinde anında yüklenir. 20 saniyeye kadar süre seçebilirsiniz.'),
            ('Filigransız ve reklamsız çıktı', 'Çevrimiçi GIF dönüştürücülerin çoğunun aksine üretilen GIF veya WebP çıkartmaların köşesine hiçbir site logosu veya reklam etiketi eklenmez.'),
        ],
        'en': [
            ('Ready-made WhatsApp animated WebP stickers', 'WhatsApp animated stickers require lightweight WebP encoding. Linkten automatically scales and encodes your chosen clip into a compliant animated WebP sticker.'),
            ('Balancing GIF smoothness and size', 'Keeping reaction clips between 2 and 6 seconds produces sharper frames and instant loading on Discord, Telegram, and X, while longer clips up to 20 seconds are also supported.'),
            ('Clean output with zero watermarks', 'Unlike ad-heavy GIF converters, Linkten never stamps corner logos or promotional watermarks onto your exported GIFs or stickers.'),
        ],
    },
    'chrome-video-indirme-eklentisi': {
        'tr': [
            ('Reklamsız ve Manifest V3 uyumlu', 'Linkten Studio Chrome eklentisi en güncel Manifest V3 mimarisiyle çalışır; arka planda tarama geçmişinizi toplamaz, yeni sekmede pop-up reklam açmaz.'),
            ('Sekmeden ayrılmadan tek tık inceleme', 'YouTube, Instagram, TikTok, X, Spotify veya desteklenen 14 platformdan birinde gezinirken eklenti simgesine tıkladığınızda açık sayfadaki medya bağlantısı otomatik yakalanır.'),
            ('Web hesabınızla eşzamanlı tema ve dil', 'Eklenti 6 arayüz dili, koyu/açık tema ve kapak görseli önizlemesiyle Linkten web panelindeki tüm kalite, kırpma ve ses seçeneklerine anında köprü kurar.'),
        ],
        'en': [
            ('Ad-free Manifest V3 architecture', 'The Linkten Studio Chrome extension is built on modern Manifest V3 permissions with zero pop-up ads, no background browsing trackers, and no bundled bloat.'),
            ('One-click detection on 14 platforms', 'Click the toolbar icon while watching on YouTube, Instagram, TikTok, X, Spotify, or any supported site to inspect the active tab URL automatically.'),
            ('Synced look and direct format handoff', 'Supports 6 languages, instant dark/light themes, and cover artwork previews with direct handoff to 4K MP4, 320 kbps MP3, FLAC, and clip trimming.'),
        ],
    },
    'instagram-video-indir': {
        'tr': [
            ('Reels, Karusel ve Fotoğraf ayrımı', 'Tekli Reels videoları doğrudan 1080p MP4 olarak iner. Birden fazla fotoğraf ve video barındıran karusel gönderilerinde tüm görselleri ayrı ayrı görebilir veya tek ZIP dosyasıyla indirebilirsiniz.'),
            ('Paylaş bağlantısındaki gereksiz ekler', 'Instagram uygulamasının link sonuna eklediği ?igsh=... takip parametrelerini temizlemeniz gerekmez; Linkten gönderi kimliğini otomatik ayıklar.'),
            ('Yüksek çözünürlüklü kapak ve ses', 'Reels videoları sıkıştırma kaybı olmadan orijinal sesle iner; yalnızca arka plan müziği gerekiyorsa MP3 ses çıkarma seçeneğini kullanabilirsiniz.'),
        ],
        'en': [
            ('Reels, carousels, and single photos', 'Instagram Reels save directly as crisp 1080p MP4 files. Multi-slide carousels display every photo and video individually or bundle the full post into a single ZIP.'),
            ('Tracking query parameters handled automatically', 'No need to strip ?igsh= parameters from mobile share links. Paste the raw Instagram URL and Linkten resolves the post cleanly.'),
            ('Original audio or standalone MP3', 'Reels keep their original AAC audio without re-encoding glitches, and you can switch to MP3 mode whenever you only want the soundtrack.'),
        ],
    },
    'tiktok-video-indir': {
        'tr': [
            ('Filigransız orijinal akış', 'Linkten, TikTok logosu ve kullanıcı adı filigranı basılmamış ham HD MP4 video akışını seçer; kurgu ve arşiv için temiz görüntü elde edersiniz.'),
            ('TikTok fotoğraf slaytları (Photo Mode)', 'Son dönemdeki kaydırmalı TikTok fotoğraf gönderileri tek tek yüksek çözünürlüklü görsel olarak listelenir, ayrıca arka plan müziğini MP3 olarak indirebilirsiniz.'),
            ('vm.tiktok.com kısa bağlantıları', 'Mobil uygulamadan kopyalanan kısa vm.tiktok.com ve vt.tiktok.com linkleri yönlendirme beklemeden doğrudan çözülür.'),
        ],
        'en': [
            ('Clean HD MP4 without TikTok watermark', 'Linkten fetches the clean source video stream free of floating TikTok usernames and end-card logos, ideal for archiving or editing.'),
            ('TikTok Photo Mode slideshows', 'Swipeable TikTok photo carousels are extracted at full resolution as individual images or a ZIP bundle, alongside the optional background MP3 track.'),
            ('Short mobile links supported', 'Paste vm.tiktok.com or vt.tiktok.com short links straight from the mobile app without expanding them in a browser first.'),
        ],
    },
    'youtube-video-indir': {
        'tr': [
            ('4K/2K ile 1080p H.264 uyumluluk seçimi', 'Eski televizyonlarda, iPhone galerisinde veya kurgu programlarında sorunsuz oynatma için 1080p H.264 MP4 en uyumlu seçenektir; maksimum keskinlik için 1440p ve 2160p (4K) akışlarını seçebilirsiniz.'),
            ('Çoklu dublaj ve ses dili desteği', 'Birden fazla seslendirme dili (ör. Türkçe dublaj + orijinal İngilizce) barındıran YouTube videolarında istediğiniz ses dilini indirme öncesinde seçebilirsiniz.'),
            ('YouTube Shorts ve bölüm kırpma', 'Shorts linkleri dikey HD MP4 olarak tam çözünürlükte iner; uzun videolarda ise yalnızca istediğiniz saniye aralığını kırparak beklemeden indirebilirsiniz.'),
        ],
        'en': [
            ('Choosing 4K vs. 1080p H.264 compatibility', 'Pick 1080p H.264 MP4 for universal playback across iPhone Photos, smart TVs, and video editors, or step up to 1440p/4K when maximum sharpness matters most.'),
            ('Multi-language audio track picker', 'For YouTube videos with dubbed audio tracks, Linkten lets you choose the exact spoken language before merging audio and video.'),
            ('Shorts and precision clip trimming', 'Vertical YouTube Shorts save at native HD quality, while long uploads can be trimmed by timestamps or chapters before downloading.'),
        ],
    },
    'video-whatsapp-cikartma-yap': {
        'tr': [
            ('Hareketli WebP boyut ve süre dengesi', 'WhatsApp hareketli çıkartmaları WebP formatı ve hafif dosya boyutu ister; 2–5 saniyelik net kesitler en hızlı yüklenir, en fazla 20 saniye desteklenir.'),
            ('Aynı kesiti GIF olarak da al', 'Discord, X veya forumlar için klasik .gif, WhatsApp ve Telegram sohbetleri için ise daha keskin 24-bit Hareketli WebP seçeneğini tercih edin.'),
            ('Reklamsız ve logosuz çıktı', 'Çoğu çevrimiçi çıkartma aracının aksine hazırlanan WebP ve GIF dosyalarına hiçbir Linkten logosu veya filigran basılmaz.'),
        ],
        'en': [
            ('Optimal 2–5 second sticker loops', 'WhatsApp animated stickers prefer lightweight WebP loops; 2–5 second highlights load instantly, while clips up to 20 seconds are supported.'),
            ('Animated WebP vs. classic GIF', 'Use 24-bit Animated WebP for crisp WhatsApp & Telegram stickers and .gif when posting to Discord, Slack, or older forums.'),
            ('Zero corner logos or pop-ups', 'Every exported WebP sticker and GIF comes out completely clean with zero overlaid brand badges.'),
        ],
    },
    'tiktok-fotograf-slayt-indir': {
        'tr': [
            ('TikTok Photo Mode çoklu görselleri', 'Kaydırmalı TikTok fotoğraf gönderilerindeki tüm görseller tek tek önizlenir ve filigransız orijinal JPG ya da tek ZIP dosyası olarak indirilir.'),
            ('Arka plan müziğini ayrı sakla', 'Fotoğraf slaytının altında çalan şarkıyı tek tıkla 320 kbps MP3, M4A veya kayıpsız FLAC olarak indirebilirsiniz.'),
            ('Kısa vm.tiktok.com linkleri', 'TikTok uygulamasından kopyalanan tüm kısa paylaşım bağlantıları ekstra yönlendirme beklemeden doğrudan çözülür.'),
        ],
        'en': [
            ('Clean TikTok Photo Mode extraction', 'Every slide from swipeable TikTok photo carousels is listed cleanly as full-resolution JPG or bundled in one ZIP.'),
            ('Isolate the slideshow audio', 'Save the trending background track separately as 320 kbps MP3, M4A, or lossless FLAC alongside the images.'),
            ('Instant mobile link support', 'Short vm.tiktok.com and vt.tiktok.com URLs copied from mobile expand automatically.'),
        ],
    },
    'reddit-sesli-video-indir': {
        'tr': [
            ('DASH video ve ses birleştirme', 'Reddit 720p/1080p videoları ayrı akışlarda sunar; Linkten FFmpeg ile ses ve görüntüyü tek MP4 içinde kayıpsız birleştirir.'),
            ('Mobil /s/ paylaşım linkleri', 'Reddit uygulamasından kopyalanan /r/.../s/... kısa bağlantıları ve v.redd.it medya URL’leri aynı hızda açılır.'),
            ('Çoklu Reddit galerileri', 'Birden fazla fotoğraf barındıran subreddit gönderileri tekil JPG veya toplu ZIP arşivi olarak indirilebilir.'),
        ],
        'en': [
            ('Seamless DASH video + audio muxing', 'Reddit hosts high-res video and audio separately; Linkten remuxes both losslessly so your MP4 always has sound.'),
            ('Full support for /s/ mobile share URLs', 'Shortened /r/.../s/... mobile links and direct v.redd.it post URLs resolve cleanly in one step.'),
            ('Multi-image Reddit gallery ZIP', 'Gallery posts display every attached high-resolution image for individual download or ZIP export.'),
        ],
    },
    'instagram-karusel-indir': {
        'tr': [
            ('Ekran görüntüsünden kat kat net', 'Instagram fotoğraf gönderilerini ekran görüntüsüyle kırpmak yerine doğrudan sunucudaki tam çözünürlüklü JPG dosyasını kaydedin.'),
            ('Fotoğraf + video karma karuseller', 'Aynı gönderide hem Reels/video slaytı hem fotoğraflar varsa hepsi listelenir ve tek ZIP içinde indirilebilir.'),
            ('Takip parametreleri otomatik temizlenir', '?igsh= veya ?utm_ eklerini linkten silmenize gerek kalmadan paylaşım URL’sini olduğu gibi yapıştırabilirsiniz.'),
        ],
        'en': [
            ('Full resolution instead of blurry screenshots', 'Skip cropping phone screenshots; Linkten downloads original JPG dimensions directly from the post.'),
            ('Mixed photo and video carousel support', 'Posts mixing vertical video clips with multiple JPG slides are listed together and packed into one ZIP.'),
            ('Clean mobile URL handling', 'Paste mobile links straight from Instagram without manually deleting ?igsh= tracking suffixes.'),
        ],
    },
    'x-gif-indir': {
        'tr': [
            ('MP4 döngü vs gerçek .gif dosya çıktısı', 'X üzerindeki GIF’ler teknik olarak MP4 videosudur; dilerseniz ham MP4’ü, dilerseniz gerçek animasyonlu .gif veya WhatsApp WebP dosyasını indirin.'),
            ('Karma tweet medyaları', 'Aynı gönderide birden fazla GIF, video ve yüksek çözünürlüklü fotoğraf varsa tümü ayrı kartlar halinde indirilir.'),
            ('x.com ve twitter.com tam uyumu', 'Hem güncel x.com hem eski twitter.com bağlantıları ?s=20 parametreleriyle birlikte sorunsuz çözülür.'),
        ],
        'en': [
            ('Native MP4 loop or real .gif conversion', 'X stores GIFs internally as MP4 videos; choose either the clean looping MP4, true .gif conversion, or an animated WebP sticker.'),
            ('Multi-media tweets handled cleanly', 'Posts containing multiple GIFs, videos, or full-res photos list every attachment individually.'),
            ('Automatic x.com & twitter.com resolution', 'Legacy twitter.com links and ?s=20 mobile query strings resolve reliably without cleanup.'),
        ],
    },
}


_RELATED_GUIDE_BY_SLUG = {
    'iphone-video-indir': ('iphone-video-galeriye-kaydetme', 'save-videos-to-iphone-photos', 'iPhone Galeriye Video Kaydetme Rehberi', 'Guide: Save Videos to iPhone Photos'),
    'youtube-video-indir': ('youtube-4k-mp4-webm-ses-sorunu', 'youtube-4k-mp4-webm-codec-guide', 'YouTube 4K MP4, WebM ve Ses Sorunu Rehberi', 'Guide: YouTube 4K MP4 vs WebM & Audio'),
    'youtube-video-kirpma': ('youtube-4k-mp4-webm-ses-sorunu', 'youtube-4k-mp4-webm-codec-guide', 'YouTube 4K MP4, WebM ve Ses Sorunu Rehberi', 'Guide: YouTube 4K MP4 vs WebM & Audio'),
    'youtube-altyazi-indir': ('youtube-altyazi-srt-vtt-rehberi', 'youtube-subtitles-srt-vtt-guide', 'YouTube Altyazı (SRT & VTT) Rehberi', 'Guide: YouTube SRT & VTT Subtitles'),
    'vimeo-video-indir': ('youtube-altyazi-srt-vtt-rehberi', 'youtube-subtitles-srt-vtt-guide', 'SRT & VTT Altyazı İndirme Rehberi', 'Guide: SRT & VTT Subtitles'),
    'youtube-mp3-indir': ('mp3-m4a-opus-flac-ses-kalitesi', 'mp3-vs-m4a-opus-flac-audio-guide', 'MP3 320 kbps, M4A, Opus ve FLAC Karşılaştırması', 'Guide: MP3 vs M4A, Opus & FLAC Audio'),
    'spotify-muzik-indir': ('mp3-m4a-opus-flac-ses-kalitesi', 'mp3-vs-m4a-opus-flac-audio-guide', 'MP3 320 kbps, M4A, Opus ve FLAC Karşılaştırması', 'Guide: MP3 vs M4A, Opus & FLAC Audio'),
    'soundcloud-muzik-indir': ('mp3-m4a-opus-flac-ses-kalitesi', 'mp3-vs-m4a-opus-flac-audio-guide', 'MP3 320 kbps, M4A, Opus ve FLAC Karşılaştırması', 'Guide: MP3 vs M4A, Opus & FLAC Audio'),
    'instagram-video-indir': ('instagram-reels-karusel-indirme-rehberi', 'instagram-reels-carousel-download-guide', 'Instagram Reels ve Karusel İndirme Rehberi', 'Guide: Instagram Reels & Carousel Downloads'),
    'instagram-karusel-indir': ('instagram-reels-karusel-indirme-rehberi', 'instagram-reels-carousel-download-guide', 'Instagram Reels ve Karusel İndirme Rehberi', 'Guide: Instagram Reels & Carousel Downloads'),
    'threads-video-indir': ('instagram-reels-karusel-indirme-rehberi', 'instagram-reels-carousel-download-guide', 'Instagram ve Threads Medya İndirme Rehberi', 'Guide: Instagram & Threads Media Downloads'),
    'tiktok-video-indir': ('tiktok-filigransiz-video-ve-gif-rehberi', 'tiktok-no-watermark-and-gif-sticker-guide', 'TikTok Filigransız Video ve GIF Rehberi', 'Guide: TikTok No-Watermark & GIF Stickers'),
    'tiktok-fotograf-slayt-indir': ('tiktok-filigransiz-video-ve-gif-rehberi', 'tiktok-no-watermark-and-gif-sticker-guide', 'TikTok Filigransız Video ve GIF Rehberi', 'Guide: TikTok No-Watermark & GIF Stickers'),
    'video-gif-yap': ('tiktok-filigransiz-video-ve-gif-rehberi', 'tiktok-no-watermark-and-gif-sticker-guide', 'Video’dan GIF ve WhatsApp WebP Çıkartma Rehberi', 'Guide: Video to GIF & WhatsApp WebP Stickers'),
    'video-whatsapp-cikartma-yap': ('tiktok-filigransiz-video-ve-gif-rehberi', 'tiktok-no-watermark-and-gif-sticker-guide', 'Video’dan GIF ve WhatsApp WebP Çıkartma Rehberi', 'Guide: Video to GIF & WhatsApp WebP Stickers'),
    'x-gif-indir': ('tiktok-filigransiz-video-ve-gif-rehberi', 'tiktok-no-watermark-and-gif-sticker-guide', 'Video’dan GIF ve WhatsApp WebP Çıkartma Rehberi', 'Guide: Video to GIF & WhatsApp WebP Stickers'),
    'reddit-video-indir': ('youtube-4k-mp4-webm-ses-sorunu', 'youtube-4k-mp4-webm-codec-guide', 'DASH Video & Ses Birleştirme Rehberi', 'Guide: DASH Video & Audio Muxing'),
    'reddit-sesli-video-indir': ('youtube-4k-mp4-webm-ses-sorunu', 'youtube-4k-mp4-webm-codec-guide', 'DASH Video & Ses Birleştirme Rehberi', 'Guide: DASH Video & Audio Muxing'),
    'x-video-indir': ('iphone-video-galeriye-kaydetme', 'save-videos-to-iphone-photos', 'iPhone Galeriye Video Kaydetme Rehberi', 'Guide: Save Videos to iPhone Photos'),
    'facebook-video-indir': ('iphone-video-galeriye-kaydetme', 'save-videos-to-iphone-photos', 'iPhone Galeriye Video Kaydetme Rehberi', 'Guide: Save Videos to iPhone Photos'),
    'twitch-klip-indir': ('tiktok-filigransiz-video-ve-gif-rehberi', 'tiktok-no-watermark-and-gif-sticker-guide', 'Klip Kırpma ve GIF/WebP Çıkartma Rehberi', 'Guide: Clip Trimming & GIF Stickers'),
    'pinterest-indir': ('instagram-reels-karusel-indirme-rehberi', 'instagram-reels-carousel-download-guide', 'Orijinal Çözünürlükte Medya İndirme Rehberi', 'Guide: Saving Original Photos & Video'),
    'bluesky-video-indir': ('linkten-nasil-calisir-guvenlik-ve-telif', 'how-linkten-works-privacy-and-copyright', 'Linkten Nasıl Çalışır? Güvenlik ve Gizlilik Rehberi', 'Guide: How Linkten Works, Privacy & Copyright'),
    'chrome-video-indirme-eklentisi': ('linkten-nasil-calisir-guvenlik-ve-telif', 'how-linkten-works-privacy-and-copyright', 'Linkten Nasıl Çalışır? Güvenlik ve Gizlilik Rehberi', 'Guide: How Linkten Works, Privacy & Copyright'),
}

def _render_landing_guide_html(slug: str, lang: str) -> str:
    clean = i18n.normalize_lang(lang) or i18n.DEFAULT_LANG
    data = get_landing_copy(slug, clean)
    ui = _CHROME_UI.get(clean) or _CHROME_UI['en']
    specs = _SPECS_BY_SLUG.get(slug) or {}
    prefix_example = f'linkten.app/{data["placeholder"]}'

    highlights_html = '\n'.join(
        f'          <article class="seo-card">'
        f'<h3>{_html.escape(h)}</h3>'
        f'<p>{_html.escape(b)}</p>'
        f'</article>'
        for h, b in data['highlights']
    )
    chevron = (
        '<svg class="seo-faq-chevron" viewBox="0 0 24 24" width="16" height="16" aria-hidden="true">'
        '<path d="m6 9 6 6 6-6"/></svg>'
    )
    faqs_html = '\n'.join(
        f'          <details class="seo-faq-item">'
        f'<summary><span>{_html.escape(q)}</span>{chevron}</summary>'
        f'<p>{_html.escape(a)}</p>'
        f'</details>'
        for q, a in data['faqs']
    )

    specs_html = ''
    if specs:
        specs_html = f"""
        <div class="seo-specs-block" aria-labelledby="seoSpecsHeading">
          <h2 id="seoSpecsHeading" class="seo-section-title">{_html.escape(ui['specs_title'])}</h2>
          <dl class="seo-specs-grid">
            <div class="seo-spec-card"><dt>{_html.escape(ui['spec_formats'])}</dt><dd>{_html.escape(specs.get('formats', ''))}</dd></div>
            <div class="seo-spec-card"><dt>{_html.escape(ui['spec_links'])}</dt><dd><code>{_html.escape(specs.get('links', ''))}</code></dd></div>
            <div class="seo-spec-card"><dt>{_html.escape(ui['spec_devices'])}</dt><dd>{_html.escape(ui['devices_val'])}</dd></div>
          </dl>
        </div>"""

    tips_items = (_PLATFORM_TIPS.get(slug) or {}).get(clean) or []
    tips_html = ''
    if tips_items:
        tips_cards = '\n'.join(
            f'            <article class="seo-card"><h3>{_html.escape(t)}</h3><p>{_html.escape(b)}</p></article>'
            for t, b in tips_items
        )
        tips_heading = ui.get('tips_title') or ('Practical tips & compatibility guide' if clean == 'en' else 'Pratik ipuçları ve uyumluluk rehberi')
        tips_html = f'''
        <div class="seo-tips-block" aria-labelledby="seoTipsHeading">
          <h2 id="seoTipsHeading" class="seo-section-title">{_html.escape(tips_heading)}</h2>
          <div class="seo-card-grid">
{tips_cards}
          </div>
        </div>'''

    related_links = [
        f'<a class="seo-pill" href="{_html.escape(home_href_for_lang(clean))}">{_html.escape(ui["all_home"])}</a>'
    ]
    g_info = _RELATED_GUIDE_BY_SLUG.get(slug)
    if g_info:
        g_tr, g_en, g_tr_lbl, g_en_lbl = g_info
        if clean == 'tr':
            related_links.append(f'<a class="seo-pill" href="rehber/{_html.escape(g_tr)}">{_html.escape(g_tr_lbl)}</a>')
        else:
            related_links.append(f'<a class="seo-pill" href="en/guides/{_html.escape(g_en)}">{_html.escape(g_en_lbl)}</a>')
    for other_slug, other_meta in LANDING_PAGES.items():
        if other_slug == slug:
            continue
        lbl = other_meta['short_label'].get(clean) or other_meta['short_label']['en']
        related_links.append(
            f'<a class="seo-pill" href="{_html.escape(href_for_slug(other_slug, clean))}">{_html.escape(lbl)}</a>'
        )
    related_html = '\n          '.join(related_links)

    return f"""
      <section class="seo-landing-guide" aria-labelledby="seoGuideHeading">
        <div class="seo-steps" aria-labelledby="seoGuideHeading">
          <h2 id="seoGuideHeading" class="seo-section-title">{_html.escape(ui['how_title'])}</h2>
          <ol class="seo-step-grid">
            <li class="seo-step"><span class="seo-step-num">1</span><strong>{_html.escape(ui['step1_t'])}</strong><p>{_html.escape(ui['step1_d'])}</p></li>
            <li class="seo-step"><span class="seo-step-num">2</span><strong>{_html.escape(ui['step2_t'])}</strong><p>{_html.escape(ui['step2_d'])}</p></li>
            <li class="seo-step"><span class="seo-step-num">3</span><strong>{_html.escape(ui['step3_t'])}</strong><p>{_html.escape(ui['step3_d'])}</p></li>
          </ol>
        </div>

        <div class="seo-card-grid">
{highlights_html}
        </div>

        <div class="seo-shortcut-banner">
          <div class="seo-shortcut-copy">
            <span class="seo-shortcut-kicker">{_html.escape(ui['shortcut_kicker'])}</span>
            <p>{_html.escape(ui['shortcut_desc'])}</p>
          </div>
          <code class="seo-shortcut-code">{_html.escape(prefix_example)}</code>
        </div>
{specs_html}
{tips_html}

        <div class="seo-faq-block" aria-labelledby="seoFaqHeading">
          <h2 id="seoFaqHeading" class="seo-section-title">{_html.escape(ui['faq_title'])}</h2>
          <div class="seo-faq-list">
{faqs_html}
          </div>
        </div>

        <nav class="seo-related" aria-labelledby="seoRelatedHeading">
          <h2 id="seoRelatedHeading" class="seo-section-title">{_html.escape(ui['related_title'])}</h2>
          <div class="seo-pill-row">
          {related_html}
          </div>
        </nav>
      </section>"""


_TITLE_RE = re.compile(r'<title\b[^>]*>.*?</title>', re.IGNORECASE | re.DOTALL)
_META_DESC_RE = re.compile(r'<meta\s+name="description"[^>]*>', re.IGNORECASE)
_OG_TITLE_RE = re.compile(r'<meta\s+property="og:title"[^>]*>', re.IGNORECASE)
_OG_DESC_RE = re.compile(r'<meta\s+property="og:description"[^>]*>', re.IGNORECASE)
_TW_TITLE_RE = re.compile(r'<meta\s+name="twitter:title"[^>]*>', re.IGNORECASE)
_TW_DESC_RE = re.compile(r'<meta\s+name="twitter:description"[^>]*>', re.IGNORECASE)
_HERO_H1_RE = re.compile(r'<h1\b[^>]*data-i18n-html="mix\.hero_title"[^>]*>.*?</h1>', re.IGNORECASE | re.DOTALL)
_URL_INPUT_RE = re.compile(r'(<input\s+id="url"\b[^>]*?)placeholder="[^"]*"([^>]*?)data-i18n-placeholder="[^"]*"', re.IGNORECASE)


def transform_landing_html(html_text: str, *, slug: str, lang: str) -> str:
    """Adapt rendered index.html into a platform-specific landing page with localized guide & FAQs."""
    data = get_landing_copy(slug, lang)
    if not data:
        return html_text
    esc_title = _html.escape(data['title'])
    esc_desc = _html.escape(data['desc'])
    html_text = _TITLE_RE.sub(f'<title>{esc_title}</title>', html_text, count=1)
    html_text = _META_DESC_RE.sub(f'<meta name="description" content="{esc_desc}">', html_text, count=1)
    html_text = _OG_TITLE_RE.sub(f'<meta property="og:title" content="{esc_title}">', html_text, count=1)
    html_text = _OG_DESC_RE.sub(f'<meta property="og:description" content="{esc_desc}">', html_text, count=1)
    html_text = _TW_TITLE_RE.sub(f'<meta name="twitter:title" content="{esc_title}">', html_text, count=1)
    html_text = _TW_DESC_RE.sub(f'<meta name="twitter:description" content="{esc_desc}">', html_text, count=1)

    hero_html = (
        f'<h1>{_html.escape(data["h1"])} <span>{_html.escape(data["h1_sub"])}</span></h1>'
        f'\n          <p class="seo-landing-lead">{_html.escape(data["lead"])}</p>'
    )
    html_text = _HERO_H1_RE.sub(lambda _m: hero_html, html_text, count=1)
    esc_ph = _html.escape(data['placeholder'])
    html_text = _URL_INPUT_RE.sub(rf'\1placeholder="{esc_ph}"\2', html_text, count=1)

    guide_html = _render_landing_guide_html(slug, lang)
    anchor = '</nav>\n    </section>\n\n    <p id="announce"'
    if anchor in html_text:
        html_text = html_text.replace(anchor, f'</nav>{guide_html}\n    </section>\n\n    <p id="announce"', 1)
    else:
        html_text = html_text.replace('<p id="announce"', f'{guide_html}\n    <p id="announce"', 1)
    # Remove homepage-only guest marketing sections that CSS already hides on landing pages,
    # keeping landing HTML lean and preventing near-duplicate boilerplate across platform pages.
    html_text = re.sub(
        r'\s*<div id="guestHeroFoot"[^>]*>.*?<section id="guestShowcase"[^>]*>.*?</section>',
        '',
        html_text,
        count=1,
        flags=re.IGNORECASE | re.DOTALL,
    )
    return html_text
