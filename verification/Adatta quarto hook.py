"""Restrict the staged, pinned graphical fixture to one ordinary turn and its Stop hooks."""
import argparse
from hashlib import sha256
from pathlib import Path
import re
import shutil

ORIGINAL = "9dc293b05a7dc1ecb710b6c9eef7fea4e16996daa6acd23f4be3092a22c897eb"


def change(text, old, new):
    if text.count(old) != 1:
        raise ValueError(f"Unexpected staged fixture at {old[:70]}")
    return text.replace(old, new)


def segment(text, first, last, replacement):
    begin = text.index(first)
    end = text.index(last, begin)
    return text[:begin] + replacement + text[end:]


def adapt(directory, candidate, live):
    expected = sha256(candidate.read_bytes()).hexdigest() if candidate else ORIGINAL
    (directory / "Codex.sha256").write_text(expected + "\n", encoding="ascii")
    config_file = directory / "Sessione.toml"
    config = config_file.read_text(encoding="utf-8-sig")
    config = config[:config.index("[mcp_servers.lab]")].rstrip() + "\n"
    if live:
        config = change(config, "[mcp_servers.cua_repl]\n", "[mcp_servers.cua_repl]\nrequired = true\n")
    config_file.write_text(config, encoding="utf-8")

    provider_file = directory / "ProviderDesktop.cjs"
    provider = provider_file.read_text(encoding="utf-8-sig")
    provider = segment(provider, "const labValue =", "function peerIdentity", "")
    provider = segment(provider, "        const q = JSON.parse", "        res.writeHead(200,", r"""        const q = JSON.parse(Buffer.concat(chunks).toString());
        const users = (q.input || []).filter(i => i.role === 'user');
        const latest = users.at(-1)?.content;
        const texts = typeof latest === 'string' ? [latest] : (latest || []).map(x => x.text);
        const kind = texts.some(s => typeof s === 'string' && s.trim() === '7') ? 'clean' : 'other';
        const responseID = 'resp_hook_' + crypto.randomUUID();
        const item = {type:'message',role:'assistant',id:'msg-'+crypto.randomUUID(),content:[{type:'output_text',text:'15'}]};
        const peer = kind === 'clean' ? peerIdentity(req.socket.remotePort) : null;
        fs.appendFileSync(tracePath,JSON.stringify({kind,time:Date.now(),peer,tool:false,valueSeen:false})+'\n');
""")
    provider_file.write_text(provider, encoding="utf-8")
    wrap_file = directory / "Tipo.cjs"
    wrap = wrap_file.read_text(encoding="utf-8-sig")
    wrap = change(wrap, "const ops=new Map();", "const ops=new Map();\nconst discovery=new Map();")
    wrap = change(wrap, " if(p.method==='tools/call'){", """ if(['initialize','tools/list'].includes(p.method) && p.id!==undefined){
  discovery.set(p.id,p.method);
  report({direction:'request',method:p.method,time:Date.now(),pid:process.pid,rpcId:p.id,server:name});
 }
 if(p.method==='tools/call'){""")
    wrap = change(wrap, "report({dispatch:true,time:Date.now()", "report({dispatch:true,pid:process.pid,rpcId:p.id,time:Date.now()")
    wrap = change(wrap, " if(!p.method&&ops.has(p.id)){", """ if(!p.method && discovery.has(p.id)){
  report({direction:'response',method:discovery.get(p.id),time:Date.now(),pid:process.pid,rpcId:p.id,server:name,
    ok:!p.error,hasCleanup:Array.isArray(p.result?.tools)?p.result.tools.some(t=>t.name==='turn_ended'):null});
  discovery.delete(p.id);
 }
 if(!p.method&&ops.has(p.id)){""")
    wrap = change(wrap, "const event={...identity,", "const event={...identity,pid:process.pid,rpcId:p.id,wireResult:ack?r:null,")
    wrap = change(wrap, "report({...event,before,during:", "report({...event,heldMs:held,forwardedAt:Date.now(),before,during:")
    wrap_file.write_text(wrap, encoding="utf-8")
    shutil.copyfile(Path(__file__).with_name("Quarto hook.cjs"),directory / "Quarto hook.cjs")

    runner_file = directory / "Runner grafico.ps1"
    runner = runner_file.read_text(encoding="utf-8-sig")
    runner = change(runner, "$expected -ine '"+ORIGINAL+"'", "$expected -ine '"+expected+"'")
    runner = segment(runner, "    if (!$externalOnly) {\n        Send-GuiPrompt '7'", "    $functionalChecksComplete = $true", """    Send-GuiPrompt '7'
    Wait-Turn '7' 1
    $final = Read-Memory '7'
    if ($final.matches -ne 1 -or $final.mode -ne 1 -or $final.ordinary -ne 1 -or $final.external -ne 0 -or $final.read -ne 0) { throw 'Single ordinary turn required' }
""")
    runner = segment(runner, "        if ($m -and $m.read -eq 1", "        if ($m -and $m.errors -gt 0)", "")
    # Preserve the signed client and its actual candidate child on both fixture hosts.
    runner = change(runner, "$peers.Count -ne $requests.Count -and !$script:turnIdentity", "$requests.Count -ne 1 -or $peers.Count -ne 1 -or !$script:turnIdentity")
    runner = change(runner, "} finally {\n    foreach ($file in @('C:\\Collaudo\\desktop-provider.ndjson'", """} finally {
    & $node 'C:\\Prova\\Quarto hook.cjs' $script:evidence
    foreach ($file in @('C:\\Collaudo\\desktop-provider.ndjson'""")
    runner = change(runner, "Write-Host \"GUI_HARNESS_EXIT prior_native_code=$LASTEXITCODE exit=0\"", """$proof = Get-Content -Raw -LiteralPath (Join-Path $script:evidence 'Riscontro quarto hook.json') | ConvertFrom-Json
if (!$proof.pass) { throw 'Fourth Stop hook failed independent verification' }
Write-Host "FOURTH_HOOK_PASS thread=$($proof.thread) turn=$($proof.turn) exact=4 before=3 bounded=1 during=1"
Write-Host "GUI_HARNESS_EXIT prior_native_code=$LASTEXITCODE exit=0" """.rstrip())
    runner = change(runner, "$mainProcess = Start-Process -FilePath $exe -ArgumentList '--force-renderer-accessibility'",
        """$env:RUST_LOG = 'warn,hook70625=warn'
    $profileDir = Join-Path 'C:\\Collaudo' 'Desktop70625'
    $mainProcess = Start-Process -FilePath $exe -ArgumentList @('--force-renderer-accessibility',('--user-data-dir=' + $profileDir))""")
    runner_file.write_text(runner, encoding="utf-8-sig")
    print("Fourth hook only", "required" if live else "original startup policy", "candidate", expected)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=Path(r"C:\Prova"))
    parser.add_argument("--candidate", type=Path, help="Instrumented binary compiled on this runner")
    parser.add_argument("--live", action="store_true", help="Require a live connection for the CUA server")
    args = parser.parse_args()
    adapt(args.directory, args.candidate, args.live)
