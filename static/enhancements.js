/* Shared platform icon badges and workspace detection helpers. */
function stopAllAudioPreviews(){}
function renderAudioPreview(container){container?.querySelector('.audio-preview')?.remove();}
const platformIcons={
  YouTube:{fill:true,svg:'<path d="M23.5 6.2a3 3 0 0 0-2.1-2.1C19.5 3.6 12 3.6 12 3.6s-7.5 0-9.4.5A3 3 0 0 0 .5 6.2 31 31 0 0 0 0 12a31 31 0 0 0 .5 5.8 3 3 0 0 0 2.1 2.1c1.9.5 9.4.5 9.4.5s7.5 0 9.4-.5a3 3 0 0 0 2.1-2.1A31 31 0 0 0 24 12a31 31 0 0 0-.5-5.8ZM9.6 15.6V8.4l6.3 3.6Z"/>'},
  'YouTube Music':{fill:true,svg:'<path fill-rule="evenodd" d="M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20Zm0 2.9a7.1 7.1 0 1 0 0 14.2 7.1 7.1 0 0 0 0-14.2Zm0 1.5a5.6 5.6 0 1 0 0 11.2 5.6 5.6 0 0 0 0-11.2Zm-1.8 2.7L15.1 12l-4.9 2.9Z"/>'},
  X:{fill:true,svg:'<path fill-rule="evenodd" d="M18.244 2.25h3.308l-7.227 8.26 8.502 11.24H16.17l-5.214-6.817L4.99 21.75H1.68l7.73-8.835L1.254 2.25H8.08l4.713 6.231zm-1.161 17.52h1.833L7.084 4.126H5.117z"/>'},
  Instagram:{fill:false,svg:'<rect x="3" y="3" width="18" height="18" rx="5"/><circle cx="12" cy="12" r="4"/><circle cx="17.5" cy="6.5" r="1.1" fill="currentColor" stroke="none"/>'},
  TikTok:{fill:true,svg:'<path d="M16.6 1c.4 3.2 2.2 5.1 5.4 5.3v4.1a10 10 0 0 1-5.3-1.6v7.7a7.5 7.5 0 1 1-6.4-7.4v4.2a3.4 3.4 0 1 0 2.3 3.2V1Z"/>'},
  Facebook:{fill:true,svg:'<path d="M22 12a10 10 0 1 0-11.6 9.9v-7h-2.5V12h2.5V9.8c0-2.5 1.5-3.9 3.8-3.9 1.1 0 2.2.2 2.2.2v2.4H15c-1.2 0-1.6.8-1.6 1.6V12h2.8l-.4 2.9h-2.4v7A10 10 0 0 0 22 12Z"/>'},
  Spotify:{fill:true,svg:'<path d="M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20Zm4.59 14.42a.62.62 0 0 1-.86.21c-2.35-1.44-5.31-1.76-8.8-.96a.62.62 0 1 1-.28-1.22c3.81-.87 7.09-.5 9.73 1.11a.62.62 0 0 1 .21.86Zm1.22-2.72a.78.78 0 0 1-1.07.26c-2.69-1.65-6.79-2.13-9.97-1.17a.78.78 0 1 1-.45-1.49c3.64-1.1 8.15-.57 11.24 1.33a.78.78 0 0 1 .25 1.07Zm.11-2.84c-3.22-1.91-8.54-2.09-11.62-1.15a.94.94 0 1 1-.54-1.8c3.53-1.07 9.41-.86 13.12 1.34a.94.94 0 0 1-.96 1.61Z"/>'}
};
function resolvePlatformName(platform,rawUrl=''){
  if(!platform)return '';
  try{
    if(platform==='YouTube'&&rawUrl&&new URL(rawUrl).hostname.toLowerCase()==='music.youtube.com')return 'YouTube Music';
  }catch{}
  return platform;
}
function createPlatformSvg(platform,rawUrl='',iconSize=13){
  if(typeof document.createElementNS!=='function')return null;
  const resolved=resolvePlatformName(platform,rawUrl);
  const spec=platformIcons[resolved];
  if(!spec)return null;
  const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
  svg.setAttribute('viewBox','0 0 24 24');
  svg.setAttribute('width',String(iconSize));
  svg.setAttribute('height',String(iconSize));
  svg.setAttribute('aria-hidden','true');
  svg.classList.add('platform-inline-svg');
  svg.dataset.platform=resolved;
  if(spec.fill)svg.classList.add('is-fill');
  svg.innerHTML=spec.svg;
  return svg;
}
function setPlatformBadge(badge,platform,rawUrl='',iconSize=13){
  if(!badge)return;
  const resolved=resolvePlatformName(platform,rawUrl);
  badge.replaceChildren();
  if(!resolved){delete badge.dataset.platform;return;}
  badge.dataset.platform=resolved;
  const svg=createPlatformSvg(resolved,rawUrl,iconSize);
  if(svg)badge.append(svg);
  badge.append(document.createTextNode(resolved));
}
const homeOpening = document.querySelector('#panel .opening');
if (homeOpening && typeof IntersectionObserver === 'function') {
  let openingVisible = false;
  const syncHalo = () => document.body.classList.toggle('home-halo-visible', openingVisible && !document.hidden);
  new IntersectionObserver(([entry]) => {
    openingVisible = entry.isIntersecting;
    syncHalo();
  }).observe(homeOpening);
  document.addEventListener('visibilitychange', syncHalo);
}

let lastDetectedLink = '';
let linkFeedbackAnimation;
function showLinkFeedback(workspace, link, platform) {
  if (!workspace || link === lastDetectedLink) return;
  lastDetectedLink = link;
  linkFeedbackAnimation?.cancel();
  if (!platform) {
    delete workspace.dataset.linkPlatform;
    return;
  }
  workspace.dataset.linkPlatform = platform;
  if (document.hidden || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  const glint = workspace.querySelector('.workspace-link-feedback > span');
  linkFeedbackAnimation = glint?.animate?.([
    { transform: 'translateX(-85%)', opacity: 0 },
    { opacity: .95, offset: .44 },
    { transform: 'translateX(85%)', opacity: 0 }
  ], { duration: 700, easing: 'cubic-bezier(.22,.72,.28,1)' });
}

function updateDetectedPlatform(){
  const badge=document.getElementById('detectedPlatform'),input=document.getElementById('url');
  const row=input?.closest('.input-row'),clearBtn=document.getElementById('clearUrlButton');
  const raw=(input?.value||'').trim();
  if(row)row.classList.toggle('has-value',Boolean(raw));
  if(clearBtn)clearBtn.hidden=!raw;
  let platform=null;
  let action='Seçenekleri gör';
  try{
    if(raw&&supportedLink(raw)){
      const url=new URL(raw);
      const host=url.hostname.toLowerCase();
      platform=host==='music.youtube.com'?'YouTube Music':host.includes('youtu')?'YouTube':host.includes('spotify')?'Spotify':host.includes('instagram')?'Instagram':host.includes('tiktok')?'TikTok':(host.includes('facebook')||host.includes('fb.watch'))?'Facebook':'X';
      const cleanPath=url.pathname.replace(/\/+$/,'');
      if((platform==='YouTube'||platform==='YouTube Music')&&cleanPath==='/playlist'){
        action='Listeyi aç';
      }else if(platform==='YouTube Music'){
        action='Şarkıyı bul';
      }
      if(platform==='Spotify'){
        const kind=url.pathname.split('/').find(part=>['playlist','album','track'].includes(part));
        action={playlist:'Listeyi aç',album:'Albümü aç',track:'Şarkıyı bul'}[kind]||action;
      }
    }
  }catch{}
  const label=document.querySelector('#inspectButton .btn-label');
  if(label&&label.textContent!==action)label.textContent=action;
  if(row)row.classList.toggle('has-platform',Boolean(platform));
  showLinkFeedback(input?.closest('.workspace'),platform ? raw : '',platform);
  if(!badge)return;
  badge.hidden=!platform;
  if(!platform){badge.replaceChildren();return;}
  setPlatformBadge(badge,platform,raw,15);
}
document.getElementById('url').addEventListener('input',updateDetectedPlatform);
document.getElementById('clearUrlButton')?.addEventListener('click',()=>{
  const input=document.getElementById('url');
  if(!input)return;
  input.value='';
  input.dispatchEvent(new Event('input',{bubbles:true}));
  input.focus();
});
