using System.Reflection;
using System.Reflection.Emit;
using System.Reflection.Metadata;
using System.Reflection.Metadata.Ecma335;
using System.Runtime.CompilerServices;
using System.Text.RegularExpressions;

// Follows the calls of one HTTP route through the compiled service. It needs no
// attributes, so it works on any design: routes come from the Map calls in the
// instructions, places from the debug symbols, text from the source files.
internal sealed class Trace
{
    private const BindingFlags All = BindingFlags.Instance | BindingFlags.Static | BindingFlags.Public
        | BindingFlags.NonPublic | BindingFlags.DeclaredOnly;
    private static readonly Dictionary<short, OpCode> Codes = typeof(OpCodes).GetFields()
        .Select(f => f.GetValue(null)).OfType<OpCode>().ToDictionary(c => c.Value);
    private const string Startup = "startup"; // schema and registration, reached from the entry point
    private readonly Assembly assembly;
    private readonly MetadataReader symbols;
    private readonly string root;
    private readonly Dictionary<string, string[]> sources = [];
    private readonly ILookup<string, FieldInfo> constants;

    public List<(string Verb, string Path, List<MethodBase> Entry)> Routes { get; } = [];

    public Trace(Assembly assembly, string pdb, string root)
    {
        (this.assembly, this.root) = (assembly, root);
        symbols = MetadataReaderProvider.FromPortablePdbStream(new MemoryStream(File.ReadAllBytes(pdb))).GetMetadataReader();
        // The compiler copies constants into their users, so only the value leads back.
        constants = assembly.GetTypes().SelectMany(t => t.GetFields(All)).Where(f => f.IsLiteral && f.GetRawConstantValue() is string { Length: > 0 })
            .ToLookup(f => (string)f.GetRawConstantValue()!);
        foreach (var method in assembly.GetTypes().SelectMany(Members)) FindRoutes(method);
        if (Routes.Count == 0) throw new Problem("no route found in the compiled service");
        Routes.Add((Startup, "", [assembly.EntryPoint!]));
        Routes.Sort((a, b) => string.CompareOrdinal($"{a.Path} {a.Verb}", $"{b.Path} {b.Verb}"));
    }

    private static IEnumerable<MethodBase> Members(Type type) => type.GetMethods(All).Cast<MethodBase>().Concat(type.GetConstructors(All));

    private void FindRoutes(MethodBase method)
    {
        foreach (var attribute in method.GetCustomAttributes().Where(a => a.GetType().Name == "RouteAttribute" && a.GetType().Assembly == assembly))
        {
            dynamic route = attribute;
            var rules = method.DeclaringType!.GetMethods(All)
                .Select(m => (Method: m, Rule: m.GetCustomAttributes().FirstOrDefault(a => a.GetType().Name == "RuleAttribute")))
                .Where(r => r.Rule is not null && ((dynamic)r.Rule).For is null or string)
                .Where(r => ((dynamic)r.Rule!).For is not string only || only == method.Name).OrderBy(r => (int)((dynamic)r.Rule!).Line);
            Routes.Add((route.Verb, route.Path, [.. rules.Select(r => (MethodBase)r.Method), method]));
        }
        string? path = null;
        MethodBase? handler = null;
        foreach (var (code, operand) in Instructions(method))
            if (operand is string text) path = text;
            else if (code == OpCodes.Ldftn && operand is MethodBase target) handler = target;
            else if (operand is MethodBase { Name: "MapGet" or "MapPost" or "MapPut" or "MapPatch" or "MapDelete" } map && path is not null && handler is not null)
            {
                Routes.Add((map.Name[3..].ToUpperInvariant(), path, [handler]));
                handler = null;
            }
    }

    // Methods and constants of the service in the order a reader of the route meets them.
    private List<MemberInfo> Follow(List<MethodBase> entry)
    {
        var startup = entry[0] == assembly.EntryPoint;
        var found = new List<MemberInfo>();
        entry.ForEach(Visit);
        return found;

        void Visit(MethodBase method)
        {
            if (found.Contains(method)) return;
            // Startup names route handlers without running them.
            if (startup && method.Name.StartsWith('<') && !method.Name.StartsWith("<Main>")) return;
            found.Add(method);
            foreach (var (code, operand) in Instructions(method))
                if (operand is string text)
                {
                    // Equal texts in two classes: the own class comes first, a private constant of another one never applies.
                    var constant = constants[text].Where(f => !f.IsPrivate || Outer(f.DeclaringType!) == Outer(method.DeclaringType!))
                        .OrderBy(f => Outer(f.DeclaringType!) != Outer(method.DeclaringType!)).FirstOrDefault();
                    if (constant is not null && !found.Contains(constant)) found.Add(constant);
                }
                else if (operand is FieldInfo { IsStatic: true, IsInitOnly: true } field && field.DeclaringType!.Assembly == assembly && !field.Name.StartsWith('<'))
                {
                    if (!found.Contains(field)) found.Add(field);
                }
                else if (operand is MethodBase { DeclaringType: { } type } called && type.Assembly == assembly)
                {
                    if (type.IsInterface) Implementations(type, called).ForEach(Visit);
                    Visit(called is MethodInfo { IsGenericMethod: true } generic ? generic.GetGenericMethodDefinition() : called);
                    if (code == OpCodes.Newobj) Handlers(type).ForEach(Visit);
                }
                else if (startup && operand is MethodInfo { IsGenericMethod: true } registration)
                    foreach (var part in registration.GetGenericArguments().Where(t => t.Assembly == assembly && t.IsClass
                        && !t.GetInterfaces().Any(i => i.IsGenericType))) // records and message handlers
                        foreach (var hook in part.GetMethods(All).Where(m => m.IsVirtual && !m.IsSpecialName)) Visit(hook);
        }
    }

    private static Type Outer(Type type) => type.DeclaringType is { } outer ? Outer(outer) : type;

    // Which class the container picks shows only at run time, so all of them count.
    private List<MethodBase> Implementations(Type contract, MethodBase called)
    {
        var found = new List<MethodBase>();
        foreach (var type in assembly.GetTypes().Where(t => t is { IsClass: true, IsAbstract: false, ContainsGenericParameters: false } && t.IsAssignableTo(contract)))
        {
            var map = type.GetInterfaceMap(contract);
            var at = Array.FindIndex(map.InterfaceMethods, m => m.MetadataToken == called.MetadataToken);
            if (at >= 0 && map.TargetMethods[at].DeclaringType!.Assembly == assembly) found.Add(map.TargetMethods[at]);
        }
        return found;
    }

    // A message leads to the class that implements a generic interface for it, such as IHandler<Reserve, ...>.
    private List<MethodBase> Handlers(Type message) => [.. assembly.GetTypes().Where(t => t.GetInterfaces().Any(i =>
            i.IsGenericType && i.Namespace != "System" && i.GetGenericArguments()[0] == message))
        .SelectMany(t => t.GetMethods(All)).Where(m => m.GetParameters().FirstOrDefault()?.ParameterType == message && m.IsVirtual)];

    private IEnumerable<(OpCode Code, object? Operand)> Instructions(MethodBase method)
    {
        // The body of an async method or an iterator lives in a generated type.
        if (method.GetCustomAttribute<StateMachineAttribute>() is { } machine)
            method = machine.StateMachineType.GetMethod("MoveNext", All)!;
        if (method.GetMethodBody()?.GetILAsByteArray() is not { } il) yield break;
        var types = method.DeclaringType!.IsGenericType ? method.DeclaringType.GetGenericArguments() : null;
        var arguments = method.IsGenericMethod ? method.GetGenericArguments() : null;
        for (var i = 0; i < il.Length;)
        {
            var code = Codes[il[i] == 0xFE ? unchecked((short)(0xFE00 | il[++i])) : il[i]];
            i++;
            object? operand = null;
            switch (code.OperandType)
            {
                case OperandType.InlineString: operand = method.Module.ResolveString(BitConverter.ToInt32(il, i)); break;
                case OperandType.InlineMethod:
                    try { operand = method.Module.ResolveMethod(BitConverter.ToInt32(il, i), types, arguments); }
                    catch (Exception e) when (e is IOException or TypeLoadException or MissingMemberException) { } // outside the service
                    break;
                case OperandType.InlineField:
                    try { operand = method.Module.ResolveField(BitConverter.ToInt32(il, i), types, arguments); }
                    catch (Exception e) when (e is IOException or TypeLoadException or MissingMemberException) { }
                    break;
            }
            i += code.OperandType switch
            {
                OperandType.InlineNone => 0,
                OperandType.ShortInlineBrTarget or OperandType.ShortInlineI or OperandType.ShortInlineVar => 1,
                OperandType.InlineVar => 2,
                OperandType.InlineI8 or OperandType.InlineR => 8,
                OperandType.InlineSwitch => 4 + 4 * BitConverter.ToInt32(il, i),
                _ => 4,
            };
            yield return (code, operand);
        }
    }

    private string[] Source(string file) => sources.TryGetValue(file, out var lines) ? lines
        : sources[file] = File.ReadAllText(Path.Combine(root, file)).ReplaceLineEndings("\n").Split('\n');

    // File and one-based first and last line, or null for generated code.
    private (string File, int First, int Last)? Place(MemberInfo member)
    {
        if (member is FieldInfo field)
        {
            foreach (var path in Directory.EnumerateFiles(root, "*.cs", SearchOption.AllDirectories).Select(Relative).Where(f => !Regex.IsMatch(f, "^(bin|obj)/")))
            {
                var text = Source(path);
                var home = Array.FindIndex(text, l => Regex.IsMatch(l, $@"\b(class|struct|record|interface)\s+{field.DeclaringType!.Name.Split('`')[0]}\b"));
                var at = home < 0 ? -1 : Array.FindIndex(text, home, l => Regex.IsMatch(l, $@"\b(const|readonly)\s.*\b{field.Name}\s*(=|$)"));
                if (at >= 0) return (path, at + 1, End(text, at) + 1);
            }
            return null;
        }
        var method = (MethodBase)member;
        if (method.GetCustomAttribute<StateMachineAttribute>() is { } machine) method = machine.StateMachineType.GetMethod("MoveNext", All)!;
        var debug = symbols.GetMethodDebugInformation(MetadataTokens.MethodDefinitionHandle(method.MetadataToken & 0xFFFFFF));
        var points = debug.GetSequencePoints().Where(p => !p.IsHidden).ToList();
        if (points.Count == 0) return null;
        var file = Relative(symbols.GetString(symbols.GetDocument(points[0].Document).Name));
        if (!File.Exists(Path.Combine(root, file))) return null;
        var lines = Source(file);
        var (first, last) = (points.Min(p => p.StartLine) - 1, points.Max(p => p.EndLine) - 1);
        // Symbols start at the first statement. Go up to the declaration and down to its closing brace.
        var type = member.DeclaringType!.Name.Split('`')[0];
        var record = Regex.IsMatch(member.Name, "^(get_|set_|\\.ctor$)") ? Array.FindIndex(lines, l => Regex.IsMatch(l, $@"\brecord\s+(class\s+|struct\s+)?{type}{(member.DeclaringType.IsGenericType ? "<" : @"\b(?!<)")}")) : -1;
        if (record >= 0)
        {
            for ((first, last) = (record, record); Depth(lines[first..(last + 1)]) > 0; last++) { }
            return Annotated(first, last);
        }
        // A handler starts at its Map call, any other lambda or local function belongs to the method around it.
        var around = Regex.Match(member.Name, "^<(.+)>[bg]__").Groups[1].Value;
        var name = Routes.Any(r => r.Entry.Contains(member)) && around != "" ? @"\.Map\w+\("
            : around != "" ? Named(around)
            : member is ConstructorInfo ? $@"\b(class|struct)\s+{type}\b|\b{type}\s*\("
            : Regex.IsMatch(member.Name, "^[gs]et_") ? $@"\b{member.Name[4..]}\b"
            : Named(member.Name);
        var start = first;
        while (start > 0 && !Regex.IsMatch(lines[start], name)) start--;
        if (Regex.IsMatch(lines[start], name)) first = start;
        while (last + 1 < lines.Length && Indent(lines[last + 1]) > Indent(lines[first])) last++;
        while (lines[last].Trim() == "") last--;
        if (last + 1 < lines.Length && last > first && lines[last + 1].StartsWith(lines[first][..Indent(lines[first])] + "}")) last++;
        return Annotated(first, last);

        (string, int, int) Annotated(int from, int to)
        {
            while (from > 0 && Regex.IsMatch(lines[from - 1], @"^\s*(\[.*\]\s*$|//)")) from--;
            return (file, from + 1, to + 1);
        }
    }

    private static string Named(string method) => $@"(?<=[\w>\]?)]\s+)(?<!\b(return|new|await)\s+){Regex.Escape(method.Split('.')[^1])}\s*(<[^>]*>)?\(";

    // The line that ends a declaration: its semicolon, outside of a raw text and of any bracket.
    private static int End(string[] lines, int at)
    {
        var (raw, depth) = (false, 0);
        for (var i = at; i < lines.Length; i++)
        {
            var quotes = Regex.Count(lines[i], "\"\"\"");
            if (!raw && quotes == 0) depth += lines[i].Count(c => c is '(' or '[' or '{') - lines[i].Count(c => c is ')' or ']' or '}');
            raw ^= quotes % 2 == 1;
            if (!raw && depth <= 0 && Regex.IsMatch(lines[i], @";\s*(//.*)?$")) return i;
        }
        return at;
    }

    private static int Depth(string[] lines) => lines.Sum(l => l.Count(c => c == '(') - l.Count(c => c == ')'));

    private static int Indent(string line) => line.Length - line.TrimStart().Length;

    private string Relative(string path) => Path.GetRelativePath(root, path).Replace('\\', '/');

    // Overlapping places are merged. Files keep the order in which the route reaches them.
    private List<(string File, int First, int Last, string Names)> Places(List<MethodBase> entry)
    {
        var places = new List<(string File, int First, int Last, string Names)>();
        foreach (var member in Follow(entry))
        {
            if (Place(member) is not { } place) continue;
            var name = member.Name.StartsWith('<') ? "" : member is ConstructorInfo || member.Name.StartsWith("get_") ? member.DeclaringType!.Name.Split('`')[0] : member.Name;
            var same = places.FindIndex(p => p.File == place.File && p.First <= place.Last && place.First <= p.Last);
            if (same < 0) places.Add((place.File, place.First, place.Last, name));
            else places[same] = (place.File, Math.Min(places[same].First, place.First), Math.Max(places[same].Last, place.Last), places[same].Names);
        }
        return places;
    }

    private List<(string Verb, string Path, List<MethodBase> Entry)> Select(string? route)
    {
        var chosen = Routes.Where(r => route is null || Plain($"{r.Verb} {r.Path}") == Plain(route)).ToList();
        return chosen.Count > 0 ? chosen : throw new Problem($"no route {route}. {Nearest(route!)}");
    }

    // A large service has thousands of routes, so only those that share most words are named.
    private string Nearest(string route)
    {
        const int shown = 12;
        var known = Routes.ConvertAll(r => $"{r.Verb} {r.Path}".Trim());
        if (known.Count <= shown) return $"Known: {string.Join(", ", known)}";
        var asked = Words(route);
        return $"Nearest of {known.Count}: {string.Join(", ", known.OrderByDescending(r => Words(r).Intersect(asked).Count()).ThenBy(r => r.Length).Take(shown))}";
    }

    private static HashSet<string> Words(string route) => [.. Regex.Matches(route.ToLowerInvariant(), @"\w+").Select(m => m.Value)];

    // Requirements often write {id} where the source has {id:long}.
    private static string Plain(string route) => Regex.Replace(route.Trim(), @"\{(\w+)[^}]*\}", "{$1}").ToUpperInvariant();

    public string Describe(string? route) => string.Concat(Select(route).Select(r => $"{r.Verb} {r.Path}".Trim() + "\n"
        + string.Concat(Places(r.Entry).GroupBy(p => p.File).Select(file => $"  {file.Key}: {string.Join(", ", file.OrderBy(p => p.First)
            .Select(p => $"{Lines(p.First, p.Last)} {p.Names}".TrimEnd()))}\n"))));

    private static string Lines(int first, int last) => last > first ? $"{first}-{last}" : $"{first}";

    public string Text(string route) => string.Concat(Places([.. Select(route).SelectMany(r => r.Entry)]).GroupBy(p => p.File).Select(file =>
        $"// {file.Key} {string.Join(", ", file.OrderBy(p => p.First).Select(p => Lines(p.First, p.Last)))} of {Source(file.Key).Length - 1}\n" + string.Concat(file.OrderBy(p => p.First).Select(p => $"{string.Join('\n', Source(p.File)[(p.First - 1)..p.Last])}\n"))));
}
