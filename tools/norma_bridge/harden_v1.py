"""Create a hardened private copy of the owner's pinned V1 converter.

No execution. Restrict automation to the actual spawned process; refuse
overwrite and existing Norma sessions. Never publish the vendor runtime.
"""
import argparse
import hashlib
from pathlib import Path

V1_SHA256='e42f130133d2b5acd61e0c0352ff28d815eb3cd41936957efe3f093b7a2ca8b0'


def harden(raw):
    if hashlib.sha256(raw).hexdigest()!=V1_SHA256:
        raise ValueError('Unknown V1 converter version; review before patching')
    s=raw.decode('utf-8-sig').replace('\r\n','\n')
    def replace(old,new):
        nonlocal s
        if s.count(old)!=1:
            raise ValueError('Unexpected V1 patch context')
        s=s.replace(old,new,1)
    replace('param([datetime]$NotBefore)','param([datetime]$NotBefore, [int]$ExpectedId)')
    replace('''$p = Get-Process -Name "norma4" -ErrorAction SilentlyContinue |
            Where-Object { $_.MainWindowHandle -ne 0 } |
            Sort-Object StartTime -Descending |
            Select-Object -First 1''','''$p = Get-Process -Id $ExpectedId -ErrorAction SilentlyContinue |
            Where-Object { $_.ProcessName -ieq "norma4" -and $_.MainWindowHandle -ne 0 -and $_.StartTime -ge $NotBefore.AddSeconds(-1) }''')
    replace('$proc = Get-NormaProcess -NotBefore $startedAt','$proc = Get-NormaProcess -NotBefore $startedAt -ExpectedId $procStart.Id')
    replace('''$ErrorActionPreference = "Stop"''','''$ErrorActionPreference = "Stop"
if ($Overwrite) { throw "OPERIS bridge refuses overwrite. Use a new queue." }
if (!$DryRun -and (Get-Process -Name "norma4","NormaSTD2","NormaExpert" -ErrorAction SilentlyContinue)) {
    throw "Close all Norma sessions before the dedicated conversion pilot."
}''')
    replace('''        $startedAt = Get-Date
        $procStart = Start-Process''','''        if (Get-Process -Name "norma4","NormaSTD2","NormaExpert" -ErrorAction SilentlyContinue) {
            throw "A Norma session already exists; no UI automation performed."
        }
        $startedAt = Get-Date
        $procStart = Start-Process''')
    # Never forcibly terminate even a dedicated process. A stalled modal
    # dialog requires manual review; the next iteration refuses to attach.
    replace('''                Stop-Process -Id $Process.Id -Force -ErrorAction SilentlyContinue''','''                Write-Log "Dedicated Norma did not close. Manual intervention required."''')
    replace('''    public static extern bool ShowWindowAsync(IntPtr hWnd, int nCmdShow);''','''    public static extern bool ShowWindowAsync(IntPtr hWnd, int nCmdShow);
    [DllImport("user32.dll")]
    public static extern IntPtr GetForegroundWindow();''')
    replace('''$roots = @($Dialog, [System.Windows.Automation.AutomationElement]::RootElement)''','''$roots = @($Dialog)''')
    # UIA-only dialog actions; do not type filenames into an arbitrary window.
    for block in ('''    # Fallback for Polish common dialog: Alt+T => "Zapisz jako typ:"
    try {
        [System.Windows.Forms.SendKeys]::SendWait("%t")
        Start-Sleep -Milliseconds 150
        [System.Windows.Forms.SendKeys]::SendWait("ATHENASOFT")
        Start-Sleep -Milliseconds 100
        [System.Windows.Forms.SendKeys]::SendWait("{ENTER}")
        return $true
    } catch {
        return $false
    }''','''    # Fallback: Polish common dialog "Nazwa pliku:"
    try {
        [System.Windows.Forms.SendKeys]::SendWait("%n")
        Start-Sleep -Milliseconds 150
        [System.Windows.Forms.SendKeys]::SendWait("^a")
        [System.Windows.Forms.SendKeys]::SendWait($OutputFile)
        return $true
    } catch {
        return $false
    }''','''    try {
        [System.Windows.Forms.SendKeys]::SendWait("{ENTER}")
        return $true
    } catch {
        return $false
    }'''):
        replace(block,'    return $false')
    replace('''        [System.Windows.Forms.SendKeys]::SendWait("^+s")''','''        if ([Win32KstAth]::GetForegroundWindow() -ne $proc.MainWindowHandle) {
            throw "Dedicated Norma is not the active window."
        }
        [System.Windows.Forms.SendKeys]::SendWait("^+s")''')
    # The menu shortcut fallback is ambiguous. Fail the pilot instead.
    replace('''        if (!$dlg) {
            # Menu fallback: Alt+F then 'A' often maps to "Zapisz jako".
            $null = Activate-Window -Handle $proc.MainWindowHandle
            [System.Windows.Forms.SendKeys]::SendWait("%f")
            Start-Sleep -Milliseconds 150
            [System.Windows.Forms.SendKeys]::SendWait("a")
            $dlg = Wait-SaveDialog -ProcessId $proc.Id
        }''','''        # No global menu fallback. Review an unsupported dialog manually.''')
    return s.replace('\n','\r\n').encode('utf-8-sig')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--source',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    data=harden(a.source.read_bytes())
    # Do not publish a private script copy inside a Git worktree.
    dest=a.output.resolve()
    repo=Path(__file__).resolve().parents[2]
    if repo in dest.parents or any((q/'.git').exists() for q in dest.parents):
        raise ValueError('Hardened script must remain outside Git')
    with dest.open('xb') as f:f.write(data)
    print(hashlib.sha256(data).hexdigest())

if __name__=='__main__':main()
