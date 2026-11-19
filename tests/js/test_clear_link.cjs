const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync(path.join(__dirname,'../../static/app.js'),'utf8');
const start=source.indexOf("$('url').addEventListener('input',");
const end=source.indexOf("$('linkForm').addEventListener",start);
for(const value of ['','   ']){
 let handler,saved=null,resets=0,arrangements=0,scheduled=0;
 const input={value,addEventListener(type,callback){handler=callback;}};
 const context=vm.createContext({$:()=>input,inputTimer:1,jobId:'existing-job',currentUrl:'https://x.com/test/status/123',currentJob:{status:'downloading'},clearTimeout(){},setTimeout(){scheduled++;},keepMainJob(...args){saved=args;},reset(){resets++;},message(){},updateDetectedPlatform(){},arrangeQueue(){arrangements++;},supportedLink(){return true;},start(){}});
 vm.runInContext(source.slice(start,end),context);handler();
 assert.equal(resets,1);assert.equal(arrangements,1);assert.equal(scheduled,0);
 assert.equal(saved[0],'existing-job');assert.equal(saved[2].status,'downloading');
}
console.log('Clearing link closes the card and retains the job');
