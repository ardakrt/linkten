"""SMTP email service for Linkten with Minimal Editorial HTML templates."""
from datetime import datetime, timezone, timedelta
import html
import logging
import os
import smtplib
import ssl
from email.message import EmailMessage

logger = logging.getLogger('akis.mailer')

EMAIL_ORIGIN = os.environ.get('PUBLIC_ORIGIN', 'https://linkten.app').strip().rstrip('/')
EMAIL_DOMAIN = EMAIL_ORIGIN.split('://', 1)[-1].split('/', 1)[0]
EMAIL_ASSET_ORIGIN = os.environ.get('EMAIL_ASSET_ORIGIN', '').strip().rstrip('/') or EMAIL_ORIGIN
EMAIL_LOGO_URL = EMAIL_ASSET_ORIGIN + '/static/email-logo.png?v=2'

_TR_MONTHS = (
    'Ocak', 'Şubat', 'Mart', 'Nisan', 'Mayıs', 'Haziran',
    'Temmuz', 'Ağustos', 'Eylül', 'Ekim', 'Kasım', 'Aralık',
)


def smtp_config():
    return {
        'host': os.environ.get('SMTP_HOST', '').strip(),
        'port': int(os.environ.get('SMTP_PORT', '587').strip() or 587),
        'user': os.environ.get('SMTP_USER', '').strip(),
        'password': os.environ.get('SMTP_PASSWORD', '').strip(),
        'from_addr': os.environ.get('SMTP_FROM', '').strip() or 'Linkten <noreply@ardakaratas.com.tr>',
        'secure': os.environ.get('SMTP_SECURE', 'tls').strip().lower(),
    }


def _format_tr_date(ts):
    if not ts:
        return ''
    dt = datetime.fromtimestamp(float(ts), tz=timezone(timedelta(hours=3)))
    return f'{dt.day} {_TR_MONTHS[dt.month - 1]} {dt.year}'


def _editorial_shell(
    *,
    title,
    preheader,
    status_label,
    status_color,
    headline,
    body_html,
    content_html,
    footnote_html,
    is_plus=False,
    cta_label=None,
    cta_url=None,
    footer_tag='Otomatik bildirim',
):
    """Build a Minimal Editorial (Apple / Linear style) email-client-safe HTML message."""
    brand_mark = (
        'Linkten<span class="em-accent" style="color: #6d28d9;">+</span>'
        if is_plus else 'Linkten'
    )
    cta_block = ''
    if cta_label and cta_url:
        cta_block = f"""
          <tr>
            <td style="padding: 24px 0 22px 0;">
              <a href="{html.escape(cta_url)}" class="em-btn" style="display: inline-block; background-color: #111318; color: #ffffff; font-size: 13.5px; font-weight: 600; text-decoration: none; padding: 11px 20px; border-radius: 10px; letter-spacing: -0.01em;">{html.escape(cta_label)} &rarr;</a>
            </td>
          </tr>"""

    return f"""<!DOCTYPE html>
<html lang="tr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <meta name="color-scheme" content="light dark">
  <meta name="supported-color-schemes" content="light dark">
  <title>{html.escape(title)}</title>
  <style>
    :root {{ color-scheme: light dark; supported-color-schemes: light dark; }}
    @media (prefers-color-scheme: dark) {{
      body, .em-bg {{ background-color: #111216 !important; color: #f4f4f6 !important; }}
      .em-ink {{ color: #f4f4f6 !important; }}
      .em-muted {{ color: #9ca3af !important; }}
      .em-soft {{ color: #6b7280 !important; }}
      .em-line {{ border-color: rgba(255, 255, 255, 0.10) !important; }}
      .em-accent {{ color: #c4b5fd !important; }}
      .em-btn {{ background-color: #f4f4f6 !important; color: #111318 !important; }}
      .em-logo {{ border: 1px solid rgba(255, 255, 255, 0.14) !important; }}
    }}
  </style>
</head>
<body class="em-bg" style="margin: 0; padding: 0; background-color: #ffffff; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, 'Helvetica Neue', Arial, sans-serif; -webkit-font-smoothing: antialiased; color: #111318;">
  <div style="display: none; max-height: 0; overflow: hidden; opacity: 0; mso-hide: all;">{html.escape(preheader)}&nbsp;&zwnj;&nbsp;&zwnj;&nbsp;&zwnj;&nbsp;&zwnj;&nbsp;&zwnj;</div>
  <table role="presentation" class="em-bg" width="100%" cellspacing="0" cellpadding="0" border="0" style="background-color: #ffffff;">
    <tr>
      <td align="center" style="padding: 36px 20px 44px 20px;">
        <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="max-width: 520px; border-collapse: collapse; text-align: left;">
          <tr>
            <td class="em-line" style="padding-bottom: 20px; border-bottom: 1px solid #eceef2;">
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="border-collapse: collapse;">
                <tr>
                  <td align="left" valign="middle">
                    <table role="presentation" cellspacing="0" cellpadding="0" border="0" style="border-collapse: collapse;">
                      <tr>
                        <td valign="middle" style="padding-right: 10px;">
                          <img src="{EMAIL_LOGO_URL}" width="28" height="28" alt="Linkten" class="em-logo" style="display: block; width: 28px; height: 28px; border-radius: 8px; border: 0;">
                        </td>
                        <td valign="middle">
                          <span class="em-ink" style="font-size: 15.5px; font-weight: 700; letter-spacing: -0.02em; color: #111318;">{brand_mark}</span>
                        </td>
                      </tr>
                    </table>
                  </td>
                  <td align="right" valign="middle">
                    <span style="font-size: 12px; font-weight: 600; color: {status_color};">{html.escape(status_label)}</span>
                  </td>
                </tr>
              </table>
            </td>
          </tr>
          <tr>
            <td style="padding: 26px 0 10px 0;">
              <h1 class="em-ink" style="margin: 0; font-size: 22px; line-height: 1.28; font-weight: 700; letter-spacing: -0.03em; color: #111318;">{html.escape(headline)}</h1>
            </td>
          </tr>
          <tr>
            <td style="padding: 0 0 22px 0;">
              <p class="em-muted" style="margin: 0; font-size: 14.5px; line-height: 1.62; color: #555b66;">{body_html}</p>
            </td>
          </tr>
          <tr>
            <td style="padding: 0;">
{content_html}
            </td>
          </tr>{cta_block}
          <tr>
            <td style="padding: {'0' if cta_block else '22px'} 0 18px 0;">
              <p class="em-soft" style="margin: 0; font-size: 12.5px; line-height: 1.58; color: #8a919e;">{footnote_html}</p>
            </td>
          </tr>
          <tr>
            <td class="em-line" style="padding-top: 16px; border-top: 1px solid #eceef2;">
              <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="border-collapse: collapse;">
                <tr>
                  <td align="left" class="em-soft" style="font-size: 12px; color: #8a919e;">
                    Linkten &middot; <a href="{EMAIL_ORIGIN}" class="em-soft" style="color: #8a919e; text-decoration: none;">{html.escape(EMAIL_DOMAIN)}</a>
                  </td>
                  <td align="right" class="em-soft" style="font-size: 12px; color: #8a919e;">
                    {html.escape(footer_tag)}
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


def email_html_template(code, purpose):
    if purpose == 'change-email':
        status_label = 'E-posta değişikliği'
        headline = 'Yeni adresini doğrula'
        desc = 'Linkten hesabının e-posta adresini değiştirmek için aşağıdaki tek seferlik kodu ayarlardaki doğrulama alanına gir.'
        preheader = f'E-posta değişikliği doğrulama kodun: {code}'
    elif purpose == 'register':
        status_label = 'Hesap onayı'
        headline = 'Doğrulama kodun hazır'
        desc = 'Linkten’a hoş geldin. Üyeliğini tamamlamak ve hesabını güvenceye almak için aşağıdaki tek seferlik kodu kullanabilirsin.'
        preheader = f'Linkten hesap doğrulama kodun: {code}'
    else:
        status_label = 'Güvenlik kodu'
        headline = 'Şifre sıfırlama kodun'
        desc = 'Linkten hesabın için şifre sıfırlama talebinde bulunuldu. Yeni şifreni belirlemek için aşağıdaki kodu gir.'
        preheader = f'Linkten şifre sıfırlama kodun: {code}'

    safe_code = html.escape(str(code))
    content_html = f"""              <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="border-collapse: collapse;">
                <tr>
                  <td class="em-line" style="padding: 20px 0; border-top: 1px solid #eceef2; border-bottom: 1px solid #eceef2;">
                    <div class="em-soft" style="font-size: 11px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.08em; color: #8a919e; margin-bottom: 10px;">Tek seferlik kod &middot; 15 dk geçerli</div>
                    <div class="em-ink" style="font-family: ui-monospace, 'SF Mono', SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 34px; font-weight: 700; letter-spacing: 0.2em; color: #111318; line-height: 1.15;">{safe_code}</div>
                  </td>
                </tr>
              </table>"""

    return _editorial_shell(
        title=headline,
        preheader=preheader,
        status_label=status_label,
        status_color='#555b66',
        headline=headline,
        body_html=desc,
        content_html=content_html,
        footnote_html='Bu işlemi sen başlatmadıysan bu e-postayı yok sayabilirsin; hesabında hiçbir değişiklik yapılmaz.',
        is_plus=False,
        footer_tag='Güvenlik bildirimi',
    )


def subscription_email_template(event_type, *, display_name='', period_end=None):
    date_text = _format_tr_date(period_end)
    first_name = (display_name or '').strip()
    greeting = f'Merhaba {html.escape(first_name)},' if first_name else 'Merhaba,'

    if event_type == 'cancel_scheduled':
        status_label = 'Dönem sonu iptal'
        status_color = '#b45309'
        headline = 'Linkten+ iptal talebin alındı'
        body_html = (
            f'{greeting} '
            + (f'<strong class="em-ink" style="color: #111318;">{html.escape(date_text)}</strong> tarihine kadar ' if date_text else 'Mevcut dönemin sonuna kadar ')
            + 'Linkten+ ayrıcalıkların sürecek; ardından hesabın otomatik olarak Linkten Free planına geçecek.'
        )
        rows = [
            ('Mevcut plan', 'Linkten+', False, '#111318'),
            ('Bitiş tarihi', date_text or 'Dönem sonu', True, '#b45309'),
            ('Sonraki plan', 'Linkten Free (₺0)', False, '#111318'),
        ]
        cta_label = 'İptali geri al'
        preheader = f'Linkten+ aboneliğin {date_text or "dönem sonunda"} sona erecek.'
        footnote = 'Fikrini değiştirirsen dönem bitmeden tek tıkla devam ettirebilirsin. Linkten+ ücretsizdir; ödeme bilgisi alınmaz.'
    elif event_type == 'resumed':
        status_label = 'Aktif'
        status_color = '#6d28d9'
        headline = 'Linkten+ aboneliğin devam ediyor'
        body_html = f'{greeting} iptal talebin geri alındı. Ücretsiz Linkten+ dönemin kesintisiz şekilde devam ediyor.'
        rows = [
            ('Plan', 'Linkten+ (Ücretsiz dönem)', False, '#111318'),
            ('Ücret', '₺0 / ay', False, '#111318'),
            ('Sonraki yenileme', date_text or 'Aylık ücretsiz dönem', True, '#6d28d9'),
        ]
        cta_label = 'Aboneliği yönet'
        preheader = f'İptal talebin geri alındı. Sonraki ücretsiz yenileme: {date_text or "aylık dönem"}.'
        footnote = 'Linkten+ şu an tamamen ücretsizdir; ödeme bilgisi alınmaz ve açık onayın olmadan hiçbir ücretlendirme yapılmaz.'
    else:
        status_label = 'Aktif'
        status_color = '#6d28d9'
        headline = 'Linkten+ aboneliğin başladı'
        body_html = (
            f'{greeting} hesabın artık Linkten+ planında. Genişletilmiş adil kullanım kotalarından ve '
            'Linkten+ deneyiminden hemen yararlanabilirsin.'
        )
        rows = [
            ('Plan', 'Linkten+ (Ücretsiz dönem)', False, '#111318'),
            ('Ücret', '₺0 / ay', False, '#111318'),
            ('Sonraki yenileme', date_text or '30 gün sonra', True, '#6d28d9'),
        ]
        cta_label = 'Aboneliği yönet'
        preheader = f'Linkten+ aboneliğin etkinleştirildi. Ücretsiz dönem yenilemesi: {date_text or "30 gün sonra"}.'
        footnote = 'Linkten+ şu an tamamen ücretsizdir; ödeme bilgisi alınmaz ve açık onayın olmadan hiçbir ücretlendirme yapılmaz.'

    row_html = []
    for idx, (label, val, is_accent, color) in enumerate(rows):
        top_border = 'border-top: 1px solid #eceef2;' if idx == 0 else ''
        bot_border = 'border-bottom: 1px solid #eceef2;'
        val_cls = 'em-accent' if (is_accent and color == '#6d28d9') else ('em-ink' if not is_accent else '')
        row_html.append(
            f"""                <tr>
                  <td class="em-muted em-line" style="padding: 12px 0; font-size: 13.5px; color: #555b66; {top_border}{bot_border}">{html.escape(label)}</td>
                  <td align="right" class="{val_cls} em-line" style="padding: 12px 0; font-size: 13.5px; font-weight: 600; color: {color}; font-variant-numeric: tabular-nums; {top_border}{bot_border}">{html.escape(val)}</td>
                </tr>"""
        )
    content_html = (
        '              <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="border-collapse: collapse;">\n'
        + '\n'.join(row_html)
        + '\n              </table>'
    )

    return _editorial_shell(
        title=headline,
        preheader=preheader,
        status_label=status_label,
        status_color=status_color,
        headline=headline,
        body_html=body_html,
        content_html=content_html,
        footnote_html=footnote,
        is_plus=True,
        cta_label=cta_label,
        cta_url=EMAIL_ORIGIN + '/ayarlar#abonelik',
        footer_tag='Abonelik bildirimi',
    )


def send_email(to_email, subject, text_content, html_content=None):
    """Send a transactional email. Never logs verification codes or credentials."""
    cfg = smtp_config()
    if not cfg['host'] or not cfg['user']:
        if os.environ.get('SMTP_DEV_MOCK', '').strip() == '1':
            logger.warning('SMTP dev mock enabled; message to %s was not sent.', to_email)
            return True, 'DEV_MOCK'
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
        return True, 'SENT'
    except Exception as exc:
        logger.error('Email delivery to %s failed: %s', to_email, type(exc).__name__)
        return False, str(exc)


def send_verification_email(to_email, code, purpose='register'):
    label = {'register': 'Doğrulama Kodu', 'change-email': 'E-posta Değişikliği Kodu'}.get(purpose, 'Şifre Sıfırlama Kodu')
    subject = f'{code} · Linkten {label}'
    text_content = f'Linkten güvenlik kodun: {code}\nBu kod 15 dakika boyunca geçerlidir.'
    html_content = email_html_template(code, purpose)
    return send_email(to_email, subject, text_content, html_content)


def send_subscription_email(to_email, event_type, *, display_name='', period_end=None):
    date_text = _format_tr_date(period_end)
    if event_type == 'cancel_scheduled':
        subject = 'Linkten+ iptal talebin alındı'
        text_content = (
            f'Linkten+ aboneliğin dönem sonunda ({date_text or "dönem sonu"}) sona erecek ve hesabın Linkten Free planına geçecek.\n'
            'Aboneliğini istediğin zaman Ayarlar -> Abonelik üzerinden yeniden etkinleştirebilirsin.\n'
            'Linkten+ ücretsizdir; ödeme bilgisi alınmaz ve otomatik ücretlendirme yapılmaz.'
        )
    elif event_type == 'resumed':
        subject = 'Linkten+ aboneliğin devam ediyor'
        text_content = (
            'Linkten+ iptal talebin geri alındı. Ücretsiz dönemin kesintisiz devam ediyor'
            + (f' (sonraki yenileme: {date_text}).\n' if date_text else '.\n')
            + 'Aboneliğini Ayarlar -> Abonelik bölümünden yönetebilirsin.'
        )
    else:
        subject = 'Linkten+ aboneliğin başladı'
        text_content = (
            'Linkten+ aboneliğin etkinleştirildi. Genişletilmiş adil kullanım kotalarından ve Linkten+ deneyiminden hemen yararlanabilirsin.\n'
            + (f'Sonraki ücretsiz yenileme: {date_text}.\n' if date_text else '')
            + 'Linkten+ şu an tamamen ücretsizdir; ödeme bilgisi alınmaz ve açık onayın olmadan ücretlendirme yapılmaz.'
        )
    html_content = subscription_email_template(event_type, display_name=display_name, period_end=period_end)
    return send_email(to_email, subject, text_content, html_content)
