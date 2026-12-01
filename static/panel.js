'use strict';
const mobile=document.querySelector('.mobile-nav'), side=document.querySelector('#sidebar');
function rail(open){if(!mobile||!side)return;side.inert=!open&&window.matchMedia('(max-width:780px)').matches;mobile.setAttribute('aria-expanded',String(open));side.classList.toggle('open',open);mobile.setAttribute('aria-label',open?'Cerrar menú':'Abrir menú');}
if(mobile){const breakpoint=window.matchMedia('(max-width:780px)');rail(false);breakpoint.addEventListener('change',()=>rail(false));mobile.addEventListener('click',()=>rail(!side.classList.contains('open')));document.addEventListener('click',e=>{if(!side.contains(e.target)&&!mobile.contains(e.target))rail(false);});document.addEventListener('keydown',e=>{if(e.key==='Escape'){rail(false);mobile.focus();}});}
const sim=document.querySelector('#sim');
if(sim){
const form=sim.querySelector('form'), input=form.querySelector('input'), log=sim.querySelector('[role=log]'),status=document.querySelector('#sim-status');
let busy=false,last=0,pollBusy=false,retry=null;
function bubble(msg,cls){const el=document.createElement('p');el.className='bubble '+cls;el.textContent=msg;log.append(el);log.scrollTop=log.scrollHeight;}
function setBusy(b){busy=b;form.querySelector('button').disabled=b;input.readOnly=b;document.querySelectorAll('.command').forEach(x=>x.disabled=b);}
async function send(msg){
  msg=msg.trim(); if(busy||!msg)return;
  const packet=retry&&retry.text===msg?retry:{id:crypto.randomUUID(),text:msg};
  if(packet!==retry)bubble(msg,'me');
  retry=packet;input.value='';setBusy(true);status.textContent='Consultando al asistente…';
  try{const r=await fetch(sim.dataset.api,{method:'POST',headers:{'Content-Type':'application/json','X-CSRFToken':document.querySelector('meta[name=csrf-token]').content},body:JSON.stringify(packet)});
  if(!r.ok){if(r.status===401||r.status===403)throw new Error('La sesión venció. Inicia sesión nuevamente.');throw new Error('No se pudo obtener una respuesta. Puedes reintentar.');}
  const data=await r.json();if(data.reply)bubble(data.reply,'bot');status.textContent=data.reply?'':'La conversación está en atención humana.';retry=null;
  }catch(e){status.textContent=e.message;input.value=msg;}finally{setBusy(false);input.focus();}
}
form.addEventListener('submit',e=>{e.preventDefault();send(input.value);});
document.querySelectorAll('[data-command]').forEach(b=>b.addEventListener('click',()=>send(b.dataset.command)));
async function poll(){if(document.hidden||pollBusy)return;pollBusy=true;try{const r=await fetch(sim.dataset.replies+'?after='+last);if(r.ok){const d=await r.json();for(const x of d.messages||[]){if(x.id>last){bubble('Recepción: '+x.text,'staff');last=x.id;}}}}catch(e){}finally{pollBusy=false;}}
poll();setInterval(poll,8000);
}
