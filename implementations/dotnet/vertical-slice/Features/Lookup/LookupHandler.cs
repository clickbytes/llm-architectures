public sealed record Lookup(string Sku);

internal static class LookupHandler
{
    public static Reply Execute(Lookup request)
    {
        using var db = Storage.Open();
        using var cmd = db.Sql(Storage.Availability, null, ("$sku", request.Sku));
        return cmd.ExecuteScalar() is long available
            ? new Reply(200, new Balance(request.Sku, available)) : new Reply(404);
    }

    public static void Map(WebApplication app)
    {
        app.MapGet("/stock/{sku}", (string sku) => LookupHandler.Execute(new Lookup(sku)).Http());
    }
}
