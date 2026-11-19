"""SMTP email service for Akış with responsive dark-themed HTML templates."""
import html
import logging
import os
import smtplib
import ssl
from email.message import EmailMessage
from urllib.parse import urlsplit

logger = logging.getLogger('akis.mailer')


def _public_origin():
    raw = os.environ.get('PUBLIC_URL', '').strip().rstrip('/')
    return raw or 'https://video.ardakaratas.com.tr'


def _public_host():
    return urlsplit(_public_origin()).hostname or 'video.ardakaratas.com.tr'


def smtp_config():
    return {
        'host': os.environ.get('SMTP_HOST', '').strip(),
        'port': int(os.environ.get('SMTP_PORT', '587').strip() or 587),
        'user': os.environ.get('SMTP_USER', '').strip(),
        'password': os.environ.get('SMTP_PASSWORD', '').strip(),
        'from_addr': os.environ.get('SMTP_FROM', '').strip() or f'Akış <noreply@{_public_host()}>',
        'secure': os.environ.get('SMTP_SECURE', 'tls').strip().lower(),
    }

def email_html_template(code, purpose):
    if purpose == 'change-email':
        badge = 'E-POSTA DEĞİŞİKLİĞİ'
        headline = 'Yeni Adresini Doğrula'
        desc = 'Akış hesabının e-posta adresini değiştirmek için bu kodu ayarlardaki doğrulama alanına gir. Bu değişikliği sen istemediysen kodu paylaşma.'
    elif purpose == 'register':
        badge = 'HESAP ONAYI'
        headline = 'Doğrulama Kodun'
        desc = 'Akış’a hoş geldin. Üyeliğini tamamlamak ve hesabını güvenceye almak için aşağıdaki tek seferlik kodu kullanabilirsin.'
    else:
        badge = 'GÜVENLİK İŞLEMİ'
        headline = 'Şifre Sıfırlama Kodu'
        desc = 'Akış hesabın için şifre sıfırlama talebinde bulunuldu. Yeni şifreni belirlemek için aşağıdaki kodu kullanabilirsin.'

    return f"""<!DOCTYPE html>
<html lang="tr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <meta name="color-scheme" content="dark">
  <meta name="supported-color-schemes" content="dark">
  <title>{headline}</title>
</head>
<body style="margin: 0; padding: 0; background-color: #07080a; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif; -webkit-font-smoothing: antialiased; color: #f3f4f6;">
  <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background-color: #07080a; padding: 48px 16px;">
    <tr>
      <td align="center">
        <table role="presentation" width="100%" style="max-width: 420px; background: #0f1117; border: 1px solid rgba(255, 255, 255, 0.09); border-radius: 24px; padding: 0; box-shadow: 0 24px 64px rgba(0, 0, 0, 0.7); overflow: hidden;">
          <tr>
            <td style="height: 3px; background: linear-gradient(90deg, rgba(255,255,255,0.05) 0%, rgba(255,255,255,0.4) 50%, rgba(255,255,255,0.05) 100%);"></td>
          </tr>
          <tr>
            <td style="padding: 36px 32px 32px 32px; text-align: center;">
              <table role="presentation" align="center" cellspacing="0" cellpadding="0" style="margin-bottom: 24px;">
                <tr>
                  <td align="center" style="background: rgba(255, 255, 255, 0.05); border: 1px solid rgba(255, 255, 255, 0.1); border-radius: 12px; padding: 8px 14px;">
                    <span style="font-size: 13px; font-weight: 700; letter-spacing: 2.5px; color: #ffffff; text-transform: uppercase;">AKIŞ</span>
                  </td>
                </tr>
              </table>
              <div style="display: inline-block; padding: 4px 12px; background: rgba(255, 255, 255, 0.04); border: 1px solid rgba(255, 255, 255, 0.08); border-radius: 999px; margin-bottom: 16px;">
                <span style="font-size: 11px; font-weight: 600; letter-spacing: 1.2px; color: #9499a5; text-transform: uppercase;">{badge}</span>
              </div>
              <h1 style="margin: 0 0 12px 0; font-size: 24px; font-weight: 700; letter-spacing: -0.6px; color: #ffffff; line-height: 1.25;">
                {headline}
              </h1>
              <p style="margin: 0 0 32px 0; font-size: 14px; line-height: 1.6; color: #8e94a2;">
                {desc}
              </p>
              <div style="background: linear-gradient(180deg, rgba(255, 255, 255, 0.05) 0%, rgba(255, 255, 255, 0.02) 100%); border: 1px solid rgba(255, 255, 255, 0.14); border-radius: 16px; padding: 20px 16px; margin-bottom: 24px; box-shadow: inset 0 1px 1px rgba(255, 255, 255, 0.1);">
                <div style="font-family: 'SF Mono', Monaco, Consolas, 'Liberation Mono', Menlo, monospace; font-size: 34px; font-weight: 700; letter-spacing: 8px; color: #ffffff; text-align: center; text-indent: 8px;">
                {code}
              </div>
              </div>
              <table role="presentation" align="center" cellspacing="0" cellpadding="0" style="margin-bottom: 28px;">
                <tr>
                  <td style="background: rgba(255, 255, 255, 0.03); border: 1px solid rgba(255, 255, 255, 0.06); border-radius: 8px; padding: 6px 14px;">
                    <span style="font-size: 12px; color: #767c8b; font-weight: 500;">
                      ⏱ Bu kod <strong style="color: #cbd2df;">15 dakika</strong> geçerlidir
                    </span>
                  </td>
                </tr>
              </table>
              <p style="margin: 0 0 24px 0; font-size: 12px; line-height: 1.5; color: #575c68;">
                Bu işlemi sen talep etmediysen bu e-postayı dikkate alma. Hesabında hiçbir değişiklik yapılmayacaktır.
              </p>
              <div style="height: 1px; background: rgba(255, 255, 255, 0.06); margin-bottom: 20px;"></div>
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0">
                <tr>
                  <td align="center">
                    <p style="margin: 0 0 4px 0; font-size: 12px; font-weight: 500; color: #515664;">
                      Akış &middot; <a href="{html.escape(_public_origin())}" style="color: #727888; text-decoration: none;">{html.escape(_public_host())}</a>
                    </p>
                    <p style="margin: 0; font-size: 11px; color: #3b3f49;">
                      Otomatik güvenlik bildirimidir. Yanıtlamayınız.
                    </p>
                  </td>
                </tr>
              </table>
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>
"""

def send_email(to_email, subject, text_content, html_content=None):
    """Send a transactional email. Never logs verification codes or credentials."""
    cfg = smtp_config()
    if not cfg['host'] or not cfg['user']:
        if os.environ.get('SMTP_DEV_MOCK', '').strip() == '1':
            logger.warning('SMTP dev mock enabled; message to %s was not sent.', to_email)
            return True, "DEV_MOCK"
        logger.error('SMTP is not configured; message to %s was not sent.', to_email)
        return False, 'SMTP yapılandırılmamış.'

    msg = EmailMessage()
    msg['Subject'] = subject
    msg['From'] = cfg['from_addr']
    msg['To'] = to_email
    msg.set_content(text_content)
    if html_content:
        msg.add_alternative(html_content, subtype='html')

    try:
        if cfg['secure'] == 'ssl' or cfg['port'] == 465:
            context = ssl.create_default_context()
            with smtplib.SMTP_SSL(cfg['host'], cfg['port'], context=context, timeout=15) as server:
                if cfg['password']:
                    server.login(cfg['user'], cfg['password'])
                server.send_message(msg)
        else:
            with smtplib.SMTP(cfg['host'], cfg['port'], timeout=15) as server:
                server.ehlo()
                if cfg['secure'] != 'none':
                    context = ssl.create_default_context()
                    server.starttls(context=context)
                    server.ehlo()
                if cfg['password']:
                    server.login(cfg['user'], cfg['password'])
                server.send_message(msg)
        return True, "SENT"
    except Exception as exc:
        logger.error('Email delivery to %s failed: %s', to_email, type(exc).__name__)
        return False, str(exc)


def send_verification_email(to_email, code, purpose='register'):
    label = {'register': 'Doğrulama Kodu', 'change-email': 'E-posta Değişikliği Kodu'}.get(purpose, 'Şifre Sıfırlama Kodu')
    subject = f"{code} · Akış {label}"
    text_content = f"Akış güvenlik kodun: {code}\nBu kod 15 dakika boyunca geçerlidir."
    html_content = email_html_template(code, purpose)
    return send_email(to_email, subject, text_content, html_content)
