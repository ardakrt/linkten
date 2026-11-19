# Oturum güvenliği / Session security

## Türkçe

24 Ekim 2026 güvenlik raporunun ardından uygulanan dar kapsamlı düzeltmeler:

- Başarılı Akış kimlik doğrulaması, tarayıcı oturumunun `last_seen` alanını yaklaşık beş dakikada bir günceller. Mevcut beş saniyelik kimlik doğrulama önbelleği nedeniyle kayıt birkaç saniye gecikebilir. Süresi dolmuş, iptal edilmiş veya erişimi kapatılmış oturumlar güncellenmez.
- Kullanıcının isteği doğrultusunda “beni hatırla” oturumlarına yeni bir mutlak veya hareketsizlik süresi eklenmez. Kullanıcı çıkışı ve oturum iptali çalışmaya devam eder. Kalıcı çerezin ele geçirilmesi halinde iptal edilene kadar kullanılabilmesi bu tercihin devam eden riskidir.
- Dashboard giriş ve çıkış çerezleri, proxy başlıklarından bağımsız olarak `Secure; HttpOnly; SameSite=Lax` taşır. Dashboard HTTPS üzerinden kullanılmalıdır.
- `ops/infra/nginx-security-tokens.conf`, Nginx'in `http` bağlamına eklenir; HTTP yönlendirmeleri ve varsayılan sunucular dahil sürüm numarasını gizler. Tek başına Nginx güncellemelerinin yerine geçmez.
- Dashboard'a ağ izin listesi veya VPN zorunluluğu eklenmez. Canlı proxy, `X-Forwarded-For` değerini `$remote_addr` ile ezer ve `X-Forwarded-Proto https` gönderir; uygulamanın loopback dışından gelen bu başlıklara güvenmemesi korunur.

Doğrulama: yeni oturum testleri ve mevcut hesap/profil/güvenlik testleri; ayrıca canlı HTTPS panel girişi, çıkışı ve iptal sonrası 401 yanıtı. Loopback üzerinden HTTPS başlığı olmadan oluşturulan çerezde de Secure doğrulandı. Sunucudaki testler izole geçici hesap veritabanı kullanır; gerçek üye hesapları değiştirilmez. Canlı HTTP sürüm başlıkları, halka açık giriş sayfası ve komşu servisler ayrıca kontrol edildi.

## English

Scoped changes following the 24 October 2026 security report:

- Successful Akış authentication updates browser-session activity approximately every five minutes. The existing five-second authentication cache can add a few seconds. Expired, revoked or disabled sessions cannot refresh activity.
- Remembered sessions retain the owner's explicitly requested persistent behavior. No absolute or idle expiry is introduced. Logout and revocation remain effective; a stolen persistent cookie remains usable until revoked.
- Dashboard login and deletion cookies always include `Secure; HttpOnly; SameSite=Lax`, independent of forwarded headers. Use the dashboard over HTTPS.
- Include `ops/infra/nginx-security-tokens.conf` inside Nginx's `http` context to hide version numbers on redirects, default hosts and HTTPS. This does not replace security updates.
- No VPN requirement or network allowlist is introduced. The live reverse proxy overwrites `X-Forwarded-For` with `$remote_addr` and sets `X-Forwarded-Proto https`. The application continues to ignore forwarded IP headers from non-loopback peers.

Validation covers focused activity/cookie regressions, existing account/profile/security suites, live HTTPS administrator login/logout, revoked-cookie rejection, loopback login without a forwarded HTTPS header, HTTP server headers and adjacent-service health. Server-side unit tests use an isolated temporary database without changing production member accounts.
