"""Create and compile a disposable Unity copy for a queued prototype."""
import os
import json
import re
import math
import shutil
import subprocess
from pathlib import Path

import unity_project
import assets_catalog

SCRIPT = 'FactoryGame.cs'

def parse_response(source):
    if not isinstance(source, str) or len(source.encode('utf8')) > 30000:
        raise ValueError('Игровые файлы превышают лимит')
    if source.lstrip().startswith('{'):
        try:
            payload = json.loads(source)
        except json.JSONDecodeError as exc:
            raise ValueError('Неверный формат игровых файлов') from exc
        if not isinstance(payload, dict) or set(payload) - {'files','scene'} or not isinstance(payload.get('files'), list):
            raise ValueError('Ожидается список игровых файлов')
        entries = payload['files']
        scene = payload.get('scene')
    else:
        entries = [{'path':SCRIPT, 'content':source}]
        scene = None
    if not 1 <= len(entries) <= 8:
        raise ValueError('Допускается от одного до восьми файлов')
    files = {}
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != {'path','content'}:
            raise ValueError('Неверное описание файла')
        name,content = entry['path'],entry['content']
        if not isinstance(name,str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,63}\.cs',name):
            raise ValueError('Допускаются только имена C# файлов без каталогов')
        if name.lower() in {'factorytelemetry.cs','factoryrewardedads.cs'} or name.lower() in {x.lower() for x in files}:
            raise ValueError('Имя файла зарезервировано или повторяется')
        if not isinstance(content,str) or not content.strip() or re.search(r'\bUnityEditor\b',content):
            raise ValueError('Некорректный игровой файл')
        files[name] = content
    if SCRIPT not in files or 'RuntimeInitializeOnLoadMethod' not in files[SCRIPT]:
        raise ValueError('FactoryGame.cs должен запускаться при старте сцены')
    if scene is not None:
        if not isinstance(scene,dict) or set(scene) != {'background','objects'}:
            raise ValueError('Некорректное описание сцены')
        if not isinstance(scene['background'],str) or not re.fullmatch(r'#[0-9A-Fa-f]{6}',scene['background']):
            raise ValueError('Цвет сцены должен быть в формате #RRGGBB')
        if not isinstance(scene['objects'],list) or len(scene['objects']) > 16:
            raise ValueError('Допускается до 16 объектов сцены')
        names = set()
        for obj in scene['objects']:
            if not isinstance(obj,dict) or set(obj) not in ({'name','x','y','scale','color'}, {'name','x','y','scale','color','sprite'}):
                raise ValueError('Некорректный объект сцены')
            if not isinstance(obj['name'],str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,39}',obj['name']) or obj['name'] in names:
                raise ValueError('Имя объекта недопустимо или повторяется')
            names.add(obj['name'])
            if not isinstance(obj['color'],str) or not re.fullmatch(r'#[0-9A-Fa-f]{6}',obj['color']):
                raise ValueError('Неверный цвет объекта')
            for key,low,high in [('x',-20,20),('y',-20,20),('scale',0.1,10)]:
                if type(obj[key]) not in (float,int) or not math.isfinite(obj[key]) or not low <= obj[key] <= high:
                    raise ValueError('Координаты или размер объекта вне допустимых границ')
        for obj in scene['objects']:
            sprite = obj.get('sprite')
            if sprite is not None and (not isinstance(sprite, str) or not re.fullmatch(r'[A-Za-z0-9_/-]+\.png', sprite) or any(part in ('', '.', '..') for part in sprite.split('/'))):
                raise ValueError('Спрайт должен быть PNG из FactoryLibrary')
    return files,scene


def files_from_response(source):
    return parse_response(source)[0]


def scene_builder(scene):
    def color(value):
        return ','.join(str(int(value[i:i+2],16)) for i in (1,3,5)) + ',255'
    imports, statements = [], []
    for index, obj in enumerate(scene['objects']):
        statements.append('var item%d = new GameObject("%s"); item%d.transform.position = new Vector3(%sf,%sf,0); item%d.transform.localScale = Vector3.one * %sf;' %
                          (index,obj['name'],index,float(obj['x']),float(obj['y']),index,float(obj['scale'])))
        if obj.get('sprite'):
            path = 'Assets/Resources/FactoryLibrary/' + obj['sprite']
            imports.append('AssetDatabase.ImportAsset("%s",ImportAssetOptions.ForceSynchronousImport); var importer%d=(TextureImporter)AssetImporter.GetAtPath("%s"); if (importer%d == null) throw new System.Exception("Sprite unavailable"); importer%d.textureType=TextureImporterType.Sprite; importer%d.SaveAndReimport(); var resource%d=AssetDatabase.LoadAssetAtPath<Sprite>("%s"); if (resource%d == null) throw new System.Exception("Sprite unavailable");' %
                           (path,index,path,index,index,index,index,path,index))
            statements.append('var sprite%d=item%d.AddComponent<SpriteRenderer>(); sprite%d.sprite=resource%d; sprite%d.color=new Color32(%s);' %
                              (index,index,index,index,index,color(obj['color'])))
    return """
using System.IO;
using System.Linq;
using UnityEngine;
using UnityEditor;
using UnityEditor.SceneManagement;
public static class FactorySceneBuilder {
    static void CheckCatalogAssets() {
        string root = "Assets/Resources/FactoryLibrary";
        foreach (var pack in new[] { "puzzle", "calm_music", "blocky_characters" }) {
            string directory = root + "/" + pack;
            if (!Directory.Exists(directory)) continue;
            foreach (string file in Directory.GetFiles(directory)) {
                string path = file.Replace('\\\\', '/');
                string extension = Path.GetExtension(path).ToLowerInvariant();
                if (extension == ".png" && AssetDatabase.LoadAssetAtPath<Texture2D>(path) == null)
                    throw new System.Exception("Texture import failed: " + path);
                if (extension == ".ogg" && AssetDatabase.LoadAssetAtPath<AudioClip>(path) == null)
                    throw new System.Exception("Audio import failed: " + path);
                if (extension == ".fbx") {
                    var model = AssetDatabase.LoadAssetAtPath<GameObject>(path);
                    var clips = AssetDatabase.LoadAllAssetsAtPath(path).OfType<AnimationClip>().Where(c => !c.name.StartsWith("__preview__"));
                    if (model == null || !clips.Any()) throw new System.Exception("Animated model import failed: " + path);
                    if (!model.GetComponentsInChildren<Renderer>(true).Any(r => r.sharedMaterials.Any(m => m != null && m.mainTexture != null)))
                        throw new System.Exception("Model texture missing: " + path);
                }
            }
        }
    }
    public static void Create() {
        CheckCatalogAssets();
        Directory.CreateDirectory("Assets/Scenes");
        %s
        var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene,NewSceneMode.Single);
        var camera = new GameObject("Main Camera");
        camera.tag = "MainCamera"; camera.transform.position = new Vector3(0,0,-10);
        var view = camera.AddComponent<Camera>();
        view.orthographic = true; view.clearFlags = CameraClearFlags.SolidColor;
        view.backgroundColor = new Color32(%s);
        camera.AddComponent<AudioListener>();
        %s
        var path = "Assets/Scenes/FactoryGenerated.unity";
        if (!EditorSceneManager.SaveScene(scene,path)) throw new System.Exception("Scene save failed");
        EditorBuildSettings.scenes = new[] { new EditorBuildSettingsScene(path,true) };
        AssetDatabase.SaveAssets();
        EditorApplication.Exit(0);
    }
}
""" % ('\n'.join(imports), color(scene['background']), '\n'.join(statements))


def editor(version):
    base = Path(os.environ.get('UNITY_HUB_EDITORS', r'C:\Program Files\Unity\Hub\Editor'))
    binary = base / version / 'Editor' / ('Unity.exe' if os.name == 'nt' else 'Unity')
    if not binary.is_file():
        raise ValueError('Не найден редактор Unity версии ' + version)
    return binary


def prepare(card):
    info = unity_project.inspect(card)
    editor(info['version'])
    return info


def build(card, attempt, source, info, active):
    files, scene = parse_response(source)
    root = Path(info['path'])
    destination = card / 'unity-attempts' / str(attempt)
    if destination.exists():
        raise ValueError('Папка попытки уже существует')
    destination.mkdir(parents=True)
    for name in ('Assets','Packages','ProjectSettings'):
        src = root / name
        for item in src.rglob('*'):
            if item.is_symlink() or getattr(item.stat(follow_symlinks=False), 'st_file_attributes', 0) & 0x400:
                raise ValueError('Unity-проект содержит ссылку: ' + str(item))
        shutil.copytree(src,destination/name)
    assets_catalog.copy_to_unity(card, destination)
    if info.get('admob_test'):
        manifest = destination/'Packages'/'manifest.json'
        settings = json.loads(manifest.read_text(encoding='utf-8-sig'))
        if (destination/'Assets'/'GoogleMobileAds').exists():
            raise ValueError('В исходном проекте уже есть ресурсы рекламного SDK; используйте чистый проект')
        deps = settings.setdefault('dependencies', {})
        if 'com.google.ads.mobile' in deps and deps['com.google.ads.mobile'] != '11.7.0':
            raise ValueError('Найдена другая версия рекламного SDK')
        deps['com.google.ads.mobile'] = '11.7.0'
        registries = settings.setdefault('scopedRegistries', [])
        if any('com.google' in r.get('scopes', []) and r.get('url') != 'https://package.openupm.com' for r in registries):
            raise ValueError('Обнаружен другой реестр com.google')
        if not any(r.get('url') == 'https://package.openupm.com' and 'com.google' in r.get('scopes', []) for r in registries):
            registries.append({'name':'OpenUPM', 'url':'https://package.openupm.com', 'scopes':['com.google']})
        manifest.write_text(json.dumps(settings,ensure_ascii=False,indent=2),encoding='utf8')
    if scene:
        (destination/'factory-scene.json').write_text(json.dumps(scene,ensure_ascii=False,indent=2),encoding='utf8')
        for obj in scene['objects']:
            if obj.get('sprite') and not (destination/'Assets'/'Resources'/'FactoryLibrary'/obj['sprite']).is_file():
                raise ValueError('Не найден готовый спрайт: '+obj['sprite'])
        helper = destination/'Assets'/'Editor'/'FactorySceneBuilder.cs'
        if helper.exists() or (destination/'Assets'/'Scenes'/'FactoryGenerated.unity').exists():
            raise ValueError('В проекте уже существуют файлы сцены фабрики')
        helper.parent.mkdir(parents=True,exist_ok=True)
        helper.write_text(scene_builder(scene),encoding='utf8')
    target = destination / 'Assets' / 'GameFactory'
    if target.exists():
        raise ValueError('В проекте уже есть Assets/GameFactory')
    target.mkdir()
    for name, content in files.items():
        (target / name).write_text(content,encoding='utf8')
    shutil.copyfile(Path(__file__).resolve().parent/'factory'/'unity'/'FactoryTelemetry.cs',
                    target/'FactoryTelemetry.cs')
    if info.get('admob_test'):
        shutil.copyfile(Path(__file__).resolve().parent/'factory'/'unity'/'FactoryRewardedAds.cs',
                        target/'FactoryRewardedAds.cs')
    log = destination / 'unity-compile.log'
    args = [str(editor(info['version'])), '-batchmode', '-nographics', '-quit',
            '-projectPath', str(destination.resolve()), '-logFile', str(log.resolve())]
    flags = getattr(subprocess,'CREATE_NO_WINDOW',0)
    with subprocess.Popen(args,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,creationflags=flags) as proc:
        try:
            from contextlib import nullcontext
            guard = nullcontext()
            if os.name == 'nt':
                from writer_windows import lifetime
                guard = lifetime(proc)
            with guard:
                import time
                deadline = time.monotonic()+600
                while proc.poll() is None:
                    if not active() or time.monotonic()>deadline:
                        raise ValueError('Проверка прервана или превысила 10 минут')
                    time.sleep(.5)
        finally:
            if proc.poll() is None:
                proc.kill()
        if proc.returncode:
            raise ValueError('Unity вернул код %s. Журнал: %s' % (proc.returncode,log))
    if not log.is_file():
        raise ValueError('Unity не создал журнал компиляции')
    text = log.read_text(encoding='utf-8',errors='replace')
    if re.search(r'error CS\d+|Scripts have compiler errors|Compilation failed',text,re.I):
        raise ValueError('Unity обнаружил ошибки компиляции. Журнал: '+str(log))
    if not (destination / 'Library' / 'ScriptAssemblies' / 'Assembly-CSharp.dll').is_file():
        raise ValueError('Unity не создал сборку скриптов. Журнал: '+str(log))
    if scene:
        scene_log = destination/'unity-scene.log'
        args = [str(editor(info['version'])), '-batchmode', '-nographics', '-quit',
                '-projectPath', str(destination.resolve()), '-executeMethod', 'FactorySceneBuilder.Create',
                '-logFile', str(scene_log.resolve())]
        with subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                              creationflags=flags) as proc:
            try:
                guard = nullcontext()
                if os.name == 'nt':
                    from writer_windows import lifetime
                    guard = lifetime(proc)
                with guard:
                    import time
                    deadline = time.monotonic()+600
                    while proc.poll() is None:
                        if not active() or time.monotonic()>deadline:
                            raise ValueError('Создание сцены остановлено или превысило лимит времени')
                        time.sleep(.5)
            finally:
                if proc.poll() is None: proc.kill()
            if proc.returncode:
                raise ValueError('Unity не создал сцену; журнал: '+str(scene_log))
        if not (destination/'Assets/Scenes/FactoryGenerated.unity').is_file():
            raise ValueError('Unity не сохранил сцену; журнал: '+str(scene_log))
    return destination, log
