'use strict';
(()=>{
const dialog=document.querySelector('#jump-dialog');if(!dialog)return;
const open=document.querySelector('.jump-open'), search=dialog.querySelector('input'), results=dialog.querySelector('#jump-results');
const nodes=[...document.querySelectorAll('.rail nav a,.portal-link,.main-action')].map(a=>({name:a.textContent.trim(),url:a.href}));
const norm=t=>t.toLocaleLowerCase('es').normalize('NFD').replace(/[\u0300-\u036f]/g,'');
function render(){results.replaceChildren();const matches=nodes.filter(n=>norm(n.name).includes(norm(search.value)));for(const n of matches){const a=document.createElement('a');a.href=n.url;a.textContent=n.name;results.append(a)}if(!matches.length)results.textContent='No hay secciones con ese nombre.'}
function show(){if(!dialog.open){dialog.showModal();search.value='';render();search.focus()}}
open.addEventListener('click',show);dialog.querySelector('[data-jump-close]').addEventListener('click',()=>dialog.close());
search.addEventListener('input',render);search.addEventListener('keydown',e=>{if(e.key==='ArrowDown'){e.preventDefault();results.querySelector('a')?.focus()}if(e.key==='Enter'){e.preventDefault();results.querySelector('a')?.click()}});
document.addEventListener('keydown',e=>{if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'){e.preventDefault();dialog.open?dialog.close():show()}});
dialog.addEventListener('close',()=>open.focus());
})();
