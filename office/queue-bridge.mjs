import {readFile} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';

const roles = {scope:'producer', design:'game-designer', monetization:'monetization',
  prototype:'unity-developer', quality:'quality-engineer', playtest:'analyst', decision:'producer'};
let rows = [], connected = false;
export function factoryTasks() {
  return rows.filter(t=>t.attempt && roles[t.id]).map(t=>({
    id:'factory/'+t.project+'/'+t.id+'/'+t.attempt, agentId:roles[t.id], agentName:t.role,
    status:t.status, phase:t.status==='running'?'thinking':'idle', workspace:t.project,
    createdAt:t.started_at, updatedAt:t.completed_at||t.started_at, finishedAt:t.completed_at,
    prompt:t.title, lastMessage:t.summary||t.title, events:[], usage:null, threadId:null,
  })).sort((a,b)=>b.updatedAt.localeCompare(a.updatedAt));
}
export function attachQueue(app, notify, indexPath) {
  let previous = '';
  async function poll() {
    try {
      const response = await fetch('http://127.0.0.1:8765/api/office-queue', {signal:AbortSignal.timeout(2500)});
      if (!response.ok) throw new Error();
      const data = await response.json();
      if (!Array.isArray(data.tasks)) throw new Error();
      rows = data.tasks;
      connected = true;
    } catch { connected = false; rows = []; }
    const signature = JSON.stringify([connected, rows]);
    if (signature !== previous) { previous = signature; notify(); }
    setTimeout(poll, 2000).unref();
  }
  poll();
  app.get('/api/factory-queue', (_req,res)=>res.json({connected,tasks:rows}));
  app.get('/factory-queue.js', (_req,res)=>res.sendFile(fileURLToPath(new URL('./queue-view.js',import.meta.url))));
  app.get('/', async (_req,res,next)=>{
    try {
      const html = await readFile(indexPath,'utf8');
      res.type('html').send(html.replace('</body>', '<script type="module" src="/factory-queue.js"></script></body>'));
    } catch(error) {next(error);}
  });
}
