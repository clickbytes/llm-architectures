namespace Warehouse;

internal static class LookupHandler
{
    public static Reply Execute(Lookup request)
    {
        using var db = Storage.Open();
        using var cmd = db.Sql(Storage.Availability, null, ("$sku", request.Sku));
        return cmd.ExecuteScalar() is long available
            ? new Reply(200, new Balance(request.Sku, available)) : new Reply(404);
    }
}
