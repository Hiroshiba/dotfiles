$ErrorActionPreference = 'Stop'

Add-Type -ReferencedAssemblies 'System.Core.dll' -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Runtime.InteropServices;

/// <summary>Windowsの録音セッションを調べる。</summary>
public static class HerdrWindowsInput
{
    /// <summary>Chrome、Discord、Slackのいずれかが音声入力を使用中か返す。</summary>
    public static bool HasActiveCallInput()
    {
        var activeProcessIds = GetActiveCaptureProcessIds();
        if (activeProcessIds.Count == 0)
        {
            return false;
        }

        var appNames = new HashSet<string>(StringComparer.OrdinalIgnoreCase)
        {
            "chrome", "Discord", "slack"
        };
        foreach (var process in Process.GetProcesses())
        {
            if (activeProcessIds.Contains((uint)process.Id) && appNames.Contains(process.ProcessName))
            {
                return true;
            }
        }
        return false;
    }

    private static HashSet<uint> GetActiveCaptureProcessIds()
    {
        const int Capture = 1;
        const uint DeviceStateActive = 1;
        const uint ClsCtxAll = 0x17;
        const int AudioSessionStateActive = 1;

        var deviceEnumerator = (IMMDeviceEnumerator)new MMDeviceEnumerator();
        IMMDeviceCollection devices;
        deviceEnumerator.EnumAudioEndpoints(Capture, DeviceStateActive, out devices);
        uint deviceCount;
        devices.GetCount(out deviceCount);

        var processIds = new HashSet<uint>();
        var managerId = typeof(IAudioSessionManager2).GUID;
        for (uint deviceIndex = 0; deviceIndex < deviceCount; deviceIndex++)
        {
            IMMDevice device;
            devices.Item(deviceIndex, out device);
            object manager;
            device.Activate(ref managerId, ClsCtxAll, IntPtr.Zero, out manager);

            IAudioSessionEnumerator sessions;
            ((IAudioSessionManager2)manager).GetSessionEnumerator(out sessions);
            int sessionCount;
            sessions.GetCount(out sessionCount);
            for (int sessionIndex = 0; sessionIndex < sessionCount; sessionIndex++)
            {
                object session;
                sessions.GetSession(sessionIndex, out session);
                var control = (IAudioSessionControl2)session;
                int state;
                control.GetState(out state);
                if (state == AudioSessionStateActive)
                {
                    uint processId;
                    control.GetProcessId(out processId);
                    processIds.Add(processId);
                }
            }
        }
        return processIds;
    }

    [ComImport, Guid("BCDE0395-E52F-467C-8E3D-C4579291692E")]
    private class MMDeviceEnumerator { }

    [ComImport, Guid("A95664D2-9614-4F35-A746-DE8DB63617E6")]
    [InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IMMDeviceEnumerator
    {
        void EnumAudioEndpoints(int dataFlow, uint stateMask, out IMMDeviceCollection devices);
    }

    [ComImport, Guid("0BD7A1BE-7A1A-44DB-8397-CC5392387B5E")]
    [InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IMMDeviceCollection
    {
        void GetCount(out uint count);
        void Item(uint index, out IMMDevice device);
    }

    [ComImport, Guid("D666063F-1587-4E43-81F1-B948E807363F")]
    [InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IMMDevice
    {
        void Activate(ref Guid iid, uint classContext, IntPtr parameters,
            [MarshalAs(UnmanagedType.IUnknown)] out object instance);
    }

    // COMの呼び出し位置がずれないよう、基底インターフェースのメソッドもSDKと同じ順序で宣言する。
    [ComImport, Guid("77AA99A0-1BD6-484F-8BC7-2C654C9A9B6F")]
    [InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IAudioSessionManager2
    {
        void GetAudioSessionControl(IntPtr sessionGuid, uint streamFlags,
            [MarshalAs(UnmanagedType.IUnknown)] out object control);
        void GetSimpleAudioVolume(IntPtr sessionGuid, uint streamFlags,
            [MarshalAs(UnmanagedType.IUnknown)] out object volume);
        void GetSessionEnumerator(out IAudioSessionEnumerator sessions);
    }

    [ComImport, Guid("E2F5BB11-0570-40CA-ACDD-3AA01277DEE8")]
    [InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IAudioSessionEnumerator
    {
        void GetCount(out int count);
        void GetSession(int index, [MarshalAs(UnmanagedType.IUnknown)] out object session);
    }

    [ComImport, Guid("BFB7FF88-7239-4FC9-8FA2-07C950BE9C6D")]
    [InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IAudioSessionControl2
    {
        void GetState(out int state);
        void GetDisplayName([MarshalAs(UnmanagedType.LPWStr)] out string name);
        void SetDisplayName([MarshalAs(UnmanagedType.LPWStr)] string name, IntPtr eventContext);
        void GetIconPath([MarshalAs(UnmanagedType.LPWStr)] out string path);
        void SetIconPath([MarshalAs(UnmanagedType.LPWStr)] string path, IntPtr eventContext);
        void GetGroupingParam(out Guid groupingId);
        void SetGroupingParam(ref Guid groupingId, IntPtr eventContext);
        void RegisterAudioSessionNotification(IntPtr client);
        void UnregisterAudioSessionNotification(IntPtr client);
        void GetSessionIdentifier([MarshalAs(UnmanagedType.LPWStr)] out string id);
        void GetSessionInstanceIdentifier([MarshalAs(UnmanagedType.LPWStr)] out string id);
        void GetProcessId(out uint processId);
    }
}
'@

[Console]::WriteLine([HerdrWindowsInput]::HasActiveCallInput())
