# gui.ps1 - mouse and keyboard in the desktop session. Commands, one per argument:
#   click x y | dclick x y | drag x1 y1 x2 y2 | rclick x y | move x y | keys <SendKeys string> | text <literal> | sleep <ms> | activate <title part> | front <process name> | minimize <process name> | windows
#   front brings a program's main window to the front for certain (activate can be refused by Windows).
#   wmove <process> <dx> <dy>: the same for a move of the pointer (a sub-menu opens on hover).
#   wclick <process> <dx> <dy>: click relative to the top left corner of that program's main window (negative dx: from its right edge).
Add-Type -A System.Windows.Forms
Add-Type @'
using System; using System.Runtime.InteropServices;
public class Gui {
 [DllImport("user32.dll")] public static extern bool SetCursorPos(int x,int y);
 [DllImport("user32.dll")] public static extern void mouse_event(uint f,uint x,uint y,uint d,UIntPtr e);
 [DllImport("user32.dll")] public static extern bool SetForegroundWindow(IntPtr h);
 [DllImport("user32.dll")] public static extern bool SetProcessDPIAware();
 [DllImport("user32.dll")] public static extern bool ShowWindow(IntPtr h,int c);
 [DllImport("user32.dll")] public static extern void keybd_event(byte k,byte s,uint f,UIntPtr e);
 [DllImport("user32.dll")] public static extern bool IsIconic(IntPtr h);
 [StructLayout(LayoutKind.Sequential)] public struct RECT { public int L,T,R,B; }
 [DllImport("user32.dll")] public static extern bool GetWindowRect(IntPtr h, out RECT r);
 public static void Front(IntPtr h){ if(IsIconic(h)) ShowWindow(h,9); keybd_event(0x12,0,0,UIntPtr.Zero); SetForegroundWindow(h); keybd_event(0x12,0,2,UIntPtr.Zero); System.Threading.Thread.Sleep(300); keybd_event(0x1B,0,0,UIntPtr.Zero); keybd_event(0x1B,0,2,UIntPtr.Zero); }   // Alt lets the switch through; Esc leaves the menu mode Alt started
 public static void Click(int x,int y,bool right,int n){ SetCursorPos(x,y); System.Threading.Thread.Sleep(80); for(int i=0;i<n;i++){ mouse_event(right?8u:2u,0,0,0,UIntPtr.Zero); mouse_event(right?16u:4u,0,0,0,UIntPtr.Zero); System.Threading.Thread.Sleep(90);} }
}
'@
[void][Gui]::SetProcessDPIAware()
function WinXY($n,$dx,$dy){   # a point counted from the top left corner of a program's main window (negative dx: from its right edge)
  $w = Get-Process $n -ea 0 | ? { $_.MainWindowHandle -ne 0 } | select -First 1
  if(-not $w){ "no window of $n"; return $null }
  $r = New-Object Gui+RECT; [void][Gui]::GetWindowRect($w.MainWindowHandle,[ref]$r)
  $L = [Math]::Max($r.L,0); $T = [Math]::Max($r.T,0)        # a maximised window reaches 8 px beyond the screen: count from the screen edge
  $R = [Math]::Min($r.R,[Windows.Forms.Screen]::PrimaryScreen.Bounds.Width)
  $x = if([int]$dx -lt 0){ $R + [int]$dx } else { $L + [int]$dx }
  ,@($x, ($T + [int]$dy))
}
foreach($c in $args){
  $p = $c -split ' ',2; $a = if($p.Count -gt 1){$p[1]}else{''}
  switch($p[0]){
    'click'  { $x,$y = $a -split ' '; [Gui]::Click([int]$x,[int]$y,$false,1) }
    'dclick' { $x,$y = $a -split ' '; [Gui]::Click([int]$x,[int]$y,$false,2) }
    'rclick' { $x,$y = $a -split ' '; [Gui]::Click([int]$x,[int]$y,$true,1) }
    'drag'   { $x1,$y1,$x2,$y2 = $a -split ' ' | % { [int]$_ }; [void][Gui]::SetCursorPos($x1,$y1); Start-Sleep -Milliseconds 150; [Gui]::mouse_event(2,0,0,0,[UIntPtr]::Zero); foreach($i in 1..12){ [void][Gui]::SetCursorPos([int]($x1+($x2-$x1)*$i/12),[int]($y1+($y2-$y1)*$i/12)); Start-Sleep -Milliseconds 40 }; Start-Sleep -Milliseconds 200; [Gui]::mouse_event(4,0,0,0,[UIntPtr]::Zero) }
    'move'   { $x,$y = $a -split ' '; [void][Gui]::SetCursorPos([int]$x,[int]$y) }
    'keys'   { [Windows.Forms.SendKeys]::SendWait($a) }
    'text'   { [Windows.Forms.SendKeys]::SendWait(($a -replace '([+^%~(){}\[\]])','{$1}')) }
    'sleep'  { Start-Sleep -Milliseconds ([int]$a) }
    'activate' { $w = Get-Process | ? { $_.MainWindowTitle -like "*$a*" } | select -First 1; if($w){ [void][Gui]::SetForegroundWindow($w.MainWindowHandle); "activated $($w.MainWindowTitle)" } else { "no window like $a" } }
    'front' { $w = Get-Process $a -ea 0 | ? { $_.MainWindowHandle -ne 0 } | select -First 1; if($w){ [Gui]::Front($w.MainWindowHandle); "front: $($w.MainWindowTitle)" } else { "no window of $a" } }
    'wmove'  { $n,$dx,$dy = $a -split ' '; $q = WinXY $n $dx $dy; if($q -is [array]){ [void][Gui]::SetCursorPos($q[0]-6,$q[1]); Start-Sleep -Milliseconds 120; [void][Gui]::SetCursorPos($q[0],$q[1]) } else { $q } }   # in two steps: a menu opens its sub-menu when the pointer moves on the item
    'wclick' { $n,$dx,$dy = $a -split ' '; $q = WinXY $n $dx $dy; if($q -is [array]){ [Gui]::Click($q[0],$q[1],$false,1) } else { $q } }
    'minimize' { Get-Process $a -ea 0 | ? { $_.MainWindowHandle -ne 0 } | % { [void][Gui]::ShowWindow($_.MainWindowHandle,6) } }
    'windows' { Get-Process | ? { $_.MainWindowTitle } | % { "$($_.ProcessName): $($_.MainWindowTitle)" } }
    default  { "unknown command: $c" }
  }
  Start-Sleep -Milliseconds 150
}
