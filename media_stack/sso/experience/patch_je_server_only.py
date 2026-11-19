#!/usr/bin/env python3
"""Fail-closed JE 12.16 source adaptation: remove ALL client JS injection.

Only usable on pinned upstream commit 321701aeb2f27eee5d9514a8ec8ce87b90074247.
Produces a distinct CI-only server-only assembly, NOT the official ZIP. 2.6 owns
any future packaging of an audited immutable binary. This source patch refuses
unknown upstream versions or mutated source files.
"""
from pathlib import Path
import subprocess
import sys

SOURCE_COMMIT = '321701aeb2f27eee5d9514a8ec8ce87b90074247'

GET_PAGES_OLD = r'''        public IEnumerable<PluginPageInfo> GetPages()
        {
            return new[]
            {
                new PluginPageInfo
                {
                    Name = this.Name,
                    DisplayName = "Jellyfin Enhanced",
                    EnableInMainMenu = true,
                    EmbeddedResourcePath = "Jellyfin.Plugin.JellyfinEnhanced.Configuration.configPage.html",
                    // MenuIcon was previously ignored - jellyfin-web hardcoded <Folder /> regardless of
                    // this value. Jellyfin 12 reads it https://github.com/jellyfin/jellyfin-web/commit/ca55f7998bb774b3c05af3ae410b1b24f72805a5
                    MenuIcon = "tune"
                },
                // The old address of the Media Tags settings, now the Media Tags tab of the page above:
                // a redirect only (bookmarks, older links), not in the dashboard menu.
                new PluginPageInfo
                {
                    Name = "JellyfinEnhancedMediaTags",
                    DisplayName = "Jellyfin Enhanced: Media Tags",
                    EnableInMainMenu = false,
                    EmbeddedResourcePath = "Jellyfin.Plugin.JellyfinEnhanced.Configuration.mediaTagsPage.html",
                }
            };
        }

'''
GET_PAGES_NEW = r'''        public IEnumerable<PluginPageInfo> GetPages()
        {
            // Server-only build: do not expose inline-script admin HTML pages.
            return Array.Empty<PluginPageInfo>();
        }

'''

GET_VIEWS_OLD = r'''        public IEnumerable<PluginPageInfo> GetViews()
        {
            return new[]
            {
                new PluginPageInfo {
                    Name = "calendarPage",
                    EmbeddedResourcePath = $"{GetType().Namespace}.PluginPages.CalendarPage.html"
                },
                new PluginPageInfo {
                    Name = "downloadsPage",
                    EmbeddedResourcePath = $"{GetType().Namespace}.PluginPages.DownloadsPage.html"
                },
                new PluginPageInfo {
                    Name = "bookmarksPage",
                    EmbeddedResourcePath = $"{GetType().Namespace}.PluginPages.BookmarksPage.html"
                },
                new PluginPageInfo {
                    Name = "hiddenContentPage",
                    EmbeddedResourcePath = $"{GetType().Namespace}.PluginPages.HiddenContentPage.html"
                },
                new PluginPageInfo {
                    Name = "recommendationsPage",
                    EmbeddedResourcePath = $"{GetType().Namespace}.PluginPages.RecommendationsPage.html"
                },
                new PluginPageInfo {
                    Name = "activityPage",
                    EmbeddedResourcePath = $"{GetType().Namespace}.PluginPages.ActivityPage.html"
                },
                new PluginPageInfo {
                    Name = "catchUpPage",
                    EmbeddedResourcePath = $"{GetType().Namespace}.PluginPages.CatchUpPage.html"
                }
            };
        }
'''
GET_VIEWS_NEW = r'''        public IEnumerable<PluginPageInfo> GetViews()
        {
            // Server-only build: remove user-facing embedded HTML pages too.
            return Array.Empty<PluginPageInfo>();
        }
'''

CHANGES = {
    'Jellyfin.Plugin.JellyfinEnhanced/Configuration/PluginConfiguration.cs': [
        ('DisableScriptInjectionMiddleware = false;',
         'DisableScriptInjectionMiddleware = true;'),
        ('DisableBrandingMiddleware = false;',
         'DisableBrandingMiddleware = true;'),
    ],
    'Jellyfin.Plugin.JellyfinEnhanced/PluginServiceRegistrator.cs': [
        ('serviceCollection.AddSingleton<IStartupFilter, ScriptInjectionStartupFilter>();',
         '// Server-only build: script injection startup filter is not registered.'),
        ('serviceCollection.AddSingleton<IStartupFilter, BrandingAssetStartupFilter>();',
         '// Server-only build: branding rewrite startup filter is not registered.'),
    ],
    'Jellyfin.Plugin.JellyfinEnhanced/Services/StartupService.cs': [
        ('JellyfinEnhanced.Instance?.InjectScript();',
         '// Server-only build: never write the legacy script tag into index.html.'),
        ('Script injection middleware is disabled; using the legacy on-disk index.html fallback.',
         'Server-only build: legacy on-disk script injection is disabled.'),
        ('Client script will be injected at request time by the injection middleware.',
         'Server-only build: no client script injection middleware is registered.'),
    ],
    'Jellyfin.Plugin.JellyfinEnhanced/Controllers/JellyfinEnhancedController.cs': [
        ('public ActionResult GetMainScript() => GetScriptResource("js/plugin.js");',
         'public ActionResult GetMainScript() => NotFound(); // Server-only: no browser JS.'),
        ('public ActionResult GetScript(string path) => GetScriptResource($"js/{path}");',
         'public ActionResult GetScript(string path) => NotFound(); // Server-only: no browser JS.'),
        ('public ActionResult GetAdminScript() => ServeConcatenated("jeAdmin.js", ".js", "application/javascript");',
         'public ActionResult GetAdminScript() => NotFound(); // Server-only: no browser JS.'),
        ('public ActionResult GetScriptBundle() => GetScriptBundleResource(map: false);',
         'public ActionResult GetScriptBundle() => NotFound(); // Server-only: no browser JS.'),
        ('public ActionResult GetScriptBundleMap() => GetScriptBundleResource(map: true);',
         'public ActionResult GetScriptBundleMap() => NotFound(); // Server-only: no source maps.'),
    ],
    'Jellyfin.Plugin.JellyfinEnhanced/JellyfinEnhanced.cs': [
        (GET_PAGES_OLD, GET_PAGES_NEW),
        (GET_VIEWS_OLD, GET_VIEWS_NEW),
        ('''        public void InjectScript()
        {
            UpdateIndexHtml(true);
        }''',
         '''        public void InjectScript()
        {
            // Server-only CI build: legacy script injection is permanently disabled.
        }'''),
    ],
}


# Even with all routes and registrations disabled, the stock build embeds
# untrusted browser HTML and JavaScript inside the DLL. A future controller
# could accidentally make those resources reachable again. Remove the assets
# at compile time as defense in depth; keep JSON/config and poster resources.
NO_WEB_RESOURCES = (
    'PluginPages\\CalendarPage.html',
    'PluginPages\\DownloadsPage.html',
    'PluginPages\\BookmarksPage.html',
    'PluginPages\\HiddenContentPage.html',
    'PluginPages\\RecommendationsPage.html',
    'PluginPages\\ActivityPage.html',
    'PluginPages\\CatchUpPage.html',
    'Configuration\\configPage.html',
    'Configuration\\mediaTagsPage.html',
    'Configuration\\jeAdmin.js',
    'Configuration\\admin\\*.js',
)
CHANGES['Jellyfin.Plugin.JellyfinEnhanced/JellyfinEnhanced.csproj'] = [
    (f'<EmbeddedResource Include="{resource}"/>',
     f'<!-- server-only: omitted browser asset {resource} -->')
    for resource in NO_WEB_RESOURCES
] + [
    # The js/ directory also holds SERVER-REQUIRED JSON data for poster tag
    # status vocabulary/rules and localization. Removing the whole glob makes
    # JE public-config return HTTP 500 (StatusRules type initializer fails).
    # Preserve just the non-executable JSON resources, never browser JS/HTML.
    ('<EmbeddedResource Include="js\\**" />',
     '<EmbeddedResource Include="js\\**\\*.json" />'),
]


class PatchError(RuntimeError):
    pass


def patch_root(root: Path, *, verify_commit=True):
    if not root.is_dir() or root.is_symlink():
        raise PatchError('JE source directory missing or unsafe')
    if verify_commit:
        result = subprocess.run(['git', 'rev-parse', 'HEAD'], cwd=root,
                                capture_output=True, text=True, check=True)
        if result.stdout.strip() != SOURCE_COMMIT:
            raise PatchError('Unsupported JE source commit')
    source_files = {}
    for rel, replacements in CHANGES.items():
        target = root / rel
        if target.is_symlink() or not target.is_file():
            raise PatchError('Missing or symlinked JE source file')
        text = target.read_text(encoding='utf-8')
        for before, after in replacements:
            if text.count(before) != 1 or after in text:
                raise PatchError('Unexpected or already-patched JE source: ' + rel)
            text = text.replace(before, after)
        source_files[target] = text
    # Stage all checks before modifying any source file. No partial patch if a
    # future upstream release changes a registered hook or public method.
    for target, text in source_files.items():
        target.write_text(text, encoding='utf-8')
    return len(source_files)


def main():
    try:
        if len(sys.argv) != 2:
            raise PatchError('Usage: patch_je_server_only.py <pinned source checkout>')
        count = patch_root(Path(sys.argv[1]))
        print(f'Patched {count} pinned JE source files: all client script injection disabled')
    except (OSError, PatchError, subprocess.CalledProcessError) as exc:
        print(f'Server-only JE patch refused: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
