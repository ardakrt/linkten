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
        'related_title': 'Diğer platformlar',
        'all_home': 'Tüm platformlar (Ana sayfa)',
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
        'related_title': 'Other platforms',
        'all_home': 'All platforms (Home)',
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
        'related_title': 'Weitere Plattformen',
        'all_home': 'Alle Plattformen (Startseite)',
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
        'related_title': 'Otras plataformas',
        'all_home': 'Todas las plataformas (Inicio)',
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
        'related_title': 'Autres plateformes',
        'all_home': 'Toutes les plateformes (Accueil)',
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
        'related_title': 'Outras plataformas',
        'all_home': 'Todas as plataformas (Início)',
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
                    ('YouTube Shorts ve uzun videolar destekleniyor mu?', 'Evet. Hem dikey Shorts bağlantıları hem de 45 dakikaya kadar standart YouTube videoları desteklenir.'),
                    ('Sadece videonun bir kısmını kırpıp indirebilir miyim?', 'Evet. Sonuç kartındaki Kırp bölümünden başlangıç-bitiş saniyesini veya YouTube bölümlerini seçip yalnızca o kısmı indirebilirsin.'),
                ],
            },
            'en': {
                'title': 'YouTube Video Downloader — 4K, 1080p MP4 & Subtitles · Linkten',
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
                ],
            },
            'de': {
                'title': 'YouTube Video Downloader — 4K, 1080p MP4 & Untertitel · Linkten',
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
                'title': 'Descargar Videos de YouTube — 4K, 1080p MP4 y Subtítulos · Linkten',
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
                'title': 'Télécharger Vidéo YouTube — 4K, 1080p MP4 & Sous-titres · Linkten',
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
                'title': 'Baixar Vídeos do YouTube — 4K, 1080p MP4 e Legendas · Linkten',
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
                    ('YouTube videolarını 320 kbps MP3 olarak indirebilir miyim?', 'Evet. Sonuç kartında Ses sekmesini seçip 320 kbps MP3, M4A, Opus veya FLAC indirebilirsin.'),
                    ('Albüm kapağı ve sanatçı bilgileri dosyaya ekleniyor mu?', 'Evet. Kapak görseli gömme seçeneğiyle şarkı kapağı ve temel etiketler ses dosyasına işlenir.'),
                    ('YouTube Music çalma listelerini toplu indirebilir miyim?', 'Evet. Çalma listesi linkini yapıştırdığında parçaları seçip tek seferde kuyruğa ekleyebilirsin.'),
                ],
            },
            'en': {
                'title': 'YouTube to MP3 Converter — 320 kbps MP3, M4A, Opus & FLAC · Linkten',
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
                    ('Can I download 320 kbps MP3 from YouTube?', 'Yes. Switch to the Audio tab on the result card and choose 320 kbps MP3, M4A, Opus, or FLAC.'),
                    ('Are album covers embedded in the audio file?', 'Yes. Enable cover art embedding to save square artwork directly inside your MP3/FLAC/M4A file.'),
                    ('Does it support YouTube Music playlists?', 'Yes. Paste any public YouTube or YouTube Music playlist URL to queue multiple tracks at once.'),
                ],
            },
            'de': {
                'title': 'YouTube zu MP3 Konverter — 320 kbps MP3, M4A & FLAC · Linkten',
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
                'title': 'Convertidor de YouTube a MP3 — 320 kbps, M4A y FLAC · Linkten',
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
                'title': 'Convertisseur YouTube MP3 — 320 kbps, M4A, Opus & FLAC · Linkten',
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
                'title': 'Instagram Video, Reels & Fotoğraf İndir — HD MP4 & ZIP · Linkten',
                'desc': 'Instagram Reels videolarını, çoklu karusel gönderilerini ve yüksek çözünürlüklü fotoğrafları tek tıkla MP4 veya ZIP olarak indir.',
                'h1': 'Instagram video indir.',
                'h1_sub': 'Reels, gönderi & fotoğraflar.',
                'lead': 'Instagram Reels videolarını tam kalitede MP4 kaydet, çoklu fotoğraf albümlerini tek tıkla ZIP olarak indir.',
                'highlights': [
                    ('Reels & çoklu video', 'Karusel gönderilerdeki her videoyu ayrı ayrı önizleyip seç.'),
                    ('HD fotoğraf & ZIP arşivi', 'Çoklu fotoğraf gönderilerini tek ZIP paketinde veya tek tek indir.'),
                    ('iPhone & Chrome uyumlu', 'iPhone Kestirmesi v16 ile doğrudan Fotoğraflar galerisine kaydet.'),
                ],
                'faqs': [
                    ('Instagram Reels videoları orijinal kalitede mi iniyor?', 'Evet, Instagram’ın sunduğu en yüksek MP4 çözünürlüğü ve ses kanalı korunur.'),
                    ('Çoklu fotoğraf (karusel) gönderileri indirebilir miyim?', 'Evet. Gönderideki tüm fotoğraflar yüksek çözünürlüklü JPG veya tek bir ZIP arşivi olarak hazırlanır.'),
                    ('Gönderideki fon müziğini ayrı MP3 olarak alabilir miyim?', 'Fotoğraf gönderisinde müzik eşlik ediyorsa Ses seçeneğiyle müziği ayrı indirebilirsin.'),
                ],
            },
            'en': {
                'title': 'Instagram Video, Reels & Photo Downloader — HD MP4 & ZIP · Linkten',
                'desc': 'Download Instagram Reels, multi-video carousels, and full-resolution photo albums as MP4 or ZIP in one click.',
                'h1': 'Instagram downloader.',
                'h1_sub': 'Reels, posts & photos.',
                'lead': 'Save Instagram Reels in full MP4 quality or download multi-photo carousel posts as a clean ZIP archive.',
                'highlights': [
                    ('Reels & video carousels', 'Switch between multiple videos in a single Instagram post.'),
                    ('HD photos & ZIP export', 'Save individual high-res JPGs or download the whole album as a ZIP.'),
                    ('iPhone & Chrome ready', 'Save directly to iPhone Photos via Shortcut v16 or use our Chrome extension.'),
                ],
                'faqs': [
                    ('Are Instagram Reels downloaded in original HD quality?', 'Yes, Linkten preserves the highest available MP4 resolution and audio stream.'),
                    ('Can I download multi-photo Instagram carousel posts?', 'Yes. All photos in a carousel can be downloaded individually or bundled into a single ZIP file.'),
                    ('Can I extract the audio from an Instagram Reel?', 'Yes. Pick the Audio tab in the result card to save the sound as MP3, M4A, Opus, or FLAC.'),
                ],
            },
            'de': {
                'title': 'Instagram Video, Reels & Foto Downloader — HD MP4 & ZIP · Linkten',
                'desc': 'Lade Instagram Reels, Karussell-Videos und hochauflösende Foto-Alben als MP4 oder ZIP herunter.',
                'h1': 'Instagram Downloader.',
                'h1_sub': 'Reels, Beiträge & Fotos.',
                'lead': 'Speichere Instagram Reels in voller MP4-Qualität oder lade Foto-Karussells gebündelt als ZIP.',
                'highlights': [
                    ('Reels & Karussell-Videos', 'Wähle einzelne Videos aus mehrteiligen Instagram-Beiträgen.'),
                    ('HD-Fotos & ZIP-Export', 'Lade Fotos einzeln oder das gesamte Album als ZIP-Datei herunter.'),
                    ('iPhone & Chrome bereit', 'Direkt über iOS-Kurzbefehl v16 oder Chrome-Erweiterung nutzen.'),
                ],
                'faqs': [
                    ('Werden Instagram Reels in HD gespeichert?', 'Ja, die höchste verfügbare MP4-Auflösung und Tonspur bleiben erhalten.'),
                    ('Funktionieren Foto-Karussells mit mehreren Bildern?', 'Ja, alle Fotos werden in Originalqualität einzeln oder als ZIP bereitgestellt.'),
                    ('Kann ich nur den Ton eines Reels speichern?', 'Ja, wähle in der Ergebniskarte den Tab Audio für MP3, M4A, Opus oder FLAC.'),
                ],
            },
            'es': {
                'title': 'Descargar Videos, Reels y Fotos de Instagram — HD MP4 y ZIP · Linkten',
                'desc': 'Descarga Reels de Instagram, carruseles con varios videos y álbumes de fotos en máxima calidad MP4 o ZIP.',
                'h1': 'Descargar de Instagram.',
                'h1_sub': 'Reels, posts y fotos.',
                'lead': 'Guarda Reels de Instagram en MP4 HD o descarga carruseles de fotos en un solo archivo ZIP.',
                'highlights': [
                    ('Reels y carruseles', 'Selecciona cada video por separado dentro de publicaciones múltiples.'),
                    ('Fotos HD y ZIP', 'Descarga cada foto en alta resolución o el álbum completo en ZIP.'),
                    ('Compatible con iPhone y Chrome', 'Guarda directo en Fotos de iPhone con el Atajo v16 o la extensión de Chrome.'),
                ],
                'faqs': [
                    ('¿Los Reels de Instagram bajan en calidad HD original?', 'Sí, conservamos la mayor resolución MP4 y el audio original disponible.'),
                    ('¿Puedo descargar carruseles con varias fotos?', 'Sí, todas las fotos se descargan en JPG de alta calidad o en un ZIP.'),
                    ('¿Puedo extraer solo el audio de un Reel?', 'Sí, elige la pestaña Audio para descargarlo en MP3, M4A, Opus o FLAC.'),
                ],
            },
            'fr': {
                'title': 'Télécharger Vidéos, Reels & Photos Instagram — HD MP4 & ZIP · Linkten',
                'desc': 'Téléchargez des Reels Instagram, carrousels vidéo et albums photo en haute définition MP4 ou ZIP.',
                'h1': 'Téléchargeur Instagram.',
                'h1_sub': 'Reels, posts et photos.',
                'lead': 'Enregistrez vos Reels Instagram en MP4 HD ou téléchargez des carrousels photo en une archive ZIP.',
                'highlights': [
                    ('Reels & carrousels', 'Choisissez chaque vidéo séparément dans un carrousel Instagram.'),
                    ('Photos HD & ZIP', 'Téléchargez chaque photo ou tout l’album dans un seul fichier ZIP.'),
                    ('iPhone & Chrome', 'Enregistrez directement dans Photos sur iPhone avec le Raccourci v16.'),
                ],
                'faqs': [
                    ('Les Reels Instagram sont-ils téléchargés en HD ?', 'Oui, Linkten conserve la meilleure résolution MP4 et la piste audio d’origine.'),
                    ('Les carrousels multi-photos sont-ils pris en charge ?', 'Oui, chaque image est disponible en haute qualité ou regroupée en ZIP.'),
                    ('Puis-je extraire l’audio d’un Reel Instagram ?', 'Oui, sélectionnez l’onglet Audio pour enregistrer en MP3, M4A, Opus ou FLAC.'),
                ],
            },
            'pt': {
                'title': 'Baixar Vídeos, Reels e Fotos do Instagram — HD MP4 e ZIP · Linkten',
                'desc': 'Baixe Reels do Instagram, carrosséis de vídeo e álbuns de fotos em alta definição MP4 ou ZIP.',
                'h1': 'Baixar do Instagram.',
                'h1_sub': 'Reels, posts e fotos.',
                'lead': 'Salve Reels do Instagram em MP4 HD ou baixe carrosséis de fotos em um único arquivo ZIP.',
                'highlights': [
                    ('Reels e carrosséis', 'Escolha cada vídeo separadamente em publicações com vários vídeos.'),
                    ('Fotos HD e ZIP', 'Salve cada foto em alta resolução ou o álbum inteiro em ZIP.'),
                    ('iPhone e Chrome', 'Salve direto no app Fotos do iPhone via Atalho v16 ou extensão Chrome.'),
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
                'title': 'TikTok Video İndir (Filigransız) — HD MP4, Fotoğraf & MP3 · Linkten',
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
                    ('TikTok videoları filigransız (logosuz) mı iniyor?', 'Evet, kaynak akış mevcut olduğunda TikTok logosu olmadan orijinal HD kalitede indirilir.'),
                    ('TikTok fotoğraf slaytlarını indirebilir miyim?', 'Evet. Fotoğraf slaytlarındaki tüm kareler yüksek çözünürlüklü JPG veya tek ZIP olarak hazırlanır.'),
                    ('vm.tiktok.com kısa bağlantıları çalışıyor mu?', 'Evet, mobil uygulamadan kopyaladığın tüm kısa TikTok linkleri otomatik açılır.'),
                ],
            },
            'en': {
                'title': 'TikTok Video Downloader (No Watermark) — HD MP4, Slides & MP3 · Linkten',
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
                    ('Are TikTok videos downloaded without a watermark?', 'Yes. Whenever the clean source stream is available, Linkten downloads it without the TikTok watermark.'),
                    ('Can I download TikTok photo slideshows?', 'Yes. Photo posts are extracted in full resolution and can be downloaded individually or as a ZIP archive.'),
                    ('Do mobile vm.tiktok.com share links work?', 'Yes, paste any short link copied directly from the TikTok app.'),
                ],
            },
            'de': {
                'title': 'TikTok Video Downloader (Ohne Wasserzeichen) — HD MP4 & MP3 · Linkten',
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
                'title': 'Descargar Videos de TikTok sin Marca de Agua — HD MP4 y MP3 · Linkten',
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
                'title': 'Télécharger Vidéo TikTok sans Filigrane — HD MP4 & MP3 · Linkten',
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
                'title': 'Baixar Vídeo do TikTok Sem Marca d’Água — HD MP4 e MP3 · Linkten',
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
                    ('X üzerindeki GIF’leri MP4 olarak indirebilir miyim?', 'Evet, X’teki tüm GIF’ler doğrudan oynatılabilir MP4 video olarak indirilir.'),
                    ('Bir gönderide birden fazla video varsa ne olur?', 'Linkten tüm videoları listeler; hangisini indirmek istediğini kart üzerinden seçebilirsin.'),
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
                'title': 'Descargar Videos, GIF y Fotos de X (Twitter) — HD MP4 · Linkten',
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
                'title': 'Télécharger Vidéo, GIF & Photo X (Twitter) — HD MP4 · Linkten',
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
                'title': 'Baixar Vídeos, GIFs e Fotos do X (Twitter) — HD MP4 · Linkten',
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
                'title': 'Spotify Şarkı, Albüm & Çalma Listesi İndir — 320 kbps MP3 · Linkten',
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
                    ('Spotify çalma listesinin tamamını indirebilir miyim?', 'Evet. Herkese açık Spotify çalma listesi veya albüm linkini yapıştırdığında şarkıları seçip tek tıkla sıraya alabilirsin.'),
                    ('Hangi ses kaliteleri sunuluyor?', '320 kbps, 192 kbps ve 128 kbps MP3 seçeneklerinin yanında M4A, Opus ve FLAC formatları da bulunur.'),
                    ('Şarkı adı yazarak da arama yapabilir miyim?', 'Evet. Yukarıdaki "Şarkı bul" sekmesinden Spotify ve YouTube Music içinde doğrudan arama yapabilirsin.'),
                ],
            },
            'en': {
                'title': 'Spotify Track, Album & Playlist Downloader — 320 kbps MP3 · Linkten',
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
                    ('Can I download an entire Spotify playlist?', 'Yes. Paste any public Spotify playlist or album URL to select tracks and batch-queue them.'),
                    ('What audio formats are available?', 'Choose 320/192/128 kbps MP3, M4A, Opus, or lossless FLAC.'),
                    ('Are track titles and cover art preserved?', 'Yes, Linkten keeps track/artist metadata and embeds the square cover artwork.'),
                ],
            },
            'de': {
                'title': 'Spotify Song, Album & Playlist Downloader — 320 kbps MP3 · Linkten',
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
                'title': 'Descargar Música, Álbumes y Playlists de Spotify — MP3 320 kbps · Linkten',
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
                'title': 'Télécharger Titres, Albums & Playlists Spotify — MP3 320 kbps · Linkten',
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
                'title': 'Baixar Músicas, Álbuns e Playlists do Spotify — MP3 320 kbps · Linkten',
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
                    ('İndirilen dosyalar telefon ve bilgisayarda açılır mı?', 'Evet, tüm cihazlarla uyumlu standart MP4 formatında indirilir.'),
                    ('Videonun sadece belirli bir bölümünü indirebilir miyim?', 'Evet, Kırp seçeneğiyle yalnızca istediğin saniyeleri kesip alabilirsin.'),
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
                    ('What format are Facebook videos saved in?', 'Videos are saved as universally compatible MP4 files.'),
                    ('Can I trim a Facebook video before downloading?', 'Yes, use the Trim section to download only the exact clip you need.'),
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
                'title': 'SoundCloud MP3 & FLAC İndir — Kapak Görselli Yüksek Kalite · Linkten',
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
                ],
            },
            'en': {
                'title': 'SoundCloud to MP3 & FLAC Downloader — With Cover Art · Linkten',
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
                'title': 'Télécharger SoundCloud en MP3 & FLAC — Avec Pochette · Linkten',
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
                    ('İstersen videonun sesini ayrı alabilir miyim?', 'Evet, sonuç kartından Ses sekmesini seçip MP3 olarak kaydedebilirsin.'),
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
}


def landing_slugs() -> tuple[str, ...]:
    return tuple(LANDING_PAGES.keys())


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
        'platform': page['platform'],
        'placeholder': page['placeholder'],
        **copy,
    }


def _render_landing_guide_html(slug: str, lang: str) -> str:
    clean = i18n.normalize_lang(lang) or i18n.DEFAULT_LANG
    data = get_landing_copy(slug, clean)
    ui = _CHROME_UI.get(clean) or _CHROME_UI['en']
    lang_suffix = f'?lang={clean}' if clean != i18n.DEFAULT_LANG else ''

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

    related_links = [
        f'<a class="seo-pill" href="./{lang_suffix}">{_html.escape(ui["all_home"])}</a>'
    ]
    for other_slug, other_meta in LANDING_PAGES.items():
        if other_slug == slug:
            continue
        lbl = other_meta['short_label'].get(clean) or other_meta['short_label']['en']
        related_links.append(
            f'<a class="seo-pill" href="{_html.escape(other_slug)}{lang_suffix}">{_html.escape(lbl)}</a>'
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
    return html_text
