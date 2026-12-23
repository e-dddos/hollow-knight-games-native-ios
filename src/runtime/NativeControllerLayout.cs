using System;
using System.Runtime.InteropServices;
using UnityEngine;
using UnityEngine.InputSystem;
using UnityEngine.InputSystem.Layouts;
using UnityEngine.InputSystem.LowLevel;

// Unity picks its iOS DualShock 4 and DualSense layouts by exact product name.
// Over USB iPadOS names a DualShock 4 "Wireless Controller", so Unity used the
// generic layout: no touchpad, and the games saw an unknown (Xbox-style) pad.
// For a generic iOS controller, ask GameController what the controller is and
// use the PlayStation layout only when Apple's product category says so.
public static class NativeControllerLayout
{
    static bool installed;

    [DllImport("__Internal")] static extern string NativeController_LayoutFor(string product);
    [DllImport("__Internal")] static extern string NativeController_Describe();

    public static void Install()
    {
        if (installed) return;
        installed = true;
        InputSystem.onFindLayoutForDevice += FindLayout;
        // A controller connected before launch already has the generic layout.
        // Registering a more specific matcher (still the generic layout) makes
        // Unity look it up again, which runs FindLayout; Unity keeps its device
        // ID. Other controllers with this name keep the generic layout.
        InputSystem.RegisterLayoutMatcher("iOSGameController", new InputDeviceMatcher()
            .WithInterface("iOS").WithDeviceClass("iOSGameController").WithProduct("Wireless Controller"));
    }

    static string FindLayout(ref InputDeviceDescription description, string matchedLayout,
        InputDeviceExecuteCommandDelegate executeDeviceCommand)
    {
        if (description.interfaceName != "iOS" || description.deviceClass != "iOSGameController" ||
            matchedLayout != "iOSGameController" || string.IsNullOrEmpty(description.product))
            return null;
        string layout;
        try { layout = NativeController_LayoutFor(description.product); }
        catch (Exception ex)
        {
            Debug.LogWarning("NATIVE_INPUT: Controller category lookup failed: " + ex.Message);
            return null;
        }
        if (string.IsNullOrEmpty(layout)) return null;
        if (NativePreferences.CompatibilityLogs)
            Debug.Log("NATIVE_INPUT: product=" + description.product + " is a " + layout + " by its GameController category");
        return layout;
    }

    // Diagnostics: the GameController view of every connected controller.
    public static string DescribeControllers()
    {
        try { return NativeController_Describe(); }
        catch (Exception ex) { return "unavailable: " + ex.Message; }
    }
}
