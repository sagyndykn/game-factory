import React, {useEffect, useState} from 'react';
import UnitySetup from './UnitySetup.jsx';

const labels = {waiting:'Ожидает', ready:'Готова', running:'В работе', completed:'Завершена', failed:'Требует внимания'};

export default function Queue({project, api, action, busy}) {
  const [tasks, setTasks] = useState(null);
  const [error, setError] = useState('');
  const [selected, setSelected] = useState('');
  const [note, setNote] = useState('');
  const [version, setVersion] = useState(0);
  const [preview, setPreview] = useState(null);
  const [android, setAndroid] = useState(null);
  const [round, setRound] = useState(null);
  useEffect(()=>{
    let active = true, timer;
    async function update() {
      try {
        const data = await api('plan?id='+encodeURIComponent(project));
        if(active) {setTasks(data.tasks); setError('');}
        const build = await api('android-build?id='+encodeURIComponent(project));
        if(active) setAndroid(build.build);
        const roundResult = await api('android-round?id='+encodeURIComponent(project));
        if(active) setRound(roundResult.round);
      } catch(e) {if(active) setError(e.message);}
      finally {if(active) timer = setTimeout(update, 3000);}
    }
    update();
    return ()=>{active=false; clearTimeout(timer);};
  },[project,version]);
  const current = tasks?.find(t=>t.id===selected);
  const repair = current?.id==='prototype' && current.status==='completed' && tasks?.find(t=>t.id==='quality')?.status==='failed';
  function submit(endpoint, extra={}) {
    return action(async()=>{
      await api(endpoint,{id:project,task:selected,attempt:current?.attempt||0,summary:note,...extra});
      setVersion(v=>v+1); setNote('');
    });
  }
  return <section className="panel production-plan"><div className="panel-title"><h3>Очередь команды</h3>
    <button className="secondary" disabled={busy} onClick={()=>submit(tasks?'queue/local':'plan/create')}>
      {tasks?'Передать карточку и дизайн':'Создать план'}
    </button></div>
    {error&&<p role="alert">{error}</p>}
    <UnitySetup key={project} project={project} api={api} action={action} busy={busy}/>
    {tasks&&<><p className="hint">Локальная передача проверит заполненные brief.md и design.md. История попыток сохраняется после перезапуска.</p>
    <div className="plan-list">{tasks.map(t=><div className="plan-row" key={t.id}><div><strong>{t.title}</strong><small>{t.role} · {t.waiting_for.length?'Ожидает '+t.waiting_for.join(', '):t.summary||''}</small>
    {t.status==='running'&&<small>Ожидаемый файл: {t.expected}</small>}{t.inputs.map(i=><small key={i.task}>Вход: {i.result||i.summary}</small>)}{t.result&&<small>Результат: {t.result}</small>}</div><span>{labels[t.status]} {t.attempt?'· '+t.attempt:''}</span></div>)}</div>
    <div className="advance"><select aria-label="Задача" value={selected} onChange={e=>{setSelected(e.target.value);setNote('');setPreview(null);}}><option value="">Выберите задачу</option>
    {tasks.filter(t=>t.id!=='release'&&(['running','failed','ready'].includes(t.status)||(t.id==='prototype'&&t.status==='completed'&&tasks.find(q=>q.id==='quality')?.status==='failed'))).map(t=><option key={t.id} value={t.id}>{t.title}</option>)}</select>
    {current?.status==='running'?<><input aria-label="Краткий результат или причина остановки" value={note} onChange={e=>setNote(e.target.value)} placeholder="Результат или причина остановки"/><button disabled={busy||!note.trim()} onClick={()=>submit('queue/finish')}>Передать результат</button><button disabled={busy||!note.trim()} onClick={()=>submit('queue/fail')}>Прервать попытку</button></>:<button disabled={busy||!current||(!['ready','failed'].includes(current.status)&&!repair)} onClick={()=>submit('queue/claim')}>{repair?'Взять исправление':current?.status==='failed'?'Начать новую попытку':'Взять задачу'}</button>}</div></>}
    {current?.id==='quality'&&['ready','failed'].includes(current.status)&&<button className="secondary" disabled={busy} onClick={()=>submit('queue/test-unity')}>Запустить тесты Unity</button>}
    {tasks?.find(t=>t.id==='quality')?.status==='completed'&&<div className="idea-detail">
      <strong>Android</strong><p>{android?.message||'Соберите APK для проверки на телефоне.'}</p>
      {android?.apk&&<p>APK: games/{project}/{android.apk}</p>}
      {android?.device_message&&<p>{android.device_message}</p>}
      {round?.build===android?.id&&<p>Партия: {round.status==='running'?'проверяется':round.message}</p>}
      <button className="secondary" disabled={busy||android?.status==='running'||android?.device_status==='running'} onClick={()=>action(async()=>{await api('android/build',{id:project});setVersion(v=>v+1)})}>Собрать APK</button>
      {android?.status==='completed'&&<button className="secondary" disabled={busy||android?.device_status==='running'} onClick={()=>action(async()=>{await api('android/device',{id:project});setVersion(v=>v+1)})}>Проверить запуск на устройстве</button>}
      {android?.device_status==='completed'&&<button className="secondary" disabled={busy||(round?.build===android?.id&&round?.status==='running')} onClick={()=>action(async()=>{await api('android/round',{id:project});setVersion(v=>v+1)})}>Проверить партию и повтор</button>}
    </div>}
    {current&&['scope','design','monetization','prototype'].includes(selected)&&(['ready','failed'].includes(current.status)||repair)&&
      <div><button className="secondary" disabled={busy} onClick={()=>action(async()=>{
        setPreview(null);
        setPreview({...await api('queue/preview',{id:project,task:selected}),task:selected});
      })}>Посмотреть задание для CLI</button>
      {preview?.task===selected&&<div><p>{current.role} · {preview.expected} · {preview.prompt.length} знаков задания</p>
        <details><summary>Что получит исполнитель</summary><pre style={{whiteSpace:'pre-wrap'}}>{preview.prompt}</pre></details>
        <p>{preview.budget ? 'Бюджет в настройках: '+preview.budget+' USD. Стоимость попытки определяется вашим тарифом. Проверьте лимит у поставщика.' : 'Чтобы разрешать расходы, укажите бюджет в factory/policy.json и настройте лимит у поставщика.'}</p>
        <button className="primary" disabled={busy||!preview.budget} onClick={()=>action(async()=>{
          const ticket=preview.ticket; setPreview(null);
          await api('queue/execute',{id:project,task:selected,ticket,approved:true});
          setVersion(v=>v+1);
        })}>Разрешаю расход на одну попытку</button>
      </div>}</div>}
  </section>;
}
