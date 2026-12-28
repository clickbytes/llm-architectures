internal static class ListHistory
{
    [Route("GET", "/history", "All movements in order")]
    static Reply Get(Work work)
    {
        using var cmd = work.Sql("SELECT id, sku, action FROM history ORDER BY seq");
        using var reader = cmd.ExecuteReader();
        var rows = new List<Movement>();
        while (reader.Read()) rows.Add(new(reader.GetInt64(0), reader.GetString(1), reader.GetString(2)));
        return new Reply(200, rows);
    }
}
