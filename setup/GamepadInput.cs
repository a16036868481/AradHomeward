// Copyright (c) 2026 eirros. All rights reserved.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Runtime.InteropServices;
using System.Windows.Forms;

[StructLayout(LayoutKind.Sequential)]
internal struct XboxGamepad
{
    internal ushort Buttons;
    internal byte LeftTrigger, RightTrigger;
    internal short LeftX, LeftY, RightX, RightY;
}

internal sealed class GamepadBindings
{
    private const ushort Up = 1, Down = 2, Left = 4, Right = 8;
    private const ushort Start = 0x10, Back = 0x20, LeftShoulder = 0x100, RightShoulder = 0x200;
    private static readonly ushort[] FaceButtons = { 0x4000, 0x1000, 0x8000, 0x2000 };
    private const ushort MappedButtons = Up | Down | Left | Right | Start | Back | LeftShoulder | RightShoulder | 0xf000;
    private const int PressThreshold = 12000, ReleaseThreshold = 9000;
    private readonly Keys[] keys;
    private readonly Keys[] faceKeys = new Keys[4];
    private ushort previousButtons;
    private int horizontal, vertical;
    private bool ready, leftTrigger, rightTrigger;

    internal GamepadBindings(Keys[] bindings) { keys = bindings; }

    internal void Reset()
    {
        previousButtons = 0;
        horizontal = vertical = 0;
        leftTrigger = rightTrigger = false;
        ready = false;
    }

    private static int DigitalAxis(ushort buttons, ushort negative, ushort positive)
    {
        return ((buttons & positive) != 0 ? 1 : 0) - ((buttons & negative) != 0 ? 1 : 0);
    }

    private static int StickAxis(int value, int previous)
    {
        if (value >= (previous > 0 ? ReleaseThreshold : PressThreshold)) return 1;
        if (value <= -(previous < 0 ? ReleaseThreshold : PressThreshold)) return -1;
        return 0;
    }

    internal void Collect(XboxGamepad state, HashSet<Keys> desired)
    {
        ushort buttons = state.Buttons;
        if (!ready)
        {
            ready = (buttons & MappedButtons) == 0 &&
                Math.Abs((int)state.LeftX) < ReleaseThreshold && Math.Abs((int)state.LeftY) < ReleaseThreshold &&
                state.LeftTrigger < 55 && state.RightTrigger < 55;
            if (!ready) return;
        }

        horizontal = StickAxis(state.LeftX, horizontal);
        vertical = StickAxis(state.LeftY, vertical);
        int x = (buttons & (Left | Right)) != 0 ? DigitalAxis(buttons, Left, Right) : horizontal;
        int y = (buttons & (Down | Up)) != 0 ? DigitalAxis(buttons, Down, Up) : vertical;
        if (x != 0) desired.Add(keys[x < 0 ? 0 : 1]);
        if (y != 0) desired.Add(keys[y > 0 ? 2 : 3]);

        leftTrigger = state.LeftTrigger >= (leftTrigger ? 55 : 80);
        rightTrigger = state.RightTrigger >= (rightTrigger ? 55 : 80);
        int layer = ((buttons & LeftShoulder) != 0 || leftTrigger ? 1 : 0) +
            ((buttons & RightShoulder) != 0 || rightTrigger ? 2 : 0);
        for (int i = 0; i < FaceButtons.Length; i++)
        {
            ushort face = FaceButtons[i];
            if ((buttons & face) == 0) continue;
            if ((previousButtons & face) == 0) faceKeys[i] = keys[4 + layer * 4 + i];
            desired.Add(faceKeys[i]);
        }
        if ((buttons & Start) != 0) desired.Add(keys[20]);
        if ((buttons & Back) != 0) desired.Add(keys[21]);
        desired.Remove(Keys.None);
        previousButtons = buttons;
    }
}

internal static class GamepadInput
{
    private const string NativeKeyboardReady = "AradHomeward.GamepadKeyboardReady";
    private const int GamepadPacket = 0x41524850;
    [StructLayout(LayoutKind.Sequential)]
    private struct CopyData { internal IntPtr Tag; internal int Length; internal IntPtr Data; }

    [StructLayout(LayoutKind.Sequential)]
    private struct XInputState { internal uint Packet; internal XboxGamepad Pad; }

    [StructLayout(LayoutKind.Sequential)]
    private struct KeyboardInput
    {
        internal ushort VirtualKey, ScanCode;
        internal uint Flags, Time;
        internal UIntPtr ExtraInfo;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct MouseInput
    {
        internal int X, Y;
        internal uint Data, Flags, Time;
        internal UIntPtr ExtraInfo;
    }

    [StructLayout(LayoutKind.Explicit)]
    private struct InputFields
    {
        [FieldOffset(0)] internal KeyboardInput Keyboard;
        [FieldOffset(0)] internal MouseInput Mouse;
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct Input { internal uint Type; internal InputFields Fields; }

    private delegate uint ReadXInputState(uint controller, out XInputState state);
    private static ReadXInputState readState = SelectXInput;

    [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
    [DllImport("xinput1_4.dll", EntryPoint = "XInputGetState", ExactSpelling = true)]
    private static extern uint ReadModernXInput(uint controller, out XInputState state);
    [DefaultDllImportSearchPaths(DllImportSearchPath.System32)]
    [DllImport("xinput9_1_0.dll", EntryPoint = "XInputGetState", ExactSpelling = true)]
    private static extern uint ReadLegacyXInput(uint controller, out XInputState state);
    [DllImport("user32.dll", ExactSpelling = true)]
    private static extern IntPtr GetForegroundWindow();
    [DllImport("user32.dll", ExactSpelling = true)]
    private static extern uint GetWindowThreadProcessId(IntPtr window, out uint process);
    [DllImport("user32.dll", ExactSpelling = true)]
    private static extern uint MapVirtualKeyW(uint key, uint mapType);
    [DllImport("user32.dll", ExactSpelling = true)]
    private static extern uint SendInput(uint count, ref Input input, int size);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)]
    private static extern IntPtr GetProp(IntPtr window, string name);
    [DllImport("user32.dll", SetLastError = true)]
    private static extern IntPtr SendMessageTimeout(IntPtr window, uint message, IntPtr sender,
        ref CopyData data, uint flags, uint timeout, out UIntPtr result);
    private static readonly int InputSize = Marshal.SizeOf(typeof(Input));

    internal static void Monitor(Process game, Func<GamePlaySettings> currentSettings, Action<string> log)
    {
        var settings = currentSettings();
        var mapper = new GamepadBindings(settings.Bindings);
        var held = new HashSet<Keys>();
        var desired = new HashSet<Keys>();
        var releases = new List<Keys>();
        int controller = -1;
        int device = -1;
        IntPtr nativeWindow = IntPtr.Zero;
        bool nativePressed = false;
        bool connectedLogged = false, failureLogged = false;
        using (var devices = SdlGamepad.Create(AppDomain.CurrentDomain.BaseDirectory, log))
        try
        {
            while (!game.HasExited)
            {
                var updated = currentSettings();
                if (!ReferenceEquals(updated, settings))
                {
                    settings = updated;
                    mapper = new GamepadBindings(settings.Bindings);
                    log("INPUT controller settings applied enabled=" + settings.GamepadEnabled);
                }
                uint foreground;
                GetWindowThreadProcessId(GetForegroundWindow(), out foreground);
                desired.Clear();
                int interval = 16;
                if (!settings.GamepadEnabled || foreground != (uint)game.Id)
                {
                    mapper.Reset();
                    interval = settings.GamepadEnabled ? 48 : 200;
                }
                else
                {
                    XboxGamepad pad;
                    bool connected;
                    int currentDevice;
                    if (devices != null)
                    {
                        connected = devices.Read(out pad);
                        currentDevice = devices.Instance;
                    }
                    else
                    {
                        XInputState state;
                        connected = ReadController(ref controller, out state);
                        pad = state.Pad;
                        currentDevice = controller;
                    }
                    if (connected)
                    {
                        if (device != currentDevice)
                        {
                            mapper.Reset();
                            connectedLogged = false;
                            device = currentDevice;
                        }
                        if (!connectedLogged)
                        {
                            log(devices == null ? "INPUT XInput controller connected slot=" + controller :
                                "INPUT controller connected " + devices.Description + " instance=" + device);
                            connectedLogged = true;
                        }
                        mapper.Collect(pad, desired);
                    }
                    else
                    {
                        mapper.Reset();
                        if (connectedLogged) log("INPUT controller disconnected");
                        connectedLogged = false;
                        device = -1;
                        interval = 250;
                    }
                }

                game.Refresh();
                IntPtr window = game.MainWindowHandle;
                bool sent;
                if (window != IntPtr.Zero && GetProp(window, NativeKeyboardReady) != IntPtr.Zero)
                {
                    if (nativeWindow != window) log("INPUT controller uses native game keyboard frames");
                    nativeWindow = window;
                    // Release keys from an earlier legacy transport before enabling the native one.
                    if (held.Count > 0) ApplyKeys(held, new HashSet<Keys>(), releases);
                    sent = true;
                    if (desired.Count > 0 || nativePressed)
                    {
                        sent = SendNativeFrame(window, desired);
                        if (sent) nativePressed = desired.Count > 0;
                    }
                }
                else
                {
                    if (nativeWindow != IntPtr.Zero && nativePressed) SendNativeFrame(nativeWindow, new HashSet<Keys>());
                    nativeWindow = IntPtr.Zero;
                    nativePressed = false;
                    sent = ApplyKeys(held, desired, releases);
                }
                if (!sent && !failureLogged)
                {
                    log("INPUT controller frame was not accepted");
                    failureLogged = true;
                }
                if (game.WaitForExit(interval)) break;
            }
        }
        finally
        {
            desired.Clear();
            if (nativeWindow != IntPtr.Zero) SendNativeFrame(nativeWindow, desired);
            ApplyKeys(held, desired, releases);
        }
    }

    internal static byte[] ScanSnapshot(System.Collections.Generic.IEnumerable<Keys> keys)
    {
        var bytes = new byte[32];
        foreach (Keys key in keys)
        {
            if (key == Keys.None) continue;
            uint scan = MapVirtualKeyW((uint)key, 4);
            if (scan == 0) continue;
            int value = (int)(scan & 0xff);
            if ((scan >> 8) == 0xe0 || (key >= Keys.PageUp && key <= Keys.Down)) value |= 0x80;
            bytes[value / 8] |= (byte)(1 << (value % 8));
        }
        return bytes;
    }

    internal static bool SendNativeFrame(IntPtr window, System.Collections.Generic.IEnumerable<Keys> keys)
    {
        byte[] bytes = ScanSnapshot(keys);
        var pin = GCHandle.Alloc(bytes, GCHandleType.Pinned);
        try
        {
            var packet = new CopyData { Tag = new IntPtr(GamepadPacket), Length = bytes.Length, Data = pin.AddrOfPinnedObject() };
            UIntPtr result;
            return SendMessageTimeout(window, 0x004a, IntPtr.Zero, ref packet, 0x22, 100, out result) != IntPtr.Zero &&
                result != UIntPtr.Zero;
        }
        finally { pin.Free(); }
    }

    private static uint SelectXInput(uint controller, out XInputState state)
    {
        try
        {
            uint result = ReadModernXInput(controller, out state);
            readState = ReadModernXInput;
            return result;
        }
        catch (DllNotFoundException) { }
        catch (EntryPointNotFoundException) { }

        readState = ReadLegacyXInput;
        return readState(controller, out state);
    }

    private static bool ReadController(ref int controller, out XInputState state)
    {
        if (controller >= 0)
        {
            if (readState((uint)controller, out state) == 0) return true;
            // Release any keys from this controller before selecting a different slot.
            controller = -1;
            return false;
        }
        for (int slot = 0; slot < 4; slot++)
        {
            if (readState((uint)slot, out state) != 0) continue;
            controller = slot;
            return true;
        }
        state = new XInputState();
        return false;
    }

    private static bool ApplyKeys(HashSet<Keys> held, HashSet<Keys> desired, List<Keys> releases)
    {
        bool sent = true;
        releases.Clear();
        foreach (Keys key in held)
            if (!desired.Contains(key)) releases.Add(key);
        foreach (Keys key in releases)
        {
            if (SendKey(key, true)) held.Remove(key);
            else sent = false;
        }
        foreach (Keys key in desired)
        {
            if (held.Contains(key)) continue;
            if (SendKey(key, false)) held.Add(key);
            else sent = false;
        }
        return sent;
    }

    private static bool SendKey(Keys key, bool release)
    {
        uint virtualKey = (uint)key;
        uint scan = MapVirtualKeyW(virtualKey, 4); // MAPVK_VK_TO_VSC_EX
        if (scan == 0) return false;
        // Some keyboard layouts return the shared numpad scan code without
        // its E0 prefix. Mark the separate navigation keys explicitly.
        bool navigationKey = virtualKey >= (uint)Keys.PageUp && virtualKey <= (uint)Keys.Down;
        bool extended = navigationKey || scan >> 8 == 0xe0;
        var input = new Input
        {
            Type = 1, // INPUT_KEYBOARD
            Fields = new InputFields
            {
                Keyboard = new KeyboardInput
                {
                    ScanCode = (ushort)(scan & 0xff),
                    Flags = 8u | (extended ? 1u : 0u) | (release ? 2u : 0u)
                }
            }
        };
        return SendInput(1, ref input, InputSize) == 1;
    }
}
