#import <UIKit/UIKit.h>
#import <GameController/GameController.h>
#include "NativeControllerState.h"

static std::atomic<bool> ControllerActive{false};

@interface NativeTouchpadDevice : NSObject {
@public NativeControllerButtonState state;
}
@property(nonatomic, strong) GCController* controller;
@property(nonatomic, strong) GCControllerButtonInput* button;
@property(nonatomic, copy) GCControllerButtonValueChangedHandler previous;
@property(nonatomic, copy) GCControllerButtonValueChangedHandler installed;
@end

@implementation NativeTouchpadDevice
- (void)dealloc
{
    // Do not remove another consumer's handler if it replaced ours.
    if (self.button.pressedChangedHandler == self.installed)
        self.button.pressedChangedHandler = self.previous;
}
@end

static NSMutableArray<NativeTouchpadDevice*>* Touchpads;

static void AttachTouchpad(GCController* controller)
{
    for (NativeTouchpadDevice* device in Touchpads)
        if (device.controller == controller) return;
    GCExtendedGamepad* profile = controller.extendedGamepad;
    GCControllerButtonInput* button = nil;
    if ([profile isKindOfClass:GCDualSenseGamepad.class])
        button = ((GCDualSenseGamepad*)profile).touchpadButton;
    else if ([profile isKindOfClass:GCDualShockGamepad.class])
        button = ((GCDualShockGamepad*)profile).touchpadButton;
    if (!button) return;
    NativeTouchpadDevice* device = [NativeTouchpadDevice new];
    device.controller = controller;
    device.button = button;
    if (ControllerActive.load()) device->state.Set(button.pressed);
    device.previous = button.pressedChangedHandler;
    GCControllerButtonValueChangedHandler previous = device.previous;
    __weak NativeTouchpadDevice* weakDevice = device;
    device.installed = ^(GCControllerButtonInput* changed, float value, BOOL pressed) {
        NativeTouchpadDevice* live = weakDevice;
        if (live && ControllerActive.load()) live->state.Set(pressed);
        if (previous) previous(changed, value, pressed);
    };
    button.pressedChangedHandler = device.installed;
    [Touchpads addObject:device];
}

static void ClearTouchpads()
{
    for (NativeTouchpadDevice* device in Touchpads) device->state.Clear();
}

static void InitializeTouchpads()
{
    static dispatch_once_t once;
    dispatch_once(&once, ^{
        ControllerActive.store(UIApplication.sharedApplication.applicationState == UIApplicationStateActive);
        Touchpads = [NSMutableArray array];
        NSNotificationCenter* center = NSNotificationCenter.defaultCenter;
        [center addObserverForName:GCControllerDidConnectNotification object:nil queue:NSOperationQueue.mainQueue
            usingBlock:^(NSNotification* note) { AttachTouchpad(note.object); }];
        [center addObserverForName:GCControllerDidDisconnectNotification object:nil queue:NSOperationQueue.mainQueue
            usingBlock:^(NSNotification* note) {
                for (NSInteger i = (NSInteger)Touchpads.count - 1; i >= 0; --i)
                    if (Touchpads[(NSUInteger)i].controller == note.object)
                        [Touchpads removeObjectAtIndex:(NSUInteger)i];
            }];
        [center addObserverForName:UIApplicationWillResignActiveNotification object:nil queue:NSOperationQueue.mainQueue
            usingBlock:^(NSNotification* note) { ControllerActive.store(false); ClearTouchpads(); }];
        [center addObserverForName:UIApplicationDidBecomeActiveNotification object:nil queue:NSOperationQueue.mainQueue
            usingBlock:^(NSNotification* note) { ClearTouchpads(); ControllerActive.store(true); }];
        for (GCController* controller in GCController.controllers) AttachTouchpad(controller);
    });
}

static int ReadTouchpad(NSString* product)
{
    InitializeTouchpads();
    if (!ControllerActive.load()) return -2;
    NativeTouchpadDevice* match = nil;
    for (NativeTouchpadDevice* device in Touchpads) {
        NSString* vendor = device.controller.vendorName;
        if (!product.length || !vendor.length || [vendor caseInsensitiveCompare:product] != NSOrderedSame) continue;
        // Unity device IDs are not Apple's controller indices. Identical names
        // cannot establish a safe association between multiple physical pads.
        if (match) {
            for (NativeTouchpadDevice* candidate in Touchpads) {
                NSString* name = candidate.controller.vendorName;
                if (name.length && [name caseInsensitiveCompare:product] == NSOrderedSame)
                    candidate->state.Clear();
            }
            return -1;
        }
        match = device;
    }
    // Some iOS versions expose different product/vendor strings. A single
    // physical controller with a touchpad is still unambiguous.
    if (!match && GCController.controllers.count == 1 && Touchpads.count == 1)
        match = Touchpads.firstObject;
    return match ? (match->state.Read() ? 1 : 0) : -1;
}

extern "C" int NativeController_ReadTouchpad(int deviceId, const char* product)
{
    // deviceId is retained in the managed diagnostic path, never treated as
    // an index into GCController.controllers.
    (void)deviceId;
    NSString* name = product ? [NSString stringWithUTF8String:product] : @"";
    if (NSThread.isMainThread) return ReadTouchpad(name ?: @"");
    __block int result = -1;
    dispatch_sync(dispatch_get_main_queue(), ^{ result = ReadTouchpad(name ?: @""); });
    return result;
}

// Diagnostics only: how iPadOS presents each controller. A DualShock 4 on
// USB arrives as a generic gamepad named "Wireless Controller"; this shows
// whether its touchpad click is still among the physical inputs.
static NSString* DescribeControllers()
{
    NSMutableArray<NSString*>* lines = [NSMutableArray array];
    for (GCController* controller in GCController.controllers) {
        GCPhysicalInputProfile* physical = controller.physicalInputProfile;
        NSArray* buttons = [physical.buttons.allKeys sortedArrayUsingSelector:@selector(compare:)] ?: @[];
        NSArray* dpads = [physical.dpads.allKeys sortedArrayUsingSelector:@selector(compare:)] ?: @[];
        [lines addObject:[NSString stringWithFormat:
            @"vendor=%@; category=%@; extended=%@; physical=%@; attached=%d; buttons=[%@]; dpads=[%@]",
            controller.vendorName ?: @"", controller.productCategory ?: @"",
            controller.extendedGamepad ? NSStringFromClass(controller.extendedGamepad.class) : @"none",
            physical ? NSStringFromClass(physical.class) : @"none", controller.isAttachedToDevice ? 1 : 0,
            [buttons componentsJoinedByString:@", "], [dpads componentsJoinedByString:@", "]]];
    }
    return lines.count ? [lines componentsJoinedByString:@" | "] : @"no GCController";
}

extern "C" char* NativeController_Describe()
{
    __block NSString* text = nil;
    if (NSThread.isMainThread) text = DescribeControllers();
    else dispatch_sync(dispatch_get_main_queue(), ^{ text = DescribeControllers(); });
    // The marshaller frees the returned copy.
    return strdup(text.UTF8String ?: "");
}

// The Unity iOS layout for the controller(s) with this name, from Apple's
// product category; "" when it is not a PlayStation pad or is ambiguous.
static NSString* LayoutFor(NSString* product)
{
    NSString* layout = nil;
    for (GCController* controller in GCController.controllers) {
        NSString* vendor = controller.vendorName;
        if (!vendor.length || [vendor caseInsensitiveCompare:product] != NSOrderedSame) continue;
        // The values of GCProductCategoryDualShock4 and GCProductCategoryDualSense.
        NSString* category = controller.productCategory;
        NSString* found = [category isEqualToString:@"DualShock 4"] ? @"DualShock4GampadiOS"
                        : [category isEqualToString:@"DualSense"] ? @"DualSenseGampadiOS" : @"";
        // Every controller with this name must agree; Unity's description
        // cannot tell two same-named controllers apart.
        if (layout && ![layout isEqualToString:found]) return @"";
        layout = found;
    }
    return layout ?: @"";
}

extern "C" char* NativeController_LayoutFor(const char* product)
{
    NSString* name = product ? [NSString stringWithUTF8String:product] : @"";
    __block NSString* layout = @"";
    if (NSThread.isMainThread) layout = LayoutFor(name ?: @"");
    else dispatch_sync(dispatch_get_main_queue(), ^{ layout = LayoutFor(name ?: @""); });
    return strdup(layout.UTF8String ?: "");
}
