using System.Reflection;
using System.Runtime.Loader;
using System.Text;

// The compiled service as reflection sees it. Kit.cs in the service defines the attributes.
internal sealed class Model
{
    private const BindingFlags Declared =
        BindingFlags.Static | BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.DeclaredOnly;
    private readonly string root;

    public List<Feature> Features { get; }

    // Loads from memory, so that the next build can overwrite the file.
    public static Assembly Load(string dll)
    {
        var resolver = new AssemblyDependencyResolver(dll);
        var context = new AssemblyLoadContext("service");
        context.Resolving += (_, name) => resolver.ResolveAssemblyToPath(name) is { } path ? context.LoadFromAssemblyPath(path) : null;
        return context.LoadFromStream(new MemoryStream(File.ReadAllBytes(dll)));
    }

    public Model(Assembly assembly, string root)
    {
        this.root = root;
        Features = [.. assembly.GetTypes().Select(Read).Where(f => f.Routes.Count > 0).OrderBy(f => f.Name)];
        if (Features.Count == 0) throw new Problem("no method in this project carries a [Route] attribute");
        foreach (var feature in Features)
            foreach (var rule in feature.Rules)
                foreach (var route in feature.Routes.Where(r => rule.For is null || rule.For == r.Method.Name))
                    if (rule.Method.ReturnType != typeof(bool) || rule.Method.GetParameters().Any(p => !route.Supplies(p)))
                        throw new Problem($"{feature.File}:{rule.Line}: rule {rule.Method.Name} must return bool and take only parameters of {route.Method.Name}");
    }

    private Feature Read(Type type)
    {
        var routes = new List<Route>();
        var rules = new List<Rule>();
        var file = "";
        foreach (var method in type.GetMethods(Declared))
            foreach (var attribute in method.GetCustomAttributes())
            {
                dynamic a = attribute;
                switch (attribute.GetType().Name)
                {
                    case "RouteAttribute": routes.Add(new(method, a.Verb, a.Path, a.Text, a.Line)); file = a.File; break;
                    case "RuleAttribute": rules.Add(new(method, a.Status, a.Text, a.For, a.Line)); break;
                }
            }
        return new(type.Name, file == "" ? "" : Path.GetRelativePath(root, file).Replace('\\', '/'),
            [.. rules.OrderBy(r => r.Line)], [.. routes.OrderBy(r => r.Line)]);
    }

    public Feature Find(string name) => Features.Find(f => f.Name.Equals(name, StringComparison.OrdinalIgnoreCase))
        ?? throw new Problem($"no feature {name}. Known: {string.Join(", ", Features.Select(f => f.Name))}");

    public string Describe(string? name = null)
    {
        var text = new StringBuilder();
        foreach (var feature in name is null ? Features : [Find(name)])
        {
            text.Append($"{feature.Name}  {feature.File}\n");
            foreach (var rule in feature.Rules)
                text.Append($"  {rule.Status} {rule.Method.Name}: {rule.Text}{(rule.For is null ? "" : $" ({rule.For} only)")}\n");
            foreach (var route in feature.Routes)
                text.Append($"  {route.Verb} {route.Path} -> {route.Method.Name}({string.Join(", ", route.Method.GetParameters().Select(Signature))}): {route.Text}\n");
        }
        return text.ToString();
    }

    private static string Signature(ParameterInfo parameter)
    {
        var nullable = new NullabilityInfoContext();
        var type = parameter.ParameterType;
        var fields = type.Assembly == parameter.Member.Module.Assembly && type.Name != "Work"
            ? $" {{ {string.Join(", ", type.GetProperties().Select(p => $"{Name(p.PropertyType, nullable.Create(p))} {p.Name}"))} }}" : "";
        return $"{Name(type, nullable.Create(parameter))} {parameter.Name}{fields}";
    }

    internal static string Name(Type type, NullabilityInfo? info = null)
    {
        if (Nullable.GetUnderlyingType(type) is { } inner) return Name(inner) + "?";
        var name = type.Name switch
        {
            "String" => "string", "Int32" => "int", "Int64" => "long", "Boolean" => "bool", "Object" => "object", var other => other,
        };
        if (type.IsArray) name = Name(type.GetElementType()!, info?.ElementType) + "[]";
        if (type.IsGenericType) name = $"{name[..name.IndexOf('`')]}<{string.Join(", ", type.GetGenericArguments().Select(a => Name(a)))}>";
        return !type.IsValueType && info?.ReadState == NullabilityState.Nullable ? name + "?" : name;
    }
}

internal sealed record Feature(string Name, string File, List<Rule> Rules, List<Route> Routes);
internal sealed record Rule(MethodInfo Method, int Status, string Text, string? For, int Line);
internal sealed record Route(MethodInfo Method, string Verb, string Path, string Text, int Line)
{
    public bool Supplies(ParameterInfo wanted) =>
        Method.GetParameters().Any(p => p.Name == wanted.Name && p.ParameterType == wanted.ParameterType);
}
