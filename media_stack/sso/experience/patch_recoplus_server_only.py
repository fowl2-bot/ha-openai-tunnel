#!/usr/bin/env python3
"""Research-only Reco+ server-side recommendations without HA-origin scripts.

The stock v1.0.42 installs a request-time IStartupFilter that injects client.js
on every Jellyfin Web page. Removing just JE injection does NOT protect the HA
browser. Fail closed on source drift; never modify live Jellyfin/HAOS.
"""
from pathlib import Path
import subprocess
import sys

SOURCE_COMMIT = '88570cfa9a2184be4328b2417e4056803849cb1b'
OLD_PAGES = '''    public IEnumerable<PluginPageInfo> GetPages()
    {
        var ns = GetType().Namespace;
        // entrée « Reco+ » dans la section Extensions du menu du tableau de bord ; icône Material « style » (affiches
        // empilées), remplacée par le logo par le script de l'interface web (client.js)
        yield return new PluginPageInfo
        {
            Name = "RecoPlus",
            DisplayName = "Reco+",
            EmbeddedResourcePath = ns + ".Web.configPage.html",
            EnableInMainMenu = true,
            MenuIcon = "style",
        };
    }'''
NEW_PAGES = '''    public IEnumerable<PluginPageInfo> GetPages()
    {
        // Source-patched server-only: all Web administration pages are omitted.
        return Array.Empty<PluginPageInfo>();
    }'''
OLD_JS = '''    public ActionResult ClientScript()
    {
        var s = Assembly.GetExecutingAssembly().GetManifestResourceStream(typeof(Plugin).Namespace + ".Web.client.js");
        if (s is null)
        {
            return NotFound();
        }

        Response.Headers.CacheControl = "no-cache";
        return File(s, "application/javascript; charset=utf-8");
    }'''
NEW_JS = '''    public ActionResult ClientScript()
    {
        // Source-patched server-only: never serve browser JS to HA Web clients.
        return NotFound();
    }'''
CHANGES = {
    'src/Jellyfin.Plugin.RecoPlus/Plugin.cs': [(OLD_PAGES, NEW_PAGES)],
    'src/Jellyfin.Plugin.RecoPlus/PluginServiceRegistrator.cs': [
        ('services.AddSingleton<IStartupFilter, ScriptInjection>();',
         '// Server-only: no request-time browser injection startup filter.'),
    ],
    'src/Jellyfin.Plugin.RecoPlus/Api/RecoController.cs': [(OLD_JS, NEW_JS)],
    'src/Jellyfin.Plugin.RecoPlus/Jellyfin.Plugin.RecoPlus.csproj': [
        ('<EmbeddedResource Include="Web/configPage.html" />',
         '<!-- Server-only: no embedded Web admin HTML. -->'),
        ('<EmbeddedResource Include="Web/client.js" />',
         '<!-- Server-only: no embedded browser JavaScript. -->'),
    ],
}


class PatchError(RuntimeError):
    pass


def patch(root: Path, *, verify_commit=True):
    if root.is_symlink() or not root.is_dir():
        raise PatchError('Unsafe or missing Reco+ checkout')
    if verify_commit:
        try:
            result = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=root,
                                    capture_output=True, check=True, text=True)
        except (OSError, subprocess.CalledProcessError):
            raise PatchError('Cannot verify pinned Reco+ source') from None
        if result.stdout.strip() != SOURCE_COMMIT:
            raise PatchError('Unreviewed Reco+ source commit')
    prepared = {}
    for relative, changes in CHANGES.items():
        target = root / relative
        if target.is_symlink() or not target.is_file():
            raise PatchError('Missing or symlinked Reco+ source file')
        current = target.read_text(encoding='utf-8')
        for before, after in changes:
            if current.count(before) != 1 or after in current:
                raise PatchError('Changed or already-patched Reco+ source: ' + relative)
            current = current.replace(before, after)
        prepared[target] = current
    for path, contents in prepared.items():
        path.write_text(contents, encoding='utf-8')
    return len(prepared)


def main():
    if len(sys.argv) != 2:
        print('Expected pinned Reco+ source checkout', file=sys.stderr)
        return 1
    try:
        print('Patched', patch(Path(sys.argv[1])), 'Reco+ source files for server-only CI')
    except (OSError, PatchError) as exc:
        print('Reco+ source patch refused:', exc, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
