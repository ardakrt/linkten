"""Sign only the empty-key template and verify the returned AEA payload.

Requires python-aea (and its cryptography dependency). No AKIS token is used.
The remote signer receives the template; never run on a configured shortcut.
"""
import base64
import hashlib
import json
from pathlib import Path
import plistlib
import secrets
import struct
import sys
import urllib.request

HOME = Path(__file__).resolve().parent
ROOT = Path(sys.argv[1]).resolve() if len(sys.argv)>1 else HOME
NAME = sys.argv[2] if len(sys.argv)>2 else 'AKIŞ ile İndir'
deps = HOME.parent / 'artifacts/shortcut-decode-deps'
if deps.exists():
    sys.path.insert(0, str(deps))
import aea
from cryptography import x509
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

source = next(ROOT.glob('*_unsigned.shortcut'))
data = source.read_bytes()
workflow = plistlib.loads(data)
if ROOT == HOME:
    assert workflow['WFWorkflowActions'][0]['WFWorkflowActionParameters']['WFTextActionText'] == ''
assert not workflow.get('WFWorkflowImportQuestions'), 'v3 must have no installation questions'
boundary = 'akis' + secrets.token_hex(12)
body = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{NAME}.shortcut"\r\nContent-Type: application/octet-stream\r\n\r\n').encode() + data + (f'\r\n--{boundary}--\r\n').encode()
provider = 'https://sign.shortcuty.app/api/v1/sign?response=json'
request = urllib.request.Request(provider, data=body, headers={
    'Content-Type': 'multipart/form-data; boundary=' + boundary,
    'User-Agent': 'AKIS-shortcut-builder/1.0',
})
with urllib.request.urlopen(request, timeout=55) as response:
    result = json.load(response)
assert result['success']
signed = base64.b64decode(result['file'].pop('content_base64'))
assert result['file']['input_sha256'] == hashlib.sha256(data).hexdigest()
assert result['file']['signed_sha256'] == hashlib.sha256(signed).hexdigest()
assert signed[:4] == b'AEA1'
metadata_size = struct.unpack('<I', signed[8:12])[0]
metadata = plistlib.loads(signed[12:12+metadata_size])
cert = x509.load_der_x509_certificate(metadata['SigningCertificateChain'][0])
public_key = cert.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
decoded = aea.decode(signed, signature_pub=public_key)
marker = decoded.index(b'bplist00')
returned = plistlib.loads(decoded[marker:])
differences = {k: {'before': workflow.get(k), 'after': returned.get(k)}
               for k in workflow.keys() | returned.keys() if workflow.get(k) != returned.get(k)}
# Apple's signer refreshes the editor version and omits the empty trigger list.
assert set(differences) <= {'WFWorkflowClientVersion', 'WFWorkflowTriggers', 'WFWorkflowName', 'WFWorkflowImportQuestions'}, differences.keys()
assert not returned.get('WFWorkflowImportQuestions'), 'Signer inserted setup questions'
assert returned.get('WFWorkflowName') in (None, NAME), 'Unexpected renamed workflow'
assert returned.get('WFWorkflowTriggers') in (None, [])
assert returned['WFWorkflowActions'] == workflow['WFWorkflowActions']
target = ROOT / (NAME+'.shortcut')
target.write_bytes(signed)
result.update(provider=provider, workflow_actions_match_source=True,
              metadata_normalization=differences,
              embedded_key_signature_verified=True,
              apple_trust_chain_verified=False, physical_iphone_tested=False,
              certificate_subject=cert.subject.rfc4514_string(),
              certificate_issuer=cert.issuer.rfc4514_string())
(ROOT / 'signing-receipt.json').write_text(json.dumps(result, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
print('PASS: signed AEA signature verified with embedded public key; workflow actions match empty-key source (signer metadata normalized).')
print('SHA256:', hashlib.sha256(signed).hexdigest())
print('This does not verify Apple trust policy or installation on a physical iPhone.')
