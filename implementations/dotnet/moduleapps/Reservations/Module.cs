using Modules;
namespace Reservations;

public sealed class ReservationsModule : IAppModule
{
    public void Register(IModuleBuilder builder)
    {
        builder.WithIdentity("stock.reservations", "1.0.0");
        builder.Messages.Handle<Reserve, Reply<Created>, ReserveHandler>();
        builder.Messages.Handle<Complete, Reply, CompleteHandler>();
    }
}
