// Inspect the *compiled* .NET assembly without executing third-party plugin code.
// The server-only binary must not retain embedded HTML or JavaScript that a
// future routing change could accidentally serve to HA's shared browser origin.
using System.Reflection.Metadata;
using System.Reflection.PortableExecutable;

if (args.Length != 1 || !File.Exists(args[0]))
{
    Console.Error.WriteLine("Expected compiled Jellyfin Enhanced assembly");
    return 2;
}

using var stream = File.OpenRead(args[0]);
using var pe = new PEReader(stream);
if (!pe.HasMetadata)
{
    Console.Error.WriteLine("No .NET metadata in plugin assembly");
    return 2;
}

var metadata = pe.GetMetadataReader();
var resources = metadata.ManifestResources
    .Select(handle => metadata.GetString(metadata.GetManifestResource(handle).Name))
    .ToArray();
var forbidden = resources.Where(name =>
    name.EndsWith(".html", StringComparison.OrdinalIgnoreCase) ||
    name.EndsWith(".htm", StringComparison.OrdinalIgnoreCase) ||
    name.EndsWith(".js", StringComparison.OrdinalIgnoreCase) ||
    name.EndsWith(".mjs", StringComparison.OrdinalIgnoreCase))
    .ToArray();
if (forbidden.Length != 0)
{
    Console.Error.WriteLine($"Unsafe browser resources embedded in server-only DLL: {forbidden.Length}");
    return 1;
}
Console.WriteLine($"Patched server-only .NET assembly contains {resources.Length} non-browser resources and no embedded JS/HTML");
return 0;
