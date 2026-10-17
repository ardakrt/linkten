"""Add monochrome platform marks without replacing unrelated page changes."""
from pathlib import Path
import re
import shutil
import sys
import time

root = Path(sys.argv[1] if len(sys.argv) > 1 else 'static')
marks = {
    'YouTube': '<path d="M23.5 6.2a3 3 0 0 0-2.1-2.1C19.5 3.6 12 3.6 12 3.6s-7.5 0-9.4.5A3 3 0 0 0 .5 6.2 31 31 0 0 0 0 12a31 31 0 0 0 .5 5.8 3 3 0 0 0 2.1 2.1c1.9.5 9.4.5 9.4.5s7.5 0 9.4-.5a3 3 0 0 0 2.1-2.1A31 31 0 0 0 24 12a31 31 0 0 0-.5-5.8ZM9.6 15.6V8.4l6.3 3.6Z"/>',
    'X': '<path d="M18.9 2H22l-6.8 7.8L23.2 22H17l-4.9-7.4L5.6 22H2.4l8.2-9.4L.8 2h6.4l4.5 6.8ZM17.8 20h1.7L6.2 3.9H4.4Z"/>',
    'TikTok': '<path d="M16.6 1c.4 3.2 2.2 5.1 5.4 5.3v4.1a10 10 0 0 1-5.3-1.6v7.7a7.5 7.5 0 1 1-6.4-7.4v4.2a3.4 3.4 0 1 0 2.3 3.2V1Z"/>',
    'Instagram': '<g fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="3" width="18" height="18" rx="5"/><circle cx="12" cy="12" r="4"/></g><circle cx="17.5" cy="6.5" r="1.2"/>',
}
items = ''.join(
    '<span><svg class="platform-logo" viewBox="0 0 24 24" width="16" height="16" aria-hidden="true" focusable="false">'
    + mark + '</svg>' + name + '</span>' for name, mark in marks.items()
)
html = (root / 'index.html').read_text(encoding='utf-8')
pattern = r'(<div class="platforms" aria-label="Desteklenen platformlar">).*?(</div>)'
html, count = re.subn(pattern, lambda m: m[1] + items + m[2], html, count=1)
assert count == 1, 'Expected platform strip missing'
html = re.sub(r'static/style\.css\?v=[^"\s]+', 'static/style.css?v=34-logos', html)
css = (root / 'style.css').read_text(encoding='utf-8')
marker = '/* Monochrome platform logos */'
if marker not in css:
    css += '\n' + marker + '\n.platforms>span{display:inline-flex;align-items:center;gap:7px;white-space:nowrap}\n.platforms .platform-logo{display:block;flex-shrink:0;width:16px;height:16px;fill:currentColor;color:#fff}\n:root[data-theme=light] .platforms .platform-logo{color:var(--ink)}\n@media(max-width:400px){.platforms{flex-wrap:wrap;justify-content:flex-start;gap:12px 18px}.platforms>span+span:before{display:none}}\n'
sw = (root / 'sw.js').read_text(encoding='utf-8')
sw = re.sub(r"const CACHE='akis-shell-[^']+';", "const CACHE='akis-shell-v34-logos';", sw)
sw = re.sub(r'/indir/static/style\.css\?v=[^\'\s]+', '/indir/static/style.css?v=34-logos', sw)
outputs = {'index.html': html, 'style.css': css, 'sw.js': sw}
if len(sys.argv) > 2:
    backup = Path(sys.argv[2]) / ('backup-' + str(time.time_ns()))
    backup.mkdir()
    for name in outputs:
        shutil.copy2(root / name, backup / name)
    print('Backup:', backup)
for name, content in outputs.items():
    target = root / name
    temporary = root / (name + '.platform-update')
    shutil.copy2(target, temporary)
    temporary.write_text(content, encoding='utf-8')
    temporary.replace(target)
print('Updated platform logos, stylesheet URL and shell cache')
