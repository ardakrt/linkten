"""Recompile with the locally built Cherri and validate action parameter names.

Do not pass --derive-uuids: this compiler revision reuses control-flow IDs.
Signing is a separate explicit command; this script never uploads anything.
"""
from pathlib import Path
import plistlib
import subprocess

root = Path(__file__).resolve().parent
compiler = root.parent / 'artifacts/cherri.exe'
source = root / 'akis-ile-indir.cherri'
source.write_bytes(source.read_bytes().replace(b'\r\n', b'\n'))
subprocess.run([str(compiler), str(source), '--no-ansi', '--skip-sign'], check=True)
path = next(root.glob('*_unsigned.shortcut'))
workflow = plistlib.loads(path.read_bytes())
workflow['WFWorkflowName'] = 'AKIŞ ile İndir'
assert not workflow.get('WFWorkflowImportQuestions')
workflow.pop('WFWorkflowImportQuestions', None)
groups = set()
for action in workflow['WFWorkflowActions']:
    p = action.get('WFWorkflowActionParameters', {})
    if action['WFWorkflowActionIdentifier'] == 'is.workflow.actions.text.match':
        # Match Text uses lowercase `text`. Replace Text uses WFInput.
        # Observed exported workflows: shortcut-lib/docs/wire-format-quirks.md.
        assert 'text' in p and 'WFInput' not in p
    if p.get('WFControlFlowMode') == 0:
        assert p['GroupingIdentifier'] not in groups
        groups.add(p['GroupingIdentifier'])
path.write_bytes(plistlib.dumps(workflow, fmt=plistlib.FMT_BINARY, sort_keys=False))
inspection = root.parent / 'artifacts' / 'ios-shortcut'
inspection.mkdir(parents=True, exist_ok=True)
(inspection / 'workflow.plist').write_bytes(plistlib.dumps(workflow, sort_keys=False))
print('Compiled', len(workflow['WFWorkflowActions']), 'actions;', len(groups), 'unique control-flow groups.')
