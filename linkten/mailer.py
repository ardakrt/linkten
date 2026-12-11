"""SMTP email service for Linkten with Minimal Editorial HTML templates."""
from datetime import datetime, timezone, timedelta
import html
import logging
import os
import smtplib
import ssl
from email.message import EmailMessage

from . import i18n

logger = logging.getLogger('akis.mailer')

EMAIL_ORIGIN = os.environ.get('PUBLIC_ORIGIN', 'https://linkten.app').strip().rstrip('/')
EMAIL_DOMAIN = EMAIL_ORIGIN.split('://', 1)[-1].split('/', 1)[0]
EMAIL_ASSET_ORIGIN = os.environ.get('EMAIL_ASSET_ORIGIN', '').strip().rstrip('/') or EMAIL_ORIGIN
EMAIL_LOGO_URL = EMAIL_ASSET_ORIGIN + '/static/email-logo.png?v=3'

def _resolve_lang(lang=None):
    return i18n.normalize_lang(lang) or i18n.get_request_lang()


def _mailer_loc(lang=None):
    return i18n.get_locale_section(_resolve_lang(lang), 'mailer')


def smtp_config():
    return {
        'host': os.environ.get('SMTP_HOST', '').strip(),
        'port': int(os.environ.get('SMTP_PORT', '587').strip() or 587),
        'user': os.environ.get('SMTP_USER', '').strip(),
        'password': os.environ.get('SMTP_PASSWORD', '').strip(),
        'from_addr': os.environ.get('SMTP_FROM', '').strip() or 'Linkten <noreply@linkten.app>',
        'secure': os.environ.get('SMTP_SECURE', 'tls').strip().lower(),
    }


def _format_tr_date(ts, lang='tr'):
    if not ts:
        return ''
    dt = datetime.fromtimestamp(float(ts), tz=timezone(timedelta(hours=3)))
    loc = _mailer_loc(lang)
    months = loc.get('months') or [str(m) for m in range(1, 13)]
    fmt = loc.get('date_fmt') or '{day} {month} {year}'
    return fmt.format(day=dt.day, month=months[dt.month - 1], year=dt.year)


def _format_tr_datetime(ts, lang='tr'):
    if not ts:
        return ''
    dt = datetime.fromtimestamp(float(ts), tz=timezone(timedelta(hours=3)))
    return f'{_format_tr_date(ts, lang=lang)} · {dt:%H:%M}'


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
    lang='tr',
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
<html lang="{html.escape(lang)}">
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


def email_html_template(code, purpose, ip_address='', *, lang=None):
    lang = _resolve_lang(lang)
    loc = _mailer_loc(lang)
    clean_ip = str(ip_address or '').strip()[:64]
    ip_line = (
        f'<br><span style="color:#8a919e;font-size:13px;">'
        + loc['code_ip_html'].format(ip=html.escape(clean_ip))
        + '</span>'
        if clean_ip else ''
    )
    purposes = loc['code_purposes']
    status_label, headline, desc, preheader_tpl, _subj_lbl = purposes.get(purpose, purposes['reset'])
    if purpose == 'login-ip' and ip_line:
        desc = desc + ip_line
    preheader = preheader_tpl.format(code=code)
    code_kicker = loc['code_kicker']
    footnote = loc['code_footnote']
    footer_tag = loc['code_footer_tag']

    safe_code = html.escape(str(code))
    content_html = f"""              <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="border-collapse: collapse;">
                <tr>
                  <td class="em-line" style="padding: 20px 0; border-top: 1px solid #eceef2; border-bottom: 1px solid #eceef2;">
                    <div class="em-soft" style="font-size: 11px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.08em; color: #8a919e; margin-bottom: 10px;">{code_kicker}</div>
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
        footnote_html=footnote,
        is_plus=False,
        footer_tag=footer_tag,
        lang=lang,
    )


def password_reset_link_email_template(reset_url, *, ip_address='', lang=None):
    lang = _resolve_lang(lang)
    loc = _mailer_loc(lang)
    clean_ip = str(ip_address or '').strip()[:64]
    ip_line = (
        f'<br><span style="color:#8a919e;font-size:13px;">'
        + loc['reset_link_ip_html'].format(ip=html.escape(clean_ip))
        + '</span>'
        if clean_ip else ''
    )
    status_label = loc['reset_link_status']
    headline = loc['reset_link_headline']
    body_html = loc['reset_link_body'] + ip_line
    preheader = loc['reset_link_preheader']
    cta_label = loc['reset_link_cta']
    kicker = loc['reset_link_kicker']
    fallback_label = loc['reset_link_fallback_label']
    footnote = loc['reset_link_footnote']
    footer_tag = loc['code_footer_tag']
    safe_url = html.escape(str(reset_url))

    content_html = f"""              <table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="border-collapse: collapse;">
                <tr>
                  <td class="em-line" style="padding: 16px 0; border-top: 1px solid #eceef2; border-bottom: 1px solid #eceef2;">
                    <div class="em-soft" style="font-size: 11px; font-weight: 600; text-transform: uppercase; letter-spacing: 0.08em; color: #8a919e; margin-bottom: 8px;">{kicker}</div>
                    <div class="em-muted" style="font-size: 12.5px; line-height: 1.55; color: #555b66; margin-bottom: 6px;">{html.escape(fallback_label)}</div>
                    <a href="{safe_url}" class="em-ink" style="font-family: ui-monospace, 'SF Mono', SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 12px; line-height: 1.5; color: #111318; word-break: break-all; text-decoration: underline;">{safe_url}</a>
                  </td>
                </tr>
              </table>"""

    return _editorial_shell(
        title=headline,
        preheader=preheader,
        status_label=status_label,
        status_color='#555b66',
        headline=headline,
        body_html=body_html,
        content_html=content_html,
        footnote_html=footnote,
        is_plus=False,
        cta_label=cta_label,
        cta_url=str(reset_url),
        footer_tag=footer_tag,
        lang=lang,
    )


def subscription_email_template(event_type, *, display_name='', period_end=None, lang=None):
    lang = _resolve_lang(lang)
    loc = _mailer_loc(lang)
    date_text = _format_tr_date(period_end, lang=lang)
    first_name = (display_name or '').strip()
    greeting = loc['sub_greeting_named'].format(name=html.escape(first_name)) if first_name else loc['sub_greeting_anon']
    footer_tag = loc['sub_footer_tag']

    if event_type == 'cancel_scheduled':
        status_label, status_color, headline = loc['sub_cancel_status'], '#b45309', loc['sub_cancel_headline']
        if date_text:
            date_html = f'<strong class="em-ink" style="color: #111318;">{html.escape(date_text)}</strong>'
            body_html = loc['sub_cancel_body_date'].format(greeting=greeting, date_html=date_html)
        else:
            body_html = loc['sub_cancel_body_nodate'].format(greeting=greeting)
        r = loc['sub_cancel_rows']
        rows = [(r[0], r[1], False, '#111318'), (r[2], date_text or r[3], True, '#b45309'), (r[4], r[5], False, '#111318')]
        cta_label = loc['sub_cancel_cta']
        preheader = loc['sub_cancel_preheader'].format(date=date_text or loc['sub_cancel_preheader_nodate'])
        footnote = loc['sub_cancel_footnote']
    elif event_type == 'resumed':
        status_label, status_color, headline = loc['sub_resumed_status'], '#6d28d9', loc['sub_resumed_headline']
        body_html = loc['sub_resumed_body'].format(greeting=greeting)
        r = loc['sub_resumed_rows']
        rows = [(r[0], r[1], False, '#111318'), (r[2], r[3], False, '#111318'), (r[4], date_text or r[5], True, '#6d28d9')]
        cta_label = loc['sub_resumed_cta']
        preheader = loc['sub_resumed_preheader'].format(date=date_text or loc['sub_resumed_preheader_nodate'])
        footnote = loc['sub_resumed_footnote']
    else:
        status_label, status_color, headline = loc['sub_resumed_status'], '#6d28d9', loc['sub_started_headline']
        body_html = loc['sub_started_body'].format(greeting=greeting)
        r = loc['sub_started_rows']
        rows = [(r[0], r[1], False, '#111318'), (r[2], r[3], False, '#111318'), (r[4], date_text or r[5], True, '#6d28d9')]
        cta_label = loc['sub_resumed_cta']
        preheader = loc['sub_started_preheader'].format(date=date_text or loc['sub_started_preheader_nodate'])
        footnote = loc['sub_resumed_footnote']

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
        footer_tag=footer_tag,
        lang=lang,
    )


def ban_email_template(*, reason='', banned_at=None, ban_expires=0, unban=False, lang=None):
    lang = _resolve_lang(lang)
    loc = _mailer_loc(lang)
    date_text = _format_tr_date(banned_at, lang=lang)
    exp = float(ban_expires or 0)
    exp_text = _format_tr_datetime(exp, lang=lang) if exp > 0 else ''
    clean_reason = str(reason or '').strip()[:240]
    footer_tag = loc['ban_footer_tag']

    if unban:
        headline, status_label, status_color = loc['ban_unban_headline'], loc['ban_unban_status'], '#16a34a'
        body_html = loc['ban_unban_body']
        rows = [(loc['ban_col_status'], loc['ban_unban_state'], False, '#16a34a')]
        if date_text:
            rows.append((loc['ban_unban_action_date'], date_text, False, '#111318'))
        preheader, cta_label, cta_url = loc['ban_unban_preheader'], loc['ban_unban_cta'], EMAIL_ORIGIN + '/'
        footnote = loc['ban_unban_footnote']
    elif exp_text:
        headline, status_label, status_color = loc['ban_temp_headline'], loc['ban_temp_status'], '#d97706'
        body_html = loc['ban_temp_body']
        rows = [(loc['ban_col_status'], loc['ban_temp_state'], False, '#d97706')]
        if date_text:
            rows.append((loc['ban_temp_started'], date_text, False, '#111318'))
        rows.append((loc['ban_temp_ends'], exp_text, False, '#111318'))
        if clean_reason:
            rows.append((loc['ban_col_reason'], clean_reason, False, '#111318'))
        preheader, cta_label, cta_url = loc['ban_temp_preheader'].format(exp=exp_text), None, None
        footnote = loc['ban_temp_footnote']
    else:
        headline, status_label, status_color = loc['ban_perm_headline'], loc['ban_perm_status'], '#dc2626'
        body_html = loc['ban_perm_body']
        rows = [(loc['ban_col_status'], loc['ban_perm_state'], False, '#dc2626')]
        if date_text:
            rows.append((loc['ban_col_date'], date_text, False, '#111318'))
        if clean_reason:
            rows.append((loc['ban_col_reason'], clean_reason, False, '#111318'))
        preheader, cta_label, cta_url = loc['ban_perm_preheader'], None, None
        footnote = loc['ban_perm_footnote']

    row_html = []
    for idx, (label, val, _is_accent, color) in enumerate(rows):
        top_border = 'border-top: 1px solid #eceef2;' if idx == 0 else ''
        bot_border = 'border-bottom: 1px solid #eceef2;'
        row_html.append(
            f"""                <tr>
                  <td class="em-muted em-line" style="padding: 12px 0; font-size: 13.5px; color: #555b66; {top_border}{bot_border}">{html.escape(label)}</td>
                  <td align="right" class="em-line" style="padding: 12px 0; font-size: 13.5px; font-weight: 600; color: {color}; {top_border}{bot_border}">{html.escape(val)}</td>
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
        is_plus=False,
        cta_label=cta_label,
        cta_url=cta_url,
        footer_tag=footer_tag,
        lang=lang,
    )


def send_ban_email(to_email, *, reason='', banned_at=None, ban_expires=0, unban=False, lang=None):
    lang = _resolve_lang(lang)
    loc = _mailer_loc(lang)
    clean_reason = str(reason or '').strip()[:240]
    exp = float(ban_expires or 0)
    exp_text = _format_tr_datetime(exp, lang=lang) if exp > 0 else ''
    reason_line = loc['ban_reason_line'].format(reason=clean_reason) if clean_reason else ''
    if unban:
        subject = loc['ban_unban_subj']
        text_content = loc['ban_unban_text'].format(origin=EMAIL_ORIGIN)
    elif exp_text:
        subject = loc['ban_temp_subj']
        text_content = loc['ban_temp_text'].format(exp=exp_text, reason_line=reason_line)
    else:
        subject = loc['ban_perm_subj']
        text_content = loc['ban_perm_text'].format(reason_line=reason_line)
    html_content = ban_email_template(reason=clean_reason, banned_at=banned_at, ban_expires=exp, unban=unban, lang=lang)
    return send_email(to_email, subject, text_content, html_content)


def send_email(to_email, subject, text_content, html_content=None, reply_to=None):
    """Send a transactional email. Never logs verification codes or credentials."""
    if not isinstance(to_email, str) or not to_email.strip() or any(ord(c) < 32 or ord(c) == 127 for c in to_email):
        return False, 'INVALID_RECIPIENT'
    to_email = to_email.strip()
    cfg = smtp_config()
    if not cfg['host'] or not cfg['user']:
        print(f'SMTP is not configured; message to {to_email} was not sent.')
        return False, 'SMTP_NOT_CONFIGURED'

    if cfg['secure'] not in ('ssl', 'tls'):
        loopback_noauth = (
            cfg['secure'] == 'none'
            and cfg['host'] in ('127.0.0.1', '::1', 'localhost')
            and not cfg['password']
        )
        if not (loopback_noauth or (cfg['secure'] == 'none' and os.environ.get('SMTP_ALLOW_INSECURE') == '1')):
            logger.error('Refusing SMTP send with unsupported SMTP_SECURE mode: %r', cfg['secure'])
            return False, 'INVALID_SMTP_SECURE'

    msg = EmailMessage()
    msg['Subject'] = ' '.join(str(subject or '').replace('\r', ' ').replace('\n', ' ').split())
    msg['From'] = cfg['from_addr']
    msg['To'] = to_email
    if reply_to:
        clean_reply = str(reply_to).replace('\r', '').replace('\n', '').strip()
        if clean_reply:
            msg['Reply-To'] = clean_reply
    msg.set_content(text_content)
    if html_content:
        msg.add_alternative(html_content, subtype='html')

    try:
        context = ssl.create_default_context()
        if cfg['secure'] == 'ssl':
            with smtplib.SMTP_SSL(cfg['host'], cfg['port'], timeout=15, context=context) as server:
                if cfg['password']:
                    server.login(cfg['user'], cfg['password'])
                server.send_message(msg)
        else:
            with smtplib.SMTP(cfg['host'], cfg['port'], timeout=15) as server:
                server.ehlo()
                if cfg['secure'] == 'tls':
                    server.starttls(context=context)
                    server.ehlo()
                if cfg['password']:
                    server.login(cfg['user'], cfg['password'])
                server.send_message(msg)
        return True, 'SENT'
    except Exception as exc:
        logger.error('Email delivery to %s failed: %s', to_email, type(exc).__name__)
        return False, str(exc)


def send_verification_email(to_email, code, purpose='register', ip_address='', *, lang=None):
    lang = _resolve_lang(lang)
    loc = _mailer_loc(lang)
    clean_ip = str(ip_address or '').strip()[:64]
    purposes = loc['code_purposes']
    label = purposes.get(purpose, purposes['reset'])[4]
    subject = loc['code_subject'].format(code=code, label=label)
    ip_txt = ('\n' + loc['code_ip_text'].format(ip=clean_ip)) if clean_ip else ''
    text_content = loc['code_text_body'].format(code=code, ip_txt=ip_txt)
    html_content = email_html_template(code, purpose, ip_address=clean_ip, lang=lang)
    return send_email(to_email, subject, text_content, html_content)


def send_password_reset_email(to_email, reset_url, ip_address='', *, lang=None):
    lang = _resolve_lang(lang)
    loc = _mailer_loc(lang)
    clean_ip = str(ip_address or '').strip()[:64]
    subject = loc['reset_link_subject']
    ip_txt = ('\n' + loc['reset_link_ip_text'].format(ip=clean_ip)) if clean_ip else ''
    text_content = loc['reset_link_text_body'].format(url=reset_url, ip_txt=ip_txt)
    html_content = password_reset_link_email_template(reset_url, ip_address=clean_ip, lang=lang)
    return send_email(to_email, subject, text_content, html_content)


def send_security_alert_email(to_email, event_title, description, ip_address='', occurred_at=None, *, lang=None):
    """Send a transactional security notification email when account security state changes."""
    lang = _resolve_lang(lang)
    loc = _mailer_loc(lang)
    default_title = loc['sec_default_title']
    clean_title = str(event_title or default_title).strip()[:120]
    clean_desc = str(description or '').strip()[:400]
    clean_ip = str(ip_address or '').strip()[:64]
    date_txt = _format_tr_datetime(occurred_at or datetime.now(timezone.utc).timestamp(), lang=lang)
    rows = []
    if date_txt:
        d_lbl = loc['sec_date']
        rows.append(f'<tr><td style="padding:4px 0;color:#8a919e;font-size:12px;">{html.escape(d_lbl)}</td><td style="padding:4px 0 4px 12px;color:#111318;font-size:13px;font-weight:600;">{html.escape(date_txt)}</td></tr>')
    if clean_ip:
        ip_lbl = loc['sec_ip']
        rows.append(f'<tr><td style="padding:4px 0;color:#8a919e;font-size:12px;">{html.escape(ip_lbl)}</td><td style="padding:4px 0 4px 12px;color:#111318;font-size:13px;font-family:ui-monospace,Menlo,Consolas,monospace;">{html.escape(clean_ip)}</td></tr>')
    meta_html = (
        f'<table role="presentation" width="100%" cellspacing="0" cellpadding="0" border="0" style="border-collapse:collapse;border-top:1px solid #eceef2;border-bottom:1px solid #eceef2;padding:12px 0;">{"".join(rows)}</table>'
        if rows else ''
    )
    html_content = _editorial_shell(
        title=clean_title,
        preheader=loc['sec_preheader'].format(title=clean_title),
        status_label=loc['sec_status'],
        status_color='#555b66',
        headline=clean_title,
        body_html=html.escape(clean_desc),
        content_html=meta_html,
        footnote_html=loc['sec_footnote'],
        is_plus=False,
        footer_tag=loc['sec_footer_tag'],
        lang=lang,
    )
    text_content = (
        loc['sec_text_head'].format(title=clean_title) + '\n'
        + f'{clean_desc}\n'
        + (loc['sec_text_date'].format(date=date_txt) + '\n' if date_txt else '')
        + (f'IP: {clean_ip}\n' if clean_ip else '')
        + loc['sec_text_foot']
    )
    return send_email(to_email, f'Linkten · {clean_title}', text_content, html_content)


def send_subscription_email(to_email, event_type, *, display_name='', period_end=None, lang=None):
    lang = _resolve_lang(lang)
    loc = _mailer_loc(lang)
    date_text = _format_tr_date(period_end, lang=lang)
    if event_type == 'cancel_scheduled':
        subject = loc['sub_cancel_headline']
        text_content = loc['sub_cancel_text'].format(date=date_text or loc['sub_cancel_preheader_nodate'])
    elif event_type == 'resumed':
        subject = loc['sub_resumed_headline']
        text_content = (
            loc['sub_resumed_text_date'].format(date=date_text)
            if date_text else
            loc['sub_resumed_text_nodate']
        )
    else:
        subject = loc['sub_started_headline']
        renewal = loc['sub_started_renewal_line'].format(date=date_text) if date_text else ''
        text_content = loc['sub_started_text'].format(renewal=renewal)
    html_content = subscription_email_template(event_type, display_name=display_name, period_end=period_end, lang=lang)
    return send_email(to_email, subject, text_content, html_content)


def send_support_email(to_email, reply_to, topic_label, message_text, page_lang='tr', client_ip='', member_id=None):
    """Deliver a support request submitted from /destek to the support inbox."""
    clean_reply = str(reply_to or '').replace('\r', '').replace('\n', '').strip()[:254]
    clean_topic = ' '.join(str(topic_label or 'Destek').replace('\r', ' ').replace('\n', ' ').split())[:120]
    clean_msg = str(message_text or '').strip()[:2000]
    clean_ip = str(client_ip or '').strip()[:64]
    clean_lang = str(page_lang or 'tr').strip()[:12]
    acct_line = f'Uye ID: {member_id}' if member_id else 'Misafir ziyaretci'

    subject = f'[Linkten Destek] {clean_topic} — {clean_reply}'
    text_lines = [
        f'Konu: {clean_topic}',
        f'Yanit E-posta: {clean_reply}',
        f'Hesap: {acct_line}',
        f'Sayfa Dili: {clean_lang}',
    ]
    if clean_ip:
        text_lines.append(f'IP: {clean_ip}')
    text_lines.extend(['', 'Mesaj:', clean_msg])
    text_content = '\n'.join(text_lines)

    ip_row = (
        f'<tr><td style="padding:4px 0;color:#8a919e;font-size:12px;">IP</td>'
        f'<td style="padding:4px 0 4px 12px;color:#111318;font-size:13px;font-family:ui-monospace,Menlo,Consolas,monospace;">{html.escape(clean_ip)}</td></tr>'
        if clean_ip else ''
    )
    msg_html = '<br>'.join(html.escape(line) for line in clean_msg.splitlines())
    html_content = f"""<!doctype html>
<html><body style="margin:0;padding:24px;background:#f5f6f8;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif;color:#111318;">
<div style="max-width:600px;margin:0 auto;background:#ffffff;border:1px solid #e5e7eb;border-radius:16px;padding:24px;">
  <p style="margin:0 0 8px;font-size:11px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:#6b7280;">Linkten Destek Talebi</p>
  <h1 style="margin:0 0 16px;font-size:20px;line-height:1.3;color:#111318;">{html.escape(clean_topic)}</h1>
  <table style="border-collapse:collapse;width:100%;margin-bottom:18px;">
    <tr><td style="padding:4px 0;color:#8a919e;font-size:12px;">Yanit adresi</td><td style="padding:4px 0 4px 12px;font-size:13px;font-weight:600;"><a href="mailto:{html.escape(clean_reply)}">{html.escape(clean_reply)}</a></td></tr>
    <tr><td style="padding:4px 0;color:#8a919e;font-size:12px;">Hesap</td><td style="padding:4px 0 4px 12px;font-size:13px;">{html.escape(acct_line)}</td></tr>
    <tr><td style="padding:4px 0;color:#8a919e;font-size:12px;">Sayfa dili</td><td style="padding:4px 0 4px 12px;font-size:13px;">{html.escape(clean_lang)}</td></tr>
    {ip_row}
  </table>
  <div style="padding:16px;border-radius:12px;background:#f8f9fb;border:1px solid #e5e7eb;font-size:14px;line-height:1.6;color:#1f2329;">{msg_html}</div>
</div>
</body></html>"""
    return send_email(to_email, subject, text_content, html_content, reply_to=clean_reply)
