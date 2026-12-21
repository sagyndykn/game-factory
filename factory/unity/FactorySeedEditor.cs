using System.IO;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;

public static class FactorySeed
{
    public static void Create()
    {
        Directory.CreateDirectory("Assets/Scenes");
        Directory.CreateDirectory("Assets/Resources");
        var texture = new Texture2D(32, 32, TextureFormat.RGBA32, false);
        var pixels = new Color32[32 * 32];
        for (int i = 0; i < pixels.Length; i++) pixels[i] = new Color32(255, 255, 255, 255);
        texture.SetPixels32(pixels);
        texture.Apply();
        File.WriteAllBytes("Assets/Resources/FactorySquare.png", texture.EncodeToPNG());
        Object.DestroyImmediate(texture);
        AssetDatabase.ImportAsset("Assets/Resources/FactorySquare.png", ImportAssetOptions.ForceSynchronousImport);
        var importer = (TextureImporter)AssetImporter.GetAtPath("Assets/Resources/FactorySquare.png");
        importer.textureType = TextureImporterType.Sprite;
        importer.spritePixelsPerUnit = 32;
        importer.SaveAndReimport();

        var scene = EditorSceneManager.NewScene(NewSceneSetup.EmptyScene, NewSceneMode.Single);
        var camera = new GameObject("Main Camera");
        camera.tag = "MainCamera";
        camera.transform.position = new Vector3(0, 0, -10);
        var view = camera.AddComponent<Camera>();
        view.orthographic = true;
        view.backgroundColor = new Color(0.09f, 0.12f, 0.2f);
        view.clearFlags = CameraClearFlags.SolidColor;
        camera.AddComponent<AudioListener>();
        var path = "Assets/Scenes/Main.unity";
        if (!EditorSceneManager.SaveScene(scene, path)) throw new System.Exception("Unable to save scene");
        EditorBuildSettings.scenes = new[] { new EditorBuildSettingsScene(path, true) };
        AssetDatabase.SaveAssets();
        EditorApplication.Exit(0);
    }
}
