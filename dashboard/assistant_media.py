"""Register a bounded read-only report tool without changing existing assistant actions."""
import re
import media_care


def register(namespace,context,insights):
    if namespace.get('_media_registered'):return
    namespace['_media_registered']=True
    name='media_reports'
    namespace['TOOLS'][name]='Yöneticinin kaydettiği son video/oynatma sorun raporlarını oku. Eşleşen kayıtlar kök nedeni tek başına kanıtlamaz. args:{}'
    context.READ_TOOLS=context.READ_TOOLS|{name};insights.READ_TOOLS.add(name)
    original=namespace['_execute']
    def execute(tool,args,core,actor=''):
        if tool!=name:return original(tool,args,core,actor)
        result=media_care.reports()
        for row in result['items'][:5]:
            snap=row['snapshot'];row['snapshot']={**snap,'logs':[line[:500] for line in snap.get('logs',[])[:3]],'sessions':snap.get('sessions',[])[:2]}
        return dict(at=result['at'],items=[{k:r[k] for k in ('id','at','title','note','resolved','snapshot')} for r in result['items'][:5]])
    namespace['_execute']=execute
    required=context.required_read
    def required_read(message,state):
        value=context.norm(message)
        if ('rapor' in value and re.search('video|oynat|sorun',value)) or ('bildir' in value and re.search('video|sorun',value)):return name
        return required(message,state)
    context.required_read=required_read
