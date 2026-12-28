using Modules;
namespace History;

public sealed class HistoryModule : IAppModule
{
    public void Register(IModuleBuilder builder)
    {
        builder.WithIdentity("stock.history", "1.0.0");
        builder.Messages.Handle<ListHistory, Reply<List<Movement>>, ListHistoryHandler>();
    }
}
