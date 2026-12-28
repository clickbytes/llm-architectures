using Modules;
namespace Warehouse;

[Operation("stock.lookup", 1, "Lookup operation.")]
public sealed record Lookup(string Sku) : IQuery<Reply<Balance>>;
