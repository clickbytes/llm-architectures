using Modules;
namespace Warehouse;

public sealed class LookupHandler : IHandler<Lookup, Reply<Balance>>
{
    public Task<Reply<Balance>> HandleAsync(Lookup request, CancellationToken ct)
        => Task.FromResult(Execute(request));

    public static Reply<Balance> Execute(Lookup request)
    {
        using var db = Storage.Open();
        using var cmd = db.Sql(Storage.Availability, null, ("$sku", request.Sku));
        return cmd.ExecuteScalar() is long available
            ? new Reply<Balance>(200, new Balance(request.Sku, available)) : new Reply<Balance>(404);
    }
}
