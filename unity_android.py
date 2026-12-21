"""Build a development APK and run an explicit device launch check."""
import os
import re
import secrets
import shutil
import sqlite3
import subprocess
import threading
import time
import zipfile
from contextlib import closing
from contextlib import nullcontext
from pathlib import Path

import pipeline
import unity_worker

BUILDER = r"""
using System;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEditor.Build.Reporting;
using UnityEditor.SceneManagement;

public static class FactoryAndroidBuild {
    public static void Build() {
        var args = Environment.GetCommandLineArgs();
        string Arg(string key) { var i = Array.IndexOf(args, key); if (i < 0 || i + 1 >= args.Length) throw new Exception("Missing " + key); return args[i + 1]; }
        if (File.Exists("Assets/GameFactory/FactoryRewardedAds.cs")) {
            var type = AppDomain.CurrentDomain.GetAssemblies().Select(a => a.GetType("GoogleMobileAds.Editor.GoogleMobileAdsSettings")).FirstOrDefault(t => t != null);
            if (type == null) throw new Exception("Google Mobile Ads settings unavailable");
            var method = type.GetMethod("LoadInstance", System.Reflection.BindingFlags.Static | System.Reflection.BindingFlags.NonPublic);
            if (method == null) throw new Exception("Google Mobile Ads settings method unavailable");
            var instance = method.Invoke(null, null) as UnityEngine.Object;
            var serialized = new SerializedObject(instance);
            var field = serialized.FindProperty("adMobAndroidAppId");
            if (field == null) throw new Exception("Google Mobile Ads Android App ID setting unavailable");
            field.stringValue = "ca-app-pub-3940256099942544~3347511713";
            serialized.ApplyModifiedPropertiesWithoutUndo();
            EditorUtility.SetDirty(instance);
            AssetDatabase.SaveAssets();
        }
        var scenes = EditorBuildSettings.scenes.Where(s => s.enabled).Select(s => s.path).ToArray();
        if (scenes.Length == 0) {
            Directory.CreateDirectory("Assets/GameFactory");
            var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
            if (!EditorSceneManager.SaveScene(scene, "Assets/GameFactory/Bootstrap.unity")) throw new Exception("Scene save failed");
            scenes = new[] { "Assets/GameFactory/Bootstrap.unity" };
        }
        PlayerSettings.SetApplicationIdentifier(BuildTargetGroup.Android, Arg("-factoryPackage"));
        EditorUserBuildSettings.buildAppBundle = false;
        EditorUserBuildSettings.exportAsGoogleAndroidProject = false;
        var result = BuildPipeline.BuildPlayer(new BuildPlayerOptions {
            scenes = scenes, locationPathName = Arg("-factoryOutput"), target = BuildTarget.Android,
            options = BuildOptions.Development
        });
        if (result.summary.result != BuildResult.Succeeded || result.summary.totalErrors != 0)
            throw new Exception("Android build failed: " + result.summary.result);
        EditorApplication.Exit(0);
    }
}
"""
DEVICE_LOCK = threading.Lock()


def connection(card):
    db = sqlite3.connect(card/'android.sqlite', timeout=10)
    db.row_factory = sqlite3.Row
    db.execute("""CREATE TABLE IF NOT EXISTS builds(
        id TEXT PRIMARY KEY, prototype INTEGER, status TEXT, apk TEXT,
        package TEXT, message TEXT, device_status TEXT, device_message TEXT)""")
    return db


def prototype(card):
    tasks = {t['id']: t for t in pipeline.describe(pipeline.load(card))}
    p = tasks['prototype']
    if p['status'] != 'completed' or tasks['quality']['status'] != 'completed':
        raise ValueError('Сначала завершите прототип и проверки Unity')
    number = p.get('attempt')
    if type(number) is not int or number < 1:
        raise ValueError('Нет проверенной попытки прототипа')
    directory = card/'unity-attempts'/str(number)
    if directory.resolve() != card.resolve()/'unity-attempts'/str(number):
        raise ValueError('Недопустимый путь прототипа')
    version_file = directory/'ProjectSettings'/'ProjectVersion.txt'
    if not version_file.is_file() or not (directory/'Assets'/'GameFactory'/unity_worker.SCRIPT).is_file():
        raise ValueError('Файлы прототипа не найдены')
    lines = version_file.read_text(encoding='utf-8-sig').splitlines()
    if not lines or not re.fullmatch(r'm_EditorVersion: [A-Za-z0-9.]+',lines[0]):
        raise ValueError('Не найдена версия Unity')
    version = lines[0].split(': ',1)[1]
    exe = unity_worker.editor(version)
    android = exe.parent/'Data'/'PlaybackEngines'/'AndroidPlayer'
    if not android.is_dir():
        raise ValueError('Для этой версии Unity не установлен Android Build Support')
    return number,directory,exe,android


def latest(card):
    with closing(connection(card)) as db:
        row = db.execute('SELECT * FROM builds ORDER BY rowid DESC LIMIT 1').fetchone()
        return dict(row) if row else None


def recover(card):
    path = card/'android.sqlite'
    if not path.is_file():
        return
    with closing(connection(card)) as db, db:
        db.execute("UPDATE builds SET status='failed',message='Сервер остановился во время сборки; запустите новую попытку.' WHERE status='running'")
        db.execute("UPDATE builds SET device_status='failed',device_message='Сервер остановился во время проверки; проверьте устройство.' WHERE device_status='running'")
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='rounds'").fetchone():
            db.execute("UPDATE rounds SET status='failed',message='Сервер остановился во время проверки партии.' WHERE status='running'")


def start(card):
    number, source, editor, _ = prototype(card)
    build_id = secrets.token_hex(8)
    package = 'com.gamefactory.test.p' + build_id
    with closing(connection(card)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if db.execute("SELECT 1 FROM builds WHERE status='running' OR device_status='running'").fetchone():
            raise ValueError('Сборка или проверка уже выполняется')
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='rounds'").fetchone() and db.execute("SELECT 1 FROM rounds WHERE status='running'").fetchone():
            raise ValueError('Проверка партии ещё выполняется')
        db.execute("INSERT INTO builds(id,prototype,status,package) VALUES(?,?,'running',?)",
                   (build_id,number,package))

    def run():
        try:
            root = card/'android-builds'/build_id
            root.mkdir(parents=True, exist_ok=False)
            copy = root/'project'
            copy.mkdir()
            for name in ('Assets','Packages','ProjectSettings'):
                src = source/name
                for item in src.rglob('*'):
                    if item.is_symlink() or getattr(item.stat(follow_symlinks=False), 'st_file_attributes', 0) & 0x400:
                        raise ValueError('Проект содержит ссылку: '+str(item))
                shutil.copytree(src,copy/name)
            helper = copy/'Assets'/'Editor'/'GameFactoryAndroidBuild.cs'
            if helper.exists():
                raise ValueError('Файл сборщика уже существует')
            helper.parent.mkdir(parents=True,exist_ok=True)
            helper.write_text(BUILDER,encoding='utf8')
            apk, log = root/'game.apk', root/'unity-android.log'
            cmd = [str(editor),'-batchmode','-nographics','-quit','-buildTarget','Android',
                   '-projectPath',str(copy.resolve()),'-executeMethod','FactoryAndroidBuild.Build',
                   '-factoryOutput',str(apk.resolve()),'-factoryPackage',package,'-logFile',str(log.resolve())]
            with subprocess.Popen(cmd,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                                  creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)) as proc:
                try:
                    guard = nullcontext()
                    if os.name == 'nt':
                        from writer_windows import lifetime
                        guard = lifetime(proc)
                    with guard:
                        result = proc.wait(timeout=1800)
                    if result:
                        raise subprocess.CalledProcessError(result,cmd)
                finally:
                    if proc.poll() is None:
                        proc.kill()
            if not apk.is_file() or apk.stat().st_size == 0:
                raise ValueError('Unity не создал APK; журнал: '+str(log))
            with zipfile.ZipFile(apk) as archive:
                if 'AndroidManifest.xml' not in archive.namelist():
                    raise ValueError('APK не содержит AndroidManifest.xml')
            with closing(connection(card)) as db, db:
                db.execute("UPDATE builds SET status='completed',apk=?,message=? WHERE id=?",
                           (apk.relative_to(card).as_posix(),'APK создан; журнал: '+str(log.resolve()),build_id))
        except Exception as exc:
            message = str(exc)[:700] + '; журнал сборки: ' + str((card/'android-builds'/build_id/'unity-android.log').resolve())
            with closing(connection(card)) as db, db:
                db.execute("UPDATE builds SET status='failed',message=? WHERE id=?",
                           (message,build_id))
    threading.Thread(target=run,daemon=True).start()
    return {'id':build_id}


def adb_for(card):
    _,_,_,android = prototype(card)
    adb = android/'SDK'/'platform-tools'/('adb.exe' if os.name == 'nt' else 'adb')
    if not adb.is_file():
        raise ValueError('ADB не найден в Android SDK редактора Unity')
    return str(adb)


def check_device(card):
    if not DEVICE_LOCK.acquire(blocking=False):
        raise ValueError('Другая проверка на устройстве уже выполняется')
    try:
        return _check_device(card)
    except BaseException:
        DEVICE_LOCK.release()
        raise


def _check_device(card):
    adb = adb_for(card)
    row = latest(card)
    if not row or row['status'] != 'completed':
        raise ValueError('Сначала создайте APK')
    result = subprocess.run([adb,'devices'],capture_output=True,text=True,timeout=15,check=True,
                            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
    devices = [line.split()[0] for line in result.stdout.splitlines()[1:]
               if len(line.split()) == 2 and line.split()[1] == 'device']
    if len(devices) != 1:
        raise ValueError('Подключите и авторизуйте ровно одно Android-устройство через USB')
    serial = devices[0]
    apk = card/row['apk']
    if apk.resolve() != card.resolve()/'android-builds'/row['id']/'game.apk' or not apk.is_file():
        raise ValueError('APK не найден')
    with closing(connection(card)) as db, db:
        db.execute('BEGIN IMMEDIATE')
        if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='rounds'").fetchone() and db.execute("SELECT 1 FROM rounds WHERE status='running'").fetchone():
            raise ValueError('Проверка партии ещё выполняется')
        cur = db.execute("UPDATE builds SET device_status='running' WHERE id=? AND status='completed' AND (device_status IS NULL OR device_status != 'running')",(row['id'],))
        if not cur.rowcount:
            raise ValueError('Проверка устройства уже выполняется')
    def run():
        def command(*args):
            return subprocess.run([adb,'-s',serial,*args],capture_output=True,text=True,timeout=120,check=True,
                                  creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0)).stdout.strip()
        try:
            existing = subprocess.run([adb,'-s',serial,'shell','pm','path',row['package']],
                                      capture_output=True,text=True,timeout=15,
                                      creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            if existing.returncode == 0 and 'package:' in existing.stdout:
                raise ValueError('Приложение с таким идентификатором уже установлено')
            command('install',str(apk))
            output = command('shell','monkey','-p',row['package'],'-c','android.intent.category.LAUNCHER','1')
            if 'Events injected: 1' not in output:
                raise ValueError('Не удалось запустить приложение: '+output[-300:])
            time.sleep(2)
            if not command('shell','pidof',row['package']):
                raise ValueError('Процесс приложения не обнаружен после запуска')
            message = 'APK установлен, процесс запущен на устройстве. Игровые действия требуют отдельной проверки.'
            status = 'completed'
        except Exception as exc:
            status, message = 'failed',str(exc)[:1000]
        try:
            with closing(connection(card)) as db, db:
                db.execute('UPDATE builds SET device_status=?,device_message=? WHERE id=?',(status,message,row['id']))
        finally:
            DEVICE_LOCK.release()
    threading.Thread(target=run,daemon=True).start()
    return {'id':row['id']}
