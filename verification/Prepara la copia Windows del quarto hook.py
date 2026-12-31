"""Prepare a new copy of the validated native lab for the isolated fourth Stop hook."""
import argparse
import hashlib
from pathlib import Path
import re
import runpy
import shutil
import tempfile
from urllib.request import urlopen

BASE = 'https://raw.githubusercontent.com/lprati70/codex/e31b629a6a38bf1b1a7bce8e11ee1f1fa7e41b3b/verification/'
# Digests pin the two public, tracing-only fixture sources and the generated native files.
MANIFEST = {'public': {'Adatta quarto hook.py': '414e9ed4916efe6a6752b29a366e10695961f59af06b7f642d33ba587dbca1c3',
            'Quarto hook.cjs': 'd4e900ff639323ea403d24a72d9bbf8ff34c26df39fb5c68acab94b3c2ab8015'},
 'inputs': {'Apri Sandbox.ps1': '70358a4d812cc5b8f2749772f4bd1dfb2204a7c973529cdd11ba152b87cd1194',
            'Kit/Prova nella Sandbox.ps1': 'e3204a6ea0baaa638434ea252aad9adf8995d85320d99044b6a453111661785d',
            'Kit/Prepara Desktop.ps1': 'fe687043a77e8571a543fc85387e28a606d507f1e1e6218dc6cde1c536129b39'},
 'generated': {'Runner grafico.ps1': 'ee9ecb096e530a9f5201a3457dcf96bade52feab142846e73396881aab4ee395',
               'ProviderDesktop.cjs': '463bcc8264af9139e84b3c500583c490d66b7aa6ead32020563ce7341fecccfc',
               'Tipo.cjs': '7976067eeea4084dc1854e12c48410a8d90dae8d1b4ba4d8eab19db093510a8d',
               'Sessione.toml': '5ddc938ab81a09f01e7e489b91474015c750027a7b066abce9999600e1998078',
               'Quarto hook.cjs': 'd4e900ff639323ea403d24a72d9bbf8ff34c26df39fb5c68acab94b3c2ab8015'},
 'edits': {'Apri Sandbox.ps1': {'edits': [[75,
                                           75,
                                           ["    if ($Punto -ne 'Desktop') { throw 'Questa variante è riservata "
                                            "al quarto hook Desktop.' }\n",
                                            '    $targetId = 53005615194\n',
                                            '    $gate = Read-Api70625 '
                                            "('contents/verification/Assegnazione%20quarto%20hook.txt?ref=' + "
                                            '[Uri]::EscapeDataString($branch))\n',
                                            '    $assignment = '
                                            '[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($gate.content)).Trim()\n',
                                            "    if ($assignment -cne 'windows:fourth-hook-20261231-r3') { throw "
                                            "'Il quarto hook risulta ancora assegnato a GitHub.' }\n",
                                            '    $dedicated = Read-Api70625 "actions/runs/$targetId"\n',
                                            '    if ($dedicated.id -ne $targetId -or $dedicated.run_attempt -ne 1 '
                                            '-or $dedicated.head_sha -ne '
                                            "'e31b629a6a38bf1b1a7bce8e11ee1f1fa7e41b3b') { throw 'Run mirato "
                                            "inatteso.' }\n",
                                            '    $observed = Read-Api70625 '
                                            '"actions/runs/$targetId/jobs?filter=all&per_page=100"\n',
                                            '    if ($observed.jobs.Count -ne $observed.total_count) { throw '
                                            "'Lista job incompleta.' }\n",
                                            '    foreach ($j in $observed.jobs) {\n',
                                            "        if (!$j.steps -and $j.status -ne 'queued') { throw 'Passi "
                                            "GitHub ancora indisponibili.' }\n",
                                            '        foreach ($s in $j.steps) {\n',
                                            "            if ($s.name -eq 'Verify exclusive assignment before "
                                            "starting the graphical turn' -and\n",
                                            "                ($s.status -eq 'in_progress' -or $s.conclusion -eq "
                                            "'success')) { throw 'Il runner GitHub ha raggiunto il controllo di "
                                            "assegnazione.' }\n",
                                            "            if ($s.name -eq 'Observe the fourth Stop hook and "
                                            "require four actual acknowledgements' -and\n",
                                            "                ($s.status -eq 'in_progress' -or $s.conclusion -in "
                                            "@('success','failure','cancelled','timed_out'))) { throw 'Il runner "
                                            "GitHub ha raggiunto il turno grafico.' }\n",
                                            '        }\n',
                                            '    }\n']],
                                          [82,
                                           83,
                                           ['        $states += @($runs.workflow_runs | Where-Object { $_ -and '
                                            '[long]$_.id -ge [long]$id -and [long]$_.id -ne $targetId })\n']],
                                          [86,
                                           87,
                                           ['    $proofs = @([pscustomobject]@{run=$targetId; '
                                            'assegnazione=$assignment; job=$observed.total_count; '
                                            'commit=$dedicated.head_sha})\n']],
                                          [141,
                                           141,
                                           ["Copy-Item -LiteralPath (Join-Path $PSScriptRoot 'Kit\\Quarto hook') "
                                            '-Recurse -Destination $kitDir\n']]],
                                'normalizedOutputSha256': '674cc4addc385a1c6cb14488481f1046e1019cad1377ac17f63c0d188fa2e3d9'},
           'Kit/Prova nella Sandbox.ps1': {'edits': [[163, 164, ["        $env:GUI_TEST_CASE = 'fourth'\n"]],
                                                     [166,
                                                      167,
                                                      ["        foreach ($marker in @('GUI_TURN_PASS "
                                                       "prompt=7','FOURTH_HOOK_PASS','REMOTE_TEST_PROCESSES_STOPPED','GUI_HARNESS_EXIT')) "
                                                       '{\n']],
                                                     [170,
                                                      171,
                                                      ["        $outcome['esito'] = 'QUARTO_HOOK_PASS'\n"]]],
                                           'normalizedOutputSha256': '57d7dc0a033d9829dc3cbdc3d4628826fb345372fb2c6d4c0fd4b936d031b233'},
           'Kit/Prepara Desktop.ps1': {'edits': [[1033,
                                                  1033,
                                                  ['\n',
                                                   "foreach ($name in @('Runner "
                                                   "grafico.ps1','ProviderDesktop.cjs','Tipo.cjs','Sessione.toml','Quarto "
                                                   "hook.cjs')) {\n",
                                                   "    $from = Join-Path (Join-Path $PSScriptRoot 'Quarto hook') "
                                                   '$name\n',
                                                   '    Copy-Item -LiteralPath $from -Destination (Join-Path '
                                                   "'C:\\Prova' $name) -Force\n",
                                                   '}\n']]],
                                       'normalizedOutputSha256': 'd19d0741c251d5f666749a13fd1a3d042ef228efeb414bc1c5409a443f62ed79'}}}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def normal(data):
    return data.decode('utf-8-sig').replace('\r\n', '\n')


def write_native_powershell(path, text):
    path.write_bytes(b'\xef\xbb\xbf' + text.replace('\n', '\r\n').encode('utf-8'))


def native_delta(source):
    updates = {}
    for name, changes in MANIFEST['edits'].items():
        data = (source / name).read_bytes()
        if digest(data) != MANIFEST['inputs'][name]:
            raise ValueError(f'Native source does not match the delivered Windows kit: {name}')
        lines = normal(data).splitlines(keepends=True)
        for start, end, replacement in reversed(changes['edits']):
            lines[start:end] = replacement
        after = ''.join(lines)
        if digest(after.encode()) != changes['normalizedOutputSha256']:
            raise ValueError(f'Unexpected patched source: {name}')
        updates[name] = after
    return updates


def stage_graphical_files(source, stage):
    # The validated preparation script writes these literal PowerShell here-strings.
    pattern = re.compile(r"\[IO.File\]::(Append|Write)AllText\('C:\\Prova\\([^'\\]+)', (.*)")
    part = None
    body = None
    for line in normal((source / 'Kit' / 'Prepara Desktop.ps1').read_bytes()).splitlines():
        if part is not None:
            if line == "'@":
                body = '\n'.join(part) + '\n'
                part = None
            else:
                part.append(line)
            continue
        if line == "$part = @'":
            part = []
            continue
        match = pattern.search(line)
        if not match:
            continue
        operation, name, value = match.groups()
        if name not in MANIFEST['generated']:
            continue
        payload = "'@\n" if value.startswith('"') else body
        if payload is None:
            raise ValueError(f'Missing literal fixture data for {name}')
        with (stage / name).open('ab' if operation == 'Append' else 'wb') as out:
            out.write(payload.encode())


def public_sources(directory, local):
    for name, expected in MANIFEST['public'].items():
        if local:
            data = (local / name).read_bytes()
        else:
            with urlopen(BASE + name.replace(' ', '%20'), timeout=30) as response:
                data = response.read(150_000)
        if digest(data) != expected:
            raise ValueError(f'Public source hash differs at {name}')
        (directory / name).write_bytes(data)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path, help='Validated Windows kit from the previous test')
    parser.add_argument('destination', type=Path, help='New directory outside the source kit')
    parser.add_argument('--public-sources', type=Path, help='Optional verified local fork checkout, verification subdirectory')
    args = parser.parse_args()
    source = args.source.resolve()
    destination = args.destination.resolve()
    if destination.exists() or source == destination or source in destination.parents:
        parser.error('Choose an unused directory outside the source kit')
    edits = native_delta(source)
    with tempfile.TemporaryDirectory() as work:
        tmp = Path(work)
        public_sources(tmp, args.public_sources)
        staged = tmp / 'staged'
        staged.mkdir()
        stage_graphical_files(source, staged)
        runpy.run_path(str(tmp / 'Adatta quarto hook.py'))['adapt'](staged, None, True)
        prepared = {}
        for name, expected in MANIFEST['generated'].items():
            data = (staged / name).read_bytes().replace(b'\r\n', b'\n')
            if digest(data) != expected:
                raise ValueError(f'Generated probe does not match the validated overlay: {name}')
            prepared[name] = data
        # All comparisons finish before creating the usable copy. Only a fresh path is written.
        with tempfile.TemporaryDirectory(dir=destination.parent) as output_stage:
            build = Path(output_stage) / 'kit'
            shutil.copytree(source, build)
            for name, after in edits.items():
                write_native_powershell(build / name, after)
            overlay = build / 'Kit' / 'Quarto hook'
            overlay.mkdir()
            for name, data in prepared.items():
                (overlay / name).write_bytes(data)
            if destination.exists():
                raise FileExistsError(destination)
            build.rename(destination)
    print('Fourth-hook kit prepared:', destination)
    print('No functional turn has started. The launcher checks the live assignment on GitHub.')


if __name__ == '__main__':
    main()
