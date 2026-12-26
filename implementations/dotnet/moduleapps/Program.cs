using Warehouse;
using History;
using Reservations;
using Modules.Hosting;

Storage.Initialize();
var builder = ModuleApp.CreateBuilder(args).UseManifest("application.json");
builder.Modules.Add<WarehouseModule>().Required();
builder.Modules.Add<HistoryModule>().Required();
builder.Modules.Add<ReservationsModule>().Required();
builder.Modules.Add<GatewayModule>().Required();
await using var app = builder.Build();
await app.RunAsync();
