using Modules;
namespace Warehouse;

public sealed class LookupHandler : IHandler<Lookup, Reply>
{
    public Task<Reply> HandleAsync(Lookup request, CancellationToken ct)
        => Task.FromResult(Execute(request));

    public static Reply Execute(Lookup request)
    {
        using var db = Storage.Open();
        using var cmd = db.Sql(Storage.Availability, null, ("$sku", request.Sku));
        return cmd.ExecuteScalar() is long available
            ? new Reply(200, new Balance(request.Sku, available)) : new Reply(404);
    }
}
