using System.Linq.Expressions;
using System.Reflection;
using System.Runtime.CompilerServices;
using Microsoft.Data.Sqlite;

// A feature is a static class. Kit finds it by reflection, so nothing registers it.
// A [Route] method answers one route. The [Rule] methods of its class run before it in
// source order. The first one that returns false ends the request with its status.
[AttributeUsage(AttributeTargets.Method)]
public sealed class RouteAttribute(string verb, string path, string text,
    [CallerFilePath] string file = "", [CallerLineNumber] int line = 0) : Attribute
{
    public string Verb => verb;
    public string Path => path;
    public string Text => text;
    public string File => file;
    public int Line => line;
}

[AttributeUsage(AttributeTargets.Method)]
public sealed class RuleAttribute(int status, string text,
    [CallerFilePath] string file = "", [CallerLineNumber] int line = 0) : Attribute
{
    public int Status => status;
    public string Text => text;
    public string File => file;
    public int Line => line;
    public string? For { get; init; } // Route method the rule is limited to
}

// One connection per request, opened on first use. Routes other than GET hold an
// immediate transaction from then on. Kit commits it for a status below 400.
public sealed class Work : IDisposable
{
    private SqliteConnection? db;
    private SqliteTransaction? tx;
    internal bool Writes;

    public SqliteCommand Sql(string sql, params (string Key, object Value)[] args)
    {
        db ??= Storage.Open();
        if (Writes) tx ??= db.BeginTransaction(deferred: false);
        return db.Sql(sql, tx, args);
    }

    public object? Find(string sql, params (string Key, object Value)[] args)
    {
        using var command = Sql(sql, args);
        return command.ExecuteScalar();
    }

    internal void Commit() => tx?.Commit();

    public void Dispose()
    {
        tx?.Dispose();
        db?.Dispose();
    }
}

internal static class Kit
{
    private const BindingFlags Declared =
        BindingFlags.Static | BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.DeclaredOnly;

    public static void Map(WebApplication app)
    {
        var known = new HashSet<string>();
        foreach (var feature in typeof(Kit).Assembly.GetTypes())
        {
            var routes = feature.GetMethods(Declared).Where(m => m.IsDefined(typeof(RouteAttribute))).ToList();
            foreach (var rule in feature.GetMethods(Declared).Select(m => m.GetCustomAttribute<RuleAttribute>()).OfType<RuleAttribute>())
                if (!routes.Any(r => rule.For is null || rule.For == r.Name))
                    throw new InvalidOperationException($"{rule.File}:{rule.Line}: rule guards no route of {feature.Name}");
            foreach (var method in routes)
            {
                var route = method.GetCustomAttribute<RouteAttribute>()!;
                if (!known.Add($"{route.Verb} {route.Path}".ToUpperInvariant()))
                    throw new InvalidOperationException($"{route.File}:{route.Line}: a second {route.Verb} {route.Path}");
                var rules = Rules(feature, method);
                var types = method.GetParameters().Select(p => p.ParameterType).Append(method.ReturnType);
                app.MapMethods(route.Path, [route.Verb], method.CreateDelegate(Expression.GetDelegateType([.. types])))
                    .AddEndpointFilter((context, next) => Run(context, next, rules, route.Verb != "GET"));
            }
        }
        // ASP.NET otherwise reports a handler that it cannot bind at the first request, for every route.
        foreach (var source in ((IEndpointRouteBuilder)app).DataSources) _ = source.Endpoints;
    }

    private static async ValueTask<object?> Run(EndpointFilterInvocationContext context,
        EndpointFilterDelegate next, List<(int Status, Func<IList<object?>, bool> Holds)> rules, bool writes)
    {
        // ASP.NET runs filters even after it failed to bind a parameter and set status 400.
        if (context.HttpContext.Response.StatusCode != 200) return Results.Empty;
        var work = context.HttpContext.RequestServices.GetRequiredService<Work>();
        work.Writes = writes;
        foreach (var (status, holds) in rules)
            if (!holds(context.Arguments))
            {
                work.Dispose(); // Release the lock before the reply is sent.
                return Results.StatusCode(status);
            }
        var reply = (Reply)(await next(context))!;
        if (reply.Status < 400) work.Commit();
        work.Dispose();
        return reply.Http();
    }

    private static List<(int, Func<IList<object?>, bool>)> Rules(Type feature, MethodInfo route)
    {
        var supplied = route.GetParameters();
        var rules = new List<(int, Func<IList<object?>, bool>)>();
        foreach (var (method, rule) in feature.GetMethods(Declared)
            .Select(m => (m, m.GetCustomAttribute<RuleAttribute>())).Where(r => r.Item2 is not null).OrderBy(r => r.Item2!.Line))
        {
            if (rule!.For is not null && rule.For != route.Name) continue;
            var positions = method.GetParameters().Select(wanted => Array.FindIndex(supplied,
                p => p.Name == wanted.Name && p.ParameterType == wanted.ParameterType)).ToArray();
            if (positions.Contains(-1) || method.ReturnType != typeof(bool))
                throw new InvalidOperationException($"{rule.File}:{rule.Line}: rule {method.Name} must return bool and "
                    + $"take only parameters of {feature.Name}.{route.Name}");
            rules.Add((rule.Status, values => (bool)method.Invoke(null, BindingFlags.DoNotWrapExceptions, null,
                [.. positions.Select(i => values[i])], null)!));
        }
        return rules;
    }
}
