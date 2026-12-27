using System.Diagnostics;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;

internal sealed class Project(string root) : IDisposable
{
    private FileStream? turn;
    // STOCKROOM_BUILD moves the build output, STOCKROOM_RESTORE replaces the package sources.
    private readonly string build = Environment.GetEnvironmentVariable("STOCKROOM_BUILD")
        ?? Path.Combine(Path.GetTempPath(), "stockroom-" + Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(root)))[..12]);
    private string Dll => Path.Combine(build, "bin", "Stockroom", "release", "Stockroom.dll");

    private IEnumerable<string> Sources() => Directory.EnumerateFiles(root, "*", SearchOption.AllDirectories)
        .Where(f => Path.GetExtension(f) is ".cs" or ".csproj" or ".props" or ".targets" or ".json" && !Path.GetRelativePath(root, f).Split(Path.DirectorySeparatorChar).Any(part => part is "bin" or "obj"));

    public Model Load() => new(Model.Load(Build()), root);

    public Trace Trace() => new(Model.Load(Build()), Path.ChangeExtension(Dll, ".pdb"), root);

    private string Build()
    {
        if (!File.Exists(Path.Combine(root, "Stockroom.csproj"))) throw new Problem("run stockroom in the directory of Stockroom.csproj");
        Wait();
        // Removed files leave no newer source, so the stamp also holds their names.
        var stamp = string.Join('\n', Sources().Order().Select(f => $"{f} {File.GetLastWriteTimeUtc(f).Ticks}"));
        var saved = Path.Combine(build, "sources.txt");
        if (!File.Exists(Dll) || !File.Exists(saved) || File.ReadAllText(saved) != stamp)
        {
            Compile();
            File.WriteAllText(saved, stamp);
        }
        return Dll;
    }

    // Commands that share a build directory take turns, so none reads or overwrites the work of another.
    private void Wait()
    {
        Directory.CreateDirectory(build);
        for (var tries = 0; turn is null; tries++)
            try { turn = new FileStream(Path.Combine(build, "turn"), FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None); }
            catch (IOException) when (tries < 600) { Thread.Sleep(100); }
            catch (IOException) { throw new Problem($"another command has used {build} for a minute"); }
    }

    public void Dispose() => turn?.Dispose();

    // The service checks its own rules and routes when it starts.
    public async Task Check()
    {
        Build();
        await using var service = new Service(Dll, root);
        await service.Start();
    }

    private void Compile()
    {
        List<string> arguments = ["build", "Stockroom.csproj", "-c", "Release", "--artifacts-path", build, "-nologo", "-v", "q",
            "-nr:false", "-p:NuGetAudit=false", "-p:UseSharedCompilation=false"];
        if (Environment.GetEnvironmentVariable("STOCKROOM_RESTORE") is { } sources) arguments.Add($"-p:RestoreSources={sources}");
        var start = new ProcessStartInfo("dotnet", arguments) { WorkingDirectory = root, RedirectStandardOutput = true };
        using var process = Process.Start(start)!;
        var output = process.StandardOutput.ReadToEnd();
        process.WaitForExit();
        if (process.ExitCode == 0) return;
        var errors = output.Split('\n').Where(l => l.Contains(": error ")).Select(l =>
            Regex.Replace(l.Replace(root + Path.DirectorySeparatorChar, ""), @"\s*\[[^\]]*\]\s*$", "").Trim()).Distinct().ToList();
        throw new Problem(errors.Count > 0 ? string.Join('\n', errors) : output);
    }

    public string Show(string name)
    {
        var file = Load().Find(name).File;
        return $"// {file}\n{File.ReadAllText(Path.Combine(root, file))}";
    }

    public async Task<string> CreateRequest(string name, string verb, string path, string text, string[] fields)
    {
        var file = Path.Combine(root, "Features", name + ".cs");
        Identifier(name);
        if (!path.StartsWith('/')) throw new Problem($"{path}: a path starts with /");
        verb = verb.ToUpperInvariant();
        var parameters = Regex.Matches(path, @"\{(\w+)(?::(\w+))?\}").Select(m => $"{(m.Groups[2].Success ? m.Groups[2].Value : "string")} {m.Groups[1].Value}").ToList();
        var code = new StringBuilder();
        Wait();
        if (File.Exists(file)) throw new Problem($"Features/{name}.cs exists");
        // ASP.NET reports two routes that match the same path only at the first request.
        if (Load().Features.SelectMany(f => f.Routes).FirstOrDefault(r => r.Verb == verb && Shape(r.Path) == Shape(path)) is { } taken)
            throw new Problem($"{verb} {taken.Path} exists");
        if (verb is "GET" or "DELETE") // Such a request has no body, so fields come from the query.
        {
            parameters.AddRange(fields.Select(f => f.Split(':', 2)).Select(f => f.Length == 2 ? $"{f[1]} {f[0]}" : throw new Problem($"{f[0]}: write FIELD:TYPE")));
        }
        else if (fields.Length > 0)
        {
            var members = fields.Select(f => f.Split(':', 2)).Select(f => f.Length == 2 && f[0] != ""
                ? (Name: char.ToUpperInvariant(f[0][0]) + f[0][1..], Type: f[1]) : throw new Problem($"{f[0]}: write FIELD:TYPE")).ToList();
            // ASP.NET otherwise accepts "1" for a number.
            var strict = members.Any(m => m.Type.TrimEnd('?') is "int" or "long");
            if (strict) code.Append("using System.Text.Json.Serialization;\n\n");
            code.Append($"public sealed record {name}Input({string.Join(", ", members.Select(m =>
                (m.Type.TrimEnd('?') is "int" or "long" ? "[property: JsonNumberHandling(JsonNumberHandling.Strict)] " : "") + $"{m.Type} {m.Name}"))});\n\n");
            parameters.Add($"{name}Input input");
        }
        parameters.Add("Work work");
        code.Append($$"""
            internal static class {{name}}
            {
                [Route("{{verb}}", "{{path}}", {{Literal(text)}})]
                static Reply {{verb[0]}}{{verb[1..].ToLowerInvariant()}}({{string.Join(", ", parameters)}})
                {
                    return new Reply(501);
                }
            }

            """.ReplaceLineEndings("\n"));
        Directory.CreateDirectory(Path.GetDirectoryName(file)!);
        File.WriteAllText(file, code.ToString());
        return await Verified(name, file, null);
    }

    public async Task<string> CreateRule(string featureName, string name, int status, string text, string condition, string[] options)
    {
        Identifier(name);
        string? after = null, only = null;
        var first = false;
        for (var i = 0; i < options.Length; i++)
            switch (options[i])
            {
                case "--first": first = true; break;
                case "--after" when i + 1 < options.Length: after = options[++i]; break;
                case "--for" when i + 1 < options.Length: only = options[++i]; break;
                default: throw new Problem($"unknown option {options[i]}");
            }
        var feature = Load().Find(featureName);
        var route = feature.Routes.Find(r => only is null || r.Method.Name == only) ?? throw new Problem($"{feature.Name} has no route {only}");
        if (feature.Rules.Select(r => r.Method).Concat(feature.Routes.Select(r => r.Method)).Any(m => m.Name == name))
            throw new Problem($"{feature.Name} already has {name}");
        var previous = first ? null : after is null ? feature.Rules.LastOrDefault()
            : feature.Rules.Find(r => r.Method.Name == after) ?? throw new Problem($"{feature.Name} has no rule {after}");
        // Before the next rule or route in the file. A last rule is followed by the end of the class.
        var places = feature.Rules.Select(r => r.Line).Concat(feature.Routes.Select(r => r.Line)).Where(l => l > (previous?.Line ?? 0)).ToList();
        var used = route.Method.GetParameters().Where(p => Regex.IsMatch(condition, $@"\b{p.Name}\b"))
            .Select(p => $"{Model.Name(p.ParameterType)} {p.Name}");
        var file = Path.Combine(root, feature.File);
        var saved = File.ReadAllBytes(file);
        var before = File.ReadAllText(file);
        var ending = before.Contains("\r\n") ? "\r\n" : "\n";
        var lines = before.Split('\n').ToList();
        var index = places.Count > 0 ? places.Min() - 1 : lines.FindIndex(previous!.Line, l => l.TrimEnd() == "}");
        if (index < 0) throw new Problem($"{feature.File}: no place found after {previous!.Method.Name}");
        while (index > 0 && Regex.IsMatch(lines[index - 1], @"^\s*(//|\[|/?\*)")) index--;
        if (places.Count == 0) lines.Insert(index++, ending == "\n" ? "" : "\r");
        lines.InsertRange(index, new[]
        {
            $"    [Rule({status}, {Literal(text)}{(only is null ? "" : $", For = nameof({only})")})]",
            $"    static bool {name}({string.Join(", ", used)}) => {condition};",
            "",
        }.Take(places.Count == 0 ? 2 : 3).Select(l => ending == "\n" ? l : l + "\r"));
        File.WriteAllText(file, string.Join('\n', lines), new UTF8Encoding(saved is [0xEF, 0xBB, 0xBF, ..]));
        return await Verified(feature.Name, file, saved);
    }

    // Parameter names, a trailing slash and case do not tell routes apart. Types do.
    private static string Shape(string path) => Regex.Replace(path, @"\{\w+", "{").TrimEnd('/').ToUpperInvariant();

    private static void Identifier(string name)
    {
        if (!Regex.IsMatch(name, "^[A-Z][A-Za-z0-9]*$")) throw new Problem($"{name} is no PascalCase name");
    }

    private static string Literal(string text) => $"\"{text.ReplaceLineEndings(" ").Replace("\\", "\\\\").Replace("\"", "\\\"")}\"";

    // A change that does not compile is taken back.
    private async Task<string> Verified(string feature, string file, byte[]? before)
    {
        try
        {
            await Check();
            return Load().Describe(feature);
        }
        catch (Problem problem)
        {
            if (before is null) File.Delete(file);
            else File.WriteAllBytes(file, before);
            throw new Problem($"{problem.Message}\nnothing changed");
        }
    }

    public async Task Call(string[] requests)
    {
        Build();
        await using var service = new Service(Dll, root);
        await service.Start();
        foreach (var request in requests)
            if (request == "restart") await service.Start();
            else Console.WriteLine(await service.Send(request));
    }
}
