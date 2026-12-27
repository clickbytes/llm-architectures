using System.Diagnostics;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;

internal sealed class Project(string root)
{
    // STOCKROOM_BUILD moves the build output, STOCKROOM_RESTORE replaces the package sources.
    private readonly string build = Environment.GetEnvironmentVariable("STOCKROOM_BUILD")
        ?? Path.Combine(Path.GetTempPath(), "stockroom-" + Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(root)))[..12]);
    private string Dll => Path.Combine(build, "bin", "Stockroom", "release", "Stockroom.dll");

    private IEnumerable<string> Sources() => Directory.EnumerateFiles(root, "*.cs*", SearchOption.AllDirectories)
        .Where(f => !Path.GetRelativePath(root, f).Split(Path.DirectorySeparatorChar).Any(part => part is "bin" or "obj"));

    public Model Load() => new(Model.Load(Build()), root);

    public Trace Trace() => new(Model.Load(Build()), Path.ChangeExtension(Dll, ".pdb"), root);

    private string Build()
    {
        if (!File.Exists(Path.Combine(root, "Stockroom.csproj"))) throw new Problem("run stockroom in the directory of Stockroom.csproj");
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

    public string CreateRequest(string name, string verb, string path, string text, string[] fields)
    {
        var file = Path.Combine(root, "Features", name + ".cs");
        Identifier(name);
        if (!path.StartsWith('/')) throw new Problem($"{path}: a path starts with /");
        if (File.Exists(file)) throw new Problem($"Features/{name}.cs exists");
        verb = verb.ToUpperInvariant();
        var parameters = Regex.Matches(path, @"\{(\w+)(?::(\w+))?\}").Select(m => $"{(m.Groups[2].Success ? m.Groups[2].Value : "string")} {m.Groups[1].Value}").ToList();
        var code = new StringBuilder();
        if (fields.Length > 0)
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
        return Verified(name, file, null);
    }

    public string CreateRule(string featureName, string name, int status, string text, string condition, string[] options)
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
        var next = first ? 0 : after is null ? feature.Rules.Count : feature.Rules.FindIndex(r => r.Method.Name == after) + 1;
        if (after is not null && next == 0) throw new Problem($"{feature.Name} has no rule {after}");
        var line = next < feature.Rules.Count ? feature.Rules[next].Line : feature.Routes[0].Line;
        var used = route.Method.GetParameters().Where(p => Regex.IsMatch(condition, $@"\b{p.Name}\b"))
            .Select(p => $"{Model.Name(p.ParameterType)} {p.Name}");
        var file = Path.Combine(root, feature.File);
        var before = File.ReadAllText(file);
        var ending = before.Contains("\r\n") ? "\r\n" : "\n";
        var lines = before.Split('\n').ToList();
        var index = line - 1;
        while (index > 0 && lines[index - 1].TrimStart().StartsWith("//")) index--;
        lines.InsertRange(index, new[]
        {
            $"    [Rule({status}, {Literal(text)}{(only is null ? "" : $", For = nameof({only})")})]",
            $"    static bool {name}({string.Join(", ", used)}) => {condition};",
            "",
        }.Select(l => ending == "\n" ? l : l + "\r"));
        File.WriteAllText(file, string.Join('\n', lines));
        return Verified(feature.Name, file, before);
    }

    private static void Identifier(string name)
    {
        if (!Regex.IsMatch(name, "^[A-Z][A-Za-z0-9]*$")) throw new Problem($"{name} is no PascalCase name");
    }

    private static string Literal(string text) => $"\"{text.ReplaceLineEndings(" ").Replace("\\", "\\\\").Replace("\"", "\\\"")}\"";

    // A change that does not compile is taken back.
    private string Verified(string feature, string file, string? before)
    {
        try
        {
            return Load().Describe(feature);
        }
        catch (Problem problem)
        {
            if (before is null) File.Delete(file);
            else File.WriteAllText(file, before);
            throw new Problem($"{problem.Message}\nnothing changed");
        }
    }

    public async Task Call(string[] requests)
    {
        Load();
        var data = Directory.CreateTempSubdirectory("stockroom-call-");
        Process? service = null;
        try
        {
            var log = new StringBuilder();
            var client = await Start();
            foreach (var request in requests)
            {
                if (request == "restart")
                {
                    service!.Kill();
                    service.WaitForExit();
                    client = await Start();
                    continue;
                }
                var parts = Regex.Match(request, @"^(\S+) (/\S*)((?: [\w-]+:\S*)*)(?: (.+))?$", RegexOptions.Singleline);
                if (!parts.Success) throw new Problem($"{request}: write VERB PATH [HEADER:VALUE ...] [JSON]");
                using var message = new HttpRequestMessage(new HttpMethod(parts.Groups[1].Value), parts.Groups[2].Value);
                foreach (var header in parts.Groups[3].Value.Split(' ', StringSplitOptions.RemoveEmptyEntries).Select(h => h.Split(':', 2)))
                    message.Headers.TryAddWithoutValidation(header[0], header[1]);
                if (parts.Groups[4].Success) message.Content = new StringContent(parts.Groups[4].Value, Encoding.UTF8, "application/json");
                log.Clear();
                using var reply = await client.SendAsync(message);
                Console.WriteLine($"{(int)reply.StatusCode} {await reply.Content.ReadAsStringAsync()}".TrimEnd());
                if ((int)reply.StatusCode == 500)
                    Console.WriteLine(string.Join('\n', log.ToString().Split('\n').SkipWhile(l => !l.Contains("Exception")).Take(3)).Replace(root + Path.DirectorySeparatorChar, ""));
            }

            async Task<HttpClient> Start()
            {
                var start = new ProcessStartInfo("dotnet", [Dll, "--urls=http://127.0.0.1:0"])
                { WorkingDirectory = data.FullName, RedirectStandardOutput = true, RedirectStandardError = true };
                var ready = new TaskCompletionSource<Uri>();
                service = Process.Start(start)!;
                service.EnableRaisingEvents = true;
                service.Exited += (_, _) => ready.TrySetException(new Problem($"the service stopped\n{log}"));
                service.OutputDataReceived += Read;
                service.ErrorDataReceived += Read;
                service.BeginOutputReadLine();
                service.BeginErrorReadLine();
                return new HttpClient { BaseAddress = await ready.Task };

                void Read(object _, DataReceivedEventArgs e)
                {
                    lock (log) log.AppendLine(e.Data);
                    if (Regex.Match(e.Data ?? "", @"Now listening on: (\S+)") is { Success: true } match) ready.TrySetResult(new Uri(match.Groups[1].Value));
                }
            }
        }
        finally
        {
            if (service is { HasExited: false }) service.Kill();
            service?.WaitForExit();
            data.Delete(recursive: true);
        }
    }
}
