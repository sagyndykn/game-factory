import React, {useEffect, useState} from 'react';

const fields = [
  ['build','Версия сборки','text'], ['country','Страна, например KZ','text'],
  ['channel','Канал привлечения','text'], ['currency','Валюта, например KZT','text'],
  ['cohort_date','Дата начала когорты','date'], ['observation_days','Дней наблюдения','number'],
  ['started','Начали первую партию','number'], ['finished','Завершили первую партию','number'],
  ['replayed','Начали вторую партию','number'], ['d1_eligible','Доступны для оценки D1','number'],
  ['d1_returned','Вернулись на следующий день','number'], ['net_revenue','Поступления после комиссий','money'],
  ['acquisition_cost','Расходы на привлечение','money'], ['other_cost','Прочие затраты','money'],
];
const empty = Object.fromEntries(fields.map(([key])=>[key,'']));
const initial = {...empty,country:'KZ',currency:'KZT'};
const fmt = m => m.percent === null ? 'Нет данных' : m.percent+'% ('+m.numerator+' из '+m.denominator+')';

export default function Cohorts({project, api, action, busy}) {
  const [form,setForm] = useState(initial);
  const [cohort,setCohort] = useState(null);
  const [history,setHistory] = useState([]);
  const [base,setBase] = useState('');
  const [variant,setVariant] = useState('');
  const [comparison,setComparison] = useState(null);
  const [error,setError] = useState('');
  const [events,setEvents] = useState(null);
  useEffect(()=>{let alive=true; api('cohorts?id='+encodeURIComponent(project))
    .then(r=>{if(alive){setCohort(r.cohort);setHistory(r.history||[])}})
    .catch(e=>{if(alive)setError(e.message)}); return ()=>{alive=false}},[project]);
  useEffect(()=>{let alive=true; api('device-events?id='+encodeURIComponent(project))
    .then(r=>{if(alive)setEvents(r.events)})
    .catch(e=>{if(alive)setError(e.message)}); return ()=>{alive=false}},[project]);
  function change(key,value) {setForm(current=>({...current,[key]:value}));}
  async function save() {
    const data = {};
    for(const [key,,type] of fields) {
      const value = form[key].trim();
      data[key] = type==='number'||type==='money' ? (value===''?null:Number(value)) : value;
    }
    const result = await api('cohorts',{id:project,cohort:data});
    setCohort(result.cohort);
    setHistory((await api('cohorts?id='+encodeURIComponent(project))).history||[]);
  }
  return <section className="panel"><div className="panel-title"><h3>Результаты игроков и экономика</h3></div>
    <p className="hint">Одна запись — одна когорта, версия, страна, канал и период. Неизвестные числа оставьте пустыми.</p>
    {error&&<p role="alert">{error}</p>}
    <div className="idea-detail"><strong>События тестового устройства</strong>
      <p>Локальные тестовые сеансы, включая автоматические проверки. Это не данные игроков и не доход.</p>
      <button className="secondary" disabled={busy} onClick={()=>action(async()=>{
        const result=await api('device-events',{id:project});setEvents(result.events);
      })}>Считать события с устройства</button>
      {events&&<p>Сборка {events.build} · сеансов: {events.sessions}<br/>
        Сеансов с началом: {events.events.round_start}, с завершением: {events.events.round_finish}, с повтором: {events.events.round_replay}<br/>
        Тестовая награда предложена: {events.events.reward_offered}, выбрана: {events.events.reward_accepted}, выдана: {events.events.reward_granted}<br/>
        Сеансов с тестовым показом: {events.events.ad_impression ?? 'нет данных'}, с событием оценки тестовой рекламы: {events.events.ad_paid_test ?? 'нет данных'}<br/>
        Доход: нет данных</p>}
    </div>
    {cohort&&<div className="idea-detail"><strong>{cohort.data.country} · {cohort.data.build} · {cohort.data.channel} · {cohort.data.cohort_date} · {cohort.data.observation_days} дней</strong>
      <p>Завершили первую партию: {fmt(cohort.metrics.completion)}<br/>Начали вторую: {fmt(cohort.metrics.replay)}<br/>Вернулись на следующий день: {fmt(cohort.metrics.d1)}</p>
      <p>Поступления на начавшего: {cohort.metrics.revenue_per_player ?? 'нет данных'} {cohort.data.currency}<br/>Поступления минус указанные затраты: {cohort.metrics.result ?? 'нет данных'} {cohort.data.currency}</p></div>}
    {history.length>=2&&<details className="idea-detail"><summary>Сравнить версии</summary>
      <p className="hint">Выберите две независимые группы. Страна, канал, валюта и период наблюдения должны совпадать.</p>
      <div className="advance">{[['Базовая группа',base,setBase],['Новая группа',variant,setVariant]].map(([label,value,set])=><label key={label}>{label}<select value={value} onChange={e=>{set(e.target.value);setComparison(null)}}><option value="">Выберите запись</option>{history.map(c=><option key={c.id} value={c.id}>#{c.id} · {c.data.build} · {c.data.country} · {c.data.cohort_date}</option>)}</select></label>)}
      <button className="secondary" disabled={busy||!base||!variant||base===variant} onClick={()=>action(async()=>{setComparison(null);const r=await api('cohorts/compare?id='+encodeURIComponent(project)+'&base='+encodeURIComponent(base)+'&variant='+encodeURIComponent(variant));setComparison(r.comparison)})}>Сравнить</button></div>
      {comparison&&<div><p>Базовая: {comparison.baseline.build}, {comparison.baseline.cohort_date}, начавших {comparison.baseline.started ?? 'нет данных'}. Новая: {comparison.variant.build}, {comparison.variant.cohort_date}, начавших {comparison.variant.started ?? 'нет данных'}.</p>
      <p>Изменение завершения: {comparison.completion_pp ?? 'нет данных'} п.п. · повтора: {comparison.replay_pp ?? 'нет данных'} п.п. · D1: {comparison.d1_pp ?? 'нет данных'} п.п.<br/>Изменение поступлений на начавшего: {comparison.revenue_per_player_delta ?? 'нет данных'} {comparison.baseline.currency}.<br/>Изменение результата после указанных затрат на начавшего: {comparison.margin_per_player_delta ?? 'нет данных'} {comparison.baseline.currency}.</p>
      <p className="hint">Разница описывает введённые группы. Состав игроков, разные даты и малый размер выборки могут влиять на результат.</p></div>}
    </details>}
    <details><summary>Записать результаты когорты</summary><div style={{display:'grid',gridTemplateColumns:'repeat(auto-fit,minmax(190px,1fr))',gap:12,margin:'12px 0'}}>
      {fields.map(([key,label,type])=><label key={key} style={{display:'grid',gap:4,fontSize:13}}>{label}<input type={type==='money'?'number':type} min={type==='number'||type==='money'?0:undefined} step={type==='money'?'0.01':undefined} value={form[key]} onChange={e=>change(key,e.target.value)}/></label>)}
    </div><p className="hint">D1 — только игроки, для которых прошёл следующий календарный день. Затраты и поступления в одной валюте и за один период. Тестовые сессии исключите.</p>
    <button className="secondary" disabled={busy} onClick={()=>action(save)}>Сохранить запись</button></details>
  </section>;
}
