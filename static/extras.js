/* PWA and offline shell utilities */
function resetBatch(){}
function keepMainJob(){}
function restoreQueue(){}
let installPrompt=null;
window.addEventListener('beforeinstallprompt',event=>{event.preventDefault();installPrompt=event;});
$('installApp').addEventListener('click',async()=>{
  if(installPrompt){const prompt=installPrompt;installPrompt=null;await prompt.prompt();await prompt.userChoice;}
  else $('installHelp').hidden=!$('installHelp').hidden;
});
window.addEventListener('appinstalled',()=>{$('installApp').hidden=true;$('installHelp').hidden=true;});
if(window.matchMedia('(display-mode: standalone)').matches||navigator.standalone)$('installApp').hidden=true;
function networkState(){$('offlineNotice').hidden=navigator.onLine;}
window.addEventListener('offline',networkState);window.addEventListener('online',networkState);networkState();
if('serviceWorker' in navigator)navigator.serviceWorker.register('sw.js',{scope:'./'}).catch(()=>{});
