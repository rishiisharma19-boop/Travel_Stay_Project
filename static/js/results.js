(()=>{'use strict';
const host=document.getElementById('journey-results'),subtitle=document.getElementById('journey-subtitle');
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const title=v=>String(v||'').replace(/\b\w/g,c=>c.toUpperCase());
const imageFor=city=>{const c=String(city||'').toLowerCase();const map={goa:'goa',ooty:'ooty',manali:'manali',shimla:'shimla',jaipur:'jaipur',kerala:'kerala',meghalaya:'meghalaya',jaisalmer:'jaisalmer',varanasi:'varanasi',rishikesh:'rishikesh',ujjain:'ujjain'};const folder=map[c]||'general';return `/static/images/fallback/${folder}/${folder}_1.webp`};
const booking=s=>`https://www.booking.com/searchresults.html?ss=${encodeURIComponent((s.property_name||'Accommodation')+' '+(s.city||''))}`;
function openDetail(payload){sessionStorage.setItem('roamlySelectedDetail',JSON.stringify(payload));location.href='/stay-details'}
const data=JSON.parse(sessionStorage.getItem('roamlyLatestResults')||'null');
if(!data||!Array.isArray(data.results)){document.getElementById('journey-empty').hidden=false;return}
subtitle.textContent=`${data.results.length} thoughtful ${data.results.length===1?'match':'matches'} based on your ${data.mode==='complete_trip'?'complete-trip':data.mode==='stay_to_destination'?'stay preference':'destination'} choices.`;
const mode=data.mode;
data.results.forEach((item,index)=>{
 const isStay=mode==='destination_to_stay',isTrip=mode==='complete_trip';
 const dest=isTrip?(item.destination||{}):item;
 const city=title(dest.city||item.city||'Your destination');
 const stays=isTrip?(item.recommended_stays||[]):[];
 const score=isTrip?dest.match_score:isStay?item.recommendation_score:item.match_score;
 const img=isStay?(item.image_url||item._fallback_image||imageFor(city)):imageFor(city);
 const card=document.createElement('article');card.className='journey-card';
 const description=isStay?(item.hotel_description||item.address||'A stay option selected around your preferences.'):`Explore ${city} with recommendations shaped around your travel style.`;
 const name=isStay?(item.property_name||'Accommodation'):city;
 const details=isTrip?`${stays.length} suggested stay${stays.length===1?'':'s'}`:isStay?[item.city,item.state,item.country].filter(Boolean).join(', '):`${item.matching_stays||0} matching properties`;
 card.innerHTML=`<div class="journey-image" style="background-image:url('${esc(img)}')"><span>${isTrip?'COMPLETE TRIP':isStay?'STAY MATCH':'DESTINATION IDEA'}</span><b>${String(index+1).padStart(2,'0')}</b></div><div class="journey-card-body"><small>${esc(isStay?[item.city,item.state].filter(Boolean).join(', '):dest.state||'INDIA')}</small><h2>${esc(name)}</h2><div class="journey-description-wrap"><p class="journey-description">${esc(description)}</p><button class="journey-description-toggle" type="button" aria-expanded="false">View more ＋</button><div class="journey-full-description" hidden>${esc(description)}</div></div><div class="journey-tags"><span>${esc(details)}</span>${score!=null?`<span>${isTrip?'Trip fit':'Match'} · ${Math.round(Number(score)*100)}%</span>`:''}${isStay&&item.review_rating?`<span>★ ${esc(item.review_rating)} rating</span>`:''}</div>${isTrip&&stays.length?`<div class="journey-stay-preview">${stays.slice(0,2).map(s=>`<span>⌂ ${esc(s.property_name||'Suggested stay')}</span>`).join('')}</div>`:''}<button class="journey-open" type="button">${isTrip?'Explore stays & trip details':isStay?'View stay details':'Explore destination details'} <span>↗</span></button><small class="double-hint">Tip: double-click / double-tap this card to open details</small></div>`;
 const payload=isTrip?{kind:'trip',item}:{kind:isStay?'stay':'destination',item};
 const descToggle=card.querySelector('.journey-description-toggle'),fullDesc=card.querySelector('.journey-full-description');descToggle.addEventListener('click',()=>{const opening=fullDesc.hidden;fullDesc.hidden=!opening;descToggle.setAttribute('aria-expanded',String(opening));descToggle.textContent=opening?'View less −':'View more ＋';});card.querySelector('.journey-open').addEventListener('click',()=>openDetail(payload));
 let tapTimer=null;card.addEventListener('dblclick',()=>openDetail(payload));
 // Touch double-tap support without making the first tap navigate away.
 card.addEventListener('touchend',()=>{const now=Date.now();if(tapTimer&&now-tapTimer<360){openDetail(payload);tapTimer=null}else tapTimer=now},{passive:true});
 host.appendChild(card);
});
})();