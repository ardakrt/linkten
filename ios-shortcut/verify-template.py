"""Structural checks and a mocked interpreter of the actual compiled plist.

These tests are not an iOS runtime or physical iPhone installation test.
No production requests or real credentials are used.
"""
from pathlib import Path
import json
import os
import plistlib
import re
import base64

ROOT = Path(__file__).resolve().parent
WORKFLOW = plistlib.loads(next(ROOT.glob('*_unsigned.shortcut')).read_bytes())
ACTIONS = WORKFLOW['WFWorkflowActions']
PREFIX = 'is.workflow.actions.'
BASE = os.environ.get('LINKTEN_BASE_URL', 'https://linkten.app/api/shortcut').rstrip('/')
TOKEN = 'akis_' + 'A' * 43  # Synthetic local test value, never a real key.
JOB = 'a' * 32
VIDEO = 'https://youtu.be/jNQXAC9IVRw'

class Halt(Exception):
    pass

class IOSNull:
    """Conservative iOS JSON-null behavior: a present object, empty display.

    Real-device evidence: complete/error:null triggered the old has-value alert.
    """
    def __bool__(self): return True
    def __str__(self): return ''

class Runner:
    def __init__(self, statuses=('queued', 'downloading', 'complete'), key=TOKEN,
                 shared=VIDEO, create=None, native_error=False, photo_error=False, entered_key='', save_empty=False, invalid_image=False, photo_api_error=False, choice='En yüksek kalite', download_error=False, menu_selections=None, oversized=False, retry_error=False):
        self.outputs = {}; self.variables = {}; self.requests = []
        self.alerts = []; self.events = []; self.delays = 0
        self.statuses = list(statuses); self.key = key; self.shared = shared
        self.create = {'id': JOB} if create is None else create
        self.native_error = native_error; self.photo_error = photo_error
        self.entered_key = entered_key; self.prompts = 0
        self.save_empty = save_empty
        self.invalid_image = invalid_image
        self.photo_api_error = photo_api_error
        self.choice=choice;self.menus=0;self.download_error=download_error;self.download_posts=[]
        self.menu_selections=list(menu_selections or []);self.last_choice=choice
        self.oversized=oversized;self.retry_error=retry_error;self.retry_posts=0;self.stage_notifications=[]
        self.encodes = 0
        self.ends = {}; stack = []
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
        serial = obj.get('WFSerializationType')
        if serial == 'WFTextTokenString':
            v = obj['Value']; text = v.get('string', '')
            for span, attachment in sorted(v.get('attachmentsByRange', {}).items(),
                                           key=lambda kv: int(re.search(r'\d+', kv[0])[0]), reverse=True):
                offset = int(re.search(r'\d+', span)[0])
                replacement = self.value(attachment)
                text = text[:offset] + str(replacement if replacement is not None else '') + text[offset+1:]
            return text
        if serial == 'WFTextTokenAttachment':
            return self.value(obj['Value'])
        if serial == 'WFNumberSubstitutableState':
            return obj['Value']
        if serial == 'WFDictionaryFieldValue':
            return {self.value(x['WFKey']): self.value(x['WFValue'])
                    for x in obj['Value']['WFDictionaryFieldValueItems']}
        if obj.get('Type') == 'ActionOutput':
            return self.outputs[obj['OutputUUID']]
        if obj.get('Type') == 'ExtensionInput':
            return self.shared
        if obj.get('Type') == 'Variable':
            return self.variables.get(obj['VariableName'], '')
        raise AssertionError(('Unhandled token', obj))

    def run(self, begin=0, end=None):
        end = len(ACTIONS) if end is None else end
        i = begin
        while i < end:
            a = ACTIONS[i]; name = a['WFWorkflowActionIdentifier'].removeprefix(PREFIX)
            p = a.get('WFWorkflowActionParameters', {}); out = None
            get = lambda k, default='': self.value(p.get(k, default))
            if name == 'conditional':
                value = get('WFInput'); code = p['WFCondition']
                cond = {100: bool(value), 101: not bool(value),
                        4: value == get('WFConditionalActionString'),
                        5: value != get('WFConditionalActionString')}[code]
                if cond: self.run(i+1, self.ends[i])
                i = self.ends[i]+1; continue
            if name == 'repeat.count':
                for n in range(int(get('WFRepeatCount'))):
                    self.variables['Repeat Index'] = n+1
                    self.run(i+1, self.ends[i])
                i = self.ends[i]+1; continue
            if name == 'repeat.each':
                for item in get('WFInput'):
                    self.variables['Repeat Item'] = item
                    self.run(i+1,self.ends[i])
                i = self.ends[i]+1; continue
            if name == 'gettext': out = self.key if i == 0 else get('WFTextActionText')
            elif name == 'number': out = get('WFNumberActionNumber')
            elif name == 'math':
                assert get('WFMathOperation') == '+'
                out = get('WFInput') + get('WFMathOperand')
            elif name == 'text.trimwhitespace': out = get('WFInput').strip()
            elif name == 'text.replace':
                out = re.sub(get('WFReplaceTextFind'), get('WFReplaceTextReplace'), get('WFInput'), flags=re.I)
            elif name == 'text.match':
                assert 'text' in p and 'WFInput' not in p
                out = re.findall(get('WFMatchTextPattern'), get('text'), flags=0 if p.get('WFMatchTextCaseSensitive', True) else re.I)
            elif name == 'ask':
                self.prompts += 1; out = self.entered_key
            elif name == 'detect.link': out = re.findall(r'https?://[^\s]+', get('WFInput'))
            elif name == 'getitemfromlist': out = get('WFInput')[0]
            elif name == 'detect.dictionary':
                out = get('WFInput'); assert isinstance(out, dict)
            elif name == 'getvalueforkey':
                out = get('WFInput').get(get('WFDictionaryKey'), '')
                if out is None: out = IOSNull()
            elif name == 'setvariable': self.variables[get('WFVariableName')] = get('WFInput')
            elif name == 'downloadurl':
                url = get('WFURL'); headers = get('WFHTTPHeaders'); method = get('WFHTTPMethod')
                assert headers['Authorization'] == 'Bearer ' + TOKEN
                assert url.startswith(BASE+'/')
                self.requests.append((method, url))
                if self.native_error: raise OSError('Simulated native networking failure')
                if method == 'POST':
                    if url == BASE+'/inspect':
                        assert get('WFJSONValues') == {'url': VIDEO, 'ios_compatible':True, 'include_photos':True,'select_quality':True}
                        out = self.create
                    else:
                        if url.endswith('/retry'):
                            assert url == BASE+'/jobs/'+JOB+'/retry'
                            assert get('WFJSONValues') == {'quality':self.last_choice}
                            self.retry_posts+=1
                            out={'error':'Retry rejected'} if self.retry_error else {'id':JOB,'ok':True,'accepted':'yes'}
                        else:
                            assert url == BASE+'/jobs/'+JOB+'/download'
                            assert get('WFJSONValues') == {'quality':self.last_choice,'quality_feedback':True}
                            self.download_posts.append(self.last_choice)
                            out = {'error':'Download rejected'} if self.download_error else {'ok':True,'accepted':'yes'}
                            if self.oversized:
                                self.oversized=False
                                out={'ok':False,'accepted':'no','error':'Too large','suggested_choices':['720p · ≈ 20 MB']}
                elif url.endswith('/file') or url.endswith('/file?encoding=base64'):
                    if '/items/' in url:
                        assert re.fullmatch(re.escape(BASE+'/jobs/'+JOB)+r'/items/[0-9]+/file\?encoding=base64',url)
                        out = {'error':'Photo unavailable'} if self.photo_api_error else {'content_base64':base64.b64encode(b'MOCK JPEG').decode(),'filename':'AKIS-1.jpg','mime_type':'image/jpeg'}
                    else:
                        assert url == BASE+'/jobs/'+JOB+'/file'
                        out = b'MOCK MP4'
                else:
                    assert url == BASE+'/jobs/'+JOB
                    status = self.statuses.pop(0) if len(self.statuses)>1 else self.statuses[0]
                    out = status if isinstance(status, dict) else {'status': status, 'menu_choices':['En yüksek kalite','1080p','720p'] if status=='ready' else []}
            elif name == 'choosefromlist':
                self.menus += 1
                assert not p.get('WFChooseFromListActionSelectMultiple',False)
                selection=self.menu_selections.pop(0) if self.menu_selections else self.choice
                assert not selection or selection in get('WFInput'), (selection,get('WFInput'))
                self.last_choice=selection;out=selection
            elif name == 'encodemedia':
                assert get('WFMedia') == b'MOCK MP4'
                self.encodes += 1
                out = b'MOCK MEDIA ASSET'
            elif name == 'base64encode':
                assert get('WFEncodeMode') == 'Decode'
                out = base64.b64decode(get('WFInput'),validate=True)
            elif name == 'setitemname':
                if get('WFInput') == b'MOCK MP4':
                    assert get('WFName') == 'AKIS-'+JOB+'.mp4'
                    out = ('named-mp4', get('WFInput'))
                else:
                    assert get('WFInput') == b'MOCK JPEG' and re.fullmatch('AKIS-'+JOB+r'-[0-9]+\.jpg',get('WFName'))
                    out = ('named-jpeg', get('WFInput'))
            elif name == 'detect.images':
                assert get('WFInput') == ('named-jpeg', b'MOCK JPEG')
                out = [] if self.invalid_image else [b'MOCK DECODED IMAGE']
            elif name == 'count':
                assert isinstance(get('Input'),list)
                out = len(get('Input'))
            elif name == 'savetocameraroll':
                assert get('WFInput') in (('named-mp4', b'MOCK MP4'), [b'MOCK DECODED IMAGE'])
                if self.photo_error: raise PermissionError('Simulated Photos denial')
                self.events.append('saved')
                out = None if self.save_empty else b'MOCK SAVED PHOTO'
            elif name == 'notification':
                if p.get('WFNotificationActionSound'):
                    assert self.events and all(e=='saved' for e in self.events); self.events.append('notified')
                else:self.stage_notifications.append((get('WFNotificationActionTitle'),get('WFNotificationActionBody')))
            elif name == 'alert': self.alerts.append(get('WFAlertActionTitle'))
            elif name == 'delay': assert get('WFDelayTime') == 1; self.delays += 1
            elif name == 'exit': raise Halt()
            elif name != 'nothing': raise AssertionError(('Unhandled action', name))
            if 'UUID' in p: self.outputs[p['UUID']] = out
            i += 1

def execute(**kwargs):
    runner = Runner(**kwargs)
    try: runner.run()
    except Halt: pass
    return runner

assert 'ActionExtension' in WORKFLOW['WFWorkflowTypes']
assert not WORKFLOW.get('WFWorkflowImportQuestions'), 'v3 must not open an import questionnaire'
assert ACTIONS[0]['WFWorkflowActionParameters']['WFTextActionText'] == ''
# Regression: these field names come from exported Apple workflows, not our
# compiler or interpreter. The v1 builder incorrectly renamed text to WFInput.
def check_match_schema(actions):
    for a in actions:
        if a['WFWorkflowActionIdentifier'] == PREFIX+'text.match':
            p = a['WFWorkflowActionParameters']
            assert 'text' in p and 'WFInput' not in p, 'Match Text must use lowercase text'
check_match_schema(ACTIONS)
import copy
broken = copy.deepcopy(ACTIONS)
first_match = next(a for a in broken if a['WFWorkflowActionIdentifier'] == PREFIX+'text.match')
params = first_match['WFWorkflowActionParameters']
params['WFInput'] = params.pop('text')
try:
    check_match_schema(broken)
except AssertionError:
    pass
else:
    raise AssertionError('Regression check did not reject v1 defect')
groups = [a['WFWorkflowActionParameters']['GroupingIdentifier'] for a in ACTIONS
          if a.get('WFWorkflowActionParameters', {}).get('WFControlFlowMode') == 0]
assert len(set(groups)) == len(groups)
assert sum(a['WFWorkflowActionIdentifier'] == PREFIX+'downloadurl' for a in ACTIONS) == 7
assert not any('openurl' in a['WFWorkflowActionIdentifier'] or 'runworkflow' in a['WFWorkflowActionIdentifier'] for a in ACTIONS)
assert not any(a['WFWorkflowActionIdentifier'] == PREFIX+'repeat.each' for a in ACTIONS), 'No localized Repeat Item dependency'
# Photo saving must consume a decoded image, never raw HTTP output. Inspect
# the emitted references independently of the interpreter's sentinel values.
image_action = next(a for a in ACTIONS if a['WFWorkflowActionIdentifier'] == PREFIX+'detect.images')
image_params = image_action['WFWorkflowActionParameters']
named_uuid = image_params['WFInput']['Value']['OutputUUID']
named = next(a for a in ACTIONS if a.get('WFWorkflowActionParameters',{}).get('UUID') == named_uuid)
assert named['WFWorkflowActionIdentifier'] == PREFIX+'setitemname'
decoded_uuid = named['WFWorkflowActionParameters']['WFInput']['Value']['OutputUUID']
decoded = next(a for a in ACTIONS if a.get('WFWorkflowActionParameters',{}).get('UUID') == decoded_uuid)
assert decoded['WFWorkflowActionIdentifier'] == PREFIX+'base64encode'
assert decoded['WFWorkflowActionParameters']['WFEncodeMode'] == 'Decode'
photo_save = next(a for a in ACTIONS if a['WFWorkflowActionIdentifier'] == PREFIX+'savetocameraroll')
assert photo_save['WFWorkflowActionParameters']['WFInput']['Value']['OutputUUID'] == image_params['UUID']
assert not any(a['WFWorkflowActionIdentifier'] == PREFIX+'encodemedia' for a in ACTIONS)
video_save = [a for a in ACTIONS if a['WFWorkflowActionIdentifier'] == PREFIX+'savetocameraroll'][-1]
video_named_uuid = video_save['WFWorkflowActionParameters']['WFInput']['Value']['OutputUUID']
video_named = next(a for a in ACTIONS if a.get('WFWorkflowActionParameters',{}).get('UUID') == video_named_uuid)
assert video_named['WFWorkflowActionIdentifier'] == PREFIX+'setitemname'
video_download_uuid = video_named['WFWorkflowActionParameters']['WFInput']['Value']['OutputUUID']
video_download = next(a for a in ACTIONS if a.get('WFWorkflowActionParameters',{}).get('UUID') == video_download_uuid)
assert video_download['WFWorkflowActionIdentifier'] == PREFIX+'downloadurl'

passed = []
for name, kwargs, expected in [
    ('single photo bypasses video encoding', {'statuses':({'status':'complete','media_type':'image','items':[{'index':0}],'image_count':1},)}, ['saved','notified']),
    ('photo album saves every image in order', {'statuses':({'status':'complete','media_type':'image','items':[{'index':0},{'index':1}],'image_count':2},)}, ['saved','saved','notified']),
    ('missing item dictionaries cannot produce empty file index', {'statuses':({'status':'complete','media_type':'image','items':[{},{}],'image_count':2},)}, ['saved','saved','notified']),
    ('maximum photo album uses all twenty explicit indices', {'statuses':({'status':'complete','media_type':'image','items':[{}]*20,'image_count':20},)}, ['saved']*20+['notified']),
    ('oversized photo list cannot save', {'statuses':({'status':'complete','media_type':'image','items':[{}]*21,'image_count':21},)}, []),
    ('empty photo list cannot report success', {'statuses':({'status':'complete','media_type':'image','items':[],'image_count':0},)}, []),
    ('empty photo save return does not imply failure', {'statuses':({'status':'complete','media_type':'image','items':[{'index':0}],'image_count':1},),'save_empty':True}, ['saved','notified']),
    ('undecodable image cannot reach Photos or success', {'statuses':({'status':'complete','media_type':'image','items':[{'index':0}],'image_count':1},),'invalid_image':True}, []),
    ('photo API JSON error cannot reach decoder or Photos', {'statuses':({'status':'complete','media_type':'image','items':[{'index':0}],'image_count':1},),'photo_api_error':True}, []),
    ('normal complete, all three authenticated endpoints', {}, ['saved', 'notified']),
    ('ready intermediate status', {'statuses': ('ready','complete')}, ['saved','notified']),
    ('selected 720p sent to authenticated download endpoint', {'statuses':('ready','downloading','complete'),'choice':'720p'}, ['saved','notified']),
    ('stale ready response cannot show a second menu', {'statuses':('ready','ready','downloading','complete')}, ['saved','notified']),
    ('cancel quality selection prevents file save', {'statuses':('ready',),'choice':''}, []),
    ('empty quality list prevents download', {'statuses':({'status':'ready','menu_choices':[]},)}, []),
    ('download API rejection prevents success', {'statuses':('ready',),'download_error':True}, []),
    ('estimated size label reaches download intact', {'statuses':({'status':'ready','menu_choices':['720p · ≈ 20 MB']},'complete'),'choice':'720p · ≈ 20 MB'}, ['saved','notified']),
    ('oversized choice offers a lower option without silent downgrade', {'statuses':('ready','complete'),'oversized':True,'menu_selections':['En yüksek kalite','720p · ≈ 20 MB']}, ['saved','notified']),
    ('transient error retries same job', {'statuses':({'status':'error','error':'Temporary failure','recovery_choices':['Tekrar dene','Vazgeç']},'downloading','complete'),'menu_selections':['Tekrar dene']}, ['saved','notified']),
    ('size failure retries with chosen lower quality', {'statuses':({'status':'error','error':'Too large','recovery_choices':['720p · ≈ 20 MB','Vazgeç']},'downloading','complete'),'menu_selections':['720p · ≈ 20 MB']}, ['saved','notified']),
    ('retry rejection cannot report success', {'statuses':({'status':'error','error':'Temporary failure','recovery_choices':['Tekrar dene','Vazgeç']},),'menu_selections':['Tekrar dene'],'retry_error':True}, []),
    ('phase notifications only on transitions', {'statuses':({'status':'downloading','stage_key':'download','stage_message':'Video indiriliyor'},{'status':'downloading','stage_key':'download','stage_message':'Video indiriliyor'},{'status':'downloading','stage_key':'iphone','stage_message':'iPhone için hazırlanıyor'},'complete')}, ['saved','notified']),
    ('real device regression: complete with JSON null error', {'statuses': ({'status':'complete','error':None},)}, ['saved','notified']),
    ('JSON null error through all active stages', {'statuses': ({'status':'queued','error':None},{'status':'downloading','error':None},{'status':'complete','error':None})}, ['saved','notified']),
    ('creation with ID and null error', {'create':{'id':JOB,'error':None}}, ['saved','notified']),
    ('actual error status with null detail still reports failure', {'statuses':({'status':'error','error':None},)}, []),
    ('empty native save return does not imply failure', {'save_empty':True}, ['saved','notified']),
    ('Bearer prefix and whitespace normalized', {'key': '  Bearer '+TOKEN+'  '}, ['saved','notified']),
    ('skipped setup asks for key and continues', {'key':'', 'entered_key':TOKEN}, ['saved','notified']),
    ('creation JSON error', {'create': {'error': 'Denied'}}, []),
    ('missing job ID', {'create': {}}, []),
    ('job error', {'statuses': ({'status':'error','error':'Failed'},)}, []),
    ('cancelled job', {'statuses': ('cancelled',)}, []),
    ('missing status', {'statuses': ({},)}, []),
    ('bounded polling timeout', {'statuses': ('downloading',)}, []),
    ('empty personal key', {'key': ''}, []),
    ('missing shared URL', {'shared': ''}, []),
    ('unsupported URL', {'shared': 'https://example.org/video'} , []),
]:
    r = execute(**kwargs)
    assert r.events == expected, name
    if not expected and name != 'cancel quality selection prevents file save': assert r.alerts, name
    if name == 'stale ready response cannot show a second menu':assert r.menus==1 and len(r.download_posts)==1
    if name == 'selected 720p sent to authenticated download endpoint':assert r.download_posts==['720p']
    if name in ('transient error retries same job','size failure retries with chosen lower quality'):assert r.retry_posts==1
    if name == 'oversized choice offers a lower option without silent downgrade':assert r.menus==2 and r.download_posts==['En yüksek kalite','720p · ≈ 20 MB']
    assert not r.stage_notifications, name
    if 'notified' in expected:assert not r.alerts, name
    if name in ('single photo bypasses video encoding','photo album saves every image in order'):assert r.menus==0 and not r.download_posts
    if name == 'bounded polling timeout':
        assert len(r.requests) == 601 and r.delays == 600
    if name in ('empty personal key','missing shared URL','unsupported URL'): assert not r.requests
    if name == 'skipped setup asks for key and continues': assert r.prompts == 1
    if name == 'normal complete, all three authenticated endpoints': assert r.prompts == 0
    assert r.encodes == 0
    photo_urls=[url for method,url in r.requests if '/items/' in url]
    if photo_urls:
        assert photo_urls == [BASE+'/jobs/'+JOB+'/items/'+str(i)+'/file?encoding=base64' for i in range(len(photo_urls))], name
    passed.append(name)
for name, kwargs, exception in [
    ('native network failure prevents save and success', {'native_error':True}, OSError),
    ('Photos denial prevents success notification', {'photo_error':True}, PermissionError),
    ('photo branch Photos denial prevents success notification', {'photo_error':True,'statuses':({'status':'complete','media_type':'image','items':[{'index':0}],'image_count':1},)}, PermissionError),
]:
    r = Runner(**kwargs)
    try: r.run()
    except exception: pass
    else: raise AssertionError(name)
    assert r.events == []
    passed.append(name)
report = {'structural_checks': 'PASS', 'actions':len(ACTIONS), 'control_flow_groups':len(groups),
          'mocked_workflow_scenarios':passed, 'physical_iphone_tested':False,
          'note':'Interpreter checks the compiled plist logic; does not emulate Apple Shortcuts runtime.'}
(ROOT/'verification.json').write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
print('PASS: structural checks and',len(passed),'compiled-workflow scenarios; no physical iOS runtime test.')

