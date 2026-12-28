using Modules;
namespace Reservations;

[Operation("stock.reserve", 1, "Reserve operation.")]
public sealed record Reserve(ReservationInput Input) : ICommand<Reply<Created>>;
