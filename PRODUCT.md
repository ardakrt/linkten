# Linkten

<!-- impeccable:product-schema 1 -->

## Platform
web, pwa, chrome-extension, electron, ios-shortcut

## Stack
Python, yt-dlp, FFmpeg ve sade monokrom cam HTML/CSS/JavaScript.

## Users
Kullanıcının telefon veya bilgisayardan tek bağlantıyla video, ses ve fotoğraf indirmesi.

## Product Purpose
YouTube, YouTube Music, Spotify, X, TikTok, Instagram, Facebook ve ek desteklenen platformlardaki içerikleri tek panelde algılamak ve indirmeye hazırlamak.

## Operating Context
`https://linkten.app` üzerinde çalışan hibrit mimari: Oracle Linux ARM64 (web, API, SQLite, Nginx/TLS) + AWS medya işçisi + OCI Object Storage.

## Capabilities and Constraints
E-posta/Google oturumu, kalite/format/klip/altyazı seçimi, gerçek zamanlı SSE ilerleme akışı, eşzamanlı işlem kuyruğu ve geçici dosya temizliği. Platform engelleri anlaşılır hatalarla gösterilir. Mevcut sunucu servisleri ve veritabanı korunur.
