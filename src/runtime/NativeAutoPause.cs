using GlobalEnums;
using UnityEngine;

// Application suspension requests the original pause flow, never an Esc pulse
// or an unpause. Keep a rejected request only in the same gameplay scene so a
// transient original pause guard can finish before the request is retried.
[DefaultExecutionOrder(-10000)]
public sealed class NativeAutoPause : MonoBehaviour
{
    GameManager pendingGame;
    string pendingScene;

    // Silksong exposes GameState as a property; Hollow Knight as a field.
    static GameState State(GameManager game)
    {
#if HOLLOW_KNIGHT
        return game.gameState;
#else
        return game.GameState;
#endif
    }

    public static bool EnsurePaused(GameManager game)
    {
        if (!game) return false;
        if (game.isPaused || State(game) == GameState.PAUSED) return true;
        if (State(game) != GameState.PLAYING) return false;
        // StartCoroutine advances the original iterator immediately. Its pause
        // state is committed before its first yield, making repeated requests
        // harmless without modifying the game's own transition or guards.
#if HOLLOW_KNIGHT
        game.StartCoroutine(game.PauseGameToggle());
#else
        game.StartCoroutine(game.PauseGameToggle(playSound: false));
#endif
        return game.isPaused || State(game) == GameState.PAUSED;
    }

    internal void OnApplicationPause(bool paused)
    {
        if (paused) RequestPause("background");
        else ApplyPending();
    }

    internal void OnApplicationFocus(bool focused)
    {
        if (!focused) RequestPause("focus-lost");
        else ApplyPending();
    }

    internal void Update() { ApplyPending(); }

    void RequestPause(string source)
    {
        var game = GameManager.UnsafeInstance;
        if (!game) return;
        if (game.isPaused || State(game) == GameState.PAUSED)
        {
            pendingGame = null;
            if (NativePreferences.CompatibilityLogs)
                Debug.Log("NATIVE_PAUSE: kept existing pause; source=" + source + "; scene=" + game.sceneName);
            return;
        }
        if (State(game) != GameState.PLAYING) return;
        if (pendingGame != game || pendingScene != game.sceneName)
        {
            pendingGame = game;
            pendingScene = game.sceneName;
            if (NativePreferences.CompatibilityLogs)
                Debug.Log("NATIVE_PAUSE: requested; source=" + source + "; scene=" + pendingScene);
        }
        ApplyPending();
    }

    void ApplyPending()
    {
        var game = pendingGame;
        if (!game || game != GameManager.UnsafeInstance || game.sceneName != pendingScene ||
            game.isPaused || State(game) != GameState.PLAYING)
        {
            pendingGame = null;
            return;
        }
        if (!EnsurePaused(game)) return;
        pendingGame = null;
        if (NativePreferences.CompatibilityLogs)
            Debug.Log("NATIVE_PAUSE: paused; scene=" + game.sceneName);
    }
}
