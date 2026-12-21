import React, {useEffect, useState} from 'react';

export default function UnitySetup({project, api, action, busy}) {
  const [info,setInfo] = useState(null);
  const [path,setPath] = useState('');
  const [ads,setAds] = useState(true);
  const [error,setError] = useState('');
  const [seed,setSeed] = useState(null);
  const [editors,setEditors] = useState([]);
  const [version,setVersion] = useState('');
  const [refresh,setRefresh] = useState(0);
  useEffect(()=>{
    let active=true;
    api('unity-project?id='+encodeURIComponent(project)).then(data=>{
      if(active) setInfo(data);
    }).catch(e=>{if(active && !e.message.includes('Сначала подключите')) setError(e.message)});
    return ()=>{active=false};
  },[project]);
  useEffect(()=>{
    let active=true, timer;
    async function update() {
      try {
        const data=await api('unity-seed?id='+encodeURIComponent(project));
        if(active) {
          setSeed(data.seed);
          setEditors(data.editors);
          setVersion(current=>current||data.editors[0]||'');
          if(data.seed?.status==='completed') {
            const connected=await api('unity-project?id='+encodeURIComponent(project));
            if(active) setInfo(connected);
          }
        }
      } catch(e) {if(active) setError(e.message)}
      finally {if(active) timer=setTimeout(update,3000)}
    }
    update();
    return ()=>{active=false; clearTimeout(timer)};
  },[project,refresh]);
  return <div className="idea-detail">
    <strong>Unity и тестовая реклама</strong>
    {error&&<p role="alert">{error}</p>}
    {info?<p>{info.path} · Unity {info.version} · {info.admob_test?'тестовая реклама включена':'реклама отключена'}</p>:
      <div><p>Создайте основу проекта или подключите существующий проект. В работе используется копия.</p>
      <select aria-label="Версия Unity" value={version} onChange={e=>setVersion(e.target.value)}>
        {editors.length===0&&<option value="">Редактор не найден</option>}
        {editors.map(item=><option key={item} value={item}>{item}</option>)}
      </select>
      <button className="secondary" disabled={busy||!version||seed?.status==='running'} onClick={()=>action(async()=>{
        await api('unity-seed',{id:project,version,admob_test:ads});setRefresh(n=>n+1);
      })}>Создать проект с нуля</button>
      {seed&&<p>{seed.status==='running'?'Создаём сцену и ресурс…':seed.message}</p>}
      <input aria-label="Путь к Unity-проекту" value={path} onChange={e=>setPath(e.target.value)} placeholder="C:\Games\MyProject"/>
      <label style={{display:'block',margin:'8px 0'}}><input type="checkbox" checked={ads} onChange={e=>setAds(e.target.checked)}/> Тестовая добровольная реклама</label>
      <button className="secondary" disabled={busy||!path.trim()||seed?.status==='running'} onClick={()=>action(async()=>{
        setInfo(await api('unity-project',{id:project,path:path.trim(),admob_test:ads}));
      })}>Подключить проект</button></div>}
  </div>;
}
