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
