internal static class Inventory
{
    public static void Map(WebApplication app)
    {
        app.MapGet("/stock/{sku}", (string sku) => StockService.Lookup(sku).Http());
        app.MapGet("/history", () => ReservationService.History().Http());
        app.MapPost("/reservations", (ReservationInput input) => ReservationService.Reserve(input).Http());
        app.MapPost("/reservations/{id:long}/cancel", (long id) => ReservationService.Cancel(id).Http());
        app.MapPost("/reservations/{id:long}/dispatch", (long id) => ReservationService.Dispatch(id).Http());
    }
}
