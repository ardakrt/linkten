/* A deliberate quality selection prepares the file. Download remains a separate action. */
let selectedQuality=null;
function selectQuality(quality){
  if(active||!readyForSelection||!jobId)return;
  const source=typeof activeEntrySource==='function'?activeEntrySource(inspectedJob):inspectedJob;
  const bytes=quality==='best'?source?.best_source_bytes:source?.estimates?.[outputMode]?.[String(quality)];
  if(bytes>2*1024**3){message('Bu kalite için tahmini boyut 2 GB sınırını aşıyor. Daha düşük bir kalite seç.');return;}
  selectedQuality=quality;
  for(const button of $('qualityOptions').children)button.setAttribute('aria-pressed','false');
  const index=(outputMode==='audio'?[320,192,128]:['best',...[...new Set((source?.qualities||[]).filter(v=>typeof v==='number'))].sort((a,b)=>b-a)]).indexOf(quality);
  $('qualityOptions').children[index]?.setAttribute('aria-pressed','true');
  prepare(quality);
}
function clearFilePreview(){
  for(const media of $('previewContent').querySelectorAll('video,audio')){media.pause();media.removeAttribute('src');media.load();}
  $('previewContent').replaceChildren();$('filePreview').hidden=true;
  $('previewNotice').textContent='';$('previewFile').setAttribute('aria-expanded','false');
  $('result').classList.remove('is-photo');delete $('previewContent').dataset.photoJob;closePhotoViewer();
}
function renderCompletedMedia(job){
  const photos=job.media_type==='image';
  $('result').classList.toggle('is-photo',photos);$('result').setAttribute('aria-label',photos?'Fotoğraf gönderisi':'Video işlemi');
  $('file').hidden=photos;$('previewFile').hidden=photos;
  $('previewFile').textContent='Önizle';
  $('chosenQuality').textContent=photos?job.image_count+' fotoğraf':qualityLabel(job);
  if(photos){
    if($('previewContent').dataset.photoJob!==jobId){clearFilePreview();$('result').classList.add('is-photo');renderPhotoGallery(job);}
  }else{$('filePreview').querySelector('h3').textContent='Dosya önizlemesi';}
}
$('previewFile').addEventListener('click',()=>{
  if(!$('filePreview').hidden){clearFilePreview();return;}
  if(currentJob?.status!=='complete'||!jobId)return;
  stopAllAudioPreviews();
  const id=encodeURIComponent(jobId),job=currentJob;
  $('filePreview').hidden=false;$('previewFile').setAttribute('aria-expanded','true');
  {
    const media=document.createElement(job.mode==='audio'?'audio':'video');
    media.controls=true;media.preload='metadata';media.setAttribute('playsinline','');
    media.setAttribute('aria-label',job.title||'Hazırlanan dosya');
    media.src='api/jobs/'+id+'/watch';
    $('previewNotice').textContent='Hazırlanan dosyanın kendisi. Oynat düğmesiyle görüntü ve sesi kontrol et.';
    media.addEventListener('error',()=>{if(media.isConnected)$('previewNotice').textContent='Dosya bu tarayıcıda oynatılamadı veya süresi doldu. Dosyayı indirerek açabilir ya da yeniden hazırlayabilirsin.';});
    $('previewContent').append(media);
  }
});

function photoSize(bytes){
  if(!Number.isFinite(bytes)||bytes<=0)return '';
  return new Intl.NumberFormat('tr-TR',{maximumFractionDigits:1}).format(bytes/(bytes<1024**2?1024:1024**2))+(bytes<1024**2?' KB':' MB');
}
function photoIcon(type){
  const span=document.createElement('span');span.className='photo-icon';span.setAttribute('aria-hidden','true');
  const paths={download:'M12 3v12m-5-5 5 5 5-5M5 20h14',expand:'M8 3H3v5m13-5h5v5M3 16v5h5m13-5v5h-5',close:'m6 6 12 12M6 18 18 6',previous:'m15 5-7 7 7 7',next:'m9 5 7 7-7 7'};
  span.innerHTML='<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="'+paths[type]+'"/></svg>';
  return span;
}
let photoViewer=null,viewerImage=null,viewerIndex=0,viewerItems=[],viewerJob=null;
function closePhotoViewer(){if(photoViewer?.open)photoViewer.close();if(viewerImage)viewerImage.removeAttribute('src');viewerItems=[];viewerJob=null;}
function photoEndpoint(id,index){return 'api/jobs/'+encodeURIComponent(id)+'/items/'+index+'/file';}
function ensurePhotoViewer(){
  if(photoViewer)return;
  photoViewer=document.createElement('dialog');photoViewer.className='photo-viewer';photoViewer.setAttribute('aria-labelledby','photoViewerTitle');
  const bar=document.createElement('div');bar.className='photo-viewer-bar';
  const heading=document.createElement('h2');heading.id='photoViewerTitle';
  const actions=document.createElement('div');actions.className='photo-viewer-actions';
  const save=document.createElement('a');save.id='photoViewerSave';save.className='button';save.append(photoIcon('download'),document.createTextNode('İndir'));
  const close=document.createElement('button');close.type='button';close.className='quiet';close.autofocus=true;close.setAttribute('aria-label','Büyütülmüş görseli kapat');close.append(photoIcon('close'));close.addEventListener('click',()=>photoViewer.close());
  actions.append(save,close);bar.append(heading,actions);
  const stage=document.createElement('div');stage.className='photo-viewer-stage';viewerImage=document.createElement('img');stage.append(viewerImage);
  viewerImage.addEventListener('error',()=>{$('photoViewerNotice').textContent='Görsel açılamadı. Gönderiyi yeniden hazırla.';});
  const footer=document.createElement('div');footer.className='photo-viewer-footer';
  for(const [key,label,direction] of [['previous','Önceki görsel',-1],['next','Sonraki görsel',1]]){
    const button=document.createElement('button');button.type='button';button.className='quiet';button.id='photoViewer'+key;button.setAttribute('aria-label',label);button.append(photoIcon(key));button.addEventListener('click',()=>showPhoto(viewerIndex+direction));footer.append(button);
  }
  const notice=document.createElement('p');notice.id='photoViewerNotice';notice.className='hint';notice.setAttribute('role','status');footer.firstChild.after(notice);
  photoViewer.append(bar,stage,footer);document.body.append(photoViewer);
  photoViewer.addEventListener('keydown',event=>{if(event.key==='ArrowLeft'||event.key==='ArrowRight'){event.preventDefault();showPhoto(viewerIndex+(event.key==='ArrowRight'?1:-1));}});
  photoViewer.addEventListener('click',event=>{const r=photoViewer.getBoundingClientRect();if(event.target===photoViewer&&(event.clientX<r.left||event.clientX>r.right||event.clientY<r.top||event.clientY>r.bottom))photoViewer.close();});
  photoViewer.addEventListener('close',()=>{document.body.classList.remove('photo-viewer-open');viewerImage.removeAttribute('src');});
}
function showPhoto(index){
  if(index<0||index>=viewerItems.length)return;
  viewerIndex=index;const item=viewerItems[index],endpoint=photoEndpoint(viewerJob,item.index??index);
  viewerImage.src=endpoint+'?inline=1';viewerImage.alt=(index+1)+'. görsel';
  $('photoViewerTitle').textContent=(index+1)+'. görsel / '+viewerItems.length;
  $('photoViewerSave').href=endpoint;$('photoViewerSave').setAttribute('aria-label',(index+1)+'. görseli indir');
  $('photoViewerprevious').disabled=index===0;$('photoViewernext').disabled=index===viewerItems.length-1;
  $('photoViewerNotice').textContent=[item.width&&item.height?item.width+' × '+item.height:'',photoSize(item.size)].filter(Boolean).join(' · ');
}
function renderPhotoGallery(job){
  const id=jobId,items=job.items||[],gallery=document.createElement('div');gallery.className='photo-gallery';gallery.dataset.count=String(items.length);
  $('filePreview').hidden=false;$('filePreview').querySelector('h3').textContent=items.length+' görsel';
  $('previewNotice').textContent='Büyütmek için görsele dokun. Her görseli ayrı indirebilirsin.';
  $('previewContent').dataset.photoJob=id;
  for(const [index,item] of items.entries()){
    const endpoint=photoEndpoint(id,item.index??index),figure=document.createElement('figure');figure.className='photo-tile';
    const frame=document.createElement('div');frame.className='photo-tile-frame';
    const expand=document.createElement('button');expand.type='button';expand.className='photo-expand';expand.setAttribute('aria-label',(index+1)+'. görseli büyüt');expand.setAttribute('aria-haspopup','dialog');
    const image=document.createElement('img');image.src=endpoint+'?inline=1';image.alt=(index+1)+'. görsel';image.loading=index<2?'eager':'lazy';
    const expandIcon=photoIcon('expand');expandIcon.classList.add('photo-expand-hint');expand.append(image,expandIcon);
    expand.addEventListener('click',()=>{ensurePhotoViewer();viewerItems=items;viewerJob=id;showPhoto(index);photoViewer.showModal();document.body.classList.add('photo-viewer-open');});
    const quick=document.createElement('a');quick.className='photo-quick-save';quick.href=endpoint;quick.setAttribute('aria-label',(index+1)+'. görseli indir');quick.title='Görseli indir';quick.append(photoIcon('download'));
    const caption=document.createElement('figcaption'),copy=document.createElement('div'),title=document.createElement('strong'),meta=document.createElement('span');
    title.textContent=(index+1)+'. görsel';meta.textContent=[item.width&&item.height?item.width+' × '+item.height:'',photoSize(item.size)].filter(Boolean).join(' · ');copy.append(title,meta);
    const save=document.createElement('a');save.className='button photo-save';save.href=endpoint;save.append(document.createTextNode((index+1)+'. görseli indir'),photoIcon('download'));
    caption.append(copy,save);frame.append(expand,quick);figure.append(frame,caption);gallery.append(figure);
    image.addEventListener('error',()=>{if(!frame.isConnected)return;frame.classList.add('photo-load-error');$('previewNotice').textContent='Bir görsel yüklenemedi. Dosyanın süresi dolmuş olabilir; gönderiyi yeniden hazırla.';});
  }
  $('previewContent').append(gallery);
}
