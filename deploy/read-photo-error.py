import re
from pathlib import Path
text=Path('/home/opc/akis-instagram-photos/live-error.log').read_text(errors='replace')
print(re.sub(r'https?://\S+','[URL]',text)[-4000:])
