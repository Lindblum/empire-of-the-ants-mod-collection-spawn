// Empire of the Ants asset exporter (CUE4Parse).
// Usage: Exporter <PaksDir> <OutDir> [--usmap file] [--list filter] [--json] <package-path-prefix>...
// Example prefix: Empire/Content/Assets/Animalia/JumpingSpider
using CUE4Parse.Compression;
using CUE4Parse.Encryption.Aes;
using CUE4Parse.FileProvider;
using CUE4Parse.MappingsProvider;
using CUE4Parse.UE4.Assets.Exports;
using CUE4Parse.UE4.Assets.Exports.Animation;
using CUE4Parse.UE4.Assets.Exports.Material;
using CUE4Parse.UE4.Assets.Exports.SkeletalMesh;
using CUE4Parse.UE4.Assets.Exports.StaticMesh;
using CUE4Parse.UE4.Assets.Exports.Texture;
using CUE4Parse.UE4.Objects.Core.Misc;
using CUE4Parse.UE4.Versions;
using CUE4Parse_Conversion;
using CUE4Parse_Conversion.Meshes;
using CUE4Parse_Conversion.Animations;
using CUE4Parse_Conversion.Textures;
using Newtonsoft.Json;

var pos = new List<string>();
string? usmap = null, listFilter = null; var raws = new List<string>(); bool json = false, psk = false, names = false, jsonOnly = false; string? skinDump = null; string? texOnly = null; bool geo = false;
for (int i = 0; i < args.Length; i++)
{
    switch (args[i])
    {
        case "--usmap": usmap = args[++i]; break;
        case "--list": listFilter = args[++i]; break;
        case "--raw": raws.Add(args[++i]); break;
        case "--json": json = true; break;
        case "--json-only": json = true; jsonOnly = true; break;
        case "--names": names = true; break;
        case "--psk": psk = true; break;
        case "--geo": geo = true; break; // static meshes only, no materials/textures
        case "--tex-only": texOnly = args[++i]; break; // only textures whose name starts with this prefix
        case "--skin": skinDump = args[++i]; break;
        default: pos.Add(args[i]); break;
    }
}
if (pos.Count < 2) { Console.Error.WriteLine("Usage: Exporter <PaksDir> <OutDir> [--usmap f] [--list filter] [--json] [--psk] <prefix>..."); return 1; }
string paks = pos[0], outDir = pos[1];
var prefixes = pos.Skip(2).ToList();

var provider = new DefaultFileProvider(paks, SearchOption.TopDirectoryOnly, new VersionContainer(EGame.GAME_UE5_4), StringComparer.OrdinalIgnoreCase);
provider.Initialize();
provider.SubmitKey(new FGuid(), new FAesKey(new byte[32]));
if (usmap != null) provider.MappingsContainer = new FileUsmapTypeMappingsProvider(usmap);
provider.PostMount();
Console.WriteLine($"Mounted {provider.Files.Count} files (mappings: {(usmap ?? "none")})");

if (skinDump != null)
{
    // Debug: raw LOD0 skinning data (sections, bone maps, per-vertex influences) as JSON
    var sk = provider.LoadPackageObject<USkeletalMesh>(skinDump);
    var lod = sk.LODModels![0];
    var verts = lod.VertexBufferGPUSkin.VertsFloat.Length > 0
        ? lod.VertexBufferGPUSkin.VertsFloat.Select(v => (v.Pos, v.Infs)).ToArray()
        : lod.VertexBufferGPUSkin.VertsHalf.Select(v => (v.Pos, v.Infs)).ToArray();
    var dump = new
    {
        bones = sk.ReferenceSkeleton.FinalRefBoneInfo.Select(b => b.Name.Text).ToArray(),
        extraInfluences = lod.VertexBufferGPUSkin.bExtraBoneInfluences,
        sections = lod.Sections.Select(s => new { s.MaterialIndex, s.BaseVertexIndex, s.NumVertices, s.BaseIndex, s.NumTriangles, s.MaxBoneInfluences, s.bUse16BitBoneIndex, s.BoneMap }).ToArray(),
        pos = verts.Select(v => new[] { v.Pos.X, v.Pos.Y, v.Pos.Z }).ToArray(),
        idx = verts.Select(v => v.Infs.BoneIndex).ToArray(),
        w = verts.Select(v => v.Infs.BoneWeight).ToArray(),
    };
    Directory.CreateDirectory(outDir);
    var outFile = Path.Combine(outDir, Path.GetFileName(skinDump.Split('.')[0]) + ".skin.json");
    File.WriteAllText(outFile, JsonConvert.SerializeObject(dump));
    Console.WriteLine($"[skin] {verts.Length} verts, {lod.Sections.Length} sections -> {outFile}");
    return 0;
}

if (raws.Count > 0)
{
    var expanded = raws.SelectMany(r => r.EndsWith("/") ? provider.Files.Keys.Where(k => k.StartsWith(r, StringComparison.OrdinalIgnoreCase) && (k.EndsWith(".umap") || k.EndsWith(".uasset"))) : new[] { r }).ToList();
    foreach (var r in expanded)
    {
        var dest = Path.Combine(outDir, r);
        Directory.CreateDirectory(Path.GetDirectoryName(dest)!);
        File.WriteAllBytes(dest, provider.Files[r].Read());
        Console.WriteLine($"[raw] {r} -> {dest}");
    }
    return 0;
}

if (listFilter != null)
{
    foreach (var f in provider.Files.Keys.Where(k => k.Contains(listFilter, StringComparison.OrdinalIgnoreCase)).OrderBy(k => k))
        Console.WriteLine(f);
    return 0;
}

var meshOpts = new ExporterOptions
{
    MeshFormat = psk ? EMeshFormat.ActorX : EMeshFormat.Gltf2,
    AnimFormat = EAnimFormat.ActorX,
    TextureFormat = ETextureFormat.Png,
    LodFormat = ELodFormat.FirstLod,
    ExportMaterials = !geo,
    ExportMorphTargets = true,
};

int ok = 0, fail = 0;
var packages = provider.Files.Keys
    .Where(k => (k.EndsWith(".uasset", StringComparison.OrdinalIgnoreCase) || k.EndsWith(".umap", StringComparison.OrdinalIgnoreCase)) && prefixes.Any(p => k.StartsWith(p, StringComparison.OrdinalIgnoreCase)))
    .OrderBy(k => k).ToList();
Console.WriteLine($"{packages.Count} packages match");
if (names)
{
    var exts = new[] { ".uasset", ".umap" };
    var pk = provider.Files.Keys.Where(k => exts.Any(e => k.EndsWith(e, StringComparison.OrdinalIgnoreCase)) && prefixes.Any(p => k.StartsWith(p, StringComparison.OrdinalIgnoreCase))).OrderBy(k => k);
    Directory.CreateDirectory(outDir);
    foreach (var k in pk)
    {
        try
        {
            var pkg = provider.LoadPackage(k);
            var nm = pkg.NameMap.Select(n => n.Name ?? "").ToList();
            File.WriteAllLines(Path.Combine(outDir, Path.GetFileNameWithoutExtension(k) + ".names.txt"), nm);
            Console.WriteLine($"[names] {k}: {nm.Count}");
        }
        catch (Exception e) { Console.WriteLine($"[ERR] {k}: {e.Message.Split((char)10)[0]}"); }
    }
    return 0;
}

foreach (var pkgPath in packages)
{
    try
    {
        var exports = provider.LoadPackage(pkgPath).GetExports().ToList();
        if (json)
        {
            var jdir = Path.Combine(outDir, "json", Path.GetDirectoryName(pkgPath)!);
            Directory.CreateDirectory(jdir);
            File.WriteAllText(Path.Combine(jdir, Path.GetFileNameWithoutExtension(pkgPath) + ".json"), JsonConvert.SerializeObject(exports, Formatting.Indented));
        }
        if (jsonOnly) { Console.WriteLine($"[json] {pkgPath}"); ok++; continue; }
        foreach (var obj in exports)
        {
            switch (obj)
            {
                case not UTexture2D when texOnly != null: break;
                case not UStaticMesh when geo: break;
                case UTexture2D t2 when texOnly != null && !t2.Name.StartsWith(texOnly, StringComparison.OrdinalIgnoreCase): break;
                case USkeletalMesh or UStaticMesh or USkeleton or UAnimSequence:
                {
                    var exp = new Exporter(obj, meshOpts);
                    if (exp.TryWriteToDir(new DirectoryInfo(outDir), out var label, out var saved))
                    { Console.WriteLine($"[ok] {obj.GetType().Name} {obj.Name} -> {saved}"); ok++; }
                    else { Console.WriteLine($"[--] {obj.GetType().Name} {obj.Name} not written ({label})"); fail++; }
                    break;
                }
                case UTexture2D tex:
                {
                    var bmp = tex.Decode(ETexturePlatform.DesktopMobile);
                    if (bmp == null) { Console.WriteLine($"[--] texture {tex.Name} decode failed"); fail++; break; }
                    var dir = Path.Combine(outDir, Path.GetDirectoryName(pkgPath)!);
                    Directory.CreateDirectory(dir);
                    // embedded textures (e.g. landscape heightmaps) can share a name across owners: prefix the owner
                    var owner = tex.Outer is null or CUE4Parse.UE4.Assets.IPackage ? "" : tex.Outer.Name + ".";
                    var file = Path.Combine(dir, owner + tex.Name + ".png");
                    using (var data = bmp.Encode(SkiaSharp.SKEncodedImageFormat.Png, 100)) File.WriteAllBytes(file, data.ToArray());
                    Console.WriteLine($"[ok] Texture {tex.Name} -> {file}"); ok++;
                    break;
                }
            }
        }
    }
    catch (Exception e)
    {
        Console.WriteLine($"[ERR] {pkgPath}: {e.GetType().Name}: {e.Message.Split('\n')[0]}"); fail++;
    }
}
Console.WriteLine($"Done. ok={ok} fail={fail}");
return 0;
