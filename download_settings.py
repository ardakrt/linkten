"""Validate custom download names independently of shell syntax."""
import re


def settings(payload, duration=None):
    name = payload.get('download_name', '')
    if not isinstance(name, str) or len(name) > 100:
        raise ValueError('Dosya adı en fazla 100 karakter olabilir.')
    name = name.strip().rstrip('.')
    if re.search(r'[<>:"/\\|?*\x00-\x1f\x7f]', name) or re.fullmatch(r'(?i:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?', name):
        raise ValueError('Dosya adında özel işaret veya ayrılmış sistem adı kullanma.')
    result = dict(download_name=name)
    if payload.get('watermark') is True:
        result['watermark'] = True
    return result
