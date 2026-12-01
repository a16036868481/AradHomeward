// Copyright (c) 2026 eirros. All rights reserved.
using System;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;

internal sealed class SdlGamepad : IDisposable
{
    private const uint ControllerSubsystem = 0x00002000;
    private readonly IntPtr library;
    private readonly Stopwatch clock = Stopwatch.StartNew();
    private IntPtr controller, joystick;
    private long lastScan = -1000;
    private int instance = -1;
    private bool mapped;
    internal string Description { get; private set; }
    internal int Instance { get { return instance; } }

    [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern IntPtr LoadLibraryEx(string file, IntPtr reserved, uint flags);
    [DllImport("kernel32.dll")] private static extern bool FreeLibrary(IntPtr module);
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern int SDL_InitSubSystem(uint flags);
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern void SDL_QuitSubSystem(uint flags);
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern int SDL_SetHint(string name, string value);
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern IntPtr SDL_GetError();
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern void SDL_PumpEvents();
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern void SDL_GameControllerUpdate();
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern void SDL_FlushEvents(uint first, uint last);
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern int SDL_NumJoysticks();
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern int SDL_IsGameController(int index);
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern IntPtr SDL_GameControllerOpen(int index);
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern IntPtr SDL_GameControllerGetJoystick(IntPtr value);
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern int SDL_GameControllerGetAttached(IntPtr value);
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern byte SDL_GameControllerGetButton(IntPtr value, int button);
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern short SDL_GameControllerGetAxis(IntPtr value, int axis);
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern void SDL_GameControllerClose(IntPtr value);
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern IntPtr SDL_JoystickOpen(int index);
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern int SDL_JoystickGetAttached(IntPtr value);
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern void SDL_JoystickClose(IntPtr value);
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern int SDL_JoystickInstanceID(IntPtr value);
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern IntPtr SDL_JoystickName(IntPtr value);
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern Guid SDL_JoystickGetGUID(IntPtr value);
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern void SDL_JoystickGetGUIDString(Guid guid, StringBuilder text, int size);
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern int SDL_JoystickNumButtons(IntPtr value);
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern int SDL_JoystickNumAxes(IntPtr value);
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern int SDL_JoystickNumHats(IntPtr value);
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern byte SDL_JoystickGetButton(IntPtr value, int button);
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern short SDL_JoystickGetAxis(IntPtr value, int axis);
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern byte SDL_JoystickGetHat(IntPtr value, int hat);
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern IntPtr SDL_RWFromConstMem(IntPtr data, int size);
    [DllImport("SDL2.dll", CallingConvention = CallingConvention.Cdecl)]
    private static extern int SDL_GameControllerAddMappingsFromRW(IntPtr source, int freeSource);

    internal static SdlGamepad Create(string root, Action<string> log)
    {
        try { return new SdlGamepad(root); }
        catch (Exception error)
        {
            if (!(error is IOException || error is UnauthorizedAccessException ||
                error is InvalidOperationException || error is DllNotFoundException ||
                error is EntryPointNotFoundException || error is BadImageFormatException)) throw;
            log("INPUT universal controller reader unavailable: " + error.Message);
            return null;
        }
    }

    private SdlGamepad(string root)
    {
        string folder = Path.Combine(root, "runtime", "gamepad");
        library = LoadLibraryEx(Path.Combine(folder, "SDL2.dll"), IntPtr.Zero, 0x00000008);
        if (library == IntPtr.Zero) throw new InvalidOperationException("Missing runtime/gamepad/SDL2.dll.");
        bool initialized = false;
        try
        {
            SDL_SetHint("SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS", "1");
            SDL_SetHint("SDL_JOYSTICK_HIDAPI", "1");
            SDL_SetHint("SDL_JOYSTICK_HIDAPI_PS4_RUMBLE", "0");
            SDL_SetHint("SDL_JOYSTICK_HIDAPI_PS5_RUMBLE", "0");
            if (SDL_InitSubSystem(ControllerSubsystem) != 0)
                throw new InvalidOperationException(Utf8(SDL_GetError()));
            initialized = true;
            AddMappings(Path.Combine(folder, "gamecontrollerdb.txt"));
            string custom = Path.Combine(root, "setup", "gamecontrollerdb.txt");
            if (File.Exists(custom)) AddMappings(custom);
        }
        catch
        {
            if (initialized) SDL_QuitSubSystem(ControllerSubsystem);
            FreeLibrary(library);
            throw;
        }
    }

    private static void AddMappings(string path)
    {
        byte[] bytes = File.ReadAllBytes(path);
        var pin = GCHandle.Alloc(bytes, GCHandleType.Pinned);
        try
        {
            IntPtr stream = SDL_RWFromConstMem(pin.AddrOfPinnedObject(), bytes.Length);
            if (stream == IntPtr.Zero || SDL_GameControllerAddMappingsFromRW(stream, 1) < 0)
                throw new InvalidOperationException("Controller mappings could not load: " + Utf8(SDL_GetError()));
        }
        finally { pin.Free(); }
    }

    private static string Utf8(IntPtr text)
    {
        if (text == IntPtr.Zero) return "";
        int length = 0;
        while (length < 4096 && Marshal.ReadByte(text, length) != 0) ++length;
        byte[] bytes = new byte[length];
        Marshal.Copy(text, bytes, 0, length);
        return Encoding.UTF8.GetString(bytes).Replace('\r', ' ').Replace('\n', ' ');
    }

    internal bool Read(out XboxGamepad state)
    {
        state = new XboxGamepad();
        SDL_PumpEvents();
        SDL_GameControllerUpdate();
        // This reader consumes state snapshots; it has no SDL event consumer.
        // Keep long sessions from accumulating unused joystick/controller events.
        SDL_FlushEvents(0x600, 0x6ff);
        if (joystick != IntPtr.Zero && (mapped ? SDL_GameControllerGetAttached(controller) :
            SDL_JoystickGetAttached(joystick)) == 0)
        {
            Close();
            lastScan = clock.ElapsedMilliseconds - 1000;
            return false;
        }
        if (joystick == IntPtr.Zero)
        {
            if (clock.ElapsedMilliseconds - lastScan < 1000) return false;
            lastScan = clock.ElapsedMilliseconds;
            int count = SDL_NumJoysticks();
            for (int index = 0; index < count && joystick == IntPtr.Zero; ++index)
            {
                if (SDL_IsGameController(index) == 0) continue;
                controller = SDL_GameControllerOpen(index);
                if (controller == IntPtr.Zero) continue;
                joystick = SDL_GameControllerGetJoystick(controller);
                mapped = true;
            }
            for (int index = 0; index < count && joystick == IntPtr.Zero; ++index)
            {
                IntPtr candidate = SDL_JoystickOpen(index);
                if (candidate == IntPtr.Zero) continue;
                if (SDL_JoystickNumButtons(candidate) < 4 ||
                    (SDL_JoystickNumAxes(candidate) < 2 && SDL_JoystickNumHats(candidate) == 0))
                { SDL_JoystickClose(candidate); continue; }
                joystick = candidate;
                mapped = false;
            }
            if (joystick == IntPtr.Zero) return false;
            instance = SDL_JoystickInstanceID(joystick);
            var guid = new StringBuilder(33);
            SDL_JoystickGetGUIDString(SDL_JoystickGetGUID(joystick), guid, guid.Capacity);
            Description = (mapped ? "mapped " : "generic ") + Utf8(SDL_JoystickName(joystick)) + " guid=" + guid;
        }

        if (mapped)
        {
            // SDL normalizes Xbox, PlayStation, Nintendo and database-mapped HID pads.
            int[] buttons = { 11, 12, 13, 14, 6, 4, 9, 10, 0, 1, 2, 3 };
            ushort[] masks = { 1, 2, 4, 8, 0x10, 0x20, 0x100, 0x200, 0x1000, 0x2000, 0x4000, 0x8000 };
            for (int i = 0; i < buttons.Length; ++i)
                if (SDL_GameControllerGetButton(controller, buttons[i]) != 0) state.Buttons |= masks[i];
            state.LeftX = SDL_GameControllerGetAxis(controller, 0);
            state.LeftY = Invert(SDL_GameControllerGetAxis(controller, 1));
            state.RightX = SDL_GameControllerGetAxis(controller, 2);
            state.RightY = Invert(SDL_GameControllerGetAxis(controller, 3));
            state.LeftTrigger = Trigger(SDL_GameControllerGetAxis(controller, 4));
            state.RightTrigger = Trigger(SDL_GameControllerGetAxis(controller, 5));
        }
        else
        {
            int count = SDL_JoystickNumButtons(joystick);
            int[] buttons = { 0, 1, 2, 3, 4, 5, count >= 10 ? 8 : 6, count >= 10 ? 9 : 7 };
            ushort[] masks = { 0x1000, 0x2000, 0x4000, 0x8000, 0x100, 0x200, 0x20, 0x10 };
            for (int i = 0; i < buttons.Length; ++i)
                if (buttons[i] < count && SDL_JoystickGetButton(joystick, buttons[i]) != 0) state.Buttons |= masks[i];
            if (count >= 10)
            {
                state.LeftTrigger = SDL_JoystickGetButton(joystick, 6) != 0 ? (byte)255 : (byte)0;
                state.RightTrigger = SDL_JoystickGetButton(joystick, 7) != 0 ? (byte)255 : (byte)0;
            }
            if (SDL_JoystickNumAxes(joystick) >= 2)
            {
                state.LeftX = SDL_JoystickGetAxis(joystick, 0);
                state.LeftY = Invert(SDL_JoystickGetAxis(joystick, 1));
            }
            if (SDL_JoystickNumHats(joystick) > 0)
            {
                byte hat = SDL_JoystickGetHat(joystick, 0);
                if ((hat & 1) != 0) state.Buttons |= 1;
                if ((hat & 2) != 0) state.Buttons |= 8;
                if ((hat & 4) != 0) state.Buttons |= 2;
                if ((hat & 8) != 0) state.Buttons |= 4;
            }
        }
        return true;
    }

    private static short Invert(short value) { return (short)Math.Min(short.MaxValue, -(int)value); }
    private static byte Trigger(short value) { return (byte)(Math.Max(0, (int)value) * 255 / short.MaxValue); }

    private void Close()
    {
        if (controller != IntPtr.Zero) SDL_GameControllerClose(controller);
        else if (joystick != IntPtr.Zero) SDL_JoystickClose(joystick);
        controller = joystick = IntPtr.Zero;
        instance = -1;
    }

    public void Dispose()
    {
        Close();
        SDL_QuitSubSystem(ControllerSubsystem);
        FreeLibrary(library);
    }
}
