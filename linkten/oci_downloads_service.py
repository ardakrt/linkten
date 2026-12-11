"""Serve only Linkten's OCI operations on a group-restricted Unix socket."""
from datetime import datetime, timezone
import json
import math
import os
import re
import socket
from socketserver import BaseRequestHandler, ThreadingUnixStreamServer
import stat
import time
from urllib.parse import urlsplit

import oci


OBJECT_NAME = re.compile(r'akis/[0-9a-f]{32}/video\.(mp4|mp3|m4a|opus|flac)')
PAR_ID = re.compile(r'[A-Za-z0-9_+/:=.-]{1,2048}')
AUDIO_VIDEO_MIMES = {
    'mp4': 'video/mp4',
    'mp3': 'audio/mpeg',
    'm4a': 'audio/mp4',
    'opus': 'audio/ogg',
    'flac': 'audio/flac',
}


class ObjectRequests:
    def __init__(self, bucket):
        self.bucket = bucket
        no_retry = oci.retry.NoneRetryStrategy()
        signer = oci.auth.signers.InstancePrincipalsSecurityTokenSigner(
            federation_client_retry_strategy=no_retry,
        )
        config = {'region': signer.region}
        self.client = oci.object_storage.ObjectStorageClient(
            config, signer=signer, timeout=(4, 6), retry_strategy=no_retry,
        )
        self.uploader = oci.object_storage.ObjectStorageClient(
            config, signer=signer, timeout=(4, 120), retry_strategy=no_retry,
        )
        namespace = self.client.get_namespace()
        self.namespace = namespace.data
        endpoint = urlsplit(namespace.request.url)
        self.origin = f'{endpoint.scheme}://{endpoint.netloc}'

    def run(self, body, fds):
        if body.get('bucket') != self.bucket:
            raise ValueError('unexpected bucket')
        action = body['action']
        name = body['name']
        target = (self.namespace, self.bucket, name)
        if action == 'delete_link' and PAR_ID.fullmatch(name) and not fds:
            self.client.delete_preauthenticated_request(*target)
            return {}
        if not OBJECT_NAME.fullmatch(name):
            raise ValueError('unexpected object name')
        if action == 'upload' and len(fds) == 1:
            mime = AUDIO_VIDEO_MIMES[name.rsplit('.', 1)[1]]
            disposition = body['disposition']
            fd_info = os.fstat(fds[0])
            size = body['size']
            if (not stat.S_ISREG(fd_info.st_mode) or type(size) is not int or not 0 < size <= 2 * 1024**3
                    or size != fd_info.st_size or body['content_type'] != mime
                    or not isinstance(disposition, str) or not disposition.isascii()
                    or not disposition.startswith('attachment; ')
                    or '\r' in disposition or '\n' in disposition or len(disposition) > 4096):
                raise ValueError('invalid upload')
            with os.fdopen(os.dup(fds[0]), 'rb') as stream:
                stream.seek(0)
                self.uploader.put_object(*target, stream, content_length=size, content_type=mime,
                                         content_disposition=disposition, cache_control='private, no-store')
            return {}
        if fds:
            raise ValueError('unexpected file descriptor')
        if action in ('link', 'write_link'):
            expires = body['expires']
            if not isinstance(expires, (int, float)) or isinstance(expires, bool) or not math.isfinite(expires):
                raise ValueError('invalid expiry')
            now = time.time()
            max_ttl = 1800 if action == 'write_link' else 3600
            if not now < expires <= now + max_ttl:
                raise ValueError('invalid expiry')
            access_type = 'ObjectWrite' if action == 'write_link' else 'ObjectRead'
            par = self.client.create_preauthenticated_request(
                self.namespace, self.bucket,
                oci.object_storage.models.CreatePreauthenticatedRequestDetails(
                    name=name.split('/')[1], object_name=name, access_type=access_type,
                    time_expires=datetime.fromtimestamp(expires, timezone.utc),
                ),
            ).data
            if not par.access_uri.startswith('/p/'):
                raise ValueError('unexpected pre-authenticated request path')
            return {'id': par.id, 'url': self.origin + par.access_uri}
        if action == 'head_object':
            head = self.client.head_object(*target)
            hdrs = getattr(head, 'headers', None) or {}
            ci = {str(k).lower(): str(v) for k, v in hdrs.items()}
            raw_len = ci.get('content-length', '0')
            try:
                size_val = int(raw_len)
            except (TypeError, ValueError):
                size_val = 0
            return {
                'size': size_val,
                'content_type': ci.get('content-type', ''),
                'content_disposition': ci.get('content-disposition', ''),
            }
        if action == 'delete_object':
            self.client.delete_object(*target)
            return {}
        raise ValueError('invalid operation')


class Handler(BaseRequestHandler):
    def handle(self):
        fds = []
        try:
            self.request.settimeout(8)
            payload, fds, _, _ = socket.recv_fds(self.request, 8192, 1)
            if not payload.endswith(b'\n') and len(payload) < 8192:
                with self.request.makefile('rb') as stream:
                    payload += stream.readline(8192 - len(payload))
            parsed = json.loads(payload)
            if not isinstance(parsed, dict):
                raise ValueError('invalid payload')
            response = self.server.operations.run(parsed, fds)
        except Exception as error:
            response = {'error': getattr(error, 'code', type(error).__name__),
                        'status': getattr(error, 'status', None)}
        finally:
            for fd in fds:
                os.close(fd)
        try:
            self.request.sendall(json.dumps(response).encode() + b'\n')
        except OSError:
            pass


if __name__ == '__main__':
    path = '/run/akis-oci-downloads/oci.sock'
    operations = ObjectRequests(os.environ['AKIS_OCI_BUCKET'])
    if os.path.exists(path):
        os.unlink(path)
    with ThreadingUnixStreamServer(path, Handler) as server:
        os.chmod(path, 0o660)
        server.operations = operations
        server.serve_forever()
