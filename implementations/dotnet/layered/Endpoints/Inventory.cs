internal static class Inventory
{
    public static void Map(WebApplication app)
    {
        app.MapGet("/stock/{sku}", (string sku) => LookupHandler.Execute(new Lookup(sku)).Http());
        app.MapGet("/history", () => ListHistoryHandler.Execute(new ListHistory()).Http());
        app.MapPost("/reservations", (ReservationInput input) => ReserveHandler.Execute(new Reserve(input)).Http());
        app.MapPost("/reservations/{id:long}/cancel", (long id) => CompleteHandler.Execute(new Complete(id, false)).Http());
        app.MapPost("/reservations/{id:long}/dispatch", (long id) => CompleteHandler.Execute(new Complete(id, true)).Http());
    }
}
