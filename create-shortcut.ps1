# Adds a comp-alert icon to your desktop and Start menu.
# To undo, delete the two shortcuts.
$ErrorActionPreference = 'Stop'

$python = Join-Path $PSScriptRoot '.venv\Scripts\python.exe'
$target = Join-Path $PSScriptRoot '.venv\Scripts\pythonw.exe'
$icon = Join-Path $PSScriptRoot 'src\comp_alert\assets\icon.ico'

# Actually load the app: after a folder is moved, files can exist but not work.
$works = $false
if (Test-Path $python) {
    Push-Location $env:SystemRoot
    & $python -c "import sys, importlib.util as u; sys.exit(u.find_spec('comp_alert') is None)"
    $works = $LASTEXITCODE -eq 0
    Pop-Location
}
if (-not $works) {
    throw 'comp-alert is not installed here. Delete the .venv folder if there is one, then follow the install steps in the README.'
}

# Windows' usual shortcut tool, WScript.Shell, fails on some folder names in
# other languages. This is the version that handles every name.
Add-Type -TypeDefinition @'
using System;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
using System.Text;

[ComImport, Guid("000214F9-0000-0000-C000-000000000046"),
 InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
interface IShellLinkW {
    void GetPath([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder file, int max, IntPtr data, uint flags);
    void GetIDList(out IntPtr list);
    void SetIDList(IntPtr list);
    void GetDescription([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder text, int max);
    void SetDescription([MarshalAs(UnmanagedType.LPWStr)] string text);
    void GetWorkingDirectory([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder folder, int max);
    void SetWorkingDirectory([MarshalAs(UnmanagedType.LPWStr)] string folder);
    void GetArguments([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder arguments, int max);
    void SetArguments([MarshalAs(UnmanagedType.LPWStr)] string arguments);
    void GetHotkey(out short key);
    void SetHotkey(short key);
    void GetShowCmd(out int show);
    void SetShowCmd(int show);
    void GetIconLocation([Out, MarshalAs(UnmanagedType.LPWStr)] StringBuilder file, int max, out int index);
    void SetIconLocation([MarshalAs(UnmanagedType.LPWStr)] string file, int index);
    void SetRelativePath([MarshalAs(UnmanagedType.LPWStr)] string file, uint reserved);
    void Resolve(IntPtr window, uint flags);
    void SetPath([MarshalAs(UnmanagedType.LPWStr)] string file);
}

public static class CompAlertShortcut {
    public static void Create(string at, string target, string arguments, string folder, string icon, string text) {
        Type shellLink = Type.GetTypeFromCLSID(new Guid("00021401-0000-0000-C000-000000000046"));
        object made = Activator.CreateInstance(shellLink);
        IShellLinkW link = (IShellLinkW)made;
        link.SetPath(target);
        link.SetArguments(arguments);
        link.SetWorkingDirectory(folder);
        link.SetIconLocation(icon, 0);
        link.SetDescription(text);
        ((IPersistFile)made).Save(at, true);
    }
}
'@

foreach ($place in 'Desktop', 'Programs') {
    $folder = [Environment]::GetFolderPath($place)
    $file = Join-Path $folder 'comp-alert.lnk'
    [CompAlertShortcut]::Create($file, $target, '-m comp_alert', $PSScriptRoot, $icon, 'A polite eye-rest reminder')
    "Added to $folder"
}
