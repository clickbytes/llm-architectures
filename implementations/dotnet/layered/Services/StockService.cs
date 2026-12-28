internal static class StockService
{
    public static Reply Lookup(string sku)
    {
        using var db = new DbSession();
        return StockRepository.Available(db, sku) is long available
            ? new Reply(200, new Balance(sku, available)) : new Reply(404);
    }
}
