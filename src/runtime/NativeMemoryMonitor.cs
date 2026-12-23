using System;
using System.Globalization;
using System.Runtime.InteropServices;
using UnityEngine;
using UnityEngine.SceneManagement;

// iOS ends the game when its footprint reaches the device's memory limit.
// The original SceneLoad.TryClearMemory already unloads unused assets and
// collects garbage on every scene transition; this adds the same on iOS
// memory warnings, which can arrive mid-scene (opening the map, for example).
// With Diagnostic Logs, footprint and headroom are logged at scene changes,
// every 10 s and at each new 50 MB high, so a log ending in a kill shows the
// last level reached.
public sealed class NativeMemoryMonitor : MonoBehaviour
{
#if UNITY_IOS && !UNITY_EDITOR
    [DllImport("__Internal")] static extern void NativeMemory_Read(out ulong footprint, out ulong available);
#else
    static void NativeMemory_Read(out ulong footprint, out ulong available) { footprint = available = 0; }
#endif
    const float CleanupInterval = 10f, SampleInterval = .25f, ReportInterval = 10f;
    const ulong HighStep = 50UL << 20;
    float lastCleanup = float.NegativeInfinity, nextSample, nextReport;
    ulong peak, high;

    public static void Read(out ulong footprint, out ulong available) { NativeMemory_Read(out footprint, out available); }
    public static string Megabytes(ulong bytes) { return (bytes >> 20).ToString(CultureInfo.InvariantCulture); }

    void Awake()
    {
        Application.lowMemory += LowMemory;
        // Sampling and scene hooks exist only for logs; cleanup needs neither.
        enabled = NativePreferences.ResourceLogs;
        if (!enabled) return;
        // Qualified: Hollow Knight has its own global SceneManager class.
        UnityEngine.SceneManagement.SceneManager.sceneLoaded += SceneLoaded;
        UnityEngine.SceneManagement.SceneManager.sceneUnloaded += SceneUnloaded;
        Log("monitor started; " + Snapshot());
    }

    // Sent by the touch controls' Options panel through UnitySendMessage.
    void SetPerformanceOverlay(string value)
    {
        var overlay = GetComponent<NativePerformanceOverlay>();
        if (value == "1" && !overlay) gameObject.AddComponent<NativePerformanceOverlay>();
        else if (value != "1" && overlay) Destroy(overlay);
    }

    void OnDestroy()
    {
        Application.lowMemory -= LowMemory;
        UnityEngine.SceneManagement.SceneManager.sceneLoaded -= SceneLoaded;
        UnityEngine.SceneManagement.SceneManager.sceneUnloaded -= SceneUnloaded;
    }

    void LowMemory()
    {
        float now = Time.realtimeSinceStartup;
        bool clean = now - lastCleanup >= CleanupInterval;
        if (NativePreferences.ResourceLogs) Log("iOS memory warning; cleanup=" + clean + "; " + Snapshot());
        if (!clean) return;
        lastCleanup = now;
        Resources.UnloadUnusedAssets().completed += operation =>
        {
            GC.Collect();
            if (NativePreferences.ResourceLogs)
                Log("cleanup finished in " + (Time.realtimeSinceStartup - now).ToString("F2", CultureInfo.InvariantCulture) + "s; " + Snapshot());
        };
    }

    void Update()
    {
        float now = Time.realtimeSinceStartup;
        if (now < nextSample) return;
        nextSample = now + SampleInterval;
        ulong footprint, available;
        Read(out footprint, out available);
        if (footprint > peak) peak = footprint;
        if (footprint >= high + HighStep)
        {
            high = footprint - footprint % HighStep;
            Log("new high; " + Snapshot());
        }
        if (now < nextReport) return;
        nextReport = now + ReportInterval;
        Log("peak since last report=" + Megabytes(peak) + " MB; " + Snapshot());
        peak = 0;
    }

    static void SceneLoaded(Scene scene, LoadSceneMode mode) { Log("scene loaded " + scene.name + " (" + mode + "); " + Snapshot()); }
    static void SceneUnloaded(Scene scene) { Log("scene unloaded " + scene.name + "; " + Snapshot()); }

    static string Snapshot()
    {
        ulong footprint, available;
        Read(out footprint, out available);
        int bundles = 0;
        foreach (var bundle in AssetBundle.GetAllLoadedAssetBundles()) bundles++;
        return "scene=" + UnityEngine.SceneManagement.SceneManager.GetActiveScene().name + "; footprint=" + Megabytes(footprint) + " MB; available="
            + Megabytes(available) + " MB; textures=" + Megabytes(Texture.currentTextureMemory) + " MB; bundles=" + bundles
            + "; managed=" + Megabytes((ulong)GC.GetTotalMemory(false)) + " MB";
    }

    static void Log(string message) { Debug.Log("NATIVE_MEMORY: " + message); }
}

// Exists only while the overlay is on, set in Settings or the touch controls'
// Options panel. Frame rate and memory (footprint / limit) in the top-right
// corner, refreshed twice a second.
public sealed class NativePerformanceOverlay : MonoBehaviour
{
    GUIStyle style;
    string text = "";
    float elapsed;
    int frames;

    void Awake() { useGUILayout = false; }

    void Update()
    {
        elapsed += Time.unscaledDeltaTime;
        frames++;
        if (elapsed < .5f) return;
        ulong footprint, available;
        NativeMemoryMonitor.Read(out footprint, out available);
        text = Mathf.RoundToInt(frames / elapsed) + " FPS   " + Gigabytes(footprint)
            + (available > 0 ? " / " + Gigabytes(footprint + available) : "") + " GB";
        elapsed = 0f;
        frames = 0;
    }

    void OnGUI()
    {
        if (Event.current.type != EventType.Repaint) return;
        if (style == null) style = new GUIStyle(GUI.skin.label) { fontSize = Math.Max(12, Screen.height / 60), alignment = TextAnchor.UpperRight };
        // safeArea uses a bottom-left origin; IMGUI uses top-left.
        Rect safe = Screen.safeArea;
        var area = new Rect(safe.x, Screen.height - safe.yMax + 6, safe.width - 10, style.fontSize * 2);
        Color color = GUI.color;
        GUI.color = Color.black;
        GUI.Label(new Rect(area.x + 1, area.y + 1, area.width, area.height), text, style);
        GUI.color = color;
        GUI.Label(area, text, style);
    }

    static string Gigabytes(ulong bytes) { return (bytes / 1073741824.0).ToString("F2", CultureInfo.InvariantCulture); }
}
