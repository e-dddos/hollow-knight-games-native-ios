using System;
using System.Collections;
using System.IO;
using System.Runtime.InteropServices;
using UnityEngine;
using UnityEngine.SceneManagement;

// Hollow Knight keeps every scene and asset in the app's own Data folder, so
// unlike Silksong there is no resource pack or Addressables catalog to check.
// This installs input and diagnostics, then the original game runs unchanged.
public sealed class NativeBootstrap : MonoBehaviour
{
    static string logPath, fatal;
    static bool installed, booted;
    static long logBytes;
#if UNITY_IOS && !UNITY_EDITOR
    [DllImport("__Internal")] static extern void NativeTouchControls_Install();
#endif

    [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.BeforeSplashScreen)]
    public static void Install()
    {
        if (installed) return;
        installed = true;
        NativePreferences.Initialize();
        logPath = Path.Combine(Application.persistentDataPath, "native.log");
        try { File.WriteAllText(logPath, "Native compatibility startup (Hollow Knight)\n"); } catch { }
        Application.logMessageReceived += Log;
        if (NativePreferences.ResourceLogs || NativePreferences.StartupDetails)
        {
            // Qualified: Hollow Knight has its own global SceneManager class.
            UnityEngine.SceneManagement.SceneManager.sceneLoaded += (scene, mode) => Step("Scene loaded: " + scene.name);
            UnityEngine.SceneManagement.SceneManager.sceneUnloaded += scene => Step("Scene unloaded: " + scene.name);
        }
        try { NativeInputCompatibility.Install(); }
        catch (Exception ex) { fatal = ex.ToString(); Debug.LogException(ex); }
    }

    [RuntimeInitializeOnLoadMethod(RuntimeInitializeLoadType.AfterSceneLoad)]
    public static void Boot()
    {
        if (booted) return;
        booted = true;
        var host = new GameObject("NativeCompatibilityBoundary");
        DontDestroyOnLoad(host);
        host.AddComponent<NativeBootstrap>();
        host.AddComponent<NativeAutoPause>();
        host.AddComponent<NativeMemoryMonitor>();
        if (NativePreferences.PerformanceOverlay) host.AddComponent<NativePerformanceOverlay>();
        if (NativePreferences.StartupDetails) host.AddComponent<NativeDiagnosticOverlay>();
        if (NativePreferences.ResourceLogs) host.AddComponent<NativePerformanceSampler>();
    }

    IEnumerator Start()
    {
        yield return null;
        yield return null;
        if (fatal != null) { NativePreferences.Show(6, fatal); yield break; }
#if UNITY_IOS && !UNITY_EDITOR
        NativeTouchControls_Install();
#endif
        Step("Touch controls installed; the original game owns startup");
        if (NativePreferences.ResourceLogs)
            while (true)
            {
                yield return new WaitForSecondsRealtime(10);
                Step("scene=" + UnityEngine.SceneManagement.SceneManager.GetActiveScene().name + "; fps=" + NativePerformanceSampler.FramesPerSecond.ToString("F1")
                    + "; targetFPS=" + Application.targetFrameRate + "; render=" + Display.main.renderingWidth + "x" + Display.main.renderingHeight
                    + "; managedMB=" + GC.GetTotalMemory(false) / 1048576);
            }
    }

    static void Step(string message)
    {
        if (NativePreferences.ResourceLogs || NativePreferences.StartupDetails) Debug.Log("NATIVE_BOOT: " + message);
    }

    static void Log(string message, string trace, LogType type)
    {
        bool error = type == LogType.Error || type == LogType.Exception || type == LogType.Assert;
        if (!error && !NativePreferences.Diagnostics) return;
        if (NativePreferences.StartupDetails) NativeDiagnosticOverlay.Add(message);
        if (logBytes >= 4 * 1024 * 1024) return;
        string line = type + ": " + message + "\n" + (error ? trace + "\n" : "");
        try { File.AppendAllText(logPath, line); logBytes += line.Length * 2; } catch { }
    }
}
