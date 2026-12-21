import React, {useEffect, useState} from 'react';

export default function UnitySetup({project, api, action, busy}) {
  const [info,setInfo] = useState(null);
  const [path,setPath] = useState('');
  const [ads,setAds] = useState(true);
  const [error,setError] = useState('');
  useEffect(()=>{
    let active=true;
    api('unity-project?id='+encodeURIComponent(project)).then(data=>{
      if(active) setInfo(data);
    }).catch(e=>{if(active && !e.message.includes('Сначала подключите')) setError(e.message)});
    return ()=>{active=false};
  },[project]);
  return <div className="idea-detail">
    <strong>Unity и тестовая реклама</strong>
    {error&&<p role="alert">{error}</p>}
    {info?<p>{info.path} · Unity {info.version} · {info.admob_test?'тестовая реклама включена':'реклама отключена'}</p>:
      <div><p>Подключите отдельный существующий Unity-проект. В работе используется его копия.</p>
      <input aria-label="Путь к Unity-проекту" value={path} onChange={e=>setPath(e.target.value)} placeholder="C:\Games\MyProject"/>
      <label style={{display:'block',margin:'8px 0'}}><input type="checkbox" checked={ads} onChange={e=>setAds(e.target.checked)}/> Тестовая добровольная реклама</label>
      <button className="secondary" disabled={busy||!path.trim()} onClick={()=>action(async()=>{
        setInfo(await api('unity-project',{id:project,path:path.trim(),admob_test:ads}));
      })}>Подключить проект</button></div>}
  </div>;
}
