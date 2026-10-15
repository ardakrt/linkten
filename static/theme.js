// Runs before styles so a saved light theme never flashes dark on load.
(()=>{
  const key='akis-theme',choices=['dark','light','system'];
  const system=window.matchMedia('(prefers-color-scheme: light)');
  let preference='dark';
  try{const saved=localStorage.getItem(key);if(choices.includes(saved))preference=saved;}catch{}
  function apply(){
    const light=preference==='light'||(preference==='system'&&system.matches);
    document.documentElement.dataset.theme=light?'light':'dark';
    document.querySelector('meta[name="theme-color"]').setAttribute('content',light?'#f5f5f7':'#08090b');
    document.querySelectorAll('input[name="appearance"]').forEach(input=>input.checked=input.value===preference);
  }
  apply();
  let activeTransition,settleTimer;
  function changeTheme(){
    const light=preference==='light'||(preference==='system'&&system.matches);
    if(document.documentElement.dataset.theme===(light?'light':'dark')||window.matchMedia('(prefers-reduced-motion: reduce)').matches){apply();return;}
    if(activeTransition)activeTransition.skipTransition();
    clearTimeout(settleTimer);
    document.documentElement.classList.add('theme-changing');
    if(document.startViewTransition){
      const transition=document.startViewTransition(apply);activeTransition=transition;
      transition.finished.catch(()=>{}).finally(()=>{if(activeTransition===transition){activeTransition=null;document.documentElement.classList.remove('theme-changing');}});
    }else{
      apply();settleTimer=setTimeout(()=>document.documentElement.classList.remove('theme-changing'),300);
    }
  }
  system.addEventListener('change',()=>{if(preference==='system')changeTheme();});
  window.addEventListener('storage',event=>{
    if(event.storageArea!==localStorage||(event.key!==key&&event.key!==null))return;
    preference=choices.includes(event.newValue)?event.newValue:'dark';changeTheme();
  });
  document.addEventListener('DOMContentLoaded',()=>{
    apply();
    document.querySelectorAll('input[name="appearance"]').forEach(input=>input.addEventListener('change',()=>{
      if(!input.checked)return;
      preference=input.value;changeTheme();
      let saved=true;try{localStorage.setItem(key,preference);}catch{saved=false;}
      document.getElementById('themeNotice').textContent=saved?'Tema tercihin bu tarayıcıda kaydedildi.':'Tema uygulandı. Tarayıcı depolamaya izin vermediği için tercih kaydedilemedi.';
    }));
  });
})();
