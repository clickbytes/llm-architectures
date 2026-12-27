using Modules;
namespace History;

[Operation("stock.listhistory", 1, "ListHistory operation.")]
public sealed record ListHistory() : IQuery<Reply<List<Movement>>>;
