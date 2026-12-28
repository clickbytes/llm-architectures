using Modules;
namespace Reservations;

[Operation("stock.complete", 1, "Complete operation.")]
public sealed record Complete(long Id, bool Dispatch) : ICommand<Reply>;
