using System;
using System.Collections.Generic;
using UnityEngine;

// Created only when requested. Disabled diagnostics have no IMGUI callback,
// sample clock, text layout, string formatting or preference polling per frame.
public sealed class NativeDiagnosticOverlay : MonoBehaviour
{
    static readonly Queue<string> lines = new Queue<string>();
    static string text = "";
    GUIStyle style;
    public static void Add(string message)
    {
        lines.Enqueue(message);
        while (lines.Count > 8) lines.Dequeue();
        text = string.Join("\n", lines.ToArray());
    }
    void OnGUI()
    {
        if (style == null) style = new GUIStyle(GUI.skin.label) { fontSize = Math.Max(14, Screen.height / 65), wordWrap = true };
        GUI.Label(new Rect(12, 12, Screen.width - 24, Screen.height * .4f), text, style);
    }
}
public sealed class NativePerformanceSampler : MonoBehaviour
{
    float elapsed;
    int frames;
    public static float FramesPerSecond { get; private set; }
    void LateUpdate()
    {
        elapsed += Time.unscaledDeltaTime;
        frames++;
        if (elapsed >= 1f) { FramesPerSecond = frames / elapsed; frames = 0; elapsed = 0f; }
    }
}
