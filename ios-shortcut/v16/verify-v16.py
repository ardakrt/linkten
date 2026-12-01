"""Structural checks and a mocked interpreter of the actual compiled v16 plist."""
from pathlib import Path
import io
import json
import plistlib
import re
import zipfile

ROOT = Path(__file__).resolve().parent
WORKFLOW = plistlib.loads(next(ROOT.glob('*_unsigned.shortcut'), ROOT / 'workflow-v16.plist').read_bytes())
ACTIONS = WORKFLOW['WFWorkflowActions']
PREFIX = 'is.workflow.actions.'
BASE = 'https://linkten.app/api/shortcut'
TOKEN = 'akis_' + 'A' * 43
JOB = 'a' * 32
VIDEO = 'https://youtu.be/jNQXAC9IVRw'


class Halt(Exception):
    pass


class IOSNull:
    """Conservative iOS JSON-null behavior: a present object, empty display."""
    def __bool__(self):
        return True

    def __str__(self):
        return ''


class MockArchiveItem:
    def __init__(self, filename, data, display_name=None):
        self.filename = filename
        self.data = data
        self.display_name = display_name if display_name is not None else filename


def build_mock_zip(count):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', compression=zipfile.ZIP_STORED) as zf:
        for idx in range(1, count + 1):
            zf.writestr(f'LINKTEN-{idx:02d}.jpg', b'\xff\xd8\xff\xe0MOCKJPEG' + str(idx).encode())
    return buf.getvalue()


class Runner:
    def __init__(
        self,
        create=None,
        statuses=('complete',),
        download_result=None,
        key=TOKEN,
        shared=VIDEO,
        native_error=False,
        photo_error=False,
        entered_key='',
        save_empty=False,
        invalid_image_count=None,
        archive_api_error=False,
        strip_zip_ext_in_getname=False,
        choice='En yüksek kalite',
        download_error=False,
        menu_selections=None,
        oversized=False,
        retry_error=False,
        retry_result=None,
    ):
        self.outputs = {}
        self.variables = {}
        self.requests = []
        self.alerts = []
        self.events = []
        self.menu_prompts = []
        self.delays = 0
        self.statuses = list(statuses)
        self.key = key
        self.shared = shared
        self.create = (
            {
                'id': JOB,
                'status': 'ready',
                'menu_prompt': 'Örnek Video · Kalite seç',
                'menu_choices': ['En yüksek kalite', '2160p', '1440p', '1080p · Anında', '720p', 'Sadece Ses (MP3)'],
            }
            if create is None
            else create
        )
        self.download_result = download_result
        self.retry_result = retry_result
        self.native_error = native_error
        self.photo_error = photo_error
        self.entered_key = entered_key
        self.prompts = 0
        self.save_empty = save_empty
        self.invalid_image_count = invalid_image_count
        self.archive_api_error = archive_api_error
        self.strip_zip_ext_in_getname = strip_zip_ext_in_getname
        self.choice = choice
        self.menus = 0
        self.download_error = download_error
        self.download_posts = []
        self.menu_selections = list(menu_selections or [])
        self.last_choice = choice
        self.oversized = oversized
        self.retry_error = retry_error
        self.retry_posts = 0
        self.saved_files = []
        self.saved_photo_batches = []
        self.ends = {}
        stack = []
        for i, a in enumerate(ACTIONS):
            p = a.get('WFWorkflowActionParameters', {})
            if p.get('WFControlFlowMode') == 0:
                stack.append((i, p['GroupingIdentifier']))
            elif p.get('WFControlFlowMode') == 2:
                start, group = stack.pop()
                assert p['GroupingIdentifier'] == group
                self.ends[start] = i
        assert not stack

    def value(self, obj):
        if not isinstance(obj, dict):
            return obj
        if obj.get('Type') == 'Variable' and 'Variable' in obj:
            return self.value(obj['Variable'])
        if 'Value' in obj and 'WFSerializationType' not in obj:
            return self.value(obj['Value'])
        val = obj.get('Value', {})
        if isinstance(val, dict) and 'string' in val:
            if 'attachmentsByRange' not in val:
                return val['string']
            text = val['string']
            for key, att in sorted(val['attachmentsByRange'].items(), key=lambda x: -int(x[0].strip('{}').split(',')[0])):
                pos, length = [int(n) for n in key.strip('{}').split(',')]
                if att.get('Type') == 'ActionOutput':
                    rep = self.outputs.get(att['OutputUUID'], '')
                elif att.get('Type') == 'Variable':
                    rep = self.variables.get(att['VariableName'], '')
                elif att.get('Type') == 'ExtensionInput':
                    rep = self.shared
                else:
                    raise AssertionError(att)
                text = text[:pos] + str(rep) + text[pos + length:]
            return text
        if isinstance(val, dict) and val.get('Type') == 'ActionOutput':
            return self.outputs.get(val['OutputUUID'], '')
        if isinstance(val, dict) and val.get('Type') == 'Variable':
            return self.variables.get(val['VariableName'], '')
        if isinstance(val, dict) and val.get('Type') == 'ExtensionInput':
            return self.shared
        if obj.get('WFSerializationType') == 'WFDictionaryFieldValue' and val == {}:
            return {}
        if isinstance(val, dict) and 'WFDictionaryFieldValueItems' in val:
            return {
                self.value(it['WFKey']): (
                    bool(it['WFValue']['Value'])
                    if it.get('WFItemType') == 4
                    else self.value(it['WFValue'])
                )
                for it in val['WFDictionaryFieldValueItems']
            }
        raise AssertionError(('Unrecognized value', obj))

    def run(self, start=0, end=None):
        i = start
        end = len(ACTIONS) if end is None else end
        while i < end:
            action = ACTIONS[i]
            ident = action['WFWorkflowActionIdentifier']
            assert ident.startswith(PREFIX)
            name = ident[len(PREFIX):]
            p = action.get('WFWorkflowActionParameters', {})
            get = lambda k, default='': self.value(p.get(k, default))
            if name == 'conditional':
                value = get('WFInput')
                code = p['WFCondition']
                cond = {
                    100: bool(value),
                    101: not bool(value),
                    4: str(value) == str(get('WFConditionalActionString')),
                    5: str(value) != str(get('WFConditionalActionString')),
                }[code]
                if cond:
                    self.run(i + 1, self.ends[i])
                i = self.ends[i] + 1
                continue
            if name == 'repeat.count':
                for n in range(int(get('WFRepeatCount'))):
                    self.variables['Repeat Index'] = n + 1
                    self.run(i + 1, self.ends[i])
                i = self.ends[i] + 1
                continue
            if name == 'gettext':
                out = self.key if i == 0 else get('WFTextActionText')
            elif name == 'dictionary':
                out = get('WFItems') if 'WFItems' in p else {}
            elif name == 'text.trimwhitespace':
                out = get('WFInput').strip()
            elif name == 'text.replace':
                out = re.sub(get('WFReplaceTextFind'), get('WFReplaceTextReplace'), get('WFInput'), flags=re.I)
            elif name == 'text.match':
                assert 'text' in p and 'WFInput' not in p
                out = re.findall(
                    get('WFMatchTextPattern'),
                    get('text'),
                    flags=0 if p.get('WFMatchTextCaseSensitive', True) else re.I,
                )
            elif name == 'ask':
                self.prompts += 1
                out = self.entered_key
            elif name == 'detect.link':
                out = re.findall(r'https?://[^\s]+', get('WFInput'))
            elif name == 'getitemfromlist':
                out = get('WFInput')[0]
            elif name == 'detect.dictionary':
                val = get('WFInput')
                if isinstance(val, MockArchiveItem):
                    val = json.loads(val.data.decode('utf-8'))
                out = val
                assert isinstance(out, dict), out
            elif name == 'getvalueforkey':
                out = get('WFInput').get(get('WFDictionaryKey'), '')
                if out is None:
                    out = IOSNull()
            elif name == 'setvariable':
                self.variables[get('WFVariableName')] = get('WFInput')
            elif name == 'downloadurl':
                url = get('WFURL')
                headers = get('WFHTTPHeaders')
                method = get('WFHTTPMethod')
                assert headers['Authorization'] == 'Bearer ' + TOKEN
                assert url.startswith(BASE + '/')
                self.requests.append((method, url))
                if self.native_error:
                    raise OSError('Simulated native networking failure')
                if method == 'POST':
                    if url == BASE + '/inspect':
                        payload = dict(get('WFJSONValues'))
                        assert payload.pop('client_version', None) in (16, '16'), payload
                        assert payload == {
                            'url': self.shared,
                            'ios_compatible': True,
                            'include_photos': True,
                            'select_quality': True,
                            'inline_state': True,
                        }, payload
                        out = self.create
                    elif url.endswith('/retry'):
                        assert url == BASE + '/jobs/' + JOB + '/retry'
                        payload = get('WFJSONValues')
                        assert payload == {'quality': self.last_choice, 'inline_state': True}
                        self.retry_posts += 1
                        if self.retry_error:
                            out = {'error': 'Retry rejected'}
                        elif self.retry_result is not None:
                            out = self.retry_result
                        else:
                            out = {'id': JOB, 'ok': True, 'accepted': 'yes', 'status': 'complete', 'media_type': 'video'}
                    else:
                        assert url == BASE + '/jobs/' + JOB + '/download'
                        payload = get('WFJSONValues')
                        assert payload == {'quality': self.last_choice, 'quality_feedback': True, 'inline_state': True}
                        self.download_posts.append(self.last_choice)
                        if self.download_error:
                            out = {'error': 'Download rejected'}
                        elif self.oversized:
                            self.oversized = False
                            out = {
                                'ok': False,
                                'accepted': 'no',
                                'status': 'ready',
                                'error': 'Too large',
                                'suggested_choices': ['720p · ≈ 20,0 MB'],
                            }
                        elif self.download_result is not None:
                            out = self.download_result
                        elif self.last_choice == 'Sadece Ses (MP3)':
                            out = {
                                'ok': True,
                                'accepted': 'yes',
                                'id': JOB,
                                'status': 'complete',
                                'media_type': 'audio',
                                'download_filename': 'Test Şarkı.mp3',
                            }
                        elif str(self.last_choice).startswith('Fotoğraf'):
                            out = {
                                'ok': True,
                                'accepted': 'yes',
                                'id': JOB,
                                'status': 'complete',
                                'media_type': 'image',
                                'items': [{'index': 0}, {'index': 1}, {'index': 2}],
                                'image_count': 3,
                            }
                        else:
                            out = {
                                'ok': True,
                                'accepted': 'yes',
                                'id': JOB,
                                'status': 'complete',
                                'media_type': 'video',
                            }
                elif url == BASE + '/jobs/' + JOB + '/archive':
                    if self.archive_api_error:
                        out = MockArchiveItem('archive.json', json.dumps({'error': 'Fotoğrafların süresi doldu.'}).encode(), 'archive')
                    else:
                        expected_n = len(self.variables.get('state', {}).get('items', []))
                        disp = f'LINKTEN-{JOB}' if self.strip_zip_ext_in_getname else f'LINKTEN-{JOB}.zip'
                        out = MockArchiveItem(f'LINKTEN-{JOB}.zip', build_mock_zip(expected_n), disp)
                elif url == BASE + '/jobs/' + JOB + '/file':
                    if self.variables.get('mediaType') == 'audio':
                        out = b'MOCK MP3'
                    else:
                        out = b'MOCK MP4'
                else:
                    assert url == BASE + '/jobs/' + JOB + '?v=16', url
                    status = self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0]
                    out = (
                        status
                        if isinstance(status, dict)
                        else {
                            'id': JOB,
                            'status': status,
                            'menu_choices': ['En yüksek kalite', '1080p', '720p', 'Sadece Ses (MP3)']
                            if status == 'ready'
                            else [],
                        }
                    )
            elif name == 'getitemname':
                item = get('WFInput')
                out = item.display_name if isinstance(item, MockArchiveItem) else 'file'
            elif name == 'choosefromlist':
                self.menus += 1
                self.menu_prompts.append(get('WFChooseFromListActionPrompt'))
                assert not p.get('WFChooseFromListActionSelectMultiple', False)
                selection = self.menu_selections.pop(0) if self.menu_selections else self.choice
                assert not selection or selection in get('WFInput'), (selection, get('WFInput'))
                self.last_choice = selection
                out = selection
            elif name == 'setitemname':
                inp = get('WFInput')
                nm = get('WFName')
                if isinstance(inp, MockArchiveItem):
                    assert nm == f'LINKTEN-{JOB}.zip'
                    out = ('named-zip', inp.data)
                elif inp == b'MOCK MP3':
                    assert nm.endswith('.mp3'), nm
                    out = ('named-mp3', nm, inp)
                else:
                    assert inp == b'MOCK MP4' and nm == f'LINKTEN-{JOB}.mp4'
                    out = ('named-mp4', inp)
            elif name == 'unzip':
                kind, zbytes = get('WFArchive')
                assert kind == 'named-zip'
                with zipfile.ZipFile(io.BytesIO(zbytes), 'r') as zf:
                    out = [(n, zf.read(n)) for n in zf.namelist()]
            elif name == 'detect.images':
                files = get('WFInput')
                assert isinstance(files, list) and all(n.endswith('.jpg') for n, _ in files)
                if self.invalid_image_count is not None:
                    out = [b'IMG'] * self.invalid_image_count
                else:
                    out = [data for _, data in files]
            elif name == 'count':
                assert isinstance(get('Input'), list)
                out = len(get('Input'))
            elif name == 'savetocameraroll':
                inp = get('WFInput')
                if self.photo_error:
                    raise PermissionError('Simulated Photos denial')
                if isinstance(inp, list):
                    assert all(x.startswith(b'\xff\xd8') for x in inp)
                    self.saved_photo_batches.append(len(inp))
                else:
                    assert inp == ('named-mp4', b'MOCK MP4')
                self.events.append('saved')
                out = None if self.save_empty else b'MOCK SAVED'
            elif name == 'documentpicker.save':
                inp = get('WFInput')
                assert isinstance(inp, tuple) and inp[0] == 'named-mp3'
                self.saved_files.append(inp[1])
                self.events.append('saved_file')
                out = inp
            elif name == 'notification':
                assert self.events and all(e in ('saved', 'saved_file') for e in self.events)
                self.events.append('notified')
            elif name == 'alert':
                self.alerts.append(get('WFAlertActionTitle'))
            elif name == 'delay':
                self.delays += 1
            elif name == 'exit':
                raise Halt()
            elif name != 'nothing':
                raise AssertionError(('Unhandled action', name))
            if 'UUID' in p:
                self.outputs[p['UUID']] = out
            i += 1


def execute(**kwargs):
    runner = Runner(**kwargs)
    try:
        runner.run()
    except Halt:
        pass
    return runner


assert 'ActionExtension' in WORKFLOW['WFWorkflowTypes']
assert not WORKFLOW.get('WFWorkflowImportQuestions')
assert ACTIONS[0]['WFWorkflowActionParameters']['WFTextActionText'] == ''
assert not any(a['WFWorkflowActionIdentifier'] == PREFIX + 'delay' for a in ACTIONS)
assert not any('openurl' in a['WFWorkflowActionIdentifier'] or 'runworkflow' in a['WFWorkflowActionIdentifier'] for a in ACTIONS)

# 1. Dynamic video title prompt from server + v16 inspect/download
r_title = execute(choice='1080p · Anında')
assert r_title.events == ['saved', 'notified'] and r_title.delays == 0
assert r_title.menu_prompts == ['Örnek Video · Kalite seç'], r_title.menu_prompts

# 2. Missing menu_prompt falls back cleanly to 'Kalite seç' and polling uses ?v=16
r_fallback = execute(
    create={'id': JOB, 'status': 'queued'},
    statuses=('ready', 'complete'),
    download_result={'ok': True, 'accepted': 'yes', 'id': JOB, 'status': 'downloading'},
    choice='720p',
)
assert r_fallback.events == ['saved', 'notified']
assert r_fallback.menu_prompts == ['Kalite seç'], r_fallback.menu_prompts
assert ('GET', BASE + '/jobs/' + JOB + '?v=16') in r_fallback.requests

# 3. iOS Get Name strips '.zip' from Content-Disposition AND Photo/Video menu works cleanly
r_ios_strip = execute(
    create={
        'id': JOB, 'status': 'ready',
        'menu_prompt': 'Tatil · Ne kaydedilsin?',
        'menu_choices': ['Fotoğraf (3 görsel)', 'Video · Müzikli MP4', 'Sadece Ses (MP3)'],
    },
    choice='Fotoğraf (3 görsel)',
    strip_zip_ext_in_getname=True,
)
assert r_ios_strip.events == ['saved', 'notified']
assert r_ios_strip.saved_photo_batches == [3]
assert r_ios_strip.menu_prompts == ['Tatil · Ne kaydedilsin?']

# 4. Choosing Video · Müzikli MP4, MP3, 2GB oversized fallback, retry, album20, and archive error
r_photo_vid = execute(
    create={'id': JOB, 'status': 'ready', 'menu_choices': ['Fotoğraf (3 görsel)', 'Video · Müzikli MP4', 'Sadece Ses (MP3)']},
    choice='Video · Müzikli MP4',
)
assert r_photo_vid.events == ['saved', 'notified'] and r_photo_vid.saved_photo_batches == []

r_over = execute(oversized=True, menu_selections=['En yüksek kalite', '720p · ≈ 20,0 MB'])
assert r_over.events == ['saved', 'notified'] and r_over.download_posts == ['En yüksek kalite', '720p · ≈ 20,0 MB']

r_retry = execute(
    create={'id': JOB, 'status': 'error', 'error': 'Ağ hatası', 'recovery_choices': ['Tekrar dene', 'Vazgeç']},
    choice='Tekrar dene',
)
assert r_retry.events == ['saved', 'notified'] and r_retry.retry_posts == 1

r_album20 = execute(create={'id': JOB, 'status': 'complete', 'media_type': 'image', 'items': [{}] * 20, 'image_count': 20}, strip_zip_ext_in_getname=True)
assert r_album20.events == ['saved', 'notified'] and r_album20.saved_photo_batches == [20]

r_mp3 = execute(choice='Sadece Ses (MP3)')
assert r_mp3.events == ['saved_file', 'notified'] and r_mp3.saved_files == ['Test Şarkı.mp3']

r_arch_err = execute(create={'id': JOB, 'status': 'complete', 'media_type': 'image', 'items': [{'index': 0}], 'image_count': 1}, archive_api_error=True)
assert r_arch_err.events == [] and r_arch_err.alerts == ['Linkten · Fotoğraf alınamadı']

print('PASS: all v16 structural checks, dynamic title prompts, ?v=16 polling, and media scenarios succeeded!')
