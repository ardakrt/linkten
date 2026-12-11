"""Standalone legal & support pages (Privacy Policy, Terms of Service, Support) for Linkten."""
import html
import os
import re

from flask import Response, g, has_request_context, jsonify, redirect, request

from . import i18n, mailer, seo
from .accounts import client_ip_bucket

UPDATED = '26.11.2026'
DEFAULT_CONTACT = os.environ.get('LEGAL_CONTACT_EMAIL', 'destek@linkten.app').strip() or 'destek@linkten.app'
DEFAULT_ORIGIN = seo.PUBLIC_ORIGIN.rstrip('/')
_EMAIL_RE = re.compile(r'^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$')


def _contact():
    return os.environ.get('LEGAL_CONTACT_EMAIL', DEFAULT_CONTACT).strip() or DEFAULT_CONTACT


def _origin():
    return seo.PUBLIC_ORIGIN.rstrip('/')


def _toc_items(items):
    return '\n'.join(
        f'          <a class="legal-toc-link" href="#{html.escape(sec_id)}">{html.escape(short_label)}</a>'
        for sec_id, short_label in items
    )


def _summary_cards(cards):
    return '\n'.join(
        f"""      <article class="legal-highlight">
        <strong>{html.escape(heading)}</strong>
        <p>{html.escape(body)}</p>
      </article>"""
        for heading, body in cards
    )


def _section_cards(sections):
    return '\n'.join(
        f"""      <section id="{html.escape(sec_id)}" class="glass legal-card legal-section" aria-labelledby="{html.escape(sec_id)}-title">
        <h2 id="{html.escape(sec_id)}-title">{html.escape(title)}</h2>
        {body}
      </section>"""
        for sec_id, _, title, body in sections
    )


def _faq_cards(faqs, contact_escaped):
    chevron = (
        '<svg class="support-faq-chevron" viewBox="0 0 24 24" width="18" height="18" aria-hidden="true">'
        '<path d="m6 9 6 6 6-6"/></svg>'
    )
    items = []
    for idx, (question, answer_html) in enumerate(faqs, 1):
        body = answer_html.replace('{contact}', contact_escaped)
        items.append(
            f"""          <details class="support-faq-item" id="sss-{idx}">
            <summary class="support-faq-q"><span>{html.escape(question)}</span>{chevron}</summary>
            <div class="support-faq-body legal-section-body">{body}</div>
          </details>"""
        )
    return '\n'.join(items)


def _shell(
    title,
    lead,
    summary_cards,
    toc_links,
    sections_html,
    footer_note,
    *,
    lang='tr',
    active_slug='gizlilik',
    kicker_override=None,
    og_desc_override=None,
    toc_action_href='ayarlar#guvenlik',
    toc_action_label=None,
    hero_badge_html=None,
    faqs_for_schema=None,
):
    contact = html.escape(_contact())
    loc = i18n.get_locale_section(lang, 'legal')
    meta = i18n.lang_meta(lang)
    privacy_current = ' aria-current="page"' if active_slug == 'gizlilik' else ''
    terms_current = ' aria-current="page"' if active_slug == 'kullanim-sartlari' else ''
    support_current = ' aria-current="page"' if active_slug == 'destek' else ''
    origin = _origin()
    slug = active_slug
    if active_slug == 'kullanim-sartlari':
        og_kind = 'terms'
    elif active_slug == 'destek':
        og_kind = 'support'
    else:
        og_kind = 'privacy'
    og_image = html.escape(seo.legal_og_image(og_kind, lang))
    og_url = html.escape(f'{origin}/{slug}')
    if og_desc_override is not None:
        og_desc = html.escape(og_desc_override)
    elif active_slug == 'kullanim-sartlari':
        og_desc = html.escape(loc['og_desc_terms'])
    else:
        og_desc = html.escape(loc['og_desc_privacy'])
    skip_txt = html.escape(loc['skip_txt'])
    home_aria = html.escape(loc['home_aria'])
    theme_aria = html.escape(loc['theme_aria'])
    nav_aria = html.escape(loc['nav_aria'])
    privacy_lbl = html.escape(loc['privacy_lbl'])
    terms_lbl = html.escape(loc['terms_lbl'])
    support_lbl = html.escape(loc.get('support_lbl') or 'Destek')
    back_lbl = html.escape(loc['back_lbl'])
    kicker_lbl = html.escape(kicker_override or loc['kicker_lbl'])
    updated_lbl = html.escape(loc['updated_lbl'])
    updated_date = html.escape(loc.get('updated_date') or UPDATED)
    sidebar_aria = html.escape(loc['sidebar_aria'])
    toc_title = html.escape(loc['toc_title'])
    toc_actions_html = ''
    if toc_action_href:
        toc_data = html.escape(toc_action_label or loc['toc_data'])
        toc_actions_html = f"""
        <div class="legal-toc-actions">
          <a class="quiet" href="{html.escape(toc_action_href)}">{toc_data}</a>
        </div>"""
    contact_title = html.escape(loc['contact_title'])
    contact_prefix = html.escape(loc['contact_prefix'])
    copy_note = html.escape(loc['copy_note'])
    pref = i18n.normalize_lang_choice(request.cookies.get(i18n.LANG_COOKIE)) if has_request_context() else 'auto'
    footer_lang_html = i18n.footer_lang_select_html(lang, pref)

    if hero_badge_html is None:
        hero_badge_html = f"""      <div class="legal-updated-pill">
        <span>{updated_lbl}</span>
        <strong>{updated_date}</strong>
      </div>"""

    full_title = html.escape(f'{title} · Linkten')
    explicit_lang = request.args.get('lang') if has_request_context() else None
    is_indexable = seo.is_indexable_query(request.args, allow_en=False) if has_request_context() else True
    robots_content = 'index, follow' if is_indexable else 'noindex, follow'
    canonical = seo.canonical_url_for(slug, explicit_lang)
    og_alt_block = seo.og_locale_alternates_html(lang)
    raw_og_desc = og_desc_override if og_desc_override is not None else (
        loc['og_desc_terms'] if active_slug == 'kullanim-sartlari' else loc['og_desc_privacy']
    )
    jsonld_block = seo.legal_jsonld_tag(
        slug=slug,
        title=title,
        description=raw_og_desc,
        lang=lang,
        canonical=canonical,
        faqs=faqs_for_schema,
        contact=_contact(),
    )
    raw_html = f"""<!doctype html>
<html lang="{html.escape(lang)}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="{robots_content}">
<link rel="canonical" href="{html.escape(canonical)}">
<meta name="theme-color" content="#08090b">
<title>{full_title}</title>
<meta name="description" content="{og_desc}">
<meta property="og:type" content="website">
<meta property="og:locale" content="{html.escape(meta['og_locale'])}">
{og_alt_block}
<meta property="og:site_name" content="Linkten">
<meta property="og:title" content="{full_title}">
<meta property="og:description" content="{og_desc}">
<meta property="og:url" content="{html.escape(canonical)}">
<meta property="og:image" content="{og_image}">
<meta property="og:image:secure_url" content="{og_image}">
<meta property="og:image:type" content="image/jpeg">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="{full_title}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{full_title}">
<meta name="twitter:description" content="{og_desc}">
<meta name="twitter:image" content="{og_image}">
<meta name="twitter:image:alt" content="{full_title}">
{jsonld_block}
<link rel="icon" href="/favicon.ico" sizes="48x48">
<link rel="icon" type="image/png" sizes="192x192" href="static/icon-192.png?v=2428916">
<link rel="icon" type="image/svg+xml" href="static/linkten.svg?v=1442673">
<script src="static/i18n.js?v=4631434"></script>
<script src="static/theme.js?v=6229472"></script>
<link rel="stylesheet" href="static/style.css?v=1873762">
  <link rel="stylesheet" href="static/mobile.css?v=7643309">
<script src="static/legal.js?v=8737580" defer></script>
</head>
<body class="legal-page">
<div class="ambient" aria-hidden="true"><div class="ambient-halo"></div><div class="ambient-arc"></div></div>
<a class="skip-link" href="#main">{skip_txt}</a>
<header>
  <a class="brand" href="./" aria-label="{home_aria}"><img src="static/linkten.svg?v=1442673" width="36" height="36" alt="">Linkten</a>
  <div class="header-right">
    <button class="quiet theme-toggle" type="button" data-theme-toggle aria-label="{theme_aria}" title="{theme_aria}"><svg class="icon-sun" viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.93 4.93l1.41 1.41m11.32 11.32 1.41 1.41M2 12h2m16 0h2M4.93 19.07l1.41-1.41m11.32-11.32 1.41-1.41"/></svg><svg class="icon-moon" viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8Z"/></svg></button>
    <nav class="header-actions" aria-label="{nav_aria}">
      <a class="quiet" href="gizlilik"{privacy_current}>{privacy_lbl}</a>
      <a class="quiet" href="kullanim-sartlari"{terms_current}>{terms_lbl}</a>
      <a class="quiet" href="destek"{support_current}>{support_lbl}</a>
      <a class="quiet" href="./">{back_lbl}</a>
    </nav>
  </div>
</header>
<main id="main">
  <section class="glass legal-card legal-hero" aria-labelledby="legalPageTitle">
    <div class="legal-hero-top">
      <div class="legal-hero-copy">
        <span class="legal-kicker">{kicker_lbl}</span>
        <h1 id="legalPageTitle">{html.escape(title)}</h1>
        <p class="legal-lead">{html.escape(lead)}</p>
      </div>
{hero_badge_html}
    </div>
    <div class="legal-highlights">
{_summary_cards(summary_cards)}
    </div>
  </section>

  <div class="legal-layout">
    <aside class="legal-sidebar" aria-label="{sidebar_aria}">
      <nav class="glass legal-toc" aria-label="{toc_title}">
        <p class="legal-toc-title">{toc_title}</p>
        <div class="legal-toc-links">
{_toc_items(toc_links)}
        </div>{toc_actions_html}
      </nav>
    </aside>

    <div class="legal-sections">
{sections_html}
      <aside class="glass legal-note" aria-label="{contact_title}">
        <strong>{contact_title}</strong>
        <p>{footer_note} {contact_prefix} <!--email_off--><a href="mailto:{contact}">{contact}</a><!--/email_off-->.</p>
      </aside>
    </div>
  </div>
</main>
<footer><span class="footer-brand">Linkten</span><p class="hint">{copy_note}</p><div class="footer-center"><nav class="footer-links" aria-label="{nav_aria}"><a href="./">{back_lbl}</a><a href="gizlilik"{privacy_current}>{privacy_lbl}</a><a href="kullanim-sartlari"{terms_current}>{terms_lbl}</a><a href="destek"{support_current}>{support_lbl}</a></nav>{footer_lang_html}</div></footer>
</body>
</html>"""
    return i18n.inject_html_bundle(raw_html, lang, preference=pref)


def _legal_doc_content(doc_key: str, lang: str = 'tr'):
    contact = html.escape(_contact())
    loc = i18n.get_locale_section(lang, 'legal')
    doc = loc[doc_key]
    sections = tuple(
        (sid, sl, st, body.replace('{contact}', contact))
        for sid, sl, st, body in doc['sections']
    )
    cards = tuple((h, b) for h, b in doc['cards'])
    return doc['lead'], cards, sections, doc['footer_note'].replace('{contact}', contact)


def _privacy_content(lang='tr'):
    return _legal_doc_content('privacy', lang)


def _terms_content(lang='tr'):
    return _legal_doc_content('terms', lang)


def _privacy_body(lang=None):
    lang = i18n.normalize_lang(lang) or i18n.get_request_lang()
    loc = i18n.get_locale_section(lang, 'legal')
    lead, cards, sections, footer_note = _privacy_content(lang)
    toc_links = [(sid, sl) for sid, sl, _, _ in sections]
    return _shell(
        loc['privacy_title'],
        lead,
        cards,
        toc_links,
        _section_cards(sections),
        footer_note,
        lang=lang,
        active_slug='gizlilik',
    )


def _terms_body(lang=None):
    lang = i18n.normalize_lang(lang) or i18n.get_request_lang()
    loc = i18n.get_locale_section(lang, 'legal')
    lead, cards, sections, footer_note = _terms_content(lang)
    toc_links = [(sid, sl) for sid, sl, _, _ in sections]
    return _shell(
        loc['terms_title'],
        lead,
        cards,
        toc_links,
        _section_cards(sections),
        footer_note,
        lang=lang,
        active_slug='kullanim-sartlari',
    )


def _support_body(lang=None):
    lang = i18n.normalize_lang(lang) or i18n.get_request_lang()
    loc = i18n.get_locale_section(lang, 'legal')
    sup = loc['support']
    raw_contact = _contact()
    contact = html.escape(raw_contact)
    user_part, _, domain_part = raw_contact.partition('@')

    prefill_email = ''
    if has_request_context():
        user = getattr(g, 'video_user', None)
        if isinstance(user, dict) and user.get('email'):
            prefill_email = html.escape(str(user['email']).strip())

    topic_items = sup['form_topics']
    first_topic_label = topic_items[0][1] if topic_items else ''
    topic_options = '\n'.join(
        f'                <option value="{html.escape(val)}">{html.escape(label)}</option>'
        for val, label in topic_items
    )
    check_svg = (
        '<svg class="filter-check" viewBox="0 0 24 24" width="15" height="15" aria-hidden="true">'
        '<path d="M20 6 9 17l-5-5"/></svg>'
    )
    topic_buttons = '\n'.join(
        f'                <button type="button" class="filter-option{" is-selected" if idx == 0 else ""}" '
        f'role="option" data-topic-value="{html.escape(val)}" '
        f'aria-selected="{"true" if idx == 0 else "false"}">'
        f'<span class="filter-option-content"><span class="filter-option-text">{html.escape(label)}</span></span>'
        f'{check_svg}</button>'
        for idx, (val, label) in enumerate(topic_items)
    )

    contact_desc = html.escape(sup['contact_desc'].replace('{contact}', raw_contact))
    form_desc = html.escape(sup['form_desc'].replace('{contact}', raw_contact))
    err_generic = html.escape(sup['form_err_generic'].replace('{contact}', raw_contact))

    mail_svg = (
        '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" '
        'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3 7 9 6 9-6"/></svg>'
    )
    copy_svg = (
        '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" '
        'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">'
        '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>'
    )

    sections_html = f"""      <section id="iletisim" class="glass legal-card legal-section" aria-labelledby="iletisim-title">
        <h2 id="iletisim-title">{html.escape(sup['contact_sec_title'])}</h2>
        <p class="support-section-desc">{contact_desc}</p>
        <!--email_off-->
        <div class="support-direct-box">
          <div class="support-email-row">
            <span class="support-email-address">{contact}</span>
            <div class="support-direct-actions">
              <a class="button primary support-btn" href="mailto:{contact}">{mail_svg}<span>{html.escape(sup['email_btn'])}</span></a>
              <button class="quiet support-btn" type="button" data-copy-email="{contact}" data-copy-user="{html.escape(user_part)}" data-copy-domain="{html.escape(domain_part)}" data-copy-label="{html.escape(sup['copy_btn'])}" data-copied-label="{html.escape(sup['copied_btn'])}">{copy_svg}<span data-copy-text>{html.escape(sup['copy_btn'])}</span></button>
            </div>
          </div>
          <p class="support-tip">{html.escape(sup['tip'])}</p>
        </div>
        <!--/email_off-->
      </section>

      <section id="form" class="glass legal-card legal-section" aria-labelledby="form-title">
        <h2 id="form-title">{html.escape(sup['form_sec_title'])}</h2>
        <p class="support-section-desc"><!--email_off-->{form_desc}<!--/email_off--></p>
        <form id="supportContactForm" class="support-form" novalidate data-err-email="{html.escape(sup['form_err_email'])}" data-err-msg="{html.escape(sup['form_err_msg'])}" data-err-generic="{err_generic}" data-sending="{html.escape(sup['form_sending'])}" data-sent="{html.escape(sup['form_sent'])}" data-submit-label="{html.escape(sup['form_submit'])}">
          <div class="support-form-row">
            <label class="support-field">
              <span>{html.escape(sup['form_email_lbl'])}</span>
              <input id="supportEmail" name="email" type="email" autocomplete="email" required value="{prefill_email}" placeholder="{html.escape(sup['form_email_ph'])}">
            </label>
            <div class="support-field">
              <span id="supportTopicLabel" class="support-field-label">{html.escape(sup['form_topic_lbl'])}</span>
              <div id="supportTopicControl" class="filter-select support-topic-select">
                <select id="supportTopic" name="topic" class="sr-only" tabindex="-1" aria-hidden="true">
{topic_options}
                </select>
                <button id="supportTopicTrigger" type="button" class="filter-trigger support-topic-trigger" aria-haspopup="listbox" aria-expanded="false" aria-labelledby="supportTopicLabel supportTopicText">
                  <span class="filter-trigger-content">
                    <span id="supportTopicText" class="filter-trigger-text">{html.escape(first_topic_label)}</span>
                  </span>
                  <svg class="filter-chevron" viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="m7 10 5 5 5-5"/></svg>
                </button>
                <div id="supportTopicMenu" class="filter-menu support-topic-menu" role="listbox" aria-labelledby="supportTopicLabel" hidden>
{topic_buttons}
                </div>
              </div>
            </div>
          </div>
          <label class="support-field">
            <span>{html.escape(sup['form_msg_lbl'])}</span>
            <textarea id="supportMessage" name="message" rows="4" minlength="10" maxlength="2000" required placeholder="{html.escape(sup['form_msg_ph'])}"></textarea>
          </label>
          <div class="sr-only" aria-hidden="true">
            <label>Website<input id="supportWebsite" name="website" type="text" tabindex="-1" autocomplete="off" value=""></label>
          </div>
          <div class="support-form-actions">
            <button id="supportSubmitBtn" class="button primary support-btn" type="submit">{html.escape(sup['form_submit'])}</button>
            <p id="supportFormStatus" class="support-form-status" role="status" aria-live="polite" hidden></p>
          </div>
        </form>
      </section>

      <section id="sss" class="glass legal-card legal-section" aria-labelledby="sss-title">
        <h2 id="sss-title">{html.escape(sup['faq_sec_title'])}</h2>
        <p class="support-section-desc">{html.escape(sup['faq_sec_desc'])}</p>
        <div class="support-faq-list">
{_faq_cards(sup['faqs'], contact)}
        </div>
      </section>"""

    hero_badge_html = f"""      <!--email_off--><a class="legal-updated-pill support-hero-pill" href="mailto:{contact}">
        <span>{html.escape(sup['email_btn'])}</span>
        <strong>{contact}</strong>
      </a><!--/email_off-->"""

    return _shell(
        loc.get('support_title') or 'Destek',
        sup['lead'],
        tuple((h, b) for h, b in sup['cards']),
        sup['toc_items'],
        sections_html,
        html.escape(sup['footer_note']),
        lang=lang,
        active_slug='destek',
        kicker_override=sup['kicker'],
        og_desc_override=loc.get('og_desc_support'),
        toc_action_href=None,
        hero_badge_html=hero_badge_html,
        faqs_for_schema=sup['faqs'],
    )


def register_legal(app, base, ctx=None):
    def privacy():
        resp = Response(_privacy_body(), mimetype='text/html; charset=utf-8')
        resp.vary.update(('Cookie', 'Accept-Language'))
        return resp

    def privacy_slash():
        return redirect('../gizlilik', code=301)

    def terms():
        resp = Response(_terms_body(), mimetype='text/html; charset=utf-8')
        resp.vary.update(('Cookie', 'Accept-Language'))
        return resp

    def terms_slash():
        return redirect('../kullanim-sartlari', code=301)

    def support():
        resp = Response(_support_body(), mimetype='text/html; charset=utf-8')
        resp.vary.update(('Cookie', 'Accept-Language'))
        return resp

    def support_slash():
        return redirect('../destek', code=301)

    def support_submit():
        payload = request.get_json(silent=True) or {}
        if str(payload.get('website') or '').strip():
            return jsonify(ok=True, message='Destek talebin alındı. En kısa sürede yanıt vereceğiz.')

        email = str(payload.get('email') or '').replace('\r', '').replace('\n', '').strip().lower()
        if not email or len(email) > 254 or not _EMAIL_RE.match(email):
            return jsonify(error='Geçerli bir e-posta adresi gir.'), 400

        message_text = str(payload.get('message') or '').strip()
        if len(message_text) < 10 or len(message_text) > 2000:
            return jsonify(error='Mesajın en az 10, en fazla 2000 karakter olmalı.'), 400

        req_lang = i18n.get_request_lang()
        loc = i18n.get_locale_section(req_lang, 'legal')
        topics = dict(loc['support']['form_topics'])
        topic_key = str(payload.get('topic') or 'other').strip()
        topic_label = topics.get(topic_key) or topics.get('other') or 'Destek'

        client_ip = request.remote_addr or ''
        ip_bucket = client_ip_bucket(client_ip)
        if ctx is not None and getattr(ctx, 'accounts', None) is not None:
            if (
                ctx.accounts.limited('support-ip', ip_bucket, 5, 900)
                or ctx.accounts.limited('support-email', email, 3, 900)
                or ctx.accounts.limited('support-global', 'global', 50, 3600)
            ):
                return jsonify(error='Çok fazla destek talebi gönderdin. Birkaç dakika sonra tekrar dene veya doğrudan e-posta gönder.'), 429

        user = getattr(g, 'video_user', None)
        member_id = user.get('id') if isinstance(user, dict) else None
        ok, _ = mailer.send_support_email(
            _contact(),
            email,
            topic_label,
            message_text,
            page_lang=req_lang,
            client_ip=client_ip,
            member_id=member_id,
        )
        if not ok:
            return jsonify(error='Destek e-postası şu an gönderilemedi. Lütfen destek@linkten.app adresine doğrudan yaz.'), 502

        return jsonify(ok=True, message='Destek talebin alındı. En kısa sürede yanıt vereceğiz.')

    app.add_url_rule(base + '/gizlilik', 'legal_privacy', privacy)
    app.add_url_rule(base + '/gizlilik/', 'legal_privacy_slash', privacy_slash)
    app.add_url_rule(base + '/kullanim', 'legal_terms_short', terms)
    app.add_url_rule(base + '/kullanim/', 'legal_terms_short_slash', terms_slash)
    app.add_url_rule(base + '/kullanim-sartlari', 'legal_terms', terms)
    app.add_url_rule(base + '/kullanim-sartlari/', 'legal_terms_slash', terms_slash)
    app.add_url_rule(base + '/destek', 'legal_support', support)
    app.add_url_rule(base + '/destek/', 'legal_support_slash', support_slash)
    app.add_url_rule(base + '/api/support', 'legal_support_submit', support_submit, methods=['POST'])
