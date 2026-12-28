const string Help = """
    stockroom map [FEATURE]      features, their rules in order, routes and files
    stockroom show FEATURE       source of one feature
    stockroom trace ['VERB PATH']   files and lines each route runs through
    stockroom read 'VERB PATH'   source of the methods on that path, or of `startup`: schema and registration
    stockroom check              compile and start, print errors only
    stockroom create request NAME VERB PATH "TEXT" [FIELD:TYPE ...]
    stockroom create rule FEATURE NAME STATUS "TEXT" "CONDITION" [--first | --after RULE] [--for ROUTE]
    stockroom call 'VERB PATH [HEADER:VALUE ...] [JSON]' ...   send requests to a fresh service, `restart` keeps its data
    """;
try
{
    using var project = new Project(Directory.GetCurrentDirectory());
    switch (args)
    {
        case ["map"]: Console.Write(project.Load().Describe()); break;
        case ["map", var name]: Console.Write(project.Load().Describe(name)); break;
        case ["show", var name]: Console.Write(project.Show(name)); break;
        case ["trace"]: Console.Write(project.Trace().Describe(null)); break;
        case ["trace", var route]: Console.Write(project.Trace().Describe(route)); break;
        case ["read", var route]: Console.Write(project.Trace().Text(route)); break;
        case ["check"]: await project.Check(); Console.WriteLine("ok"); break;
        case ["create", "request", var name, var verb, var path, var text, .. var fields]:
            Console.Write(await project.CreateRequest(name, verb, path, text, fields)); break;
        case ["create", "rule", var feature, var name, var status, var text, var condition, .. var options]:
            Console.Write(await project.CreateRule(feature, name,
                (int.TryParse(status, out var code) && code is >= 400 and < 500 ? code : throw new Problem($"{status}: a rule answers with a status from 400 to 499")),
                text, condition, options)); break;
        case ["call", .. var requests] when requests.Length > 0: await project.Call(requests); break;
        default: Console.WriteLine(Help); return args.Length == 0 || args[0] is "help" or "--help" ? 0 : 2;
    }
    return 0;
}
catch (Problem problem)
{
    Console.Error.WriteLine(problem.Message);
    return 1;
}

internal sealed class Problem(string message) : Exception(message);
