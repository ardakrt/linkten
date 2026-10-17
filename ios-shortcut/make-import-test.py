"""One-action import probe: no setup, API, credentials, Photos or permissions."""
from pathlib import Path
import plistlib

root = Path(__file__).resolve().parent
template = plistlib.loads(next(root.glob('*_unsigned.shortcut')).read_bytes())
workflow = dict(template)
workflow.pop('WFWorkflowName',None)
workflow.update(WFWorkflowTypes=[], WFWorkflowInputContentItemClasses=[],
    WFWorkflowHasShortcutInputVariables=False,
    WFWorkflowActions=[{
        'WFWorkflowActionIdentifier':'is.workflow.actions.alert',
        'WFWorkflowActionParameters':{
            'WFAlertActionTitle':'AKIŞ kurulum testi',
            'WFAlertActionMessage':'Bu test kestirmesi eklendi ve çalıştı. API isteği yapılmadı; kişisel anahtar kullanılmadı.',
            'WFAlertActionCancelButtonShown':False}}])
target = root/'import-test'
target.mkdir(exist_ok=True)
(target/'AKIS-Test_unsigned.shortcut').write_bytes(plistlib.dumps(workflow,fmt=plistlib.FMT_BINARY))
print('Created single native alert action; no import questions.')
