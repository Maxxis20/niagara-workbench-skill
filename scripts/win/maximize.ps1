# maximize.ps1 [process name] - restore and maximize a program's main window (after a resolution change it keeps its
# old size). Default: the Workbench process names below (untested guess; set the name when it differs).
param([string]$Name = '')
Add-Type @'
using System; using System.Runtime.InteropServices;
public class SW { [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h, int c); }
'@
$names = if($Name){ $Name } else { 'wb_w','wb','java','javaw' }
$p = Get-Process $names -ErrorAction SilentlyContinue | ? { $_.MainWindowHandle -ne 0 } | select -First 1
if(-not $p){ "no window of $($names -join ', ')"; exit 1 }
[void][SW]::ShowWindow($p.MainWindowHandle,9); Start-Sleep 1; [void][SW]::ShowWindow($p.MainWindowHandle,3); "maximized $($p.ProcessName): $($p.MainWindowTitle)"
