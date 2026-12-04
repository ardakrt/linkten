"""Pure-stdlib RFC 6238 TOTP and ISO/IEC 18004 QR Code matrix generator for Linkten."""

import base64
import hashlib
import hmac
import os
import secrets
import struct
import time
from urllib.parse import quote

# GF(256) tables with primitive polynomial x^8 + x^4 + x^3 + x^2 + 1 (0x11D).
_GF_EXP = [0] * 512
_GF_LOG = [0] * 256
_x = 1
for _i in range(255):
    _GF_EXP[_i] = _x
    _GF_LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _GF_EXP[_i] = _GF_EXP[_i - 255]

# ISO/IEC 18004 Version 1..12 ECC-M parameters:
# (total_codewords, ec_per_block, g1_blocks, g1_data_cw, g2_blocks, g2_data_cw, align_centers)
_QR_SPEC_M = {
    1: (26, 10, 1, 16, 0, 0, ()),
    2: (44, 16, 1, 28, 0, 0, (6, 18)),
    3: (70, 26, 1, 44, 0, 0, (6, 22)),
    4: (100, 18, 2, 32, 0, 0, (6, 26)),
    5: (134, 24, 2, 43, 0, 0, (6, 30)),
    6: (172, 16, 4, 27, 0, 0, (6, 34)),
    7: (196, 18, 4, 31, 0, 0, (6, 22, 38)),
    8: (242, 22, 2, 38, 2, 39, (6, 24, 42)),
    9: (292, 22, 3, 36, 2, 37, (6, 26, 46)),
    10: (346, 26, 4, 43, 1, 44, (6, 28, 50)),
    11: (404, 30, 1, 50, 4, 51, (6, 30, 54)),
    12: (466, 22, 6, 36, 2, 37, (6, 32, 58)),
}


def generate_secret(num_bytes=20):
    """Return a 160-bit Base32 TOTP secret without padding."""
    return base64.b32encode(secrets.token_bytes(num_bytes)).decode('ascii').rstrip('=')


def normalize_secret(secret):
    clean = ''.join(ch for ch in str(secret or '').upper() if ch in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ234567')
    if len(clean) < 16:
        raise ValueError('Geçersiz Authenticator anahtarı.')
    return clean


def format_secret(secret):
    clean = normalize_secret(secret)
    return ' '.join(clean[i:i + 4] for i in range(0, len(clean), 4))


def _decode_secret(secret):
    clean = normalize_secret(secret)
    padded = clean + '=' * (-len(clean) % 8)
    return base64.b32decode(padded, casefold=False)


def hotp_code(secret, counter, digits=6):
    """Compute an RFC 4226 HMAC-SHA1 OTP for the given integer counter."""
    key = _decode_secret(secret)
    msg = struct.pack('>Q', int(counter))
    digest = hmac.new(key, msg, hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    code_int = struct.unpack('>I', digest[offset:offset + 4])[0] & 0x7FFFFFFF
    return str(code_int % (10 ** digits)).zfill(digits)


def totp_code(secret, for_time=None, period=30, digits=6):
    """Compute an RFC 6238 TOTP code for the given Unix timestamp."""
    now = time.time() if for_time is None else float(for_time)
    return hotp_code(secret, int(now // period), digits=digits)


def verify_totp(secret, code, *, for_time=None, window=1, period=30, last_step=0):
    """Verify a 6-digit TOTP code within +/-window steps and enforce anti-replay."""
    clean_code = str(code or '').strip().replace(' ', '')
    if len(clean_code) != 6 or not clean_code.isdigit():
        raise ValueError('Authenticator kodu 6 haneli bir sayı olmalıdır.')
    now = time.time() if for_time is None else float(for_time)
    current_step = int(now // period)
    min_allowed = max(0, int(last_step or 0))
    for delta in range(-int(window), int(window) + 1):
        step = current_step + delta
        if step < 0:
            continue
        expected = hotp_code(secret, step)
        if hmac.compare_digest(expected, clean_code):
            if step <= min_allowed:
                raise ValueError('Bu Authenticator kodu daha önce kullanıldı. Yeni kodun üretilmesini bekle.')
            return True, step
    raise ValueError('Authenticator kodu hatalı veya süresi dolmuş. Lütfen tekrar dene.')


def provisioning_uri(email, secret, issuer='Linkten'):
    """Build standard otpauth:// URI compatible with Google Authenticator, Apple Passwords, etc."""
    clean_secret = normalize_secret(secret)
    label = f'{quote(issuer)}:{quote(str(email or "").strip())}'
    return f'otpauth://totp/{label}?secret={clean_secret}&issuer={quote(issuer)}&algorithm=SHA1&digits=6&period=30'


_RECOVERY_ALPHABET = 'ABCDEFGHJKLMNPQRSTUVWXYZ23456789'


def generate_recovery_codes(count=8):
    """Generate single-useXXXX-XXXX backup recovery codes using an unambiguous alphabet."""
    codes = []
    seen = set()
    while len(codes) < int(count):
        part1 = ''.join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(4))
        part2 = ''.join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(4))
        code = f'{part1}-{part2}'
        if code not in seen:
            seen.add(code)
            codes.append(code)
    return codes


def normalize_recovery_code(raw):
    clean = ''.join(ch for ch in str(raw or '').upper() if ch.isalnum())
    if len(clean) != 8 or any(ch not in _RECOVERY_ALPHABET for ch in clean):
        raise ValueError('Geçersiz kurtarma kodu biçimi (XXXX-XXXX).')
    return f'{clean[:4]}-{clean[4:]}'


_ENC_PREFIX = 'enc1:'
_RECOVERY_HMAC_PREFIX = 'hmac1:'


def _resolve_key_bytes(key_material=None):
    raw = key_material
    if raw is None:
        raw = os.environ.get('TOTP_ENCRYPTION_KEY') or os.environ.get('SESSION_SECRET') or ''
    if isinstance(raw, str):
        raw = raw.encode('utf-8')
    if not raw:
        raise RuntimeError('TOTP encryption key material is not configured.')
    return bytes(raw)


def _derive_subkey(key_material, domain):
    return hmac.new(_resolve_key_bytes(key_material), domain, hashlib.sha256).digest()


def _ctr_xor(enc_key, nonce, data):
    out = bytearray(len(data))
    offset = 0
    counter = 0
    while offset < len(data):
        block = hmac.new(enc_key, nonce + struct.pack('>I', counter), hashlib.sha256).digest()
        chunk = data[offset:offset + len(block)]
        for idx, b in enumerate(chunk):
            out[offset + idx] = b ^ block[idx]
        offset += len(chunk)
        counter += 1
    return bytes(out)


def is_encrypted_secret(stored_secret):
    return isinstance(stored_secret, str) and stored_secret.startswith(_ENC_PREFIX)


def encrypt_secret(plain_secret, *, key_material=None):
    """Encrypt a Base32 TOTP secret at rest using Encrypt-then-MAC (HMAC-SHA256 CTR + tag)."""
    clean = normalize_secret(plain_secret)
    enc_key = _derive_subkey(key_material, b'linkten-totp-enc-v1')
    mac_key = _derive_subkey(key_material, b'linkten-totp-mac-v1')
    nonce = secrets.token_bytes(16)
    ciphertext = _ctr_xor(enc_key, nonce, clean.encode('ascii'))
    tag = hmac.new(mac_key, b'enc1:' + nonce + ciphertext, hashlib.sha256).digest()
    token = base64.urlsafe_b64encode(nonce + ciphertext + tag).decode('ascii')
    return _ENC_PREFIX + token


def decrypt_secret(stored_secret, *, key_material=None):
    """Decrypt an at-rest TOTP secret; transparently accepts legacy plaintext Base32 secrets."""
    raw = str(stored_secret or '').strip()
    if not raw:
        return ''
    if not raw.startswith(_ENC_PREFIX):
        return normalize_secret(raw)
    try:
        blob = base64.urlsafe_b64decode(raw[len(_ENC_PREFIX):].encode('ascii'))
    except Exception as exc:
        raise ValueError('Authenticator anahtarı çözülemedi.') from exc
    if len(blob) < 16 + 16 + 32:
        raise ValueError('Authenticator anahtarı bozuk.')
    nonce = blob[:16]
    tag = blob[-32:]
    ciphertext = blob[16:-32]
    enc_key = _derive_subkey(key_material, b'linkten-totp-enc-v1')
    mac_key = _derive_subkey(key_material, b'linkten-totp-mac-v1')
    expected_tag = hmac.new(mac_key, b'enc1:' + nonce + ciphertext, hashlib.sha256).digest()
    if not hmac.compare_digest(tag, expected_tag):
        raise ValueError('Authenticator anahtarı doğrulanamadı.')
    plaintext = _ctr_xor(enc_key, nonce, ciphertext).decode('ascii', 'strict')
    return normalize_secret(plaintext)


def hash_recovery_code(member_id, normalized_code, *, key_material=None):
    if key_material is not None:
        mac_key = _derive_subkey(key_material, b'linkten-recovery-v2')
        digest = hmac.new(mac_key, f'{member_id}:{normalized_code}'.encode('utf-8'), hashlib.sha256).hexdigest()
        return _RECOVERY_HMAC_PREFIX + digest
    return hashlib.sha256(f'linkten-recovery-v1:{member_id}:{normalized_code}'.encode('utf-8')).hexdigest()


def verify_recovery_code_hash(stored_hash, member_id, normalized_code, *, key_material=None):
    stored = str(stored_hash or '')
    if not stored:
        return False
    if stored.startswith(_RECOVERY_HMAC_PREFIX):
        expected = hash_recovery_code(member_id, normalized_code, key_material=key_material)
        return hmac.compare_digest(stored, expected)
    legacy = hash_recovery_code(member_id, normalized_code)
    return hmac.compare_digest(stored, legacy)


def _gf_mul(x, y):
    if x == 0 or y == 0:
        return 0
    return _GF_EXP[_GF_LOG[x] + _GF_LOG[y]]


def _rs_divisor(degree):
    result = [1] + [0] * (degree - 1)
    root = 1
    for _ in range(degree):
        for j in range(degree):
            result[j] = _gf_mul(result[j], root)
            if j + 1 < degree:
                result[j] ^= result[j + 1]
        root = _gf_mul(root, 0x02)
    return result


def _rs_remainder(data, degree):
    div = _rs_divisor(degree)
    rem = [0] * degree
    for b in data:
        factor = b ^ rem[0]
        rem = rem[1:] + [0]
        for j in range(degree):
            rem[j] ^= _gf_mul(div[j], factor)
    return rem


def _format_bits(mask):
    # ECC Level M -> 0b00
    data = (0b00 << 3) | (mask & 0b111)
    rem = data
    for _ in range(10):
        rem = (rem << 1) ^ (((rem >> 9) & 1) * 0x537)
    return ((data << 10) | rem) ^ 0x5412


def _version_bits(version):
    rem = version
    for _ in range(12):
        rem = (rem << 1) ^ (((rem >> 11) & 1) * 0x1F25)
    return (version << 12) | rem


def _draw_function_patterns(version, size, align_centers):
    grid = [[False] * size for _ in range(size)]
    func = [[False] * size for _ in range(size)]

    def set_fn(x, y, dark):
        if 0 <= x < size and 0 <= y < size:
            grid[y][x] = dark
            func[y][x] = True

    def draw_finder(cx, cy):
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                dist = max(abs(dx), abs(dy))
                set_fn(cx + dx, cy + dy, dist != 2 and dist != 4)

    draw_finder(3, 3)
    draw_finder(size - 4, 3)
    draw_finder(3, size - 4)

    # Alignment patterns
    for i, cy in enumerate(align_centers):
        for j, cx in enumerate(align_centers):
            if (i == 0 and j == 0) or (i == 0 and j == len(align_centers) - 1) or (i == len(align_centers) - 1 and j == 0):
                continue
            for dy in range(-2, 3):
                for dx in range(-2, 3):
                    set_fn(cx + dx, cy + dy, max(abs(dx), abs(dy)) != 1)

    # Timing patterns
    for i in range(size):
        if not func[6][i]:
            set_fn(i, 6, i % 2 == 0)
        if not func[i][6]:
            set_fn(6, i, i % 2 == 0)

    # Format reserves + dark module
    for i in range(9):
        if i != 6:
            set_fn(8, i, False)
            set_fn(i, 8, False)
    for i in range(8):
        set_fn(size - 1 - i, 8, False)
        set_fn(8, size - 1 - i, False)
    set_fn(8, size - 8, True)

    # Version info (>= 7)
    if version >= 7:
        bits = _version_bits(version)
        for i in range(18):
            bit = bool((bits >> i) & 1)
            a = size - 11 + (i % 3)
            b = i // 3
            set_fn(a, b, bit)
            set_fn(b, a, bit)

    return grid, func


def _apply_format(grid, size, mask):
    bits = _format_bits(mask)
    for i in range(6):
        bit = bool((bits >> i) & 1)
        grid[i][8] = bit
    grid[7][8] = bool((bits >> 6) & 1)
    grid[8][8] = bool((bits >> 7) & 1)
    grid[8][7] = bool((bits >> 8) & 1)
    for i in range(9, 15):
        grid[8][14 - i] = bool((bits >> i) & 1)

    for i in range(8):
        grid[8][size - 1 - i] = bool((bits >> i) & 1)
    for i in range(8, 15):
        grid[size - 15 + i][8] = bool((bits >> i) & 1)


def _penalty_score(grid, size):
    score = 0
    # Rule 1: adjacent runs >= 5
    for y in range(size):
        run_color = False
        run_len = 0
        for x in range(size):
            c = grid[y][x]
            if x == 0 or c != run_color:
                run_color = c
                run_len = 1
            else:
                run_len += 1
                if run_len == 5:
                    score += 3
                elif run_len > 5:
                    score += 1
    for x in range(size):
        run_color = False
        run_len = 0
        for y in range(size):
            c = grid[y][x]
            if y == 0 or c != run_color:
                run_color = c
                run_len = 1
            else:
                run_len += 1
                if run_len == 5:
                    score += 3
                elif run_len > 5:
                    score += 1
    # Rule 2: 2x2 blocks
    for y in range(size - 1):
        for x in range(size - 1):
            c = grid[y][x]
            if grid[y][x + 1] == c and grid[y + 1][x] == c and grid[y + 1][x + 1] == c:
                score += 3
    # Rule 3: finder-like 1:1:3:1:1 patterns
    pat1 = (True, False, True, True, True, False, True, False, False, False, False)
    pat2 = (False, False, False, False, True, False, True, True, True, False, True)
    for y in range(size):
        row = grid[y]
        for x in range(size - 10):
            seg = tuple(row[x:x + 11])
            if seg == pat1 or seg == pat2:
                score += 40
    for x in range(size):
        for y in range(size - 10):
            seg = tuple(grid[y + k][x] for k in range(11))
            if seg == pat1 or seg == pat2:
                score += 40
    # Rule 4: dark ratio balance
    dark = sum(1 for y in range(size) for x in range(size) if grid[y][x])
    total = size * size
    k = abs(dark * 20 - total * 10) // total
    score += k * 10
    return score


def qr_matrix(text):
    """Encode UTF-8 text as an ISO/IEC 18004 QR Code (ECC-M, byte mode) matrix of '0'/'1' rows."""
    raw = str(text or '').encode('utf-8')
    chosen = None
    for ver in range(1, 13):
        spec = _QR_SPEC_M[ver]
        _, _, g1_b, g1_d, g2_b, g2_d, _ = spec
        cap_cw = g1_b * g1_d + g2_b * g2_d
        char_bits = 8 if ver <= 9 else 16
        # Byte mode indicator (4) + char count + payload bytes
        needed_bits = 4 + char_bits + len(raw) * 8
        if needed_bits <= cap_cw * 8:
            chosen = (ver, spec, cap_cw, char_bits)
            break
    if chosen is None:
        raise ValueError('QR kodu için metin çok uzun.')

    ver, spec, cap_cw, char_bits = chosen
    total_cw, ec_cw, g1_b, g1_d, g2_b, g2_d, align = spec

    # Build bit stream
    bits = []
    def push(val, width):
        for shift in range(width - 1, -1, -1):
            bits.append((val >> shift) & 1)

    push(0b0100, 4)  # Byte mode
    push(len(raw), char_bits)
    for b in raw:
        push(b, 8)
    cap_bits = cap_cw * 8
    term = min(4, cap_bits - len(bits))
    push(0, term)
    while len(bits) % 8 != 0:
        bits.append(0)
    data_cw = []
    for i in range(0, len(bits), 8):
        val = 0
        for b in bits[i:i + 8]:
            val = (val << 1) | b
        data_cw.append(val)
    pad_toggle = True
    while len(data_cw) < cap_cw:
        data_cw.append(0xEC if pad_toggle else 0x11)
        pad_toggle = not pad_toggle

    # Split into blocks and compute Reed-Solomon EC codewords
    blocks_data = []
    blocks_ec = []
    pos = 0
    for count, length in ((g1_b, g1_d), (g2_b, g2_d)):
        for _ in range(count):
            blk = data_cw[pos:pos + length]
            pos += length
            blocks_data.append(blk)
            blocks_ec.append(_rs_remainder(blk, ec_cw))

    # Interleave codewords
    interleaved = []
    max_data = max(len(b) for b in blocks_data)
    for i in range(max_data):
        for blk in blocks_data:
            if i < len(blk):
                interleaved.append(blk[i])
    for i in range(ec_cw):
        for ec in blocks_ec:
            interleaved.append(ec[i])

    # Place codewords onto matrix
    size = 17 + 4 * ver
    base_grid, func = _draw_function_patterns(ver, size, align)

    stream_bits = []
    for cw in interleaved:
        for shift in range(7, -1, -1):
            stream_bits.append((cw >> shift) & 1)

    idx = 0
    upward = True
    x = size - 1
    while x >= 1:
        if x == 6:
            x -= 1
        y_range = range(size - 1, -1, -1) if upward else range(size)
        for y in y_range:
            for dx in (0, -1):
                col = x + dx
                if not func[y][col]:
                    bit = bool(stream_bits[idx]) if idx < len(stream_bits) else False
                    base_grid[y][col] = bit
                    idx += 1
        upward = not upward
        x -= 2

    # Choose best of 8 masks
    mask_fns = (
        lambda r, c: (r + c) % 2 == 0,
        lambda r, c: r % 2 == 0,
        lambda r, c: c % 3 == 0,
        lambda r, c: (r + c) % 3 == 0,
        lambda r, c: ((r // 2) + (c // 3)) % 2 == 0,
        lambda r, c: (r * c) % 2 + (r * c) % 3 == 0,
        lambda r, c: ((r * c) % 2 + (r * c) % 3) % 2 == 0,
        lambda r, c: ((r + c) % 2 + (r * c) % 3) % 2 == 0,
    )
    best_grid = None
    best_score = None
    for mask_idx, mfn in enumerate(mask_fns):
        cand = [row[:] for row in base_grid]
        for y in range(size):
            for x in range(size):
                if not func[y][x] and mfn(y, x):
                    cand[y][x] = not cand[y][x]
        _apply_format(cand, size, mask_idx)
        score = _penalty_score(cand, size)
        if best_score is None or score < best_score:
            best_score = score
            best_grid = cand

    return [''.join('1' if cell else '0' for cell in row) for row in best_grid]
