"""Create and compile a disposable Unity copy for a queued prototype."""
import os
import json
import re
import math
import shutil
import subprocess
from pathlib import Path

import unity_project
import procedural_assets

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
        if not isinstance(scene,dict) or set(scene) not in ({'background','objects'}, {'background','objects','assets'}):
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
        if 'assets' in scene:
            procedural_assets.validate(scene['assets'], scene['objects'])
        elif any('sprite' in obj for obj in scene['objects']):
            raise ValueError('Объект ссылается на отсутствующие ресурсы')
    return files,scene


def files_from_response(source):
    return parse_response(source)[0]


def scene_builder(scene):
    def color(value):
        return ','.join(str(int(value[i:i+2],16)) for i in (1,3,5)) + ',255'
    statements = []
    imports = []
    assets = scene.get('assets', {'sprites':[], 'animations':[], 'sounds':[]})
    for index, item in enumerate(assets['sprites']):
        path = 'Assets/Resources/FactoryGenerated/'+item['name']+'.png'
        imports.append('AssetDatabase.ImportAsset("%s",ImportAssetOptions.ForceSynchronousImport); '
                       'var importer%d = (TextureImporter)AssetImporter.GetAtPath("%s"); '
                       'importer%d.textureType = TextureImporterType.Sprite; importer%d.spritePixelsPerUnit = 64; '
                       'importer%d.SaveAndReimport(); var generated%d = AssetDatabase.LoadAssetAtPath<Sprite>("%s"); '
                       'if (generated%d == null) throw new System.Exception("Sprite unavailable");' %
                       (path,index,path,index,index,index,index,path,index))
    for item in assets['sounds']:
        path = 'Assets/Resources/FactoryGenerated/'+item['name']+'.wav'
        imports.append('AssetDatabase.ImportAsset("%s",ImportAssetOptions.ForceSynchronousImport); '
                       'if (AssetDatabase.LoadAssetAtPath<AudioClip>("%s") == null) '
                       'throw new System.Exception("Sound unavailable");' % (path,path))
    sprite_names = {item['name']:i for i,item in enumerate(assets['sprites'])}
    object_indices = {item['name']:i for i,item in enumerate(scene['objects'])}
    for index, obj in enumerate(scene['objects']):
        sprite = 'generated'+str(sprite_names[obj['sprite']]) if obj.get('sprite') else 'square'
        statements.append(
            'var item%d = new GameObject("%s"); item%d.transform.position = new Vector3(%sf,%sf,0); '
            'item%d.transform.localScale = Vector3.one * %sf; '
            'var sprite%d = item%d.AddComponent<SpriteRenderer>(); '
            'sprite%d.sprite = %s; sprite%d.color = new Color32(%s);' %
            (index, obj['name'], index, float(obj['x']), float(obj['y']), index, float(obj['scale']),
             index,index,index,sprite,index,color(obj['color'])))
    for index,item in enumerate(assets['animations']):
        target = object_indices[item['target']]
        obj = scene['objects'][target]
        path = 'Assets/Resources/FactoryGenerated/'+item['name']+'.anim'
        statements.append('var clip%d = new AnimationClip(); clip%d.legacy = true; clip%d.wrapMode = WrapMode.Loop;' % (index,index,index))
        if item['preset']=='pulse':
            for axis in ('x','y'):
                statements.append('clip%d.SetCurve("",typeof(Transform),"m_LocalScale.%s",new AnimationCurve(new Keyframe(0,%sf),new Keyframe(.5f,%sf),new Keyframe(1,%sf)));' %
                                  (index,axis,float(obj['scale']),float(obj['scale'])*1.12,float(obj['scale'])))
        else:
            statements.append('clip%d.SetCurve("",typeof(Transform),"m_LocalPosition.y",new AnimationCurve(new Keyframe(0,%sf),new Keyframe(.5f,%sf),new Keyframe(1,%sf)));' %
                              (index,float(obj['y']),float(obj['y'])+.25,float(obj['y'])))
        statements.append('AssetDatabase.CreateAsset(clip%d,"%s"); var anim%d=item%d.AddComponent<Animation>(); '
                          'anim%d.AddClip(clip%d,"%s"); anim%d.clip=clip%d; anim%d.playAutomatically=true;' %
                          (index,path,index,target,index,index,item['name'],index,index,index))
    return """
using System.IO;
using UnityEngine;
using UnityEditor;
using UnityEditor.SceneManagement;
public static class FactorySceneBuilder {
    public static void Create() {
        Directory.CreateDirectory("Assets/Scenes");
        Directory.CreateDirectory("Assets/Resources");
        var texture = new Texture2D(32,32,TextureFormat.RGBA32,false);
        var pixels = new Color32[1024];
        for (int i=0;i<pixels.Length;i++) pixels[i]=new Color32(255,255,255,255);
        texture.SetPixels32(pixels); texture.Apply();
        File.WriteAllBytes("Assets/Resources/FactoryGeneratedSquare.png",texture.EncodeToPNG());
        Object.DestroyImmediate(texture);
        AssetDatabase.ImportAsset("Assets/Resources/FactoryGeneratedSquare.png",ImportAssetOptions.ForceSynchronousImport);
        var importer = (TextureImporter)AssetImporter.GetAtPath("Assets/Resources/FactoryGeneratedSquare.png");
        importer.textureType = TextureImporterType.Sprite;
        importer.spritePixelsPerUnit = 32;
        importer.SaveAndReimport();
        var square = AssetDatabase.LoadAssetAtPath<Sprite>("Assets/Resources/FactoryGeneratedSquare.png");
        if (square == null) throw new System.Exception("Sprite unavailable");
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
        manifest = destination/'Packages'/'manifest.json'
        settings = json.loads(manifest.read_text(encoding='utf-8-sig'))
        settings.setdefault('dependencies', {}).setdefault('com.unity.modules.imageconversion', '1.0.0')
        if scene.get('assets'):
            settings['dependencies'].setdefault('com.unity.modules.animation','1.0.0')
            settings['dependencies'].setdefault('com.unity.modules.audio','1.0.0')
            procedural_assets.write(scene['assets'], destination/'Assets'/'Resources'/'FactoryGenerated')
        manifest.write_text(json.dumps(settings,ensure_ascii=False,indent=2),encoding='utf8')
        helper = destination/'Assets'/'Editor'/'FactorySceneBuilder.cs'
        if helper.exists() or (destination/'Assets'/'Scenes'/'FactoryGenerated.unity').exists() or (destination/'Assets'/'Resources'/'FactoryGeneratedSquare.png').exists():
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
        if not (destination/'Assets/Scenes/FactoryGenerated.unity').is_file() or not (destination/'Assets/Resources/FactoryGeneratedSquare.png').is_file():
            raise ValueError('Unity не сохранил сцену или ресурс; журнал: '+str(scene_log))
        for item in scene.get('assets', {}).get('animations', []):
            if not (destination/'Assets'/'Resources'/'FactoryGenerated'/(item['name']+'.anim')).is_file():
                raise ValueError('Unity не сохранил анимацию; журнал: '+str(scene_log))
    return destination, log
