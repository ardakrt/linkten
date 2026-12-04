const BASE_URL = 'https://linkten.app';
const API_BASE = BASE_URL + '/api/';
const $ = (id) => document.getElementById(id);

let sessionToken = '';
let tokenLoaded = false;
let panelInitialized = false;
let currentJobId = null;
let currentJobMediaType = null;
let inspectedJob = null;
let lastInspectedUrl = '';
let outputMode = 'video';
let audioFormat = 'mp3';
let pollTimer = null;
let autoInputTimer = null;
let sseSource = null;
let sseActive = false;
let generation = 0;
let activeTabId = null;
let selectedVideoIndex = 1;
let activeEntry = null;
let lastFailedJob = null;
let pendingTwoFactor = null;
let currentCollectionItems = [];
let selectedCollectionUrls = new Set();
let lastGlintUrl = '';
const stage1AttemptedJobs = new Set();
const RECOVERABLE_CODES = new Set(['platform_blocked', 'login_required', 'rate_limit', 'region']);

/* Pre-paint synchronous theme apply so popup never flashes */
(() => {
  try {
    const saved = typeof localStorage !== 'undefined' ? localStorage.getItem('linkten_ext_theme') : '';
    if ((saved === 'light' || saved === 'dark') && document?.documentElement?.setAttribute) {
      document.documentElement.setAttribute('data-theme', saved);
    }
  } catch {}
})();

/* 14-Platform Official Inline SVG Specs (matches static/enhancements.js) */
const PLATFORM_ICONS = {
  YouTube: { fill: true, svg: '<path d="M23.5 6.2a3 3 0 0 0-2.1-2.1C19.5 3.6 12 3.6 12 3.6s-7.5 0-9.4.5A3 3 0 0 0 .5 6.2 31 31 0 0 0 0 12a31 31 0 0 0 .5 5.8 3 3 0 0 0 2.1 2.1c1.9.5 9.4.5 9.4.5s7.5 0 9.4-.5a3 3 0 0 0 2.1-2.1A31 31 0 0 0 24 12a31 31 0 0 0-.5-5.8ZM9.6 15.6V8.4l6.3 3.6Z"/>' },
  'YouTube Music': { fill: true, svg: '<path fill-rule="evenodd" d="M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20Zm0 2.9a7.1 7.1 0 1 0 0 14.2 7.1 7.1 0 0 0 0-14.2Zm0 1.5a5.6 5.6 0 1 0 0 11.2 5.6 5.6 0 0 0 0-11.2Zm-1.8 2.7L15.1 12l-4.9 2.9Z"/>' },
  X: { fill: true, svg: '<path fill-rule="evenodd" d="M18.244 2.25h3.308l-7.227 8.26 8.502 11.24H16.17l-5.214-6.817L4.99 21.75H1.68l7.73-8.835L1.254 2.25H8.08l4.713 6.231zm-1.161 17.52h1.833L7.084 4.126H5.117z"/>' },
  Instagram: { fill: false, svg: '<rect x="3" y="3" width="18" height="18" rx="5"/><circle cx="12" cy="12" r="4"/><circle cx="17.5" cy="6.5" r="1.1" fill="currentColor" stroke="none"/>' },
  TikTok: { fill: true, svg: '<path d="M16.6 1c.4 3.2 2.2 5.1 5.4 5.3v4.1a10 10 0 0 1-5.3-1.6v7.7a7.5 7.5 0 1 1-6.4-7.4v4.2a3.4 3.4 0 1 0 2.3 3.2V1Z"/>' },
  Facebook: { fill: true, svg: '<path d="M22 12a10 10 0 1 0-11.6 9.9v-7h-2.5V12h2.5V9.8c0-2.5 1.5-3.9 3.8-3.9 1.1 0 2.2.2 2.2.2v2.4H15c-1.2 0-1.6.8-1.6 1.6V12h2.8l-.4 2.9h-2.4v7A10 10 0 0 0 22 12Z"/>' },
  Spotify: { fill: true, svg: '<path d="M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20Zm4.59 14.42a.62.62 0 0 1-.86.21c-2.35-1.44-5.31-1.76-8.8-.96a.62.62 0 1 1-.28-1.22c3.81-.87 7.09-.5 9.73 1.11a.62.62 0 0 1 .21.86Zm1.22-2.72a.78.78 0 0 1-1.07.26c-2.69-1.65-6.79-2.13-9.97-1.17a.78.78 0 1 1-.45-1.49c3.64-1.1 8.15-.57 11.24 1.33a.78.78 0 0 1 .25 1.07Zm.11-2.84c-3.22-1.91-8.54-2.09-11.62-1.15a.94.94 0 1 1-.54-1.8c3.53-1.07 9.41-.86 13.12 1.34a.94.94 0 0 1-.96 1.61Z"/>' },
  Reddit: { fill: false, svg: '<circle cx="12" cy="14" r="6"/><circle cx="9.5" cy="13.5" r=".8" fill="currentColor"/><circle cx="14.5" cy="13.5" r=".8" fill="currentColor"/><path d="M12 8V4l4 1m0 0a1.5 1.5 0 1 0 3 0 1.5 1.5 0 1 0-3 0"/>' },
  SoundCloud: { fill: true, svg: '<path d="M11 8.5a4.5 4.5 0 0 1 8.2 2.2A3 3 0 0 1 19 17h-8V8.5Zm-2 1.5H7.5v7H9v-7Zm-3 2H4.5v5H6v-5Zm-3 1.5H1.5v3.5H3v-3.5Z"/>' },
  Twitch: { fill: false, svg: '<path d="M4 3h16v11l-4 4h-4l-3 3H7v-3H4V3Zm11 4v4m-4-4v4"/>' },
  Pinterest: { fill: false, svg: '<circle cx="12" cy="12" r="9"/><path d="M9.5 19 11 12.5m-1.2-2.2a3.2 3.2 0 1 1 5.5 2.2c0 2-1.4 3.2-3 3.2-1 0-1.7-.5-1.9-1.2"/>' },
  Threads: { fill: false, svg: '<path d="M16.5 12a4.5 4.5 0 1 1-4.5-4.5c2.2 0 3.7 1.3 3.7 3.2 0 1.5-.8 2.6-2 2.6-1 0-1.7-.7-1.7-1.7 0-1.1.8-1.9 1.9-1.9"/><path d="M19.8 10.2A8 8 0 1 0 17.5 18"/>' },
  Bluesky: { fill: true, svg: '<path d="M12 10.8C9.8 6.6 5 3.6 3.2 5c-1.5 1.1-.8 5.9.1 7.6.8 1.5 3.1 2.2 5.4 1.9-2.8.5-5.3 2-3.4 4.9 1.8 2.8 5.2-.3 6.7-3.4 1.5 3.1 4.9 6.2 6.7 3.4 1.9-2.9-.6-4.4-3.4-4.9 2.3.3 4.6-.4 5.4-1.9.9-1.7 1.6-6.5.1-7.6-1.8-1.4-6.6 1.6-8.8 5.8Z"/>' },
  Vimeo: { fill: true, svg: '<path d="M21.5 7.4c-.1 2.2-1.6 5.2-4.6 9-3 3.9-5.6 5.8-7.7 5.8-1.3 0-2.4-1.2-3.3-3.6l-1.8-6.6c-.7-2.4-1.4-3.6-2.2-3.6-.2 0-.8.3-1.8 1L0 8.1c1.2-1 2.3-2 3.4-3C5 3.8 6.2 3.1 7 3c1.8-.2 2.9 1.1 3.3 3.8.5 3 .8 4.9 1 5.6.5 2.4 1.1 3.6 1.8 3.6.5 0 1.3-.8 2.4-2.5 1.1-1.7 1.6-3 1.7-3.9.2-1.5-.4-2.2-1.7-2.2-.6 0-1.2.1-1.9.4 1.3-4.1 3.7-6.1 7.3-6 2.6.1 3.9 1.8 3.6 5.6Z"/>' }
};

/* 6-Language Compact UI Dictionary */
const EXT_STRINGS = {
  tr: {
    openWeb: 'Panel ↗',
    yourAccount: 'Hesabın',
    signIn: 'Giriş yap',
    signInIntro: 'Devam etmek için Linkten hesabınla oturum aç.',
    emailPh: 'E-posta adresi',
    passwordPh: 'Şifre',
    rememberMe: 'Beni hatırla',
    or: 'veya',
    googleOrWeb: 'Google veya Web ile Giriş Yap',
    verify: 'Doğrula',
    back: 'Geri',
    resendCode: 'Kodu yeniden gönder',
    pastePh: 'Bağlantıyı yapıştır…',
    emptyHint: 'Bağlantıyı yapıştırdığında video bilgileri ve kalite seçenekleri otomatik yüklenir.',
    cancel: 'İptal',
    download: 'İndir',
    retry: 'Yeniden dene',
    queueAll: 'Tümünü ekle',
    downloadPhotosZip: 'Fotoğrafları İndir (ZIP)',
    toggleAll: 'Tümünü seç',
    queueSelected: 'Seçilenleri İndir',
    selectQuality: 'Kaliteyi seç',
    modeVideo: 'Video',
    modeAudio: 'Ses',
    customize: 'Dosyayı özelleştir',
    trimStart: 'Başlangıç (sn)',
    trimEnd: 'Bitiş (sn)',
    reset: 'Sıfırla',
    subtitle: 'Altyazı',
    subNone: 'Altyazı yok',
    embedCover: 'Kapak göm',
    loudnorm: 'Ses dengele',
    activeTransfers: 'Arka planda hazırlananlar',
    retryWithSession: 'Oturum izniyle tekrar dene',
    inPageBtn: 'Sayfa içi hızlı buton',
    history: 'Geçmiş ↗',
    signOut: 'Çıkış',
    source: 'Kaynak',
    losslessFlac: 'Kayıpsız FLAC',
    fetchingInfo: 'Video bilgileri alınıyor…',
    preparingAudio: 'Ses hazırlanıyor…',
    preparingVideo: 'Video hazırlanıyor…',
    cancelling: 'İptal ediliyor…',
    queued: 'Sırada bekliyor…',
    cancelledMsg: 'İşlem iptal edildi.',
    unsupportedUrl: 'Desteklenen bir video veya medya bağlantısı gir.',
    clipboardEmpty: 'Panoda bir bağlantı bulunamadı.',
    offlineErr: 'Linkten sunucusuna bağlanılamadı.',
    readyLabel: 'Hazır',
    photosWord: 'fotoğraf',
    videosFound: '{n} video bulundu',
    videosQueued: '{n} video sıraya eklendi',
    tracksSelected: '{s} / {t} parça seçili',
    tracksQueued: '{n} parça arka planda indiriliyor ✓',
    emailVerifyTitle: 'E-posta doğrulaması',
    twoFaTitle: 'İki aşamalı doğrulama',
    phaseDownload: 'İndiriliyor',
    phaseMerge: 'Birleştiriliyor',
    phaseConvert: 'Dönüştürülüyor',
    phaseVerify: 'Kontrol ediliyor',
    phaseRetry: 'Yeniden deneniyor'
  },
  en: {
    openWeb: 'Panel ↗',
    yourAccount: 'Account',
    signIn: 'Sign in',
    signInIntro: 'Sign in with your Linkten account to continue.',
    emailPh: 'Email address',
    passwordPh: 'Password',
    rememberMe: 'Remember me',
    or: 'or',
    googleOrWeb: 'Sign in with Google or Web',
    verify: 'Verify',
    back: 'Back',
    resendCode: 'Resend code',
    pastePh: 'Paste media link…',
    emptyHint: 'Paste any supported link to load media details and quality choices automatically.',
    cancel: 'Cancel',
    download: 'Download',
    retry: 'Try again',
    queueAll: 'Queue all',
    downloadPhotosZip: 'Download Photos (ZIP)',
    toggleAll: 'Select all',
    queueSelected: 'Download Selected',
    selectQuality: 'Select quality',
    modeVideo: 'Video',
    modeAudio: 'Audio',
    customize: 'Customize file',
    trimStart: 'Start (s)',
    trimEnd: 'End (s)',
    reset: 'Reset',
    subtitle: 'Subtitles',
    subNone: 'No subtitles',
    embedCover: 'Embed cover',
    loudnorm: 'Normalize audio',
    activeTransfers: 'Preparing in background',
    retryWithSession: 'Retry with session cookies',
    inPageBtn: 'In-page quick button',
    history: 'History ↗',
    signOut: 'Sign out',
    source: 'Source',
    losslessFlac: 'Lossless FLAC',
    fetchingInfo: 'Loading media details…',
    preparingAudio: 'Preparing audio…',
    preparingVideo: 'Preparing video…',
    cancelling: 'Cancelling…',
    queued: 'Waiting in queue…',
    cancelledMsg: 'Cancelled.',
    unsupportedUrl: 'Enter a supported video, audio, or photo link.',
    clipboardEmpty: 'No link found in clipboard.',
    offlineErr: 'Could not connect to Linkten.',
    readyLabel: 'Ready',
    photosWord: 'photos',
    videosFound: '{n} videos found',
    videosQueued: '{n} videos queued',
    tracksSelected: '{s} / {t} tracks selected',
    tracksQueued: 'Downloading {n} tracks in background ✓',
    emailVerifyTitle: 'Email verification',
    twoFaTitle: 'Two-factor authentication',
    phaseDownload: 'Downloading',
    phaseMerge: 'Merging',
    phaseConvert: 'Converting',
    phaseVerify: 'Verifying',
    phaseRetry: 'Retrying'
  },
  de: {
    openWeb: 'Panel ↗',
    yourAccount: 'Konto',
    signIn: 'Anmelden',
    signInIntro: 'Melde dich mit deinem Linkten-Konto an.',
    emailPh: 'E-Mail-Adresse',
    passwordPh: 'Passwort',
    rememberMe: 'Angemeldet bleiben',
    or: 'oder',
    googleOrWeb: 'Mit Google oder Web anmelden',
    verify: 'Bestätigen',
    back: 'Zurück',
    resendCode: 'Code erneut senden',
    pastePh: 'Link einfügen…',
    emptyHint: 'Füge einen Link ein – Details und Qualitätsoptionen laden automatisch.',
    cancel: 'Abbrechen',
    download: 'Herunterladen',
    retry: 'Erneut versuchen',
    queueAll: 'Alle einreihen',
    downloadPhotosZip: 'Fotos laden (ZIP)',
    toggleAll: 'Alle wählen',
    queueSelected: 'Auswahl laden',
    selectQuality: 'Qualität wählen',
    modeVideo: 'Video',
    modeAudio: 'Audio',
    customize: 'Datei anpassen',
    trimStart: 'Start (s)',
    trimEnd: 'Ende (s)',
    reset: 'Zurücksetzen',
    subtitle: 'Untertitel',
    subNone: 'Keine',
    embedCover: 'Cover einbetten',
    loudnorm: 'Lautheit angleichen',
    activeTransfers: 'Im Hintergrund aktiv',
    retryWithSession: 'Mit Sitzung erneut versuchen',
    inPageBtn: 'Schnellbutton auf Seiten',
    history: 'Verlauf ↗',
    signOut: 'Abmelden',
    source: 'Original',
    losslessFlac: 'Verlustfrei FLAC',
    fetchingInfo: 'Mediendaten werden geladen…',
    preparingAudio: 'Audio wird vorbereitet…',
    preparingVideo: 'Video wird vorbereitet…',
    cancelling: 'Wird abgebrochen…',
    queued: 'In der Warteschlange…',
    cancelledMsg: 'Abgebrochen.',
    unsupportedUrl: 'Bitte einen unterstützten Medienlink eingeben.',
    clipboardEmpty: 'Kein Link in der Zwischenablage.',
    offlineErr: 'Verbindung zu Linkten fehlgeschlagen.',
    readyLabel: 'Bereit',
    photosWord: 'Fotos',
    videosFound: '{n} Videos gefunden',
    videosQueued: '{n} Videos eingereiht',
    tracksSelected: '{s} / {t} Titel gewählt',
    tracksQueued: '{n} Titel werden geladen ✓',
    emailVerifyTitle: 'E-Mail-Bestätigung',
    twoFaTitle: 'Zwei-Faktor-Prüfung',
    phaseDownload: 'Lädt herunter',
    phaseMerge: 'Führt zusammen',
    phaseConvert: 'Konvertiert',
    phaseVerify: 'Prüft',
    phaseRetry: 'Versucht erneut'
  },
  es: {
    openWeb: 'Panel ↗',
    yourAccount: 'Tu cuenta',
    signIn: 'Iniciar sesión',
    signInIntro: 'Inicia sesión con tu cuenta de Linkten.',
    emailPh: 'Correo electrónico',
    passwordPh: 'Contraseña',
    rememberMe: 'Recordarme',
    or: 'o',
    googleOrWeb: 'Entrar con Google o Web',
    verify: 'Verificar',
    back: 'Atrás',
    resendCode: 'Reenviar código',
    pastePh: 'Pega el enlace…',
    emptyHint: 'Al pegar un enlace compatible se cargarán las calidades automáticamente.',
    cancel: 'Cancelar',
    download: 'Descargar',
    retry: 'Reintentar',
    queueAll: 'Añadir todos',
    downloadPhotosZip: 'Descargar Fotos (ZIP)',
    toggleAll: 'Seleccionar todo',
    queueSelected: 'Descargar selección',
    selectQuality: 'Elige calidad',
    modeVideo: 'Video',
    modeAudio: 'Audio',
    customize: 'Personalizar archivo',
    trimStart: 'Inicio (s)',
    trimEnd: 'Fin (s)',
    reset: 'Restablecer',
    subtitle: 'Subtítulos',
    subNone: 'Sin subtítulos',
    embedCover: 'Incrustar portada',
    loudnorm: 'Normalizar volumen',
    activeTransfers: 'Preparando en segundo plano',
    retryWithSession: 'Reintentar con sesión',
    inPageBtn: 'Botón rápido en páginas',
    history: 'Historial ↗',
    signOut: 'Salir',
    source: 'Original',
    losslessFlac: 'FLAC sin pérdida',
    fetchingInfo: 'Obteniendo información…',
    preparingAudio: 'Preparando audio…',
    preparingVideo: 'Preparando video…',
    cancelling: 'Cancelando…',
    queued: 'En cola…',
    cancelledMsg: 'Cancelado.',
    unsupportedUrl: 'Introduce un enlace compatible.',
    clipboardEmpty: 'No hay enlace en el portapapeles.',
    offlineErr: 'No se pudo conectar con Linkten.',
    readyLabel: 'Listo',
    photosWord: 'fotos',
    videosFound: '{n} videos encontrados',
    videosQueued: '{n} videos en cola',
    tracksSelected: '{s} / {t} pistas elegidas',
    tracksQueued: 'Descargando {n} pistas ✓',
    emailVerifyTitle: 'Verificación por correo',
    twoFaTitle: 'Verificación en dos pasos',
    phaseDownload: 'Descargando',
    phaseMerge: 'Uniendo',
    phaseConvert: 'Convirtiendo',
    phaseVerify: 'Verificando',
    phaseRetry: 'Reintentando'
  },
  fr: {
    openWeb: 'Panneau ↗',
    yourAccount: 'Compte',
    signIn: 'Connexion',
    signInIntro: 'Connectez-vous à votre compte Linkten.',
    emailPh: 'Adresse e-mail',
    passwordPh: 'Mot de passe',
    rememberMe: 'Se souvenir de moi',
    or: 'ou',
    googleOrWeb: 'Continuer avec Google ou le Web',
    verify: 'Vérifier',
    back: 'Retour',
    resendCode: 'Renvoyer le code',
    pastePh: 'Collez le lien…',
    emptyHint: 'Collez un lien pris en charge pour charger automatiquement les qualités.',
    cancel: 'Annuler',
    download: 'Télécharger',
    retry: 'Réessayer',
    queueAll: 'Tout ajouter',
    downloadPhotosZip: 'Télécharger Photos (ZIP)',
    toggleAll: 'Tout cocher',
    queueSelected: 'Télécharger la sélection',
    selectQuality: 'Choisir la qualité',
    modeVideo: 'Vidéo',
    modeAudio: 'Audio',
    customize: 'Personnaliser',
    trimStart: 'Début (s)',
    trimEnd: 'Fin (s)',
    reset: 'Réinitialiser',
    subtitle: 'Sous-titres',
    subNone: 'Aucun',
    embedCover: 'Intégrer pochette',
    loudnorm: 'Normaliser le son',
    activeTransfers: 'En cours en arrière-plan',
    retryWithSession: 'Réessayer avec la session',
    inPageBtn: 'Bouton rapide sur les pages',
    history: 'Historique ↗',
    signOut: 'Déconnexion',
    source: 'Source',
    losslessFlac: 'FLAC sans perte',
    fetchingInfo: 'Récupération des infos…',
    preparingAudio: 'Préparation de l’audio…',
    preparingVideo: 'Préparation de la vidéo…',
    cancelling: 'Annulation…',
    queued: 'En file d’attente…',
    cancelledMsg: 'Annulé.',
    unsupportedUrl: 'Entrez un lien média pris en charge.',
    clipboardEmpty: 'Aucun lien dans le presse-papiers.',
    offlineErr: 'Impossible de joindre Linkten.',
    readyLabel: 'Prêt',
    photosWord: 'photos',
    videosFound: '{n} vidéos trouvées',
    videosQueued: '{n} vidéos ajoutées',
    tracksSelected: '{s} / {t} titres choisis',
    tracksQueued: 'Téléchargement de {n} titres ✓',
    emailVerifyTitle: 'Vérification e-mail',
    twoFaTitle: 'Double authentification',
    phaseDownload: 'Téléchargement',
    phaseMerge: 'Fusion',
    phaseConvert: 'Conversion',
    phaseVerify: 'Vérification',
    phaseRetry: 'Nouvel essai'
  },
  pt: {
    openWeb: 'Painel ↗',
    yourAccount: 'Sua conta',
    signIn: 'Entrar',
    signInIntro: 'Entre com sua conta Linkten para continuar.',
    emailPh: 'E-mail',
    passwordPh: 'Senha',
    rememberMe: 'Lembrar de mim',
    or: 'ou',
    googleOrWeb: 'Entrar com Google ou Web',
    verify: 'Verificar',
    back: 'Voltar',
    resendCode: 'Reenviar código',
    pastePh: 'Cole o link…',
    emptyHint: 'Cole um link compatível para carregar as opções de qualidade automaticamente.',
    cancel: 'Cancelar',
    download: 'Baixar',
    retry: 'Tentar novamente',
    queueAll: 'Adicionar todos',
    downloadPhotosZip: 'Baixar Fotos (ZIP)',
    toggleAll: 'Selecionar tudo',
    queueSelected: 'Baixar selecionados',
    selectQuality: 'Escolher qualidade',
    modeVideo: 'Vídeo',
    modeAudio: 'Áudio',
    customize: 'Personalizar arquivo',
    trimStart: 'Início (s)',
    trimEnd: 'Fim (s)',
    reset: 'Limpar',
    subtitle: 'Legendas',
    subNone: 'Sem legendas',
    embedCover: 'Incorporar capa',
    loudnorm: 'Normalizar volume',
    activeTransfers: 'Preparando em segundo plano',
    retryWithSession: 'Tentar com sessão',
    inPageBtn: 'Botão rápido nas páginas',
    history: 'Histórico ↗',
    signOut: 'Sair',
    source: 'Original',
    losslessFlac: 'FLAC sem perdas',
    fetchingInfo: 'Carregando detalhes…',
    preparingAudio: 'Preparando áudio…',
    preparingVideo: 'Preparando vídeo…',
    cancelling: 'Cancelando…',
    queued: 'Na fila…',
    cancelledMsg: 'Cancelado.',
    unsupportedUrl: 'Insira um link de mídia compatível.',
    clipboardEmpty: 'Nenhum link na área de transferência.',
    offlineErr: 'Não foi possível conectar ao Linkten.',
    readyLabel: 'Pronto',
    photosWord: 'fotos',
    videosFound: '{n} vídeos encontrados',
    videosQueued: '{n} vídeos na fila',
    tracksSelected: '{s} / {t} faixas escolhidas',
    tracksQueued: 'Baixando {n} faixas ✓',
    emailVerifyTitle: 'Verificação por e-mail',
    twoFaTitle: 'Autenticação em duas etapas',
    phaseDownload: 'Baixando',
    phaseMerge: 'Mesclando',
    phaseConvert: 'Convertendo',
    phaseVerify: 'Verificando',
    phaseRetry: 'Tentando novamente'
  }
};

function detectUiLang() {
  try {
    const raw = (chrome?.i18n?.getUILanguage?.() || navigator?.language || 'tr').toLowerCase().split(/[-_]/)[0];
    return EXT_STRINGS[raw] ? raw : 'tr';
  } catch {
    return 'tr';
  }
}

const UI_LANG = detectUiLang();
function tr(key, vars = null) {
  const dict = EXT_STRINGS[UI_LANG] || EXT_STRINGS.tr;
  let val = dict[key] || EXT_STRINGS.tr[key] || key;
  if (vars) {
    for (const [k, v] of Object.entries(vars)) {
      val = val.replace(`{${k}}`, String(v));
    }
  }
  return val;
}

function applyStaticTranslations() {
  if (typeof document?.querySelectorAll !== 'function') return;
  if (document.documentElement?.setAttribute) {
    document.documentElement.setAttribute('lang', UI_LANG);
  }
  for (const el of document.querySelectorAll('[data-i18n]')) {
    const key = el.getAttribute('data-i18n');
    if (key) el.textContent = tr(key);
  }
  for (const el of document.querySelectorAll('[data-i18n-ph], [data-i18n-placeholder]')) {
    const key = el.getAttribute('data-i18n-ph') || el.getAttribute('data-i18n-placeholder');
    if (key) el.placeholder = tr(key);
  }
}

function normalizeVideoUrl(raw) {
  if (!raw || typeof raw !== 'string') return null;
  try {
    const u = new URL(raw.trim());
    if (u.protocol !== 'https:') return null;
    const host = u.hostname.toLowerCase();
    const path = u.pathname.replace(/\/+$/, '');

    if (host === 'youtu.be') {
      const id = path.slice(1);
      return /^[\w-]{11}$/.test(id) ? { url: `https://www.youtube.com/watch?v=${id}`, platform: 'YouTube' } : null;
    }

    if (['youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com'].includes(host)) {
      if (path === '/watch') {
        const v = u.searchParams.get('v') || '';
        return /^[\w-]{11}$/.test(v) ? { url: `https://www.youtube.com/watch?v=${v}`, platform: 'YouTube' } : null;
      }
      if (path === '/playlist') {
        const list = u.searchParams.get('list') || '';
        return /^(?!WL$|LL$)[\w-]{10,120}$/.test(list)
          ? { url: `https://www.youtube.com/playlist?list=${list}`, platform: 'YouTube' }
          : null;
      }
      const m = path.match(/^\/(shorts|embed|live)\/([\w-]{11})$/);
      if (m) {
        return {
          url: m[1] === 'shorts' ? `https://www.youtube.com/shorts/${m[2]}` : `https://www.youtube.com/watch?v=${m[2]}`,
          platform: 'YouTube'
        };
      }
      return null;
    }

    if (host === 'open.spotify.com') {
      const sp = path.replace(/^\/intl-[a-z]{2}(?:-[a-z]{2})?(?=\/)/i, '').match(/^\/(track|album|playlist)\/([A-Za-z0-9]{22})$/);
      return sp ? { url: `https://open.spotify.com/${sp[1]}/${sp[2]}`, platform: 'Spotify' } : null;
    }

    if (['x.com', 'www.x.com', 'mobile.x.com', 'twitter.com', 'www.twitter.com', 'mobile.twitter.com'].includes(host)) {
      const xm = path.match(/^\/(?:i\/web\/status|[A-Za-z0-9_]{1,30}\/status)\/(\d{5,25})(?:\/(?:video|photo)\/\d+)?$/);
      return xm ? { url: u.origin + path, platform: 'X' } : null;
    }

    if (['instagram.com', 'www.instagram.com', 'm.instagram.com'].includes(host)) {
      const im = path.match(/^\/(?:[A-Za-z0-9._]{1,30}\/)?(reel|reels|p|tv)\/([A-Za-z0-9_-]{5,40})$/);
      return im ? { url: `https://www.instagram.com/${im[1]}/${im[2]}/`, platform: 'Instagram' } : null;
    }

    if (['fb.watch', 'www.fb.watch'].includes(host)) {
      const fbw = path.match(/^\/([A-Za-z0-9._-]+)$/);
      return fbw ? { url: `https://${host}/${fbw[1]}`, platform: 'Facebook' } : null;
    }

    if (['facebook.com', 'www.facebook.com', 'm.facebook.com', 'web.facebook.com', 'mbasic.facebook.com'].includes(host)) {
      if (['/watch', '/watch/live', '/video.php', '/video/video.php'].includes(path)) {
        const vid = u.searchParams.get('v') || u.searchParams.get('video_id') || '';
        if (/^[A-Za-z0-9._-]+$/.test(vid)) {
          const param = u.searchParams.get('v') ? 'v' : 'video_id';
          return { url: `https://www.facebook.com${path}?${param}=${encodeURIComponent(vid)}`, platform: 'Facebook' };
        }
        return null;
      }
      if (path === '/video/embed') {
        const vid = u.searchParams.get('video_id') || '';
        return /^[A-Za-z0-9._-]+$/.test(vid)
          ? { url: `https://www.facebook.com/video/embed?video_id=${encodeURIComponent(vid)}`, platform: 'Facebook' }
          : null;
      }
      if (['/permalink.php', '/story.php'].includes(path)) {
        const story = u.searchParams.get('story_fbid') || u.searchParams.get('v') || '';
        if (/^[A-Za-z0-9._-]+$/.test(story)) {
          const p = new URLSearchParams();
          if (u.searchParams.get('story_fbid')) p.set('story_fbid', story);
          else p.set('v', story);
          if (u.searchParams.get('id')) p.set('id', u.searchParams.get('id'));
          return { url: `https://www.facebook.com${path}?${p.toString()}`, platform: 'Facebook' };
        }
        return null;
      }
      const fm = path.match(/^\/((?:reel|reels)\/[A-Za-z0-9._-]+|share\/(?:[rvp]\/)?[A-Za-z0-9._-]+|[^/]+\/videos\/(?:[^/]+\/)?[A-Za-z0-9._-]+|[^/]+\/posts\/[A-Za-z0-9._-]+|groups\/[^/]+\/(?:permalink|posts)\/[A-Za-z0-9._-]+(?:\/[A-Za-z0-9._-]+)?|events\/[A-Za-z0-9._-]+(?:\/posts\/[A-Za-z0-9._-]+)?)$/);
      return fm ? { url: `https://www.facebook.com/${fm[1]}`, platform: 'Facebook' } : null;
    }

    if (['tiktok.com', 'www.tiktok.com', 'm.tiktok.com'].includes(host)) {
      const tm = path.match(/^(\/@[\w.-]+\/(?:video|photo)\/\d+|\/t\/[A-Za-z0-9_-]+)$/);
      return tm ? { url: `https://www.tiktok.com${tm[1]}`, platform: 'TikTok' } : null;
    }

    if (['vm.tiktok.com', 'vt.tiktok.com'].includes(host)) {
      const vm = path.match(/^\/([A-Za-z0-9_-]+)$/);
      return vm ? { url: `https://${host}/${vm[1]}`, platform: 'TikTok' } : null;
    }

    if (host === 'v.redd.it' && /^\/[A-Za-z0-9]+$/.test(path)) {
      return { url: raw.trim(), platform: 'Reddit' };
    }
    if (['reddit.com', 'www.reddit.com', 'old.reddit.com', 'new.reddit.com', 'np.reddit.com'].includes(host)
      && /^\/(?:r\/[^/]+\/(?:comments|s)|user\/[^/]+\/comments|comments)\/[A-Za-z0-9]+(?:\/[^/]+)*$/.test(path)) {
      return { url: raw.trim(), platform: 'Reddit' };
    }
    if ((host === 'on.soundcloud.com' && /^\/[A-Za-z0-9_-]+$/.test(path))
      || (['soundcloud.com', 'www.soundcloud.com', 'm.soundcloud.com'].includes(host)
        && /^\/[A-Za-z0-9_.-]+\/(?:sets\/)?[A-Za-z0-9_.-]+$/.test(path))) {
      return { url: raw.trim(), platform: 'SoundCloud' };
    }
    if ((host === 'clips.twitch.tv' && /^\/[A-Za-z0-9_-]+$/.test(path))
      || (['twitch.tv', 'www.twitch.tv', 'm.twitch.tv'].includes(host)
        && /^\/(?:[A-Za-z0-9_]+\/clip\/[A-Za-z0-9_-]+|videos\/\d+)$/.test(path))) {
      return { url: raw.trim(), platform: 'Twitch' };
    }
    if ((host === 'pin.it' && /^\/[A-Za-z0-9_-]+$/.test(path))
      || ((host === 'pinterest.com' || /^[a-z0-9-]+\.pinterest\.com$/.test(host))
        && /^\/pin\/[A-Za-z0-9_-]+$/.test(path))) {
      return { url: raw.trim(), platform: 'Pinterest' };
    }
    if (['threads.net', 'www.threads.net', 'threads.com', 'www.threads.com'].includes(host)
      && /^\/(?:@[^/]+\/post\/[A-Za-z0-9_-]+(?:\/media)?|t\/[A-Za-z0-9_-]+)$/.test(path)) {
      return { url: raw.trim(), platform: 'Threads' };
    }
    if (['bsky.app', 'www.bsky.app'].includes(host)
      && /^\/profile\/[^/]+\/post\/[A-Za-z0-9_-]+$/.test(path)) {
      return { url: raw.trim(), platform: 'Bluesky' };
    }
    if ((host === 'player.vimeo.com' && /^\/video\/\d+$/.test(path))
      || (['vimeo.com', 'www.vimeo.com'].includes(host)
        && /^\/(?:\d+(?:\/[A-Za-z0-9]+)?|channels\/[^/]+\/\d+)$/.test(path))) {
      return { url: raw.trim(), platform: 'Vimeo' };
    }

    return null;
  } catch {
    return null;
  }
}

/* Instant 0ms YouTube Cover Art Predictor (lights up ambiance before inspect returns) */
function predictThumbnailUrl(rawUrl) {
  if (!rawUrl) return '';
  try {
    const u = new URL(rawUrl.trim());
    const host = u.hostname.toLowerCase();
    const path = u.pathname.replace(/\/+$/, '');
    if (host === 'youtu.be') {
      const id = path.slice(1);
      if (/^[\w-]{11}$/.test(id)) return `https://i.ytimg.com/vi/${id}/hqdefault.jpg`;
    }
    if (['youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com'].includes(host)) {
      const v = u.searchParams.get('v') || '';
      if (path === '/watch' && /^[\w-]{11}$/.test(v)) return `https://i.ytimg.com/vi/${v}/hqdefault.jpg`;
      const m = path.match(/^\/(?:shorts|embed|live)\/([\w-]{11})$/);
      if (m) return `https://i.ytimg.com/vi/${m[1]}/hqdefault.jpg`;
    }
  } catch {}
  return '';
}

function resolveDisplayPlatform(platform, rawUrl = '') {
  if (!platform) return '';
  try {
    if (platform === 'YouTube' && rawUrl && new URL(rawUrl).hostname.toLowerCase() === 'music.youtube.com') {
      return 'YouTube Music';
    }
  } catch {}
  return platform;
}

function renderPlatformPill(el, platform, rawUrl = '', iconSize = 13) {
  if (!el) return;
  const resolved = resolveDisplayPlatform(platform, rawUrl);
  if (!resolved) {
    el.hidden = true;
    el.textContent = '';
    if (el.dataset) delete el.dataset.platform;
    return;
  }
  el.hidden = false;
  if (el.dataset) el.dataset.platform = resolved;
  const spec = PLATFORM_ICONS[resolved];
  if (spec && typeof document?.createElementNS === 'function' && typeof el.replaceChildren === 'function') {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('viewBox', '0 0 24 24');
    svg.setAttribute('width', String(iconSize));
    svg.setAttribute('height', String(iconSize));
    svg.setAttribute('aria-hidden', 'true');
    svg.setAttribute('class', spec.fill ? 'platform-inline-svg is-fill' : 'platform-inline-svg');
    svg.dataset.platform = resolved;
    svg.innerHTML = spec.svg;
    el.replaceChildren(svg, document.createTextNode ? document.createTextNode(resolved) : resolved);
  } else {
    el.textContent = resolved;
  }
}

function sendBg(payload) {
  return new Promise((resolve) => {
    chrome.runtime.sendMessage(payload, (res) => resolve(res || {}));
  });
}

async function ensureSessionToken(force = false) {
  if (tokenLoaded && !force) return sessionToken;
  const res = await sendBg({ type: 'AKIS_GET_TOKEN' });
  sessionToken = res.token || '';
  tokenLoaded = true;
  return sessionToken;
}

async function api(path, body) {
  await ensureSessionToken(false);
  const headers = {
    'X-Linkten-Client': 'chrome-extension',
    'Accept-Language': UI_LANG
  };
  if (sessionToken) {
    headers['X-Linkten-Session'] = sessionToken;
  }
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }
  const response = await fetch(API_BASE + path, {
    method: body === undefined ? 'GET' : 'POST',
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
    credentials: 'include'
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    if (response.status === 401 && path !== 'login' && !path.startsWith('auth/2fa/')) {
      sessionToken = '';
      showAuth(false);
    }
    const err = new Error(data.error || 'İşlem tamamlanamadı. Tekrar dene.');
    err.status = response.status;
    throw err;
  }
  return data;
}

function showMessage(text = '') {
  $('message').textContent = text;
  $('message').hidden = !text;
}

/* Synchronized Cover-Derived Ambiance across Page Backdrop, Composer Card & Result Card */
function setAmbientThumb(src) {
  const valid = Boolean(src && /^https:\/\//.test(src));
  for (const id of ['popupAmbient', 'linkAmbient', 'resultAmbient']) {
    const img = $(id);
    if (!img) continue;
    if (valid) {
      if (img.getAttribute?.('src') !== src) img.src = src;
      img.hidden = false;
    } else {
      img.hidden = true;
      img.removeAttribute?.('src');
    }
  }
  document.body?.classList?.toggle('has-scene-ambient', valid);
  $('workspaceCard')?.classList?.toggle('has-ambient', valid);
  $('result')?.classList?.toggle('has-ambient', valid);
}

function setPlatformAura(platform, rawUrl = '') {
  const resolved = resolveDisplayPlatform(platform, rawUrl);
  if (document.body?.dataset) {
    if (resolved) document.body.dataset.platform = resolved;
    else delete document.body.dataset.platform;
  }
  if (resolved && rawUrl && rawUrl !== lastGlintUrl) {
    lastGlintUrl = rawUrl;
    const glint = $('linkGlint');
    glint?.animate?.(
      [
        { transform: 'translateX(-85%)', opacity: 0 },
        { opacity: 0.9, offset: 0.45 },
        { transform: 'translateX(85%)', opacity: 0 }
      ],
      { duration: 640, easing: 'cubic-bezier(.22,.72,.28,1)' }
    );
  } else if (!resolved) {
    lastGlintUrl = '';
  }
}

function setProgress(value = null) {
  const known = typeof value === 'number' && Number.isFinite(value);
  $('progressTrack').classList.toggle('indeterminate', !known);
  if (!known) {
    $('percent').textContent = '';
    $('progressFill').style.transform = 'scaleX(0)';
    return;
  }
  const bounded = Math.max(0, Math.min(100, value));
  $('percent').textContent = Math.round(bounded) + '%';
  $('progressFill').style.transform = 'scaleX(' + (bounded / 100) + ')';
}

function durationLabel(seconds) {
  if (!seconds) return '';
  const total = Math.round(seconds);
  const mins = Math.floor(total / 60);
  const secs = String(total % 60).padStart(2, '0');
  return `${mins}:${secs}`;
}

function sizeLabel(bytes) {
  if (!bytes) return '';
  const unit = bytes < 1048576 ? ' KB' : ' MB';
  const val = bytes / (bytes < 1048576 ? 1024 : 1048576);
  const loc = UI_LANG === 'tr' ? 'tr-TR' : UI_LANG;
  return '≈ ' + new Intl.NumberFormat(loc, { maximumFractionDigits: 1 }).format(val) + unit;
}

function qualityLabel(item) {
  if (!item || item.quality === undefined || item.quality === null) return '';
  if (item.mode === 'audio') {
    const fmt = String(item.audio_format || 'mp3').toUpperCase();
    return item.quality === 'lossless' ? 'FLAC' : `${fmt} · ${item.quality} kbps`;
  }
  return item.quality === 'best' ? tr('source') : `${item.quality}p`;
}

function transferDetails(job) {
  const phaseMap = {
    download: tr('phaseDownload'),
    merge: tr('phaseMerge'),
    convert: tr('phaseConvert'),
    verify: tr('phaseVerify'),
    retry: tr('phaseRetry')
  };
  const parts = phaseMap[job.phase] ? [phaseMap[job.phase]] : [];
  if (job.downloaded_bytes) {
    parts.push(
      (job.downloaded_bytes / 1048576).toFixed(1) +
      (job.total_bytes ? ' / ' + (job.total_bytes / 1048576).toFixed(1) : '') +
      ' MB'
    );
  }
  if (job.speed) {
    parts.push((job.speed / 1048576).toFixed(1) + ' MB/s');
  }
  return parts.join(' · ');
}

function updateDetectedPlatformBadge() {
  const raw = ($('url')?.value || '').trim();
  if ($('clearUrlBtn')) $('clearUrlBtn').hidden = !raw;
  const info = normalizeVideoUrl(raw);
  if (info) {
    renderPlatformPill($('detectedPlatform'), info.platform, raw, 13);
    setPlatformAura(info.platform, raw);
    const predictedThumb = predictThumbnailUrl(raw);
    if (predictedThumb && (!inspectedJob || inspectedJob.url !== info.url)) {
      setAmbientThumb(predictedThumb);
    }
  } else {
    renderPlatformPill($('detectedPlatform'), '', '', 13);
    setPlatformAura('', '');
    if (!currentJobId) setAmbientThumb('');
  }
}

/* Account Header: Shows User's Real Display Name + Avatar (never raw email prefix!) */
function applyAccountHeader(sessionData) {
  const user = sessionData?.account || sessionData?.user || sessionData || {};
  const isAuthed = Boolean(sessionData?.authenticated);
  const isVip = Boolean(user.is_vip || sessionData?.is_vip);
  if ($('vipBadge')) $('vipBadge').hidden = !(isAuthed && isVip);

  const chip = $('userChip');
  const avatarEl = $('userAvatar');
  const pill = $('userPill');
  if (!pill) return;

  if (!isAuthed) {
    pill.hidden = true;
    if (chip) chip.hidden = true;
    return;
  }

  const displayName = String(user.display_name || user.full_name || user.name || '').trim();
  const label = displayName
    || (user.username ? `@${user.username}` : '')
    || tr('yourAccount');

  pill.textContent = label;
  pill.hidden = false;
  if (chip) chip.hidden = false;

  if (avatarEl) {
    const rawAvatar = user.avatar_url || '';
    const avatarSrc = rawAvatar.startsWith('https://')
      ? rawAvatar
      : rawAvatar
        ? `${BASE_URL}/${rawAvatar.replace(/^\/+/, '')}`
        : '';
    const initial = (displayName || user.username || user.email || 'L').replace(/^@/, '').trim().slice(0, 1).toUpperCase() || 'L';
    if (avatarSrc && typeof document?.createElement === 'function' && typeof avatarEl.replaceChildren === 'function') {
      const img = document.createElement('img');
      img.src = avatarSrc;
      img.alt = '';
      img.addEventListener?.('error', () => {
        avatarEl.textContent = initial;
      });
      avatarEl.replaceChildren(img);
    } else {
      avatarEl.textContent = initial;
    }
  }

  // Hydrate server theme only if user has not set a local extension theme override
  const serverTheme = user.preferences?.theme;
  if ((serverTheme === 'light' || serverTheme === 'dark') && !hasSavedLocalTheme()) {
    setThemeImmediate(serverTheme, false);
  }
}

function hideRecoveryCard() {
  const card = $('recoveryCard');
  if (!card) return;
  card.hidden = true;
  const streams = $('recoveryStreams');
  if (streams) {
    if (typeof streams.replaceChildren === 'function') streams.replaceChildren();
    streams.hidden = true;
  }
  const actions = $('recoveryActions');
  if (actions) actions.hidden = true;
}

function updateFineBadge() {
  const badge = $('fineSummaryBadge');
  if (!badge) return;
  const parts = [];
  const cs = Number($('extClipStart')?.value || '');
  const ce = Number($('extClipEnd')?.value || '');
  const hasStart = $('extClipStart')?.value !== '' && Number.isFinite(cs) && cs >= 0;
  const hasEnd = $('extClipEnd')?.value !== '' && Number.isFinite(ce) && ce > 0;
  if (hasStart || hasEnd) {
    parts.push(`${hasStart ? cs : 0}s–${hasEnd ? ce + 's' : '…'}`);
  }
  if ($('extTrimClearBtn')) $('extTrimClearBtn').hidden = !(hasStart || hasEnd);
  if (outputMode === 'video' && $('extSubtitleLang')?.value) {
    parts.push($('extSubtitleLang').value.toUpperCase());
  }
  if (outputMode === 'audio' && $('extLoudnorm')?.checked) {
    parts.push('R128');
  }
  badge.textContent = parts.join(' · ');
}

function syncCustomizationVisibility(job) {
  if ($('audioFormatBar')) $('audioFormatBar').hidden = outputMode !== 'audio';
  if ($('extAudioChecks')) $('extAudioChecks').hidden = outputMode !== 'audio';

  const chaptersBox = $('extChapterList');
  const chapters = Array.isArray(job?.chapters) ? job.chapters : [];
  if (chaptersBox && typeof chaptersBox.replaceChildren === 'function') {
    if (chapters.length > 0) {
      chaptersBox.replaceChildren(
        ...chapters.slice(0, 12).map((ch) => {
          const btn = document.createElement('button');
          btn.type = 'button';
          btn.className = 'chapter-chip';
          const s = Math.max(0, Math.floor(Number(ch.start_time ?? ch.start ?? 0)));
          const e = Math.ceil(Number(ch.end_time ?? ch.end ?? 0));
          btn.textContent = `${durationLabel(s) || '0:00'} ${ch.title || ''}`.trim();
          btn.addEventListener('click', () => {
            if ($('extClipStart')) $('extClipStart').value = String(s);
            if ($('extClipEnd') && e > s) $('extClipEnd').value = String(e);
            updateFineBadge();
          });
          return btn;
        })
      );
      chaptersBox.hidden = false;
    } else {
      chaptersBox.replaceChildren();
      chaptersBox.hidden = true;
    }
  }

  const subRow = $('extSubtitleRow');
  const subSelect = $('extSubtitleLang');
  const subs = Array.isArray(job?.subtitles) ? job.subtitles : [];
  if (subRow && subSelect && typeof subSelect.replaceChildren === 'function') {
    if (outputMode === 'video' && subs.length > 0) {
      const prev = subSelect.value;
      const noneOpt = document.createElement('option');
      noneOpt.value = '';
      noneOpt.textContent = tr('subNone');
      const opts = [
        noneOpt,
        ...subs.slice(0, 20).map((s) => {
          const opt = document.createElement('option');
          const code = typeof s === 'string' ? s : (s.lang || s.code || '');
          const name = typeof s === 'object' && s.name ? `${s.name} (${code})` : code;
          opt.value = code;
          opt.textContent = name;
          return opt;
        })
      ];
      subSelect.replaceChildren(...opts);
      if (prev && subs.some((s) => (typeof s === 'string' ? s : (s.lang || s.code)) === prev)) {
        subSelect.value = prev;
      }
      subRow.hidden = false;
    } else {
      subRow.hidden = true;
    }
  }
  updateFineBadge();
}

function selectVideoEntry(index) {
  const entries = Array.isArray(inspectedJob?.video_entries) ? inspectedJob.video_entries : [];
  const chosen = entries.find((item) => item.index === index) || entries[0] || null;
  if (!chosen) return;
  selectedVideoIndex = chosen.index;
  activeEntry = chosen;
  const tabs = $('videoEntryTabs');
  if (tabs && typeof tabs.querySelectorAll === 'function') {
    for (const btn of tabs.querySelectorAll('.video-entry-tab')) {
      btn.classList.toggle('is-active', Number(btn.dataset.videoIndex) === selectedVideoIndex);
    }
  }
  if (chosen.title) $('title').textContent = chosen.title;
  const metaParts = [durationLabel(chosen.duration ?? inspectedJob?.duration), qualityLabel(inspectedJob)].filter(Boolean);
  $('metaSub').textContent = metaParts.join(' · ');
  if (chosen.thumbnail && /^https:\/\//.test(chosen.thumbnail)) {
    if ($('thumbnail').getAttribute?.('src') !== chosen.thumbnail) $('thumbnail').src = chosen.thumbnail;
    $('thumbnail').hidden = false;
    setAmbientThumb(chosen.thumbnail);
  }
  const hasAudio = chosen.audio_available !== false;
  if ($('audioMode')) $('audioMode').disabled = !hasAudio;
  if ($('formatControls')) $('formatControls').hidden = !hasAudio;
  if (!hasAudio && outputMode === 'audio') outputMode = 'video';
  syncCustomizationVisibility(inspectedJob);
  renderQualities(chosen.qualities || inspectedJob?.qualities || [], chosen.estimates || inspectedJob?.estimates);
}

function renderVideoEntries(job) {
  const box = $('videoEntries');
  const tabs = $('videoEntryTabs');
  const entries = Array.isArray(job?.video_entries) ? job.video_entries : [];
  if (!box || !tabs || entries.length <= 1) {
    if (box) box.hidden = true;
    selectedVideoIndex = job?.selected_video || 1;
    activeEntry = null;
    return false;
  }
  selectedVideoIndex = entries.some((e) => e.index === job.selected_video) ? job.selected_video : entries[0].index;
  if ($('videoEntriesHint')) {
    $('videoEntriesHint').textContent = tr('videosFound', { n: entries.length });
  }
  if ($('queueAllVideosButton')) {
    $('queueAllVideosButton').hidden = false;
    $('queueAllVideosButton').disabled = false;
  }
  if (typeof tabs.replaceChildren === 'function') {
    tabs.replaceChildren(
      ...entries.map((entry, idx) => {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'video-entry-tab';
        btn.dataset.videoIndex = String(entry.index);
        btn.textContent = `Video ${idx + 1}`;
        btn.addEventListener('click', () => selectVideoEntry(entry.index));
        return btn;
      })
    );
  }
  box.hidden = false;
  selectVideoEntry(selectedVideoIndex);
  return true;
}

function renderQualities(values, estimatesOverride = null) {
  const heights = [...new Set((values || []).filter((v) => typeof v === 'number'))].sort((a, b) => b - a);
  const options = outputMode === 'audio'
    ? (audioFormat === 'flac' ? ['lossless'] : [320, 192, 128])
    : ['best', ...heights];
  const recommended = outputMode === 'audio'
    ? options[0]
    : (heights.includes(1080) ? 1080 : options[0]);
  const sourceRef = activeEntry || inspectedJob;
  const estimateMap = estimatesOverride || sourceRef?.estimates;
  $('qualityOptions').replaceChildren(
    ...options.map((height) => {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'quality-option';
      btn.dataset.quality = String(height);
      btn.setAttribute('aria-pressed', height === recommended ? 'true' : 'false');
      const title = document.createElement('strong');
      title.textContent =
        outputMode === 'audio'
          ? (height === 'lossless' ? tr('losslessFlac') : `${audioFormat.toUpperCase()} · ${height}k`)
          : height === 'best'
            ? tr('source')
            : `${height}p`;
      const sub = document.createElement('span');
      sub.className = 'quality-size';
      const bytes = height === 'best' && outputMode === 'video'
        ? (sourceRef?.best_source_bytes || estimateMap?.video?.best)
        : estimateMap?.[outputMode]?.[String(height)];
      const sz = sizeLabel(bytes);
      if (sz) sub.textContent = sz;
      btn.append(title, sub);
      btn.addEventListener('click', () => startDownload(height, outputMode));
      return btn;
    })
  );
}

function renderCollection(items, collectionTitle = '', platform = 'Spotify') {
  const box = $('collectionBox');
  const listEl = $('collectionList');
  if (!box || !listEl || typeof listEl.replaceChildren !== 'function') return;
  currentCollectionItems = items;
  selectedCollectionUrls = new Set(items.map((it) => it.url).filter(Boolean));
  if (collectionTitle) {
    $('video').hidden = false;
    $('title').textContent = collectionTitle;
    renderPlatformPill($('resultPlatformBadge'), platform, $('url')?.value || '', 12);
  }
  const refreshMeta = () => {
    if ($('collectionMeta')) {
      $('collectionMeta').textContent = tr('tracksSelected', {
        s: selectedCollectionUrls.size,
        t: currentCollectionItems.length
      });
    }
    if ($('collectionQueueBtn')) {
      $('collectionQueueBtn').disabled = selectedCollectionUrls.size === 0;
    }
  };
  listEl.replaceChildren(
    ...items.map((item, idx) => {
      const row = document.createElement('label');
      row.className = 'collection-item';
      const cb = document.createElement('input');
      cb.type = 'checkbox';
      cb.checked = true;
      cb.addEventListener('change', () => {
        if (cb.checked) selectedCollectionUrls.add(item.url);
        else selectedCollectionUrls.delete(item.url);
        refreshMeta();
      });
      const text = document.createElement('span');
      text.className = 'collection-item-title';
      const artist = item.artist ? `${item.artist} — ` : '';
      text.textContent = `${idx + 1}. ${artist}${item.title || item.name || item.url}`;
      row.append(cb, text);
      return row;
    })
  );
  refreshMeta();
  box.hidden = false;
}

function normalizeTrackedJobsList(res) {
  if (Array.isArray(res?.jobs)) return res.jobs;
  if (res?.jobs && typeof res.jobs === 'object') {
    return Object.entries(res.jobs).map(([jobId, val]) => ({ jobId, ...(val || {}) }));
  }
  return [];
}

async function refreshActiveBackgroundQueue() {
  const box = $('activeJobsBox');
  const listEl = $('activeJobsList');
  if (!box || !listEl || typeof listEl.replaceChildren !== 'function') return [];
  const res = await sendBg({ type: 'AKIS_GET_TRACKED_JOBS' }).catch(() => ({ jobs: [] }));
  const allJobs = normalizeTrackedJobsList(res);
  const others = allJobs.filter((j) => j.jobId && j.jobId !== currentJobId);
  if (others.length === 0) {
    box.hidden = true;
    listEl.replaceChildren();
    return allJobs;
  }
  if ($('activeJobsCount')) $('activeJobsCount').textContent = String(others.length);
  listEl.replaceChildren(
    ...others.slice(0, 4).map((item) => {
      const row = document.createElement('div');
      row.className = 'active-job-row';
      const label = document.createElement('span');
      label.className = 'active-job-label';
      label.textContent = item.title || item.platform || item.url || 'Medya';
      const pct = document.createElement('span');
      pct.className = 'active-job-pct';
      pct.textContent = typeof item.progress === 'number' ? `${Math.round(item.progress)}%` : '…';
      row.append(label, pct);
      row.addEventListener('click', () => {
        currentJobId = item.jobId;
        if (item.url && $('url')) {
          $('url').value = item.url;
          lastInspectedUrl = item.url;
          updateDetectedPlatformBadge();
        }
        $('result').hidden = false;
        $('busy').hidden = false;
        pollJob(++generation);
        refreshActiveBackgroundQueue();
      });
      return row;
    })
  );
  box.hidden = false;
  return allJobs;
}

/* Real-Time SSE Stream (0ms push parity with linkten.app web) */
function openJobStream() {
  if (typeof EventSource !== 'function' || sseSource) return;
  try {
    const es = new EventSource(API_BASE + 'jobs/stream', { withCredentials: true });
    sseSource = es;
    es.addEventListener('open', () => {
      sseActive = true;
    });
    es.addEventListener('jobs', (ev) => {
      sseActive = true;
      try {
        const snap = JSON.parse(ev.data || '{}');
        const items = Array.isArray(snap.items) ? snap.items : [];
        if (currentJobId) {
          const match = items.find((it) => it.id === currentJobId);
          if (match) {
            clearTimeout(pollTimer);
            applyJobPayload(match, generation);
          }
        }
      } catch {}
    });
    es.addEventListener('error', () => {
      sseActive = false;
      try { es.close(); } catch {}
      if (sseSource === es) sseSource = null;
    });
  } catch {
    sseActive = false;
  }
}

function closeJobStream() {
  sseActive = false;
  if (sseSource) {
    try { sseSource.close(); } catch {}
    sseSource = null;
  }
}

async function handleRecoverableError(job, token) {
  const card = $('recoveryCard');
  if (!card) {
    showMessage(job.error || 'Video hazırlanamadı.');
    return;
  }
  lastFailedJob = job;
  const streamsBox = $('recoveryStreams');
  const actionsBox = $('recoveryActions');
  const confirmBtn = $('recoveryConfirmCookiesBtn');
  if (streamsBox && typeof streamsBox.replaceChildren === 'function') {
    streamsBox.replaceChildren();
    streamsBox.hidden = true;
  }
  if (actionsBox) actionsBox.hidden = true;
  if (confirmBtn) confirmBtn.disabled = false;

  if (job.used_ephemeral_cookies) {
    $('recoveryTitle').textContent = 'Geçici oturumla da indirilemedi';
    $('recoveryDesc').textContent = job.error || 'Platform isteği yine reddetti. Başka bir bağlantı dene.';
    card.hidden = false;
    return;
  }

  let cap = null;
  if (!stage1AttemptedJobs.has(job.id) && activeTabId) {
    stage1AttemptedJobs.add(job.id);
    $('recoveryTitle').textContent = 'Sekmede doğrudan akış aranıyor…';
    $('recoveryDesc').textContent = 'Çerez paylaşmadan açık sekmedeki oynatılan video akışı kontrol ediliyor.';
    card.hidden = false;
    cap = await sendBg({
      type: 'AKIS_CAPTURE_TAB_MEDIA',
      tabId: activeTabId,
      url: job.url || $('url')?.value || '',
      platform: job.platform || ''
    }).catch(() => null);
    if (token !== generation) return;
  }

  const streams = Array.isArray(cap?.streams) ? cap.streams : [];
  if (streams.length > 0 && streamsBox && typeof streamsBox.replaceChildren === 'function') {
    $('recoveryTitle').textContent = 'Tarayıcıda oynatılan akış bulundu';
    $('recoveryDesc').textContent = 'Çerez göndermeden doğrudan bu sekmeden indirebilirsin. MP3 veya farklı işlem için tek seferlik oturum izni verebilirsin.';
    streamsBox.replaceChildren(
      ...streams.slice(0, 4).map((stream) => {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'recovery-stream-btn';
        const left = document.createElement('span');
        const streamLabel = stream.label || stream.qualityLabel;
        left.textContent = streamLabel ? `Doğrudan indir (${streamLabel})` : 'Tarayıcıdan doğrudan MP4 indir';
        const right = document.createElement('span');
        right.className = 'hint';
        right.textContent = 'Çerezsiz';
        btn.append(left, right);
        btn.addEventListener('click', async () => {
          btn.disabled = true;
          try {
            const dl = await sendBg({
              type: 'AKIS_DOWNLOAD_DIRECT',
              url: stream.url,
              title: cap?.title || job.title || 'linkten-video'
            });
            if (!dl.ok) throw new Error(dl.error || 'Doğrudan indirme başlatılamadı.');
            $('recoveryDesc').textContent = 'Sekmeden doğrudan indiriliyor ✓';
            showMessage('');
          } catch (err) {
            showMessage(err.message);
          } finally {
            btn.disabled = false;
          }
        });
        return btn;
      })
    );
    streamsBox.hidden = false;
    if (actionsBox) actionsBox.hidden = false;
    card.hidden = false;
    return;
  }

  $('recoveryTitle').textContent = 'Doğrudan akış bulunamadı';
  $('recoveryDesc').textContent = 'Onaylarsan bu tarayıcıdaki aktif oturum çerezlerin tek seferlik okunur; sunucuda ve veritabanında saklanmaz, işlem bitince anında silinir.';
  if (actionsBox) actionsBox.hidden = false;
  card.hidden = false;
}

async function startInspect(urlOverride, { force = false } = {}) {
  const raw = (urlOverride || $('url').value || '').trim();
  const normalized = normalizeVideoUrl(raw);
  if (!normalized) {
    if (force) showMessage(tr('unsupportedUrl'));
    return;
  }
  if (!force && normalized.url === lastInspectedUrl && currentJobId) {
    return;
  }
  lastInspectedUrl = normalized.url;
  $('url').value = normalized.url;
  updateDetectedPlatformBadge();
  showMessage('');
  hideRecoveryCard();
  clearTimeout(pollTimer);
  clearTimeout(autoInputTimer);
  const token = ++generation;
  currentJobMediaType = null;
  inspectedJob = null;
  activeEntry = null;
  selectedVideoIndex = 1;
  currentCollectionItems = [];
  outputMode = 'video';
  if ($('videoMode')) $('videoMode').checked = true;
  if ($('extClipStart')) $('extClipStart').value = '';
  if ($('extClipEnd')) $('extClipEnd').value = '';
  if ($('extSubtitleLang') && typeof $('extSubtitleLang').replaceChildren === 'function') {
    $('extSubtitleLang').replaceChildren();
  }
  updateFineBadge();

  // Instant cover preview for YouTube/YT Music at t=0ms
  const predictedThumb = predictThumbnailUrl(raw);
  setAmbientThumb(predictedThumb);

  $('result').hidden = false;
  $('busy').hidden = false;
  $('video').hidden = true;
  $('completed').hidden = true;
  $('qualitySettings').hidden = true;
  if ($('videoEntries')) $('videoEntries').hidden = true;
  if ($('photoReadyRow')) $('photoReadyRow').hidden = true;
  if ($('collectionBox')) $('collectionBox').hidden = true;
  $('retryButton').hidden = true;
  $('cancelButton').hidden = false;
  $('cancelButton').disabled = true;
  $('statusText').textContent = tr('fetchingInfo');
  $('transferDetails').textContent = '';
  setProgress(null);

  try {
    if (normalized.platform === 'YouTube' && normalized.url.includes('/playlist?list=')) {
      const pl = await api('playlist/inspect', { url: normalized.url });
      if (token !== generation) return;
      $('busy').hidden = true;
      $('cancelButton').hidden = true;
      const items = (pl.entries || pl.items || []).map((e) => ({
        url: e.url || (e.id ? `https://www.youtube.com/watch?v=${e.id}` : ''),
        title: e.title || e.id || ''
      })).filter((e) => e.url);
      if ($('metaSub')) $('metaSub').textContent = `${items.length}`;
      renderCollection(items, pl.title || 'YouTube Playlist', 'YouTube');
      return;
    }

    // Exact parity with linkten.app web (`photo_choice: true` enables instant _find_reusable_job cache hits!)
    const res = await api('inspect', { url: normalized.url, include_photos: true, photo_choice: true });
    if (token !== generation) return;
    currentJobId = res.id;
    if (res.media_type) currentJobMediaType = res.media_type;
    $('cancelButton').disabled = false;
    pollJob(token);
  } catch (err) {
    if (token !== generation) return;
    lastInspectedUrl = '';
    $('busy').hidden = true;
    showMessage(err.message);
  }
}

async function startDownload(quality, mode = outputMode) {
  if (!currentJobId) return;
  const token = ++generation;
  showMessage('');
  hideRecoveryCard();
  if ($('videoEntries')) $('videoEntries').hidden = true;
  if ($('photoReadyRow')) $('photoReadyRow').hidden = true;
  $('qualitySettings').hidden = true;
  $('busy').hidden = false;
  $('cancelButton').hidden = false;
  $('cancelButton').disabled = false;
  $('statusText').textContent = mode === 'audio' ? tr('preparingAudio') : tr('preparingVideo');
  setProgress(null);

  try {
    const payload = { quality, mode };
    if (inspectedJob?.video_entries?.length > 1) {
      payload.video_index = selectedVideoIndex;
    }
    if (mode === 'audio') {
      payload.audio_format = audioFormat;
      if ($('extEmbedCover')) payload.embed_cover = $('extEmbedCover').checked !== false;
      if ($('extLoudnorm')?.checked) payload.loudnorm = true;
    } else if ($('extSubtitleLang')?.value) {
      payload.subtitle_lang = $('extSubtitleLang').value;
      payload.subtitle_mode = 'srt';
    }
    const rawStart = $('extClipStart')?.value ?? '';
    const rawEnd = $('extClipEnd')?.value ?? '';
    if (rawStart !== '' && Number.isFinite(Number(rawStart)) && Number(rawStart) >= 0) {
      payload.clip_start = Number(rawStart);
    }
    if (rawEnd !== '' && Number.isFinite(Number(rawEnd)) && Number(rawEnd) > 0) {
      payload.clip_end = Number(rawEnd);
    }

    await api(`jobs/${currentJobId}/download`, payload);
    if (token !== generation) return;
    await sendBg({
      type: 'AKIS_TRACK_JOB',
      jobId: currentJobId,
      tabId: activeTabId,
      autoDownload: true,
      url: $('url')?.value || '',
      title: $('title')?.textContent || '',
      platform: inspectedJob?.platform || '',
      mode
    });
    pollJob(token);
  } catch (err) {
    if (token !== generation) return;
    $('busy').hidden = true;
    $('qualitySettings').hidden = false;
    showMessage(err.message);
  }
}

async function applyJobPayload(job, token) {
  if (token !== generation || !job) return true;
  if (job.media_type) currentJobMediaType = job.media_type;
  $('retryButton').hidden = !['error', 'cancelled'].includes(job.status);
  $('transferDetails').textContent = transferDetails(job);

  if (job.platform) {
    setPlatformAura(job.platform, job.url || $('url')?.value || '');
  }

  if (job.title) {
    $('video').hidden = false;
    $('video').classList?.toggle('is-square-cover', job.platform === 'Spotify');
    $('title').textContent = job.title;
    renderPlatformPill($('resultPlatformBadge'), job.platform, job.url || $('url')?.value || '', 12);
    const metaParts = [durationLabel(job.duration), qualityLabel(job)].filter(Boolean);
    $('metaSub').textContent = metaParts.join(' · ');
    if (job.thumbnail && /^https:\/\//.test(job.thumbnail)) {
      if ($('thumbnail').getAttribute?.('src') !== job.thumbnail) {
        $('thumbnail').src = job.thumbnail;
      }
      $('thumbnail').hidden = false;
      setAmbientThumb(job.thumbnail);
    } else if (!predictThumbnailUrl($('url')?.value || '')) {
      $('thumbnail').hidden = true;
    }
  }

  if (job.status === 'ready' && !job.auto_prepare) {
    inspectedJob = job;
    hideRecoveryCard();
    $('busy').hidden = true;
    $('cancelButton').hidden = true;

    if (Array.isArray(job.spotify_tracks) && job.spotify_tracks.length > 0) {
      const tracks = job.spotify_tracks
        .map((t) => ({
          url: t.url || (t.id ? `https://open.spotify.com/track/${t.id}` : ''),
          title: t.name || t.title || '',
          artist: t.artist || ''
        }))
        .filter((t) => t.url);
      renderCollection(tracks, job.title || 'Spotify', job.platform || 'Spotify');
      return true;
    }

    if ($('photoReadyRow')) {
      if (job.photo_post) {
        const pCount = job.mixed_photo_count || 1;
        if ($('photoReadyLabel')) $('photoReadyLabel').textContent = `${pCount} ${tr('photosWord')}`;
        $('photoReadyRow').hidden = false;
      } else {
        $('photoReadyRow').hidden = true;
      }
    }

    const rawQualities = Array.isArray(job.qualities)
      ? job.qualities
      : (Array.isArray(job.video_qualities) ? job.video_qualities : []);
    const isAudioOnly = Boolean(job.audio_only) || (
      rawQualities.length === 0 &&
      job.audio_available !== false &&
      !job.photo_post
    );
    const videoLabel = $('videoMode')?.parentElement;
    if (isAudioOnly) {
      outputMode = 'audio';
      if ($('audioMode')) $('audioMode').checked = true;
      if (videoLabel) videoLabel.hidden = true;
    } else if (videoLabel) {
      videoLabel.hidden = false;
    }

    const hasMultiple = renderVideoEntries(job);
    if (!hasMultiple) {
      $('audioMode').disabled = job.audio_available === false;
      $('formatControls').hidden = isAudioOnly || job.audio_available === false;
      syncCustomizationVisibility(job);
      renderQualities(rawQualities);
    }
    $('qualitySettings').hidden = Boolean(job.photo_post && !job.audio_available);
    return true;
  }

  if (job.status === 'complete') {
    hideRecoveryCard();
    if ($('videoEntries')) $('videoEntries').hidden = true;
    if ($('photoReadyRow')) $('photoReadyRow').hidden = true;
    if ($('collectionBox')) $('collectionBox').hidden = true;
    $('busy').hidden = true;
    $('cancelButton').hidden = true;
    $('qualitySettings').hidden = true;
    $('completed').hidden = false;
    const isImage = job.media_type === 'image';
    const photoCount = Array.isArray(job.items) ? job.items.length : (job.image_count || 0);
    const mb = ((job.size || 0) / 1048576).toFixed(1);
    const fmtTag = job.mode === 'audio' ? String(job.audio_format || 'mp3').toUpperCase() : 'MP4';
    $('size').textContent = isImage
      ? `${tr('readyLabel')} · ${photoCount || 1} ${tr('photosWord')} · ${mb} MB (ZIP)`
      : `${tr('readyLabel')} · ${mb} MB (${fmtTag})`;
    refreshActiveBackgroundQueue();
    return true;
  }

  if (job.status === 'cancelled') {
    hideRecoveryCard();
    $('busy').hidden = true;
    $('cancelButton').hidden = true;
    $('metaSub').textContent = tr('cancelledMsg');
    refreshActiveBackgroundQueue();
    return true;
  }

  if (job.status === 'error') {
    $('busy').hidden = true;
    $('cancelButton').hidden = true;
    showMessage(job.error || 'Video hazırlanamadı.');
    if (RECOVERABLE_CODES.has(job.error_code)) {
      await handleRecoverableError(job, token);
    } else {
      hideRecoveryCard();
    }
    refreshActiveBackgroundQueue();
    return true;
  }

  $('statusText').textContent =
    job.status === 'cancelling'
      ? tr('cancelling')
      : job.status === 'queued'
        ? tr('queued')
        : job.status === 'inspecting'
          ? tr('fetchingInfo')
          : job.mode === 'audio'
            ? tr('preparingAudio')
            : tr('preparingVideo');
  setProgress(job.status === 'downloading' ? job.progress : null);
  return false;
}

async function pollJob(token) {
  if (token !== generation || !currentJobId) return;
  try {
    const job = await api(`jobs/${currentJobId}`);
    if (token !== generation) return;
    const done = await applyJobPayload(job, token);
    if (done) return;
    const delay = sseActive ? 900 : (job.status === 'inspecting' ? 180 : 320);
    pollTimer = setTimeout(() => pollJob(token), delay);
  } catch (err) {
    if (token !== generation) return;
    $('busy').hidden = true;
    showMessage(err.message);
  }
}

async function readClipboardText() {
  if (navigator.clipboard && navigator.clipboard.readText) {
    try {
      const txt = await navigator.clipboard.readText();
      if (txt) return txt.trim();
    } catch {
      // Fallback to execCommand('paste')
    }
  }
  const area = document.createElement('textarea');
  area.style.position = 'fixed';
  area.style.opacity = '0';
  document.body.appendChild(area);
  area.focus();
  document.execCommand('paste');
  const val = area.value.trim();
  area.remove();
  return val;
}

async function detectActiveTab() {
  try {
    const [trackedRes, tabs] = await Promise.all([
      sendBg({ type: 'AKIS_GET_TRACKED_JOBS' }).catch(() => ({ jobs: [] })),
      chrome.tabs.query({ active: true, currentWindow: true }).catch(() => [])
    ]);
    const trackedList = normalizeTrackedJobsList(trackedRes);
    const tab = Array.isArray(tabs) ? tabs[0] : null;
    if (tab) activeTabId = tab.id;
    const tabInfo = tab && tab.url ? normalizeVideoUrl(tab.url) : null;

    const matchingTracked = tabInfo
      ? trackedList.find((j) => j.url === tabInfo.url || j.tabId === tab.id)
      : trackedList[0];

    if (matchingTracked && matchingTracked.jobId) {
      currentJobId = matchingTracked.jobId;
      if (matchingTracked.url) {
        lastInspectedUrl = matchingTracked.url;
        $('url').value = matchingTracked.url;
        updateDetectedPlatformBadge();
      }
      $('result').hidden = false;
      $('busy').hidden = false;
      $('cancelButton').hidden = false;
      $('cancelButton').disabled = false;
      pollJob(++generation);
      refreshActiveBackgroundQueue();
      return;
    }

    if (tabInfo) {
      $('url').value = tab.url;
      updateDetectedPlatformBadge();
      startInspect(tab.url);
    }
    refreshActiveBackgroundQueue();
  } catch {
    // Ignore
  }
}

function resetAuthView() {
  pendingTwoFactor = null;
  if ($('authView')?.dataset) delete $('authView').dataset.step;
  if ($('authHeading')) $('authHeading').textContent = tr('signIn');
  if ($('authIntro')) $('authIntro').textContent = tr('signInIntro');
  if ($('loginForm')) $('loginForm').hidden = false;
  if ($('twoFactorForm')) $('twoFactorForm').hidden = true;
  if ($('twoFactorCode')) $('twoFactorCode').value = '';
  if ($('twoFactorResendBtn')) $('twoFactorResendBtn').hidden = true;
}

function enterTwoFactorStep(res, remember) {
  const step = res.step === 'email' || res.step === 'both' || (res.need_email && res.step !== 'totp')
    ? (res.step || 'email')
    : 'totp';
  pendingTwoFactor = {
    challengeToken: res.challenge_token || '',
    step,
    maskedEmail: res.masked_email || '',
    remember: Boolean(remember)
  };
  if ($('authView')?.dataset) $('authView').dataset.step = step;
  if ($('loginForm')) $('loginForm').hidden = true;
  if ($('twoFactorForm')) $('twoFactorForm').hidden = false;
  const isEmailStep = step === 'email' || step === 'both';
  if ($('authHeading')) {
    $('authHeading').textContent = isEmailStep ? tr('emailVerifyTitle') : tr('twoFaTitle');
  }
  if ($('authIntro')) {
    const fallbackPrompt = isEmailStep
      ? `${pendingTwoFactor.maskedEmail || 'E-posta'} adresine gönderilen 6 haneli doğrulama kodunu gir.`
      : 'Authenticator uygulamasındaki 6 haneli kodu veya kurtarma kodunu (ABCD-EFGH) gir.';
    $('authIntro').textContent = res.message || fallbackPrompt;
  }
  if ($('twoFactorCode')) {
    $('twoFactorCode').value = '';
    $('twoFactorCode').inputMode = step === 'email' ? 'numeric' : 'text';
    $('twoFactorCode').placeholder = step === 'email'
      ? '6 haneli e-posta kodu'
      : '6 haneli kod veya ABCD-EFGH';
    $('twoFactorCode').focus?.();
  }
  if ($('twoFactorResendBtn')) {
    $('twoFactorResendBtn').hidden = !isEmailStep;
    $('twoFactorResendBtn').disabled = false;
  }
}

function isRecoveryCodeInput(rawCode, step) {
  if (step === 'email') return false;
  const cleaned = String(rawCode || '').trim();
  if (/^\d{6}$/.test(cleaned)) return false;
  return /^[A-Za-z0-9]{4}-[A-Za-z0-9]{4}$/.test(cleaned) || /^[A-Za-z0-9]{8}$/.test(cleaned);
}

async function finalizeAuthResult(res, remember) {
  if (res && res.requires_2fa) {
    if (!res.challenge_token) {
      throw new Error('Doğrulama oturumu başlatılamadı. Tekrar giriş yap.');
    }
    enterTwoFactorStep(res, remember);
    return false;
  }
  let authenticated = Boolean(res?.authenticated);
  const token = typeof res?.session_token === 'string' ? res.session_token.trim() : '';
  if (!authenticated && res?.authenticated === undefined && token) {
    const probeResp = await fetch(API_BASE + 'session', {
      method: 'GET',
      headers: {
        'X-Linkten-Client': 'chrome-extension',
        'X-Linkten-Session': token
      },
      credentials: 'include'
    }).catch(() => null);
    const probeData = probeResp && probeResp.ok ? await probeResp.json().catch(() => ({})) : {};
    authenticated = Boolean(probeData.authenticated);
    applyAccountHeader(probeData);
  } else {
    applyAccountHeader(res);
  }
  if (!Boolean(authenticated && token)) {
    throw new Error(res?.error || 'Oturum doğrulanamadı. Lütfen tekrar giriş yap.');
  }
  sessionToken = token;
  tokenLoaded = true;
  await sendBg({ type: 'AKIS_SET_TOKEN', token, remember });
  resetAuthView();
  showAuth(true);
  return true;
}

function showAuth(authenticated) {
  $('loginSection').hidden = authenticated;
  $('panelSection').hidden = !authenticated;
  $('extFooter').hidden = !authenticated;
  if (!authenticated) {
    panelInitialized = false;
    closeJobStream();
    if ($('userPill')) $('userPill').hidden = true;
    if ($('userChip')) $('userChip').hidden = true;
    if ($('vipBadge')) $('vipBadge').hidden = true;
    resetAuthView();
    $('email')?.focus?.();
  } else if (!panelInitialized) {
    panelInitialized = true;
    openJobStream();
    detectActiveTab();
  }
}

/* Instant Zero-Lag Theme Switcher (direct Dark <-> Light on every click) */
function hasSavedLocalTheme() {
  try {
    const v = typeof localStorage !== 'undefined' ? localStorage.getItem('linkten_ext_theme') : '';
    return v === 'light' || v === 'dark';
  } catch {
    return false;
  }
}

function currentEffectiveTheme() {
  const attr = document.documentElement?.getAttribute?.('data-theme');
  if (attr === 'light' || attr === 'dark') return attr;
  const sysLight = typeof window !== 'undefined' && window.matchMedia?.('(prefers-color-scheme: light)')?.matches;
  return sysLight ? 'light' : 'dark';
}

function setThemeImmediate(next, persist = true) {
  const root = document.documentElement;
  if (!root || typeof root.setAttribute !== 'function') return;
  root.classList?.add('theme-switching');
  root.setAttribute('data-theme', next);
  if (typeof requestAnimationFrame === 'function') {
    requestAnimationFrame(() => {
      requestAnimationFrame(() => root.classList?.remove('theme-switching'));
    });
  } else {
    root.classList?.remove('theme-switching');
  }
  if (persist) {
    try { localStorage.setItem('linkten_ext_theme', next); } catch {}
    try { chrome.storage.local.set({ extTheme: next }); } catch {}
  }
}

applyStaticTranslations();

$('themeToggleBtn')?.addEventListener('click', () => {
  const next = currentEffectiveTheme() === 'dark' ? 'light' : 'dark';
  setThemeImmediate(next, true);
});

$('togglePasswordBtn')?.addEventListener('click', () => {
  const pw = $('password');
  if (!pw) return;
  pw.type = pw.type === 'password' ? 'text' : 'password';
  pw.focus?.();
});

$('openWebBtn').addEventListener('click', () => {
  const norm = normalizeVideoUrl($('url')?.value || '');
  const target = norm ? `${BASE_URL}/#url=${encodeURIComponent(norm.url)}` : `${BASE_URL}/`;
  chrome.tabs.create({ url: target });
});

$('historyWebBtn')?.addEventListener('click', () => {
  chrome.tabs.create({ url: `${BASE_URL}/gecmis` });
});

$('googleWebLoginBtn')?.addEventListener('click', () => {
  chrome.tabs.create({ url: `${BASE_URL}/?auth=1` });
});

$('loginForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  showMessage('');
  $('loginButton').disabled = true;
  try {
    const remember = $('remember').checked;
    const res = await api('login', {
      email: $('email').value.trim(),
      password: $('password').value,
      remember
    });
    $('password').value = '';
    await finalizeAuthResult(res, remember);
  } catch (err) {
    showMessage(err.message);
  } finally {
    $('loginButton').disabled = false;
  }
});

$('twoFactorForm')?.addEventListener('submit', async (e) => {
  e.preventDefault();
  if (!pendingTwoFactor?.challengeToken) {
    resetAuthView();
    return;
  }
  const code = ($('twoFactorCode')?.value || '').trim();
  if (!code) {
    showMessage('Doğrulama kodunu gir.');
    $('twoFactorCode')?.focus?.();
    return;
  }
  showMessage('');
  if ($('twoFactorVerifyBtn')) $('twoFactorVerifyBtn').disabled = true;
  try {
    const payload = isRecoveryCodeInput(code, pendingTwoFactor.step)
      ? { challenge_token: pendingTwoFactor.challengeToken, code, recovery_code: code }
      : { challenge_token: pendingTwoFactor.challengeToken, code };
    const res = await api('auth/2fa/verify', payload);
    await finalizeAuthResult(res, pendingTwoFactor.remember);
  } catch (err) {
    showMessage(err.message);
  } finally {
    if ($('twoFactorVerifyBtn')) $('twoFactorVerifyBtn').disabled = false;
  }
});

$('twoFactorResendBtn')?.addEventListener('click', async () => {
  if (!pendingTwoFactor?.challengeToken) return;
  const btn = $('twoFactorResendBtn');
  btn.disabled = true;
  showMessage('');
  try {
    const res = await api('auth/2fa/resend', { challenge_token: pendingTwoFactor.challengeToken });
    if (res.challenge_token) pendingTwoFactor.challengeToken = res.challenge_token;
    if (res.masked_email) pendingTwoFactor.maskedEmail = res.masked_email;
    showMessage(res.message || 'Doğrulama kodu yeniden gönderildi.');
  } catch (err) {
    showMessage(err.message);
  } finally {
    btn.disabled = false;
  }
});

$('twoFactorBackBtn')?.addEventListener('click', () => {
  showMessage('');
  resetAuthView();
  $('password')?.focus?.();
});

$('logoutButton').addEventListener('click', async () => {
  try {
    await api('logout', {});
  } catch {
    // Ignore
  }
  await sendBg({ type: 'AKIS_CLEAR_TOKEN' });
  sessionToken = '';
  tokenLoaded = true;
  lastInspectedUrl = '';
  setAmbientThumb('');
  setPlatformAura('', '');
  showAuth(false);
});

/* Instant Auto-Inspect on Paste & Supported URL Input (matches linkten.app) */
$('url').addEventListener('input', () => {
  clearTimeout(autoInputTimer);
  updateDetectedPlatformBadge();
  const val = ($('url').value || '').trim();
  if (!val) {
    lastInspectedUrl = '';
    return;
  }
  const norm = normalizeVideoUrl(val);
  if (norm && norm.url !== lastInspectedUrl) {
    autoInputTimer = setTimeout(() => startInspect(val), 110);
  }
});

$('url').addEventListener('paste', (e) => {
  const pasted = e.clipboardData?.getData?.('text')?.trim() || '';
  if (!pasted) return;
  const norm = normalizeVideoUrl(pasted);
  if (norm) {
    e.preventDefault?.();
    clearTimeout(autoInputTimer);
    $('url').value = pasted;
    updateDetectedPlatformBadge();
    startInspect(pasted, { force: true });
  }
});

$('clearUrlBtn')?.addEventListener('click', () => {
  clearTimeout(pollTimer);
  clearTimeout(autoInputTimer);
  generation++;
  currentJobId = null;
  inspectedJob = null;
  lastInspectedUrl = '';
  $('url').value = '';
  updateDetectedPlatformBadge();
  $('result').hidden = true;
  showMessage('');
  hideRecoveryCard();
  setAmbientThumb('');
  setPlatformAura('', '');
  $('url').focus?.();
  refreshActiveBackgroundQueue();
});

$('linkForm').addEventListener('submit', (e) => {
  e.preventDefault();
  clearTimeout(autoInputTimer);
  startInspect(undefined, { force: true });
});

$('pasteButton').addEventListener('click', async () => {
  showMessage('');
  const text = await readClipboardText();
  if (!text) {
    showMessage(tr('clipboardEmpty'));
    $('url').focus();
    return;
  }
  clearTimeout(autoInputTimer);
  $('url').value = text;
  updateDetectedPlatformBadge();
  startInspect(text, { force: true });
});

$('formatControls').addEventListener('change', (e) => {
  if (e.target.name === 'outputType') {
    outputMode = e.target.value;
    syncCustomizationVisibility(inspectedJob);
    if (inspectedJob) {
      const rawQ = activeEntry?.qualities || inspectedJob.qualities || inspectedJob.video_qualities || [];
      renderQualities(rawQ, activeEntry?.estimates || inspectedJob.estimates);
    }
  }
});

$('audioFormatBar')?.addEventListener('click', (e) => {
  const btn = e.target?.closest?.('[data-audio-fmt]');
  if (!btn) return;
  audioFormat = btn.dataset.audioFmt || 'mp3';
  if (typeof $('audioFormatBar').querySelectorAll === 'function') {
    for (const pill of $('audioFormatBar').querySelectorAll('[data-audio-fmt]')) {
      const active = pill.dataset.audioFmt === audioFormat;
      pill.classList.toggle('is-active', active);
      pill.setAttribute('aria-pressed', active ? 'true' : 'false');
    }
  }
  if (inspectedJob) {
    const rawQ = activeEntry?.qualities || inspectedJob.qualities || inspectedJob.video_qualities || [];
    renderQualities(rawQ, activeEntry?.estimates || inspectedJob.estimates);
  }
});

for (const id of ['extClipStart', 'extClipEnd', 'extSubtitleLang', 'extLoudnorm']) {
  $(id)?.addEventListener('input', updateFineBadge);
  $(id)?.addEventListener('change', updateFineBadge);
}

$('extTrimClearBtn')?.addEventListener('click', () => {
  if ($('extClipStart')) $('extClipStart').value = '';
  if ($('extClipEnd')) $('extClipEnd').value = '';
  updateFineBadge();
});

$('preparePhotosBtn')?.addEventListener('click', async () => {
  if (!currentJobId) return;
  $('preparePhotosBtn').disabled = true;
  try {
    await api(`jobs/${currentJobId}/photos`, {});
    $('photoReadyRow').hidden = true;
    $('qualitySettings').hidden = true;
    $('busy').hidden = false;
    await sendBg({
      type: 'AKIS_TRACK_JOB',
      jobId: currentJobId,
      tabId: activeTabId,
      autoDownload: true
    });
    pollJob(++generation);
  } catch (err) {
    showMessage(err.message);
  } finally {
    $('preparePhotosBtn').disabled = false;
  }
});

$('collectionToggleAllBtn')?.addEventListener('click', () => {
  const selectAll = selectedCollectionUrls.size < currentCollectionItems.length;
  selectedCollectionUrls = selectAll
    ? new Set(currentCollectionItems.map((i) => i.url).filter(Boolean))
    : new Set();
  if ($('collectionList') && typeof $('collectionList').querySelectorAll === 'function') {
    for (const cb of $('collectionList').querySelectorAll('input[type="checkbox"]')) {
      cb.checked = selectAll;
    }
  }
  if ($('collectionMeta')) {
    $('collectionMeta').textContent = tr('tracksSelected', {
      s: selectedCollectionUrls.size,
      t: currentCollectionItems.length
    });
  }
  if ($('collectionQueueBtn')) $('collectionQueueBtn').disabled = selectedCollectionUrls.size === 0;
});

$('collectionQueueBtn')?.addEventListener('click', async () => {
  const urls = [...selectedCollectionUrls];
  if (urls.length === 0) return;
  const btn = $('collectionQueueBtn');
  btn.disabled = true;
  showMessage('');
  try {
    const res = await api('batch', {
      urls,
      mode: 'audio',
      quality: 320
    });
    const queued = Array.isArray(res.items) ? res.items : [];
    for (const item of queued) {
      if (item.id) {
        await sendBg({
          type: 'AKIS_TRACK_JOB',
          jobId: item.id,
          tabId: activeTabId,
          autoDownload: true,
          mode: 'audio',
          title: item.title || ''
        });
      }
    }
    if ($('collectionMeta')) {
      $('collectionMeta').textContent = tr('tracksQueued', { n: queued.length || urls.length });
    }
    refreshActiveBackgroundQueue();
  } catch (err) {
    showMessage(err.message);
    btn.disabled = false;
  }
});

$('downloadFileBtn').addEventListener('click', () => {
  if (!currentJobId) return;
  const kind = (currentJobMediaType === 'image' || inspectedJob?.media_type === 'image') ? 'archive' : 'file';
  sendBg({ type: 'AKIS_DOWNLOAD_FILE', jobId: currentJobId, kind });
});

$('cancelButton').addEventListener('click', async () => {
  if (!currentJobId) return;
  $('cancelButton').disabled = true;
  try {
    await api(`jobs/${currentJobId}/cancel`, {});
    await sendBg({ type: 'AKIS_UNTRACK_JOB', jobId: currentJobId }).catch(() => {});
    clearTimeout(pollTimer);
    pollJob(generation);
  } catch (err) {
    showMessage(err.message);
    $('cancelButton').disabled = false;
  }
});

$('queueAllVideosButton')?.addEventListener('click', async () => {
  const entries = Array.isArray(inspectedJob?.video_entries) ? inspectedJob.video_entries : [];
  if (entries.length <= 1) return;
  const remaining = entries.filter((entry) => entry.index !== selectedVideoIndex);
  const targets = remaining.length > 0 ? remaining : entries;
  const btn = $('queueAllVideosButton');
  btn.disabled = true;
  try {
    const res = await api('batch', {
      urls: targets.map((entry) => ({ url: inspectedJob.url, video_index: entry.index }))
    });
    const count = Array.isArray(res.items) ? res.items.length : targets.length;
    if ($('videoEntriesHint')) {
      $('videoEntriesHint').textContent = tr('videosQueued', { n: count });
    }
  } catch (err) {
    showMessage(err.message);
    btn.disabled = false;
  }
});

$('recoveryConfirmCookiesBtn')?.addEventListener('click', async () => {
  if (!currentJobId) return;
  const btn = $('recoveryConfirmCookiesBtn');
  btn.disabled = true;
  const detected = normalizeVideoUrl($('url')?.value || '');
  const platform = lastFailedJob?.platform || detected?.platform || '';
  const shouldAutoDownload = Boolean(
    lastFailedJob?.auto_prepare || (lastFailedJob?.phase && lastFailedJob.phase !== 'inspect')
  );
  try {
    const res = await sendBg({
      type: 'AKIS_RETRY_WITH_COOKIES',
      jobId: currentJobId,
      platform,
      confirm: true,
      autoDownload: shouldAutoDownload,
      tabId: activeTabId,
      url: lastFailedJob?.url || $('url')?.value || ''
    });
    if (!res.ok) {
      throw new Error(res.error || 'Oturum izniyle yeniden denenemedi.');
    }
    showMessage('');
    hideRecoveryCard();
    $('retryButton').hidden = true;
    $('busy').hidden = false;
    $('cancelButton').hidden = false;
    $('cancelButton').disabled = false;
    $('statusText').textContent = 'Oturum izniyle yeniden deneniyor…';
    setProgress(null);
    pollJob(++generation);
  } catch (err) {
    showMessage(err.message);
    btn.disabled = false;
  }
});

$('retryButton').addEventListener('click', async () => {
  if (!currentJobId) return;
  $('retryButton').disabled = true;
  try {
    await api(`jobs/${currentJobId}/retry`, {});
    await sendBg({
      type: 'AKIS_TRACK_JOB',
      jobId: currentJobId,
      tabId: activeTabId,
      autoDownload: true
    });
    showMessage('');
    hideRecoveryCard();
    $('retryButton').hidden = true;
    $('busy').hidden = false;
    pollJob(++generation);
  } catch (err) {
    showMessage(err.message);
  } finally {
    $('retryButton').disabled = false;
  }
});

$('thumbnail').addEventListener('error', () => {
  $('thumbnail').hidden = true;
});

for (const id of ['popupAmbient', 'linkAmbient', 'resultAmbient']) {
  $(id)?.addEventListener?.('error', () => setAmbientThumb(''));
}

chrome.storage.local.get(['inPageButton', 'extTheme'], (res) => {
  $('inPageToggle').checked = res.inPageButton !== false;
  if ((res.extTheme === 'light' || res.extTheme === 'dark') && !hasSavedLocalTheme()) {
    setThemeImmediate(res.extTheme, true);
  }
});

$('inPageToggle').addEventListener('change', () => {
  chrome.storage.local.set({ inPageButton: $('inPageToggle').checked });
});

/* Parallel Zero-Waterfall Startup: if session token exists locally, open workspace & start inspect in parallel with /api/session */
(async () => {
  const existingToken = await ensureSessionToken(false).catch(() => '');
  if (existingToken) {
    showAuth(true);
  }
  try {
    const res = await api('session');
    applyAccountHeader(res);
    showAuth(Boolean(res.authenticated));
  } catch {
    if (!existingToken) {
      showAuth(false);
      showMessage(tr('offlineErr'));
    }
  }
})();
