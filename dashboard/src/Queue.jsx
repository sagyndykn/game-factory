import React, {useEffect, useState} from 'react';

const labels = {waiting:'Ожидает', ready:'Готова', running:'В работе', completed:'Завершена', failed:'Требует внимания'};

export default function Queue({project, api, action, busy}) {
  const [tasks, setTasks] = useState(null);
  const [error, setError] = useState('');
  const [selected, setSelected] = useState('');
  const [note, setNote] = useState('');
  const [version, setVersion] = useState(0);
  useEffect(()=>{
    let active = true, timer;
    async function update() {
      try {
        const data = await api('plan?id='+encodeURIComponent(project));
        if(active) {setTasks(data.tasks); setError('');}
      } catch(e) {if(active) setError(e.message);}
      finally {if(active) timer = setTimeout(update, 3000);}
    }
    update();
    return ()=>{active=false; clearTimeout(timer);};
  },[project,version]);
  const current = tasks?.find(t=>t.id===selected);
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
    {tasks&&<><p className="hint">Локальная передача проверит заполненные brief.md и design.md. История попыток сохраняется после перезапуска.</p>
    <div className="plan-list">{tasks.map(t=><div className="plan-row" key={t.id}><div><strong>{t.title}</strong><small>{t.role} · {t.waiting_for.length?'Ожидает '+t.waiting_for.join(', '):t.summary||''}</small>
    {t.status==='running'&&<small>Ожидаемый файл: {t.expected}</small>}{t.inputs.map(i=><small key={i.task}>Вход: {i.result||i.summary}</small>)}{t.result&&<small>Результат: {t.result}</small>}</div><span>{labels[t.status]} {t.attempt?'· '+t.attempt:''}</span></div>)}</div>
    <div className="advance"><select aria-label="Задача" value={selected} onChange={e=>{setSelected(e.target.value);setNote('');}}><option value="">Выберите задачу</option>
    {tasks.filter(t=>t.id!=='release'&&['running','failed','ready'].includes(t.status)).map(t=><option key={t.id} value={t.id}>{t.title}</option>)}</select>
    {current?.status==='running'?<><input aria-label="Краткий результат или причина остановки" value={note} onChange={e=>setNote(e.target.value)} placeholder="Результат или причина остановки"/><button disabled={busy||!note.trim()} onClick={()=>submit('queue/finish')}>Передать результат</button><button disabled={busy||!note.trim()} onClick={()=>submit('queue/fail')}>Прервать попытку</button></>:<button disabled={busy||!current||!['ready','failed'].includes(current.status)} onClick={()=>submit('queue/claim')}>{current?.status==='failed'?'Начать новую попытку':'Взять задачу'}</button>}</div></>}
  </section>;
}
