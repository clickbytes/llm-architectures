using Warehouse;
using History;
using Reservations;
using Modules;

public sealed class GatewayModule : IAppModule
{
    public void Register(IModuleBuilder builder)
    {
        builder.WithIdentity("stock.gateway", "1.0.0");
        builder.Messages.Require<Lookup>();
        builder.Messages.Require<ListHistory>();
        builder.Messages.Require<Reserve>();
        builder.Messages.Require<Complete>();
        builder.Services.AddSingleton<IModuleEndpoints, Gateway>();
    }
}

internal sealed class Gateway(
    IClient<Lookup, Reply<Balance>> clientLookup,
    IClient<ListHistory, Reply<List<Movement>>> clientListHistory,
    IClient<Reserve, Reply<Created>> clientReserve,
    IClient<Complete, Reply> clientComplete) : IModuleEndpoints
{
    public void Map(IEndpointRouteBuilder routes, IAvailability application)
    {
        routes.MapGet("/stock/{sku}", async (string sku, CancellationToken ct) =>
            (await clientLookup.SendAsync(new Lookup(sku), ct)).Http());
        routes.MapGet("/history", async (CancellationToken ct) =>
            (await clientListHistory.SendAsync(new ListHistory(), ct)).Http());
        routes.MapPost("/reservations", async (ReservationInput input, CancellationToken ct) =>
            (await clientReserve.SendAsync(new Reserve(input), ct)).Http());
        routes.MapPost("/reservations/{id:long}/cancel", async (long id, CancellationToken ct) =>
            (await clientComplete.SendAsync(new Complete(id, false), ct)).Http());
        routes.MapPost("/reservations/{id:long}/dispatch", async (long id, CancellationToken ct) =>
            (await clientComplete.SendAsync(new Complete(id, true), ct)).Http());
    }
}
