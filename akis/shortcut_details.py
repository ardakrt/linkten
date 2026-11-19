"""Shortcut presentation and recovery data, without URLs or credentials."""
def best_source_size(info):
    selected=info.get('requested_formats') or [info]
    sizes=[f.get('filesize') or f.get('filesize_approx') for f in selected]
    return round(sum(sizes)) if sizes and all(type(n) in (int,float) and n>0 for n in sizes) else None


def size_text(size):
    if not size:return 'boyut bilinmiyor'
    if size<1024*1024:return '≈ '+str(max(1,round(size/1024)))+' KB'
    return '≈ '+str(round(size/1024/1024,1)).replace('.',',')+' MB'


def quality_options(job,limit):
    labels=job.get('quality_labels') or {str(h)+'p':h for h in job.get('qualities',[]) if type(h) is int}
    values=[('En yüksek kalite','best')]+[(k,labels[k]) for k in sorted(labels,key=lambda k:int(k[:-1]),reverse=True)]
    result=[]
    for label,value in values:
        size=job.get('best_source_bytes') if value=='best' else job.get('estimates',{}).get('video',{}).get(str(value))
        oversized=bool(size and size>limit)
        display=label+' · '+size_text(size)+(' · sınırı aşabilir' if oversized else '')
        result.append(dict(label=label,value=value,display=display,estimated_bytes=size,over_limit=oversized))
    return result


def resolve_quality(job,value,limit):
    if value in (None,'best','En yüksek kalite'):return 'best'
    for option in quality_options(job,limit):
        if value in (option['label'],option['display']):return option['value']
    # Old jobs retain their original raw height choices.
    raise ValueError('Listeden bir kalite seç.')


def alternatives(job,limit,below=None):
    return [o['display'] for o in quality_options(job,limit)
            if o['value']!='best' and not o['over_limit'] and (below in (None,'best') or o['value']<below)]


def stage_details(job):
    phase=job.get('phase') or job.get('status','queued')
    if job.get('status') in ('ready','queued','complete','cancelled','error'):phase=job['status']
    messages={'queued':'İşlem sırada', 'inspect':'Video bilgileri alınıyor',
              'inspecting':'Video bilgileri alınıyor','ready':'Kalite seçimi bekleniyor',
              'iphone':'iPhone için hazırlanıyor','merge':'Görüntü ve ses birleştiriliyor',
              'verify':'Dosya kontrol ediliyor','photos':'Fotoğraflar hazırlanıyor',
              'complete':'Dosya hazır','cancelled':'İşlem iptal edildi','error':'İşlem tamamlanamadı'}
    if phase=='download':message='Video indiriliyor · %'+str(round(min(95,max(0,job.get('progress') or 0))))
    elif phase=='retry':message='Bağlantı yeniden deneniyor ('+str(job.get('retry_count',0))+'/2)'
    else:message=messages.get(phase,'Video hazırlanıyor')
    key=phase+(':'+str(job.get('retry_count',0)) if phase=='retry' else '')
    return key,message
