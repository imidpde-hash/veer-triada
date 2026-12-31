"use strict";
const $=id=>document.getElementById(id);
const $$=s=>[...document.querySelectorAll(s)];
const form=$("controls"), fields=form.elements;
const pretty=n=>n.toLocaleString("ru-RU",{maximumFractionDigits:2});
const percent=(n,d)=>d?pretty(100*n/d)+" %":"—";
const labels={reference:"Исходный ВЕЕР",integer:"Обычная сумма",duplicate:"Повтор суммы",three:"3 канала без защиты",range:"Диапазон",triada:"Триада",leader:"Лидер",vote:"Голосование",lookup:"Поиск по каталогу",randomSearch:"Поиск + случайные формулы",table:"Рой таблиц",last:"Последнее наблюдение",crystal:"С кристаллом",noCrystal:"Без кристалла",light:"Порог света",memory:"Память большинства",empty:"Всегда пусто"};
function element(tag,text,cls=""){const el=document.createElement(tag);el.className=cls;el.textContent=text;return el;}
function table(id,head,rows){
 const box=$(id), t=document.createElement("table");
 box.className="table";
 for(const [i,row] of [head,...rows].entries()){
   const tr=document.createElement("tr");
   for(const v of row)tr.append(element(i?"td":"th",typeof v==="number"?pretty(v):v));
   t.append(tr);
 }
 box.replaceChildren(t);
}
function route(){
 const key=["evidence","pilot"].includes(location.hash.slice(1))?location.hash.slice(1):"case";
 for(const s of $$("main>section"))s.hidden=s.id!==key;
 for(const a of $$("nav a"))a.hash==="#"+key?a.setAttribute("aria-current","page"):a.removeAttribute("aria-current");
 window.scrollTo(0,0);
}
async function request(path){
 const r=await fetch(path,{cache:"no-store"});
 if(!r.ok)throw Error(r.status===429?"Стенд занят. Повторите через секунду.":"Проверка не выполнена. Проверьте параметры и подключение к стенду.");
 return await r.json();
}
function error(e){$("error").hidden=false;$("error").textContent=e.message;}
function channelOptions(index=Number(fields.channel.value)){
 const n=({integer:1,duplicate:1,triada:4})[fields.mode.value]||3;
 fields.channel.replaceChildren(...["Первый · 15","Второй · 16","Третий · 17","Контрольный · 31"].slice(0,n).map((text,i)=>new Option(text,i)));
 fields.channel.value=String(Math.min(index,n-1));
 $("which").hidden=n===1||["common","coherent"].includes(fields.kind.value);
}
fields.mode.onchange=()=>channelOptions();
fields.kind.onchange=()=>channelOptions();
function bitsRow(name,obj,original){
 const row=element("div","","lawRow");
 row.append(element("span",name));
 const b=element("div","","bits");
 if(obj.law)for(const [i,v] of [...obj.law].entries()){
   const cell=element("i","",(v==="1"?"one ":"")+(v!==original[i]?"changed":""));
   cell.title=(31-i).toString(2).padStart(5,"0")+" → "+v;
   b.append(cell);
 }
 b.setAttribute("aria-label",obj.law||"Остановлено");
 row.append(b,element("strong",obj.law?obj.hits+" / 8":"—"));return row;
}
let runNumber=0;
async function run(){
 const id=++runNumber;
 $("error").hidden=true;
 const data=new URLSearchParams(new FormData(form));
 const kind=data.get("kind"), mode=data.get("mode");
 form.querySelector(".main").disabled=true;
 try{
  const {baseline:b,trial:t,same,sameLaw}=await request("/case?"+data);
  if(id!==runNumber)return;
  const e=t.event;
  $("sum").textContent=e.operands.join(" + ")+" = "+e.expected;
  $("used").textContent=e.used??"Стоп";
  $("used").className=e.used===e.expected?"mint":"warn";
  $("verdict").textContent=t.blocked?"Повторный сбой остановил расчёт":t.detected?"Сбой обнаружен, сумма восстановлена":"Сбой остался незамеченным";
  $("flag").className="chip "+(t.detected&&!t.blocked?"good":"bad");
  $("flag").textContent=t.blocked?"Остановка":t.detected?"Повтор выполнен":"Нет сигнала";
  $("channels").replaceChildren();
  e.before.forEach((v,i)=>{
    const changed=v!==e.after[i];
    const c=element("div","","channel"+(changed?" changed":""));
    c.append(element("small",e.before.length===1?"Сумма":"mod "+[15,16,17,31][i]));
    if(changed)c.append(element("del",v));
    c.append(String(e.after[i]));$("channels").append(c);
  });
  const messages={common:"Ошибка появилась до вычисления суммы. На вход поступил неверный операнд.",coherent:"Подставлена другая допустимая сумма. Проверка согласованности остатков не отличит её от правильной."};
  $("message").textContent=t.blocked?"Вторая попытка снова дала ошибку. Последнее корректное состояние сохранено, ответ не выдан.":
    (messages[kind]&&!t.detected?messages[kind]:t.detected?"Первая сумма отклонена. Повтор из исходных операндов дал "+e.used+". Это значение передано в отбор.":"Вместо "+e.expected+" в отбор поступило "+e.used+".");
  $("trace").replaceChildren(...b.trace.map((x,i)=>element("span",i+1,i>=t.ticks?"":x===t.trace[i]?"match":"diff")));
  $("laws").replaceChildren(bitsRow("Эталон",b,b.law),bitsRow("Опыт",t,b.law));
  $("conclusion").textContent=t.blocked?"До остановки выполнено тактов — "+t.ticks+".":same?"Все состояния совпали. Совпадение с эталоном не гарантирует, что эталон угадал закон.":sameLaw?"Состояния различаются. Итоговое правило осталось прежним.":"Правило изменилось. Различия отмечены оранжевым.";
 }catch(e){if(id===runNumber)error(e);}finally{if(id===runNumber)form.querySelector(".main").disabled=false;}
}
function preset(key){
 form.reset();
 if(["persistent","common"].includes(key))fields.kind.value=key;
 else fields.mode.value=key;
 channelOptions(2);run();
}
$("resetCase").onclick=()=>preset("triada");
form.onsubmit=e=>{e.preventDefault();run();};
for(const b of $$("[data-preset]"))b.onclick=()=>preset(b.dataset.preset);
let wideNumber=0;
async function wide(mode){
 const id=++wideNumber;
 try{
 const r=await request("/case?wide="+mode);
 if(id!==wideNumber)return;
 const t=r.trial;
 $("wideDemo").replaceChildren(element("h3",labels[mode]+" · "+(t.detected?"сбой замечен":"сбой пропущен"),t.detected?"mint":"warn"),element("p",
 "В отбор поступило "+t.event.used+". Исходная формула дала "+t.hits+" из 32 верных битов. С учётом памяти прогноз совпал в "+pretty(t.future)+" из 4 096 клеток. Без сбоя — "+pretty(r.baseline.future)+"."));
 }catch(e){error(e);}
}
for(const b of $$("[data-wide]"))b.onclick=()=>wide(b.dataset.wide);
async function reports(){
 const [s,a,t,b,w,d,devices]=await Promise.all(["study","integration","timing","stress","wide","sensors","replication"].map(n=>request("/results/"+n+".json")));
 table("platforms",["Устройство","Процессор","Система","Python","Совпало"],devices.platforms.map(r=>[r.label,r.cpu,r.os,r.python,r.matches+" / 10"]));
 const trees=s.trees, random=s.random;
 table("transfer",["Метод","Верно из 3 072","Точность","Случайные законы"],["leader","vote","lookup","randomSearch","table"].map(k=>[labels[k],trees[k],percent(trees[k],trees.total),percent(random[k],random.total)]));
 table("confidence",["Голоса","Ответов","Охват","Точность ответов","На случайных законах"],trees.thresholds.map((v,i)=>[v.support+" / 64",v.answers,percent(v.answers,trees.total),percent(v.correct,v.answers),percent(random.thresholds[i].correct,random.thresholds[i].answers)]));
 table("shock",["Модель","Хотя бы раз точно","Медиана тактов","Точно в конце","Ошибок до обновления"],Object.entries(s.drift).map(([k,v])=>[labels[k],v.recovered+" / 48",v.medianFirstExact,v.finalExact+" / 48",v.errorsBefore]));
 const ch=a.channels;
 $("allChannels").textContent="Для "+pretty(ch.values)+" чисел проверено "+pretty(ch.changes.reduce((x,y)=>x+y))+" замен. Ложных тревог на правильных словах — "+ch.cleanRejected+".";
 table("coverage",["Канал","Модуль","Замен","Пропущено"],ch.moduli.map((x,i)=>[i===3?"Контрольный":i+1,x,ch.changes[i],ch.missed[i]]));
 table("faults",["Метод","Сбоев","Обнаружено","Путь совпал","Правило совпало","мс / опыт"],[["Исходный ВЕЕР","—","—","—","—",t.reference.medianMsPerRun.toFixed(3).replace(".",",")],...Object.entries(a.methods).map(([k,v])=>[labels[k],v.faults,v.alarms,v.chainMatch,v.lawMatch,t[k].medianMsPerRun.toFixed(3).replace(".",",")])]);
 table("stress",["Проверка","Всего","Иной путь","Иное правило","Хуже","Лучше"],Object.entries(b).map(([k,v])=>[labels[k],v.total,v.changed,v.differentLaw,v.worse,v.better]));
 table("wide",["Проверка","Сбоев","Обнаружено","Неверная сумма","Путь совпал","Прогноз хуже"],Object.entries(w).map(([k,v])=>[labels[k],v.total,v.alarms,v.wrongScore,v.trajectories,v.futureWorse]));
 $("explainSensor").textContent="Обучение на "+pretty(d.training)+" наблюдениях. ВЕЕР, прямой поиск и порог света выбрали одинаковое правило. Если освещённость выше "+d.limits.Light.replace(".",",")+" лк, модель считает помещение занятым.";
 function dataset(){
 const x=d[$("dataset").value];
 table("sensors",["Метод","Ложное присутствие","Пропуск","Верно","Точность"],Object.entries(x.models).map(([k,v])=>[labels[k],v.fp,v.fn,v.correct,percent(v.correct,x.total)]));
 $("sensorDetails").textContent=pretty(x.total)+" минут, из них "+pretty(x.occupied)+" с присутствием. Неизвестные при обучении сочетания признаков встретились "+pretty(x.unseen)+" раз.";
 }
 $("dataset").onchange=dataset;dataset();
}
function economy(){
 const e=$("economy");if(!e.checkValidity()){$("payback").textContent="Проверьте значения полей.";return;}
 const x=Object.fromEntries([...new FormData(e)].map(([k,v])=>[k,Number(v)]));
 const net=x.events*x.cost-x.extra*x.inspection-x.service;
 $("payback").textContent="Чистый эффект в месяц — "+pretty(net)+". "+(net>0?"Срок окупаемости в месяцах — "+pretty(x.setup/net)+".":"При этих значениях положительного эффекта нет.");
}
$("economy").oninput=economy;$("economy").onsubmit=e=>e.preventDefault();
window.onhashchange=route;route();preset("triada");reports().catch(error);economy();wide("range");
