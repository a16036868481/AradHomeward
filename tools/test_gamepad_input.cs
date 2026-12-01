using System;
using System.Collections.Generic;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Windows.Forms;

internal static class GamepadInputCheck
{
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern int SDL_JoystickAttachVirtual(int type, int axes, int buttons, int hats);
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern int SDL_JoystickDetachVirtual(int index);
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern IntPtr SDL_JoystickOpen(int index);
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern void SDL_JoystickClose(IntPtr joystick);
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern int SDL_JoystickSetVirtualButton(IntPtr joystick, int button, byte down);
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern int SDL_JoystickSetVirtualAxis(IntPtr joystick, int axis, short value);
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern int SDL_JoystickSetVirtualHat(IntPtr joystick, int hat, byte value);
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern Guid SDL_JoystickGetDeviceGUID(int index);
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern void SDL_JoystickGetGUIDString(Guid guid, StringBuilder text, int size);
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern int SDL_GameControllerAddMapping(string mapping);
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern int SDL_HasEvents(uint first, uint last);

    private static void Check(bool passed, string message)
    { if (!passed) throw new InvalidOperationException(message); }

    private static XboxGamepad Read(SdlGamepad source)
    {
        XboxGamepad pad;
        for (int i = 0; i < 50; ++i)
        {
            if (source.Read(out pad)) return pad;
            Thread.Sleep(30);
        }
        throw new InvalidOperationException("Virtual controller was not discovered.");
    }

    private static void CheckBindings()
    {
        var settings = new GamePlaySettings();
        ushort[] faces = { 0x4000, 0x1000, 0x8000, 0x2000 };
        ushort[] layers = { 0, 0x100, 0x200, 0x300 };
        foreach (ushort layer in layers)
            for (int face = 0; face < faces.Length; ++face)
            {
                var binding = new GamepadBindings(settings.Bindings);
                var desired = new HashSet<Keys>();
                binding.Collect(new XboxGamepad(), desired);
                binding.Collect(new XboxGamepad { Buttons = (ushort)(layer | faces[face]) }, desired);
                int index = layer == 0 ? 0 : layer == 0x100 ? 1 : layer == 0x200 ? 2 : 3;
                Check(desired.SetEquals(new[] { settings.Bindings[4 + 4 * index + face] }), "Face/layer mapping differs.");
            }
        var mapper = new GamepadBindings(settings.Bindings);
        var keys = new HashSet<Keys>();
        mapper.Collect(new XboxGamepad { Buttons = 0x4000 }, keys);
        Check(keys.Count == 0, "A held button was admitted before the first neutral frame.");
        mapper.Collect(new XboxGamepad(), keys);
        mapper.Collect(new XboxGamepad { Buttons = 0x4000, LeftTrigger = 255 }, keys);
        Check(keys.SetEquals(new[] { Keys.A }), "Left trigger did not activate the shoulder layer.");
        keys.Clear();
        mapper.Collect(new XboxGamepad { Buttons = 0x4000, RightTrigger = 255 }, keys);
        Check(keys.SetEquals(new[] { Keys.A }), "A held face button changed binding with its modifier.");
        foreach (int layer in new[] { 1, 2, 3 })
        {
            var triggerBinding = new GamepadBindings(settings.Bindings);
            keys.Clear();
            triggerBinding.Collect(new XboxGamepad(), keys);
            triggerBinding.Collect(new XboxGamepad { Buttons = 0x4000,
                LeftTrigger = (layer & 1) != 0 ? (byte)255 : (byte)0,
                RightTrigger = (layer & 2) != 0 ? (byte)255 : (byte)0 }, keys);
            Check(keys.SetEquals(new[] { settings.Bindings[4 + 4 * layer] }), "Trigger layer differs.");
        }
        mapper.Reset();
        keys.Clear();
        mapper.Collect(new XboxGamepad { LeftX = 20000 }, keys);
        Check(keys.Count == 0, "Reconnect admitted a tilted stick before neutral.");
        mapper.Collect(new XboxGamepad(), keys);
        mapper.Collect(new XboxGamepad { Buttons = 0x21, LeftX = 20000 }, keys);
        Check(keys.SetEquals(new[] { Keys.Up, Keys.Right, Keys.I }), "Movement and menu mapping differ.");
        byte[] scans = GamepadInput.ScanSnapshot(new[] { Keys.Left, Keys.X, Keys.I, Keys.None });
        foreach (int scan in new[] { 0xcb, 0x2d, 0x17 })
            Check((scans[scan / 8] & (1 << (scan % 8))) != 0, "Native scan-code frame differs.");
        Check((scans[0] & 1) == 0, "Unbound input wrote scan code zero.");
        Console.WriteLine("All 16 face/layer bindings, trigger modifiers, neutral reconnect and scan codes passed.");
    }

    private static void CheckMapped(SdlGamepad source)
    {
        int index = SDL_JoystickAttachVirtual(1, 6, 15, 1);
        Check(index >= 0, "Could not attach the virtual canonical controller.");
        IntPtr joystick = SDL_JoystickOpen(index);
        try
        {
            SDL_JoystickSetVirtualAxis(joystick, 4, short.MinValue);
            SDL_JoystickSetVirtualAxis(joystick, 5, short.MinValue);
            var pad = Read(source);
            Check(source.Description.StartsWith("mapped ", StringComparison.Ordinal), "Canonical device mapping was unavailable.");
            Check(pad.LeftTrigger == 0 && pad.RightTrigger == 0, "Resting triggers were not neutral.");
            SDL_JoystickSetVirtualButton(joystick, 2, 1);
            SDL_JoystickSetVirtualButton(joystick, 11, 1);
            SDL_JoystickSetVirtualButton(joystick, 14, 1);
            SDL_JoystickSetVirtualAxis(joystick, 0, 20000);
            SDL_JoystickSetVirtualAxis(joystick, 1, -24000);
            SDL_JoystickSetVirtualAxis(joystick, 4, short.MaxValue);
            pad = Read(source);
            Check((pad.Buttons & 0x4009) == 0x4009 && pad.LeftX == 20000 && pad.LeftY == 24000 &&
                pad.LeftTrigger == 255, "Canonical buttons, dpad, axes or trigger normalization differ.");
            Console.WriteLine("SDL mapped controller buttons, dpad, axes and triggers passed.");
        }
        finally { SDL_JoystickClose(joystick); SDL_JoystickDetachVirtual(index); }
        XboxGamepad removed;
        Check(!source.Read(out removed), "Disconnected canonical controller remained active.");
    }

    private static void CheckGeneric(SdlGamepad source, bool mapped)
    {
        int index = SDL_JoystickAttachVirtual(0, 2, 10, 1);
        Check(index >= 0, "Could not attach a virtual generic HID joystick.");
        IntPtr joystick = SDL_JoystickOpen(index);
        try
        {
            if (mapped)
            {
                var guid = new StringBuilder(33);
                SDL_JoystickGetGUIDString(SDL_JoystickGetDeviceGUID(index), guid, guid.Capacity);
                Check(SDL_GameControllerAddMapping(guid + ",QA HID mapping,a:b1,b:b2,x:b0,y:b3," +
                    "leftshoulder:b4,rightshoulder:b5,back:b8,start:b9,lefttrigger:b6,righttrigger:b7," +
                    "leftx:a0,lefty:a1,dpup:h0.1,dpright:h0.2,dpdown:h0.4,dpleft:h0.8,platform:Windows,") >= 0,
                    "Custom HID mapping could not load.");
            }
            Read(source);
            Check(source.Description.StartsWith(mapped ? "mapped " : "generic ", StringComparison.Ordinal),
                "HID mapping selection differs.");
            SDL_JoystickSetVirtualButton(joystick, mapped ? 0 : 2, 1);
            SDL_JoystickSetVirtualButton(joystick, 8, 1);
            SDL_JoystickSetVirtualHat(joystick, 0, 3);
            SDL_JoystickSetVirtualAxis(joystick, 1, short.MinValue);
            var pad = Read(source);
            Check((pad.Buttons & 0x4029) == 0x4029 && pad.LeftY == short.MaxValue,
                "HID buttons, POV hat or axis normalization differ.");
            Console.WriteLine(mapped ? "SDL database/custom-mapped HID controller passed." :
                "SDL unmapped generic HID fallback passed.");
        }
        finally { SDL_JoystickClose(joystick); SDL_JoystickDetachVirtual(index); }
        XboxGamepad removed;
        Check(!source.Read(out removed), "Disconnected HID controller remained active.");
    }

    private static int Main(string[] args)
    {
        try
        {
            if (args.Length != 1) throw new ArgumentException("Pass the extracted game root.");
            CheckBindings();
            using (var source = SdlGamepad.Create(args[0], Console.WriteLine))
            {
                Check(source != null, "Universal controller runtime could not start.");
                CheckMapped(source);
                CheckGeneric(source, false);
                CheckGeneric(source, true);
                Check(SDL_HasEvents(0x600, 0x6ff) == 0, "Unused controller events accumulated.");
            }
            Console.WriteLine("Virtual-controller checks passed. Physical hardware was not tested by this executable.");
            return 0;
        }
        catch (Exception error) { Console.Error.WriteLine(error); return 1; }
    }
}
