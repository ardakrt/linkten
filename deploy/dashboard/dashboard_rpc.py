"""Bounded, local-only protocol for a fixed set of JellyPanel admin operations."""
import json
import socket

SOCKET='/run/jellypanel-admin/admin.sock'
MAX_RESPONSE=8*1024*1024

def call(operation, *args, **kwargs):
    body=json.dumps(dict(operation=operation,args=args,kwargs=kwargs)).encode()
    if len(body)>32768:raise ValueError('İstek çok büyük.')
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as client:
        client.settimeout(50)
        client.connect(SOCKET)
        client.sendall(body+b'\n')
        stream=client.makefile('rb')
        response=stream.readline(MAX_RESPONSE+1)
        if len(response)>MAX_RESPONSE:raise ValueError('Yanıt çok büyük.')
        result=json.loads(response)
    if result.get('error'):raise ValueError(result['error'])
    return result.get('result')
