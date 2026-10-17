/* A deliberate quality selection prepares the file. Download remains a separate action. */
let selectedQuality=null;
function selectQuality(quality){
  if(active||!readyForSelection||!jobId)return;
  const bytes=quality==='best'?inspectedJob?.best_source_bytes:inspectedJob?.estimates?.[outputMode]?.[String(quality)];
  if(bytes>500*1024*1024){message('Bu kalite için tahmini boyut 500 MB sınırını aşıyor. Daha düşük bir kalite seç.');return;}
  selectedQuality=quality;
  for(const button of $('qualityOptions').children)button.setAttribute('aria-pressed','false');
  const index=(outputMode==='audio'?[320,192,128]:['best',...[...new Set((inspectedJob.qualities||[]).filter(v=>typeof v==='number'))].sort((a,b)=>b-a)]).indexOf(quality);
  $('qualityOptions').children[index]?.setAttribute('aria-pressed','true');
  prepare(quality);
}
function clearFilePreview(){
  for(const media of $('previewContent').querySelectorAll('video,audio')){media.pause();media.removeAttribute('src');media.load();}
  $('previewContent').replaceChildren();$('filePreview').hidden=true;
  $('previewNotice').textContent='';$('previewFile').setAttribute('aria-expanded','false');
}
function renderCompletedMedia(job){
  $('file').hidden=job.media_type==='image';
  $('previewFile').textContent=job.media_type==='image'?'Fotoğrafları gör':'Önizle';
  $('chosenQuality').textContent=job.media_type==='image'?job.image_count+' fotoğraf':qualityLabel(job);
}
$('previewFile').addEventListener('click',()=>{
  if(!$('filePreview').hidden){clearFilePreview();return;}
  if(currentJob?.status!=='complete'||!jobId)return;
  stopAllAudioPreviews();
  const id=encodeURIComponent(jobId),job=currentJob;
  $('filePreview').hidden=false;$('previewFile').setAttribute('aria-expanded','true');
  if(job.media_type==='image'){
    $('previewNotice').textContent='Fotoğrafı tam boy açabilir veya ayrı ayrı indirebilirsin.';
    const gallery=document.createElement('div');gallery.className='photo-gallery';
    for(let index=0;index<(job.items||[]).length;index++){
      const figure=document.createElement('figure'),image=document.createElement('img');
      const endpoint='api/jobs/'+id+'/items/'+index+'/file';
      const full=document.createElement('a');full.href=endpoint+'?inline=1';full.target='_blank';full.rel='noopener';full.setAttribute('aria-label',(index+1)+'. fotoğrafı tam boy aç');
      image.src=full.href;image.alt=(index+1)+'. fotoğraf';image.loading='lazy';full.append(image);
      const caption=document.createElement('figcaption'),save=document.createElement('a');
      caption.append((index+1)+'. fotoğraf');save.href=endpoint;save.className='quiet';save.textContent='İndir';save.setAttribute('aria-label',(index+1)+'. fotoğrafı indir');caption.append(save);
      figure.append(full,caption);gallery.append(figure);
      image.addEventListener('error',()=>{$('previewNotice').textContent='Bir fotoğraf açılmadı. Dosyanın süresi dolmuş olabilir; gönderiyi yeniden hazırla.';});
    }
    $('previewContent').append(gallery);
  }else{
    const media=document.createElement(job.mode==='audio'?'audio':'video');
    media.controls=true;media.preload='metadata';media.setAttribute('playsinline','');
    media.setAttribute('aria-label',job.title||'Hazırlanan dosya');
    media.src='api/jobs/'+id+'/watch';
    $('previewNotice').textContent='Hazırlanan dosyanın kendisi. Oynat düğmesiyle görüntü ve sesi kontrol et.';
    media.addEventListener('error',()=>{if(media.isConnected)$('previewNotice').textContent='Dosya bu tarayıcıda oynatılamadı veya süresi doldu. Dosyayı indirerek açabilir ya da yeniden hazırlayabilirsin.';});
    $('previewContent').append(media);
  }
});
