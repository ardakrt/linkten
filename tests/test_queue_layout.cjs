/* Run with node tests/test_queue_layout.cjs. No network or browser needed. */
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync('static/extras.js','utf8');
const arrangement=source.slice(source.indexOf('function arrangeQueue()'),source.indexOf('function resetBatch()'));
const nodes={};
for(const id of ['batchItems','previousItems','activeQueue','previousQueue','previousCount','otherCount','batchQueue','listCount','listHint'])nodes[id]={children:[],classList:{toggle(){}},insertBefore(el,before){
 for(const parent of Object.values(nodes))parent.children=parent.children.filter(child=>child!==el);
 const index=before?this.children.indexOf(before):-1;this.children.splice(index<0?this.children.length:index,0,el);
}};
const entries=['complete','ready','downloading','error','queued','cancelled','cancelling'].map((status,i)=>({id:String(i),job:{status},element:{remove(){for(const parent of Object.values(nodes))parent.children=parent.children.filter(child=>child!==this);}}}));
const context=vm.createContext({$:id=>nodes[id],batchEntries:entries,jobId:'2'});
vm.runInContext(arrangement+';arrangeQueue()',context);
assert.equal(nodes.otherCount.textContent,'2'); // ready + queued, excluding main download
assert.equal(nodes.previousCount.textContent,'1 hazır · 1 hata'); // complete + failed; cancellations removed
assert.equal(nodes.listCount.textContent,'4');
assert.equal(context.batchEntries.length,5);
assert.equal(nodes.listHint.textContent,'1 hazırlanıyor · 1 kalite bekliyor · 1 hazır · 1 başarısız');
assert.equal(entries[2].element.hidden,true);
assert(!nodes.batchItems.children.includes(entries[2].element));
context.jobId='1';vm.runInContext('arrangeQueue()',context);
assert.equal(entries[2].element.hidden,false); // old main returns to the other list
assert.equal(entries[1].element.hidden,true);
entries[2].job.status='complete';vm.runInContext('arrangeQueue()',context);
assert.equal(nodes.previousCount.textContent,'2 hazır · 1 hata');
assert(nodes.previousItems.children.includes(entries[2].element));
context.batchEntries=[];vm.runInContext('arrangeQueue()',context);
assert.equal(nodes.batchQueue.hidden,true);
console.log('Queue layout regression checks passed');
