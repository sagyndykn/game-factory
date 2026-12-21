let target;
export function initialize(data) { target = data.target; }

// Extend only the pinned office server's public snapshots. Its persisted history stays private.
export async function load(url, context, next) {
  const result = await next(url, context);
  if (url !== target) return result;
  const snapshot = 'tasks: tasks.map(visible),';
  const staticFiles = "app.use(express.static(join(ROOT, 'dist')))";
  const source = Buffer.from(result.source).toString();
  if (!source.includes(snapshot) || !source.includes(staticFiles)) {
    throw new Error('Несовместимая версия 3D-офиса. Проверьте версию установщика.');
  }
  const bridge = new URL('./queue-bridge.mjs', import.meta.url).href;
  return {...result, source: "import { factoryTasks, attachQueue } from " + JSON.stringify(bridge) + ";\n" +
    source.replace(snapshot, 'tasks: [...factoryTasks(), ...tasks.map(visible)],')
      .replace(staticFiles, "attachQueue(app, notifyState, join(ROOT, 'dist/index.html'));\n  " + staticFiles)};
}
