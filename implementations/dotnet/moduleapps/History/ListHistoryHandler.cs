using Modules;
namespace History;

public sealed class ListHistoryHandler : IHandler<ListHistory, Reply<List<Movement>>>
{
    public Task<Reply<List<Movement>>> HandleAsync(ListHistory request, CancellationToken ct)
        => Task.FromResult(Execute(request));

    public static Reply<List<Movement>> Execute(ListHistory request)
    {
        using var db = Storage.Open();
        using var cmd = db.Sql("SELECT id, sku, action FROM history ORDER BY seq");
        using var reader = cmd.ExecuteReader();
        var rows = new List<Movement>();
        while (reader.Read()) rows.Add(new(reader.GetInt64(0), reader.GetString(1), reader.GetString(2)));
        return new Reply<List<Movement>>(200, rows);
    }
}
