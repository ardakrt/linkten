"""Subprocess entrypoint for the isolated gallery-dl photo metadata extractor."""

import json
import logging
import sys

from akis.download_errors import DownloadError, classify_download_error
from akis.photo_extract import extract, image_metadata, mobile_post_url

__all__ = ['extract', 'image_metadata', 'mobile_post_url']

if __name__ == '__main__':
    logging.disable(logging.CRITICAL)
    try:
        print(json.dumps(extract(sys.argv[1])))
    except Exception as error:
        reason = error if isinstance(error, DownloadError) else classify_download_error(type(error).__name__ + ': ' + str(error))
        print('AKIS_ERROR ' + json.dumps(dict(code=reason.code)), file=sys.stderr)
        sys.exit(1)
