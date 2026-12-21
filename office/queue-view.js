const box = document.createElement('details');
box.style.cssText = 'position:fixed;bottom:12px;left:12px;z-index:9999;background:#191f30;color:#fff;padding:10px 14px;border-radius:8px;font:13px system-ui;max-height:48vh;max-width:min(90vw,520px);overflow:auto';
const title = document.createElement('summary');
title.textContent = 'Очередь Game Factory';
const list = document.createElement('ul');
box.append(title,list);
document.body.append(box);
const labels = {ready:'готова', waiting:'ожидает', running:'в работе', completed:'завершена', failed:'ошибка'};
async function refresh() {
  if(!box.open) return;
  try {
    const data = await (await fetch('/api/factory-queue')).json();
    list.replaceChildren();
    if(!data.connected || !data.tasks.length) list.textContent = data.connected?'Очередь пуста':'Панель недоступна';
    for(const task of data.tasks) {
      const item = document.createElement('li');
      item.textContent = [task.project,task.role,task.title,labels[task.status],task.result||task.summary].filter(Boolean).join(' · ');
      list.append(item);
    }
  } catch {list.textContent = 'Нет связи с офисом';}
}
box.addEventListener('toggle',refresh);
setInterval(refresh,2500);
