internal static class StockRepository
{
    public static long? Available(DbSession db, string sku)
    {
        using var cmd = db.Sql(Storage.Availability, ("$sku", sku));
        return cmd.ExecuteScalar() as long?;
    }

    public static void Withdraw(DbSession db, string sku, int quantity)
    {
        using var cmd = db.Sql("UPDATE stock SET units = units - $qty WHERE sku = $sku",
            ("$qty", quantity), ("$sku", sku));
        cmd.ExecuteNonQuery();
    }
}
