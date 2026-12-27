using Modules;
namespace Warehouse;

public sealed class WarehouseModule : IAppModule
{
    public void Register(IModuleBuilder builder)
    {
        builder.WithIdentity("stock.warehouse", "1.0.0");
        builder.Messages.Handle<Lookup, Reply<Balance>, LookupHandler>();
    }
}
