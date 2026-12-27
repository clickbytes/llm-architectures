internal static class HistoryRepository
{
    public static List<Movement> List(DbSession db)
    {
        using var cmd = db.Sql("SELECT id, sku, action FROM history ORDER BY seq");
        using var reader = cmd.ExecuteReader();
        var rows = new List<Movement>();
        while (reader.Read()) rows.Add(new(reader.GetInt64(0), reader.GetString(1), reader.GetString(2)));
        return rows;
    }

    public static void Add(DbSession db, long id, string sku, string action)
    {
        using var cmd = db.Sql("INSERT INTO history(id, sku, action) VALUES ($id, $sku, $action)",
            ("$id", id), ("$sku", sku), ("$action", action));
        cmd.ExecuteNonQuery();
    }
}
