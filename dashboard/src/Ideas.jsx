import React, {useEffect, useState} from 'react';
import {Check, ExternalLink, Globe2, Lightbulb, RefreshCw, X} from 'lucide-react';
import './ideas.css';

function PlanDetails({idea}) {
  return <details><summary>План разработки и риски</summary>
    {idea.spec&&<ul><li><b>Правила:</b> {idea.spec.rules}</li><li><b>Окончание:</b> {idea.spec.end}</li><li><b>Первый прототип:</b> {idea.spec.prototype}</li></ul>}
    <ol>{idea.plan.map((step,i)=><li key={i}><b>{step.role}:</b> {step.task}</li>)}</ol>
    <p>Проверка: заранее выбрать аудиторию, способ набора, критерии и считать доли завершивших партию, повторивших и вернувшихся на следующий день.</p>
    <p>Экономика: после игрового теста оценить чистую выручку на игрока и стоимость привлечения. Значения пока неизвестны.</p>
    <ul>{idea.risks.map((risk,i)=><li key={i}>{risk}</li>)}</ul>
  </details>
}

export default function Ideas({api, action, busy, setPage, setSelected}) {
  const [country,setCountry]=useState('us'), [report,setReport]=useState(null), [choice,setChoice]=useState(null), [loading,setLoading]=useState(true), [error,setError]=useState('');
  useEffect(()=>{api('market').then(r=>{setReport(r.report);if(r.report?.country)setCountry(r.report.country)}).catch(e=>setError(e.message)).finally(()=>setLoading(false))},[]);
  const date = value => {try{return new Intl.DateTimeFormat('ru-RU',{dateStyle:'medium',timeStyle:'short'}).format(new Date(value))}catch{return value}};
  return <div className="idea-workspace">
    <div className="panel research-panel"><div className="panel-title"><div><span className="kicker">ИССЛЕДОВАНИЕ РЫНКА</span><h3>От данных к игровой гипотезе</h3></div><Globe2 size={20} color="#6ca780"/></div>
      <p className="hint">Исследуем публичные рейтинги игр в App Store, а затем подберём идеи по обнаруженным механикам. Это снимок одного магазина, а не прогноз успеха в Android.</p>
      <div className="research-controls"><label>Страна <select value={country} onChange={e=>setCountry(e.target.value)}><option value="us">США</option><option value="gb">Великобритания</option><option value="ca">Канада</option></select></label><button className="primary" disabled={busy||loading} onClick={()=>action(async()=>{setError('');const r=await api('market/research',{country});setReport(r.report)})}><RefreshCw size={16}/> {busy?'Исследуем…':'Исследовать и предложить'}</button></div>
      <small>Без платных запросов. Шаблонный подбор по ключевым словам; автоматический запуск внешних моделей не выполняется.</small>
      {error&&<div className="research-error" role="alert">{error}</div>}
    </div>
    {report&&<><div className="research-summary"><div><span className="kicker">ПОСЛЕДНИЙ СРЕЗ</span><h3>{report.country_name} · {date(report.created_at)}</h3><p>{report.method}</p></div><span className="badge neutral">РЕЙТИНГИ: {report.sources.length}</span></div>
      <div className="source-list">{report.sources.map(s=><a href={s.url} target="_blank" rel="noreferrer" key={s.id}>{s.title} · {s.games.length} игр <ExternalLink size={13}/></a>)}{report.errors.map(e=><span className="research-error" key={e.source}>Не получен источник: {e.source}. {e.error}</span>)}</div>
      <div className="panel research-limits"><strong>Изменения в рейтингах</strong>{report.comparison?<><p>Сравнение со срезом от {date(report.comparison.previous_at)}. Позиции показывают движение в рейтинге, но не количество игроков.</p>{report.comparison.charts.map(c=><p key={c.title}><b>{c.title}:</b> новых в выборке — {c.new_entries}; поднялись: {c.risers.length?c.risers.map(x=>`${x.name} (${x.from} → ${x.to})`).join(', '):'нет данных о росте'}.</p>)}</>:<p>Пока недостаточно истории. Повторите исследование той же страны не раньше чем через сутки, чтобы сравнить позиции.</p>}</div>
      <div className="idea-grid">{report.ideas.map(idea=><article className="panel idea-card" key={idea.id}><div className="idea-head"><div className="next-icon"><Lightbulb size={18}/></div><span className="badge neutral">{idea.signal}</span></div><h3>{idea.name}</h3><p>{idea.mechanic}</p><div className="idea-detail"><strong>Своя особенность</strong><p>{idea.twist}</p></div><div className="idea-detail"><strong>Гипотеза монетизации</strong><p>{idea.monetization}</p></div><div className="idea-detail"><strong>Сигналы в рейтингах</strong><p>Совпадений по словам: {idea.matches}. Это не оценка числа игроков.</p>{idea.evidence.map(e=><a className="evidence-link" href={e.url} target="_blank" rel="noreferrer" key={e.url}>{e.name} · {e.chart}, #{e.rank} <ExternalLink size={12}/></a>)}</div><PlanDetails idea={idea}/>{report.approvals?.[idea.id]?<button className="secondary" onClick={()=>{setSelected(report.approvals[idea.id].project_id);setPage('project')}}><Check size={15}/> Открыть созданный проект</button>:<button className="dark-button" onClick={()=>setChoice(idea)}>Выбрать идею</button>}</article>)}</div>
      <div className="panel research-limits"><strong>Как читать результаты</strong><ul>{report.limitations.map((x,i)=><li key={i}>{x}</li>)}</ul></div></>}
    {choice&&<div className="modal-bg"><div className="modal"><div className="panel-title"><div><span className="kicker">ВАШЕ РЕШЕНИЕ</span><h3>Согласовать «{choice.name}»?</h3></div><button className="icon-button" onClick={()=>setChoice(null)}><X size={20}/></button></div><p>Будут созданы карточка, план и очередь задач. Первый шаг станет готов к работе. Платные агенты и публикация автоматически не запускаются: исполнитель и контроль бюджета ещё не подключены.</p><div className="modal-actions"><button className="secondary" onClick={()=>setChoice(null)}>Пока нет</button><button className="primary" disabled={busy} onClick={()=>action(async()=>{const r=await api('market/approve',{report_id:report.id,idea_id:choice.id,approved:true});setReport(r.report);setChoice(null);setSelected(r.result.project_id);setPage('project')})}>Согласовать и подготовить</button></div></div></div>}
  </div>
}
