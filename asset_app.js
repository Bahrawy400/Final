// DD/MM/YYYY date fields with a native calendar picker.
document.addEventListener('DOMContentLoaded',()=>{
  const dates=[...document.querySelectorAll('.date-input')];
  dates.forEach(input=>{
    const wrap=document.createElement('div'); wrap.className='date-field';
    input.parentNode.insertBefore(wrap,input); wrap.appendChild(input);
    const picker=document.createElement('input'); picker.type='date'; picker.className='calendar-native'; picker.tabIndex=-1; picker.setAttribute('aria-hidden','true');
    const button=document.createElement('button'); button.type='button'; button.className='calendar-button'; button.setAttribute('aria-label','اختيار التاريخ من التقويم'); button.title='اختيار التاريخ'; button.innerHTML='<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3.5" y="5" width="17" height="16" rx="2"/><path d="M7.5 3v4M16.5 3v4M3.5 9.5h17M8 13h2m4 0h2m-8 4h2m4 0h2"/></svg>';
    wrap.append(picker,button);
    const toISO=value=>{const m=(value||'').match(/^(\d{2})\/(\d{2})\/(\d{4})$/);return m?`${m[3]}-${m[2]}-${m[1]}`:'';};
    const toDisplay=value=>{const m=(value||'').match(/^(\d{4})-(\d{2})-(\d{2})$/);return m?`${m[3]}/${m[2]}/${m[1]}`:'';};
    button.addEventListener('click',event=>{event.preventDefault();picker.value=toISO(input.value); if(typeof picker.showPicker==='function') picker.showPicker(); else {picker.focus();picker.click();}});
    picker.addEventListener('change',()=>{if(picker.value){input.value=toDisplay(picker.value);input.setCustomValidity('');input.dispatchEvent(new Event('change',{bubbles:true}));input.dispatchEvent(new Event('input',{bubbles:true}));}});
    input.addEventListener('input',()=>{
      const digits=input.value.replace(/\D/g,'').slice(0,8); let value=digits;
      if(digits.length>4)value=digits.slice(0,2)+'/'+digits.slice(2,4)+'/'+digits.slice(4);
      else if(digits.length>2)value=digits.slice(0,2)+'/'+digits.slice(2);
      input.value=value;
    });
    input.addEventListener('blur',()=>{
      if(!input.value)return;
      const match=input.value.match(/^(\d{2})\/(\d{2})\/(\d{4})$/);
      if(!match){input.setCustomValidity('اكتب التاريخ بصيغة DD/MM/YYYY');return;}
      const [,d,m,y]=match,dt=new Date(Number(y),Number(m)-1,Number(d));
      const valid=dt.getFullYear()===Number(y)&&dt.getMonth()===Number(m)-1&&dt.getDate()===Number(d);
      input.setCustomValidity(valid?'':'التاريخ غير صحيح');
    });
    input.addEventListener('input',()=>input.setCustomValidity(''));
  });
  const start=document.querySelector('#start'),end=document.querySelector('#end');
  if(start&&end){
    const toDate=v=>{const m=(v||'').match(/^(\d{2})\/(\d{2})\/(\d{4})$/);return m?new Date(+m[3],+m[2]-1,+m[1]):null;};
    end.addEventListener('blur',()=>{const a=toDate(start.value),b=toDate(end.value);if(a&&b&&b<a)end.setCustomValidity('تاريخ النهاية يجب ألا يسبق تاريخ البداية.');});
    start.addEventListener('input',()=>end.setCustomValidity(''));
  }
});
